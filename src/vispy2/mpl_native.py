"""One-shot semantic pyplot compilation with source-independent native interaction.

Select before creating figures: ``matplotlib.use('module://vispy2.mpl_native')``.
Sessions belong to figure managers. No hybrid controller is imported or used.
Lifecycle patterns follow src/vispy2/mpl_backend.py at VisPy2
fa5bb32ba12fcb603391ba0e8fbb69951362eb1b, blob
0ff118bb42a0c19d7cabc6319c416e5bfe181904. The compile/update path is independent. See docs/matplotlib-native.md for the bounded contract.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from os import getpid
from threading import get_ident, current_thread
import time
import warnings
from typing import TYPE_CHECKING, Any, cast

from matplotlib._pylab_helpers import Gcf
from matplotlib.backend_bases import CloseEvent, FigureCanvasBase, FigureManagerBase, _Backend

from . import _ipython
from ._matplotlib import DenseLinePerformanceWarning
from .mpl_bridge.semantic import CompiledFigure, SemanticImportError, compile_figure
from .mpl_bridge.source import source_transaction

if TYPE_CHECKING:
    from gsp import PathRenderingOptions, Scene
    from gsp.protocol import CapabilitySnapshot
    from .mpl_bridge._figure_capture import _Owner, _Publication

__all__ = ["FigureCanvas", "FigureManager", "configure"]
_BACKEND_NAME = "module://vispy2.mpl_native"
_POLL_S = 0.001
_backend = "datoviz"
_session_factory: Callable[[], Any] | None = None
_live: set[FigureCanvasNative] = set()
_path_rendering: PathRenderingOptions | None = None
_warn_dense_lines = True
_zoom_scale = 0.0


def configure(
    backend: str = "datoviz",
    session_factory: Callable[[], Any] | None = None,
    *,
    zoom_scale: float = 0.0,
    path_rendering: PathRenderingOptions | None = None,
    warn_dense_lines: bool = True,
) -> None:
    """Configure future managers, without opening sessions or selecting pyplot.

    A factory transfers ownership of a fresh session to each manager. Hosting the
    Matplotlib reference adapter here would recursively select this pyplot backend.
    """
    from gsp import PathRenderingOptions

    global _backend, _session_factory, _path_rendering, _warn_dense_lines, _zoom_scale
    from gsp.zoom_scale import ZoomScale

    ZoomScale(zoom_scale)
    if path_rendering is not None and not isinstance(path_rendering, PathRenderingOptions):
        raise TypeError("path_rendering must be PathRenderingOptions")
    if type(warn_dense_lines) is not bool:
        raise TypeError("warn_dense_lines must be a bool")
    if session_factory is not None and path_rendering is not None:
        raise ValueError("configure path rendering in the custom session factory")
    if not isinstance(backend, str) or not backend or backend == "matplotlib":
        raise ValueError("native pyplot requires a native GSP backend, not Matplotlib")
    if session_factory is not None and not callable(session_factory):
        raise TypeError("session_factory must be callable")
    if _live:
        raise RuntimeError("close all native figures before configuring the backend")
    _zoom_scale = zoom_scale
    _backend, _session_factory = backend, session_factory
    _path_rendering, _warn_dense_lines = path_rendering, warn_dense_lines


@contextmanager
def _authoring(figure: Any) -> Iterator[None]:
    callback = figure.stale_callback
    figure.stale_callback = None
    try:
        yield
    finally:
        figure.stale_callback = callback


def _open_session() -> Any:
    if _session_factory is not None:
        return _session_factory()
    from .session import require_session

    return require_session(_backend, extra=_backend, path_rendering=_path_rendering)


class FigureCanvasNative(FigureCanvasBase):
    """Matplotlib authoring canvas; native views own the interaction hot loop."""

    def __init__(self, figure: Any = None) -> None:
        super().__init__(figure)
        self._owner = get_ident()
        self._creator = current_thread()
        self._pid = getpid()
        self._composition_owner: _Owner | None = None
        self._composition: _Publication | None = None
        self._composition_quarantined = False
        self._session: Any = None
        self._compiled: CompiledFigure | None = None
        self._shown = self._closed = self._drawing = self._pumping = False
        self._prompt_drawing = False
        self._pending_draw = self._close_requested = self._looping = False
        # Set only by the prompt hook, which reports a failure once instead of retrying.
        self._draw_rejected = self._prompt_suspended = False
        self._source_axes: tuple[Any, ...] = ()
        self._source_registries: tuple[Any, ...] = ()
        self._limit_connections: dict[tuple[int, str], int] = {}
        self._range_requests: set[tuple[int, str]] = set()
        self._zoom_scale = _zoom_scale
        self._warn_dense_lines = _warn_dense_lines
        self._dense_warning_emitted = False
        self._dense_warning_pending = False
        self._line_labels: dict[str, str] = {}
        self.compile_count = 0
        self.compile_seconds = 0.0

    def _require_owner(self) -> None:
        if (
            get_ident() != self._owner
            or self._creator is not current_thread()
            or self._pid != getpid()
        ):
            raise RuntimeError("native canvas operations require the owning GUI thread")

    def mpl_connect(self, s: str, func: Callable[..., Any]) -> int:
        if s != "close_event" and not getattr(func, "__module__", "").startswith("matplotlib."):
            raise NotImplementedError(
                "native pyplot does not provide Matplotlib input/draw callbacks; "
                "use ordinary Matplotlib for callback-driven figures"
            )
        return int(super().mpl_connect(cast(Any, s), func))

    def draw(self) -> None:
        """Compile an explicit authoring update; never called by native navigation."""
        self._draw(prompt=False)

    def _draw(self, *, prompt: bool) -> None:
        self._require_owner()
        if self._composition is not None or self._composition_quarantined:
            raise SemanticImportError("detached figure capture is offscreen only")
        if self._closed or self._drawing:
            return
        if self._pumping:
            self._pending_draw = True
            return
        self._pending_draw = False
        self._drawing = True
        self._prompt_drawing = prompt
        try:
            with _authoring(self.figure):
                self._validate_axes_callbacks()
                start = time.perf_counter()
                compiled = compile_figure(self.figure, zoom_scale=self._zoom_scale)
                self.compile_seconds += time.perf_counter() - start
                self.compile_count += 1
                if self._compiled is None:
                    self._start(compiled)
                else:
                    self._update(compiled)
                if not self._source_axes:
                    self._observe_source_limits()
                self._range_requests.clear()
                if self._warn_dense_lines and not self._dense_warning_emitted:
                    from matplotlib.lines import Line2D

                    self._line_labels = {
                        f"mpl:artist:{i}:{j}": (
                            str(line.get_label())
                            if line.get_label() and not str(line.get_label()).startswith("_")
                            else f"axes {i + 1}, line {ax.lines.index(line) + 1}"
                        )
                        for i, ax in enumerate(self.figure.axes)
                        for j, line in enumerate(ax.get_children())
                        if type(line) is Line2D
                    }
                    self._dense_warning_pending = True
                # Explicit draw acceptance clears stale state; polling never scans artists.
                for artist in self.figure.findobj():
                    artist.stale = False
                self._draw_rejected = self._prompt_suspended = False
        finally:
            self._drawing = False
            self._prompt_drawing = False
            if self._close_requested:
                self.close()

        self._check_dense_lines(after_emit=False)

    def _check_dense_lines(self, *, after_emit: bool) -> None:
        # Called only after authoring or once after the next completed native emit.
        if not self._dense_warning_pending or self._closed:
            return
        from gsp import PathRenderingSession

        self._dense_warning_pending = False
        if not isinstance(self._session, PathRenderingSession):
            return
        assert self._compiled is not None
        reports = self._session.path_rendering_reports(scene_id=self._compiled.scene.id)
        dense = [r for r in reports if r.dense]
        if not after_emit and any(
            r.effective_mode is None and r.requested_mode != "stroked" for r in dense
        ):
            self._dense_warning_pending = True
            return
        slow = [
            r
            for r in dense
            if r.effective_mode == "stroked"
            or (r.effective_mode is None and r.requested_mode == "stroked")
        ]
        if not slow:
            return
        names = [
            f"{self._line_labels.get(r.visual_id, r.visual_id)!r} "
            f"({r.sample_count:,} samples, {r.samples_per_pixel:.0f}/framebuffer pixel; {r.reason})"
            for r in slow[:5]
        ]
        message = "Dense lines use STROKED rendering: " + "; ".join(names)
        if len(slow) > 5:
            message += f"; and {len(slow) - 5} more"
        if any(r.eligible and "envelope" in r.supported_modes for r in slow):
            message += (
                ". For eligible dense lines, select before importing pyplot:\n"
                '    vispy2.enable_matplotlib(line_rendering="envelope")\n'
                "ENVELOPE changes the line representation and does not support item picking. "
                'line_rendering="auto" is another option; it may retain STROKED when '
                "the workload/device is uncalibrated. Sparse or ineligible lines remain STROKED"
            )
        else:
            message += ". ENVELOPE is unavailable for these lines or this runtime"
        message += (
            ". Thresholds are advisory; configure dense_line_min_samples and "
            "dense_line_samples_per_pixel, or set warn_dense_lines=False to silence this warning."
        )
        self._dense_warning_emitted = True
        warnings.warn(message, DenseLinePerformanceWarning, stacklevel=3)

    def _validate_axes_callbacks(self) -> None:
        if self._source_axes and tuple(self.figure.axes) != self._source_axes:
            raise SemanticImportError(
                "native pyplot cannot replace/reorder source axes; recreate the figure"
            )
        from .mpl_bridge.colorbars import colorbar_axes

        colorbars = colorbar_axes(self.figure)
        panel = 0
        for index, ax in enumerate(self.figure.axes):
            if self._source_axes and ax.callbacks is not self._source_registries[index]:
                raise SemanticImportError(
                    "native pyplot cannot reset source axes; recreate the figure"
                )
            colorbar = colorbars.get(id(ax))
            for signal, registered in ax.callbacks.callbacks.items():
                if colorbar is not None:
                    # A stock colorbar connects its own bound methods to its axes.
                    if any(
                        getattr(ref(), "__self__", None) is not colorbar
                        for ref in registered.values()
                    ):
                        raise SemanticImportError(
                            "native pyplot does not support user axes limit callbacks"
                        )
                    continue
                own = self._limit_connections.get((panel, signal))
                if any(cid != own for cid in registered):
                    raise SemanticImportError(
                        "native pyplot does not support user axes limit callbacks"
                    )
            panel += colorbar is None

    def _panel_axes(self) -> tuple[Any, ...]:
        """Source axes that are native panels, in view order (colorbar axes are guides)."""
        from .mpl_bridge.colorbars import colorbar_axes

        colorbars = colorbar_axes(self.figure)
        return tuple(ax for ax in self.figure.axes if id(ax) not in colorbars)

    def _observe_source_limits(self) -> None:
        self._source_axes = tuple(self.figure.axes)
        self._source_registries = tuple(ax.callbacks for ax in self._source_axes)
        for index, axes in enumerate(self._panel_axes()):
            for signal in ("xlim_changed", "ylim_changed"):
                # These public authoring signals also fire for explicit same-value
                # requests. They are never emitted by native camera interaction.
                cid = axes.callbacks.connect(
                    signal,
                    lambda ax, _i=index, _s=signal: self._range_requests.add((_i, _s)),
                )
                self._limit_connections[(index, signal)] = cid

    def _start(self, compiled: CompiledFigure) -> None:
        self._install(compiled, replacing=False)

    def _install(self, compiled: CompiledFigure, *, replacing: bool) -> None:
        """Publish only after a fresh session has accepted the complete scene."""
        from gsp import RETAINED_2D_CAPABILITY, Retained2DSession
        from gsp.backends import BackendSession

        session = _open_session()
        if any(c._session is session for c in _live):
            raise RuntimeError("session_factory must return a fresh session per figure")
        host = cast(BackendSession, session)
        try:
            if getattr(session, "backend_name", None) == "matplotlib":
                raise RuntimeError("native pyplot cannot recursively host the Matplotlib adapter")
            if not isinstance(
                session, Retained2DSession
            ) or not host.capabilities.supports_extension(RETAINED_2D_CAPABILITY):
                raise RuntimeError("native pyplot requires GSP retained 2D value transactions")
            _require_paint_order(host, compiled.scene)
            _require_mplot3d(host, compiled.scene)
            _require_axes2(host, compiled.scene)
            _require_text_markup(host, compiled.scene)
            compiled = _layout_for_host(host, compiled)
            with _text_markup_refusals():
                host.render(compiled.scene)
            if replacing:
                from gsp.backends import HostedSession

                if not isinstance(session, HostedSession):
                    raise RuntimeError("replacement requires a hosted backend session")
                _require_static_navigation(compiled)
                self._show_scene(session, compiled.scene.id)
                if not session.process_events() or self._close_requested:
                    raise RuntimeError("replacement window closed during startup")
        except BaseException:
            session.close()
            raise
        self._session, self._compiled = session, compiled
        _live.add(self)

    def _update(self, compiled: CompiledFigure) -> None:
        from gsp.retained import RetainedStructureError

        assert self._compiled is not None
        if compiled.scene.views3d or self._compiled.scene.views3d:
            # Native 3D scenes are compiled once; the 2D value-update path cannot carry them.
            from .mpl_bridge.mplot3d import Mplot3DImportError

            raise Mplot3DImportError(
                "mpl.mplot3d.update.unsupported",
                "authoring changes after a native 3D figure is shown are unsupported; "
                "recreate the figure",
            )
        from .mpl_bridge.axes2 import refuse_axes2_update

        refuse_axes2_update(self._compiled.scene, compiled.scene)
        native = {v.id: v for v in self.native_views}
        authored = {v.id: v for v in self._compiled.scene.views2d}
        views = []
        for index, proposed in enumerate(compiled.scene.views2d):
            old = authored.get(proposed.id)
            live = native.get(proposed.id)
            if old is not None and live is not None:
                proposed = replace(
                    proposed,
                    x_range=(
                        live.x_range
                        if proposed.x_range == old.x_range
                        and (index, "xlim_changed") not in self._range_requests
                        else proposed.x_range
                    ),
                    y_range=(
                        live.y_range
                        if proposed.y_range == old.y_range
                        and (index, "ylim_changed") not in self._range_requests
                        else proposed.y_range
                    ),
                )
            views.append(proposed)
        compiled = _layout_for_host(self._session, compiled)
        from .mpl_bridge.axes2 import navigated_domains

        scene = replace(
            compiled.scene,
            views2d=tuple(views),
            # Twin ranges follow their view's live navigation (F6), not the authored range.
            axis_domains=navigated_domains(
                compiled.scene.views2d, tuple(views), compiled.scene.axis_domains
            ),
        )
        _require_paint_order(self._session, scene)
        _require_text_markup(self._session, scene)
        try:
            with _text_markup_refusals():
                self._session.update_scene_2d(
                    scene,
                    expected_revision=self._session.scene_revision(scene.id),
                    scene_id=scene.id,
                )
        except RetainedStructureError:
            if not (self._prompt_drawing and self._shown) or any(
                item.adaptations
                or item.scene.polar_axis_guides
                or item.scene.axis_domains
                or item.scene.figure_layers
                or any(v.constrains_plot_box for v in item.scene.views2d)
                for item in (self._compiled, compiled)
            ):
                raise
            previous = self._session
            self._install(replace(compiled, scene=scene), replacing=True)
            self._compiled = compiled  # Keep authored limits even if retiring the old host fails.
            try:
                previous.close()
            except Exception as error:
                warnings.warn(
                    f"could not retire previous native session: {error}",
                    RuntimeWarning,
                    stacklevel=2,
                )
        else:
            self._compiled = compiled

    @property
    def native_views(self) -> tuple[Any, ...]:
        """Read current native limits without changing the authored Figure."""
        self._require_owner()
        if self._compiled is None:
            return ()
        return tuple(self._session.view2d_snapshot(scene_id=self._compiled.scene.id))

    @property
    def diagnostics(self) -> tuple[str, ...]:
        if self._compiled is None:
            return ()
        return tuple(d.message for d in self._compiled.report) + tuple(self._session.diagnostics)

    @property
    def adaptations(self) -> tuple[Any, ...]:
        """Outcome adaptations of the compiled figure (``transform.producer_static.v1``).

        A figure with any adaptation is never counted as live native support.
        """
        return () if self._compiled is None else self._compiled.adaptations

    def source_readout(self, panel: int, view_xy: Any) -> Any:
        """Source coordinates at a native View2D position of panel ``panel``.

        Exact for linear panels; ``UNSUPPORTED`` with no coordinates for a static
        (Matplotlib-projected) panel, whose inverse needs Python (ARCH-XFORM-1 F).
        """
        from .mpl_bridge.static_xform import static_readout

        self._require_owner()
        if self._compiled is None:
            raise RuntimeError("draw the figure before reading source coordinates")
        view_id = self._compiled.scene.views2d[panel].id
        projected = [a for a in self.adaptations if a.view_id == view_id and a.projected]
        return static_readout(projected[0] if projected else None, view_xy)

    def sync_native_limits(self) -> None:
        """Explicitly copy native limits into source axes, without callbacks.

        Source getters otherwise report authored limits. Synchronize before further
        authoring, not while a source update is pending, to avoid discarding edits.
        A static panel's native limits live in Matplotlib's projected plane, which has
        no source limits without Python; such figures refuse synchronization.
        """
        self._require_owner()
        if self._compiled is None or self._closed:
            raise RuntimeError("show the figure before synchronizing native limits")
        if self._source_changed() or self._range_requests:
            raise RuntimeError("draw pending authored changes before synchronizing native limits")
        projected = [a.source_id for a in self.adaptations if a.projected]
        if projected:
            from .mpl_bridge.static_xform import STATIC_SYNC

            raise SemanticImportError(
                f"{STATIC_SYNC}: {', '.join(projected)} show Matplotlib's projected plane; "
                "its native limits have no source limits without Python"
            )
        views = self.native_views
        with _authoring(self.figure):
            for ax, view in zip(self._panel_axes(), views, strict=True):
                ax.set_xlim(view.x_range, emit=False, auto=None)
                ax.set_ylim(view.y_range, emit=False, auto=None)
            for artist in self.figure.findobj():
                artist.stale = False
        self._compiled = replace(self._compiled, scene=replace(self._compiled.scene, views2d=views))

    def draw_idle(self, *args: Any, **kwargs: Any) -> None:
        self._require_owner()
        if not self._closed and self._compiled is not None:
            self._pending_draw = True

    def _source_changed(self) -> bool:
        return bool(self._pending_draw or self.figure.stale or self._draw_rejected)

    def _show_scene(self, session: Any, scene_id: str) -> None:
        set_title = getattr(type(session), "set_initial_window_title", None)
        if callable(set_title) and self.manager is not None:
            title = self.manager.get_window_title()
            if title == f"Figure {self.manager.num}":
                title = f"VisPy2 — {title}"
            session.set_initial_window_title(title, scene_id=scene_id)
        session.show(scene_id=scene_id)

    def _show(self) -> None:
        self._require_owner()
        if self._closed:
            return
        self._prompt_suspended = False
        if self._compiled is None or self._source_changed():
            self.draw()
        if not self._shown and not self._closed:
            assert self._compiled is not None
            _require_static_navigation(self._compiled)
            self._show_scene(self._session, self._compiled.scene.id)
            self._shown = True

    def _pump(self) -> None:
        if self._closed or self._drawing or self._pumping:
            return
        if self._pending_draw:
            self.draw()
        if not self._shown or self._closed:
            return
        self._pumping = True
        try:
            alive = self._session.process_events()
        finally:
            self._pumping = False
            if self._close_requested:
                self.close()
        if not self._closed:
            self._check_dense_lines(after_emit=True)
        if not self._closed and not alive:
            if self.manager is not None:
                Gcf.destroy(self.manager)
            else:
                self.close()

    def flush_events(self) -> None:
        self._require_owner()
        _pump_all(self)

    def start_event_loop(self, timeout: float = 0) -> None:
        self._require_owner()
        deadline = time.monotonic() + timeout if timeout > 0 else None
        self._looping = True
        try:
            while self._looping and _has_windows():
                _pump_all(self)
                if deadline is not None and time.monotonic() >= deadline:
                    break
                time.sleep(_POLL_S)
        finally:
            self._looping = False

    def stop_event_loop(self) -> None:
        self._require_owner()
        self._looping = False

    def new_timer(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("native pyplot canvas timers/FuncAnimation are unsupported")

    def print_figure(self, filename: Any, *args: Any, **kwargs: Any) -> Any:
        self._require_owner()
        if (
            self._composition is not None
            or self._composition_quarantined
            or (
                self._composition_owner is not None
                and not getattr(self.figure, "_localaxes")
                and (self.figure.texts or self.figure.images)
            )
        ):
            raise SemanticImportError("detached figure capture does not support export")
        if self._drawing or self._pumping:
            raise RuntimeError("cannot export during a native canvas transaction")
        if kwargs.get("backend") == _BACKEND_NAME:
            raise ValueError("savefig requires a Matplotlib export writer")
        with _authoring(self.figure), source_transaction(self.figure) as agg:
            return agg.print_figure(filename, *args, **kwargs)

    def capture_png_bytes(self) -> bytes:
        self._require_owner()
        if self._closed or self._drawing or self._pumping:
            raise RuntimeError("cannot capture a closed or busy native canvas")
        if self._composition is not None or (
            self._composition_owner is not None
            and self._compiled is None
            and not getattr(self.figure, "_localaxes")
            and (self.figure.texts or self.figure.images)
        ):
            from .mpl_bridge import _figure_capture

            self._drawing = True
            try:
                return _figure_capture.capture(self)
            except ValueError as exc:
                raise SemanticImportError(f"figure composition: {exc}") from exc
            finally:
                self._drawing = False
                if self._close_requested:
                    self.close()
        if self._compiled is None or self._source_changed():
            self.draw()
        assert self._compiled is not None
        result = bytes(self._session.capture(scene_id=self._compiled.scene.id))
        self._check_dense_lines(after_emit=True)
        return result

    def close(self) -> None:
        self._require_owner()
        if self._closed:
            return
        if self._drawing or self._pumping:
            self._close_requested = True
            return
        self._closed = True
        self._shown = self._looping = self._pending_draw = self._close_requested = False
        try:
            if self._session is not None:
                self._session.close()
        finally:
            self._session = None
            self._composition = None
            self._composition_owner = None
            self._compiled = None
            for (index, signal), cid in self._limit_connections.items():
                self._source_registries[index].disconnect(cid)
            self._limit_connections.clear()
            self._source_axes = ()
            self._source_registries = ()
            self._range_requests.clear()
            _live.discard(self)
            self.callbacks.process("close_event", CloseEvent("close_event", self))


def _layout_for_host(host: Any, compiled: CompiledFigure) -> CompiledFigure:
    """Keep GSP-VIEW-011 aligned grids only on sessions that align them.

    Without ``layout.aligned_reserves.v1`` the placements alone lay the panels out with
    per-panel reserves (recorded in the report); zero-gap panels then refuse, because
    per-panel reserves would draw them apart.
    """
    from gsp.protocol import (
        LAYOUT_ALIGNED_RESERVES_CAPABILITY,
        PrimitiveVisual,
        ClipScope,
        CoordinateSpace,
        TextVisual,
    )

    from .mpl_bridge.semantic import (
        OUTLINED_SCATTER_DIAGNOSTIC,
        SHARED_BOX_DIAGNOSTIC,
        ZERO_GAP_DIAGNOSTIC,
        SemanticDiagnostic,
    )

    if any(item.code == OUTLINED_SCATTER_DIAGNOSTIC for item in compiled.report):
        extension = "markervisual.disc.opaque_inset.v1"
        supports_extension = getattr(host.capabilities, "supports_extension", None)
        if not callable(supports_extension) or not supports_extension(extension):
            raise SemanticImportError(f"outlined scatter discs require {extension}")

    scene = compiled.scene
    from gsp.protocol import (
        SegmentVisual,
        PRIMITIVE_VISUAL_PIXEL_OFFSET_CAPABILITY,
        SEGMENT_VISUAL_PIXEL_OFFSET_CAPABILITY,
        TEXT_VISUAL_ARROW_CAPABILITY,
        TEXT_VISUAL_BOX_CAPABILITY,
        FontRole,
    )

    required = set()
    for visual in scene.visuals:
        if isinstance(visual, PrimitiveVisual) and visual.offsets_px is not None:
            required.add(PRIMITIVE_VISUAL_PIXEL_OFFSET_CAPABILITY)
        if isinstance(visual, SegmentVisual) and visual.start_offsets_px is not None:
            required.add(SEGMENT_VISUAL_PIXEL_OFFSET_CAPABILITY)
        if isinstance(visual, TextVisual):
            if visual.box is not None:
                required.add(TEXT_VISUAL_BOX_CAPABILITY)
            if visual.arrow is not None:
                required.add(TEXT_VISUAL_ARROW_CAPABILITY)
            if visual.font_role in (FontRole.MONOSPACE, FontRole.SERIF):
                required.add(f"textvisual.font.{visual.font_role.value}.v1")
    query_extension = getattr(host.capabilities, "supports_extension", None)
    for name in sorted(required):
        if not callable(query_extension) or not query_extension(name):
            raise SemanticImportError(f"native scene requires {name}")

    if any(
        isinstance(v, PrimitiveVisual) and getattr(v, "color_encoding", None) is not None
        for v in scene.visuals
    ):
        from gsp.protocol import PRIMITIVE_VISUAL_SCALAR_COLOR_CAPABILITY

        supports = getattr(host.capabilities, "supports_view3d_capability", None)
        if not callable(supports) or not supports(PRIMITIVE_VISUAL_SCALAR_COLOR_CAPABILITY):
            raise SemanticImportError(
                f"mesh colorbars require {PRIMITIVE_VISUAL_SCALAR_COLOR_CAPABILITY}"
            )
    from gsp.color_updates import required_color_capabilities
    from gsp.protocol import COLOR_PLAN_CAPABILITY

    if COLOR_PLAN_CAPABILITY in required_color_capabilities(scene):
        supports = getattr(host.capabilities, "supports_extension", None)
        if not callable(supports) or not supports(COLOR_PLAN_CAPABILITY):
            raise SemanticImportError(f"linked scalar color plan requires {COLOR_PLAN_CAPABILITY}")
    panel_visual_ids = {a.visual_id for a in scene.attachments if a.clip_scope is ClipScope.PANEL}
    panel_axes_text = any(
        isinstance(v, TextVisual)
        and v.coordinate_space is CoordinateSpace.AXES
        and v.id in panel_visual_ids
        for v in scene.visuals
    )
    if panel_axes_text:
        capability = getattr(host.capabilities, "layout_capability", None)
        if getattr(capability, "panel_clip_axes_text", False) is not True:
            raise SemanticImportError(
                "mpl.text.panel_clip_axes_text.capability.missing: unclipped axes-fraction "
                "text requires LayoutCapability.panel_clip_axes_text"
            )
    from gsp.protocol.plot_tracks import PlotTrackLayoutV1
    from gsp.scene import require_plot_track_support

    layout = scene.panel_layout
    if isinstance(layout, PlotTrackLayoutV1):
        try:
            check_support: Callable[[Scene, CapabilitySnapshot], None] = require_plot_track_support
            check_support(scene, host.capabilities)
        except (ValueError, TypeError) as error:
            raise SemanticImportError(str(error)) from error
        return compiled
    if not layout.aligned_grids or host.capabilities.supports_extension(
        LAYOUT_ALIGNED_RESERVES_CAPABILITY
    ):
        return compiled
    if any(item.code == SHARED_BOX_DIAGNOSTIC for item in compiled.report):
        raise SemanticImportError(
            "fixed aspect on shared axes requires layout.aligned_reserves.v1 "
            "to preserve the linked plot edges"
        )
    if any(item.code == ZERO_GAP_DIAGNOSTIC for item in compiled.report):
        raise SemanticImportError(
            "axes touching with no gap (hspace or wspace 0) are unsupported: the GSP session "
            "does not advertise layout.aligned_reserves.v1"
        )
    if panel_axes_text and any(grid.min_plot_margins for grid in layout.aligned_grids):
        raise SemanticImportError(
            "mpl.text.panel_clip_axes_text.margins.unsupported: preserving explicit plot "
            "margins requires layout.aligned_reserves.v1"
        )
    scene = replace(scene, panel_layout=layout.without_aligned_grids())
    note = SemanticDiagnostic(
        "native-layout-unaligned",
        "The GSP session does not align panel grids (layout.aligned_reserves.v1), so panels keep per-panel reserves.",
        "figure",
    )
    return replace(compiled, scene=scene, report=(*compiled.report, note))


def _require_static_navigation(compiled: CompiledFigure) -> None:
    """Refuse an interactive window the adapter cannot restrict (ARCH-XFORM-1 F).

    A static panel navigates only as ``ax.can_pan()``/``ax.can_zoom()`` allow. GSP e92
    has no per-View2D navigation policy and the Datoviz adapter enables pan and zoom on
    every View2D at ``show()``, so a static panel that forbids either is refused here
    rather than given a controller Matplotlib does not allow. Offscreen capture and
    ``savefig`` stay available.
    """
    from .mpl_bridge.static_xform import NAVIGATION_POLICY_DEPENDENCY, STATIC_NAVIGATION

    locked = [a for a in compiled.adaptations if a.projected and not (a.pan and a.zoom)]
    if locked:
        names = ", ".join(
            f"{a.source_id} ({a.transform}: pan {'allowed' if a.pan else 'forbidden'}, "
            f"zoom {'allowed' if a.zoom else 'forbidden'})"
            for a in locked
        )
        raise SemanticImportError(
            f"{STATIC_NAVIGATION}: {names}; an interactive window needs "
            f"{NAVIGATION_POLICY_DEPENDENCY} (not in GSP e92). Offscreen capture and savefig "
            "remain available."
        )


def _require_mplot3d(host: Any, scene: Any) -> None:
    """Refuse native 3D scenes by name on sessions without the 3D box and guide."""
    if scene.views3d:
        from .mpl_bridge.mplot3d import require_mplot3d_capabilities

        require_mplot3d_capabilities(host, scene)


def _require_axes2(host: Any, scene: Any) -> None:
    """Refuse twin/side/secondary scenes by GSP code on sessions without AXES-2 (F7)."""
    from .mpl_bridge.axes2 import require_axes2_capabilities

    require_axes2_capabilities(host, scene)


def _require_text_markup(host: Any, scene: Any) -> None:
    """Refuse MATHTEXT by capability name on sessions without text.markup.mathtext.v1."""
    from .mpl_bridge.mathtext import require_text_markup

    require_text_markup(host, scene)


@contextmanager
def _text_markup_refusals() -> Iterator[None]:
    """Report a provider's GSP text-markup refusal (check or measure) in source terms."""
    try:
        yield
    except Exception as error:
        from .mpl_bridge.mathtext import provider_refusal

        refusal = provider_refusal(error)
        if refusal is None:
            raise
        raise refusal from error


def _require_paint_order(host: Any, scene: Any) -> None:
    """Refuse a stacking the session cannot composite in Matplotlib's order."""
    from gsp.protocol import (
        SCENE_PAINT_ORDER_2D_CAPABILITY,
        StockMarkerBatchV1,
        stock_marker_required_capabilities,
    )

    from .mpl_bridge.paint_order import PAINT_ORDER_UNSUPPORTED, scene_needs_paint_order

    if any(isinstance(v, StockMarkerBatchV1) for v in scene.visuals):
        missing = [
            cap
            for cap in stock_marker_required_capabilities(scene)
            if not host.capabilities.supports_extension(cap)
        ]
        if missing:
            raise SemanticImportError(f"stock_marker_unsupported: missing {', '.join(missing)}")
    if not host.capabilities.supports_extension(
        SCENE_PAINT_ORDER_2D_CAPABILITY
    ) and scene_needs_paint_order(scene):
        raise SemanticImportError(
            f"{PAINT_ORDER_UNSUPPORTED}: a translucent artist is painted below another "
            "artist and the GSP session does not advertise scene.paint_order_2d.v1"
        )


def _managed(extra: FigureCanvasNative | None = None) -> list[FigureCanvasNative]:
    canvases = [m.canvas for m in Gcf.get_all_fig_managers() if isinstance(m, FigureManagerNative)]
    if extra is not None and extra not in canvases:
        canvases.append(extra)
    return [
        c
        for c in canvases
        if isinstance(c, FigureCanvasNative) and c._owner == get_ident() and not c._closed
    ]


def _has_windows() -> bool:
    return any(c._shown for c in _managed())


def _busy() -> bool:
    return any(c._pumping or c._drawing for c in _live if c._owner == get_ident())


def _pump_all(
    extra: FigureCanvasNative | None = None,
    *,
    on_error: Callable[[FigureCanvasNative, Exception], None] | None = None,
) -> None:
    if _busy():
        return
    for canvas in _managed(extra):
        if on_error is not None and canvas._prompt_suspended:
            continue
        try:
            canvas._pump()
        except Exception as error:
            if on_error is None:
                raise
            on_error(canvas, error)


def _service_prompt(report: Callable[[str], None]) -> bool:
    """Run one prompt-idle turn; return whether any window still needs servicing.

    Never raises an ordinary exception: that would break the terminal prompt. A failed
    draw is retried after the next source edit, and a failed window is suspended.
    """
    if _busy():
        return False

    def suspend(canvas: FigureCanvasNative, error: Exception) -> None:
        canvas._prompt_suspended = True
        report(
            f"{_figure_name(canvas)} stopped responding ({type(error).__name__}: {error}); "
            "close it with plt.close() and recreate the figure"
        )

    for canvas in _managed():
        if not canvas._shown or not (canvas._pending_draw or canvas.figure.stale):
            continue
        try:
            canvas._draw(prompt=True)
        except Exception as error:
            # Later artist edits mark the figure stale again and trigger one new attempt.
            canvas._draw_rejected = True
            canvas.figure.stale = False
            report(
                f"{_figure_name(canvas)} update failed ({type(error).__name__}: {error}); "
                "call figure.canvas.draw() for the traceback"
            )
    _pump_all(on_error=suspend)
    return any(c._shown and not c._prompt_suspended for c in _managed())


def _figure_name(canvas: FigureCanvasNative) -> str:
    return "figure" if canvas.manager is None else f"figure {canvas.manager.num}"


class FigureManagerNative(FigureManagerBase):
    def __init__(self, canvas: FigureCanvasNative, num: int | str) -> None:
        super().__init__(canvas, num)
        from .mpl_bridge import _figure_capture

        canvas._composition_owner = _figure_capture.bind(self, canvas)
        _live.add(canvas)

    def show(self) -> None:
        assert isinstance(self.canvas, FigureCanvasNative)
        self.canvas._show()

    def destroy(self) -> None:
        assert isinstance(self.canvas, FigureCanvasNative)
        self.canvas.close()

    @classmethod
    def start_main_loop(cls) -> None:
        while _has_windows():
            if any(c._pumping or c._drawing for c in _managed()):
                return
            _pump_all()
            time.sleep(_POLL_S)


FigureCanvasNative.manager_class = FigureManagerNative  # type: ignore[assignment,method-assign]


@_Backend.export
class _BackendNative(_Backend):
    FigureCanvas = FigureCanvasNative
    FigureManager = FigureManagerNative
    mainloop = FigureManagerNative.start_main_loop

    @classmethod
    def show(cls, *, block: bool | None = None) -> None:
        """Show all figures, returning at once when the IPython prompt services them."""
        if block is None and _ipython.is_active():
            block = False
        super().show(block=block)


FigureCanvas = FigureCanvasNative
FigureManager = FigureManagerNative
