"""Shared source ownership and complete-frame preparation for Matplotlib figures."""

from __future__ import annotations

from dataclasses import replace
from threading import get_ident
from time import perf_counter
from typing import Any, Literal

import numpy as np
from gsp import (
    FrameHeldError,
    FrameOutcome,
    FrameOutcomeStatus,
    FrameReason,
    FrameUpdate,
    FrameSubscription,
)
from gsp.frames import FRAME_OUTCOMES_CAPABILITY, FRAME_DATA_UPDATES_CAPABILITY
from gsp.protocol import CanvasSize, View2D

from .emission import _routing, _scene
from .extraction import _extract_figure_reusing, extract_figure, float32_projection_error_px
from .layout import UnsupportedPanelLayout, initial_panel_layout, resolved_frame_layout
from .raster import (
    LayoutSeed,
    SourcePublication,
    SourceState,
    artist_map,
    raster_layers,
    source_transaction,
)
from .startup import initial_draw, prepare_layout
from .payloads import payload_tokens


class SourceTopologyChanged(ValueError):
    """A source edit requires a fresh render instead of retained replacements."""


class SourceChangedBeforeRefresh(ValueError):
    """Dirty source data cannot be mixed into an unrelated resize transaction."""


class MatplotlibController:
    """A producer with snapshot or explicitly live source ownership.

    The caller owns the session. Opt-in source updates retain supported data and
    rebuild structural changes. Source canvas identity and layout stay caller-owned.
    """

    def __init__(
        self,
        figure: Any,
        *,
        fast_layout: bool = True,
        ownership: Literal["snapshot", "live"] = "snapshot",
        updates: bool = False,
    ) -> None:
        from matplotlib.figure import Figure

        if not isinstance(figure, Figure):
            raise TypeError("bridge_figure requires a Matplotlib Figure")
        if type(fast_layout) is not bool:
            raise TypeError("fast_layout must be a bool")
        if ownership not in ("snapshot", "live"):
            raise ValueError("ownership must be 'snapshot' or 'live'")
        if ownership == "live" and figure.canvas.device_pixel_ratio != 1:
            raise ValueError("live ownership requires a source canvas with device_pixel_ratio=1")
        if type(updates) is not bool:
            raise TypeError("updates must be a bool")
        if updates and ownership != "live":
            raise ValueError("source updates require live ownership")
        self.ownership = ownership
        self.updates = updates
        self._source_dirty = False
        self._payloads_dirty = False
        self._rebuild_pending = False
        self._rebuild_canvas: Any = None
        self._accepted_generation = 0
        self._last_receipt: Any = None
        self._listeners: list[Any] = []
        self._diagnostics: list[str] = []
        self._full_renders = 0
        self._owner = get_ident()
        self._figure: Any = figure
        self._subscription: Any = None
        self._session: Any = None
        self._pending: Any = None
        self._attaching = False
        self._preparing = False
        self._publishing = False
        self._last_status: FrameOutcomeStatus | None = None
        self._fast_layout = fast_layout
        self._layout_engine = figure.get_layout_engine()
        self._reference_dpi = float(figure.dpi)
        self.timings: dict[str, float] = {}
        start = perf_counter()
        before_source = SourceState.capture(figure)
        self._layout_seed: LayoutSeed | None = LayoutSeed.capture(figure)
        with source_transaction(figure) as canvas:
            draw = initial_draw(figure, canvas, fast_layout=fast_layout)
            self._startup_report = {
                "requested_fast_layout": fast_layout,
                "strategy": draw.strategy,
                "reason": draw.reason,
            }
            self.timings["initial_layout_draw_s"] = (
                draw.elapsed_s if draw.strategy == "layout_only" else 0.0
            )
            self.timings["initial_agg_draw_s"] = (
                draw.elapsed_s if draw.strategy == "full_agg" else 0.0
            )
            before = perf_counter()
            self.snapshot = extract_figure(figure)
            self._source_snapshot = self.snapshot
            self._source_tokens = payload_tokens(figure)
            self.timings["extraction_s"] = perf_counter() - before
            before = perf_counter()
            self._selected, self._route_report = _routing(figure, self.snapshot)
            self._panel_ids = {
                axis.source_index: f"mpl:{axis.id}"
                for axis in self.snapshot.axes
                if any(a.id in self._selected for a in axis.artists)
            }
            self._panel_layout: Any = None
            if self._panel_ids:
                try:
                    self._panel_layout = initial_panel_layout(
                        figure, self.snapshot, self._panel_ids
                    )
                except UnsupportedPanelLayout as error:
                    self._selected = frozenset()
                    self._panel_ids = {}
                    self._route_report = tuple(
                        {**row, "route": "cpu", "reason": f"unsupported live allocation: {error}"}
                        for row in self._route_report
                    )
            self.timings["routing_s"] = perf_counter() - before
            self._baseline_source: SourceState | None = SourceState.capture(figure)
            self._baseline_source.canvas = before_source.canvas
            self._baseline_source.engine = self._layout_engine
            before = perf_counter()
            layers = raster_layers(figure, canvas, self._selected)
            self.timings["initial_decoration_raster_s"] = perf_counter() - before
            before = perf_counter()
            # Keep the existing standalone, static export scene self-contained.
            self.scene = _scene(self.snapshot, self._selected, layers)
            if self._panel_layout is None:
                self._panel_layout = self.scene.panel_layout
            self.frame_scene = replace(self.scene, panel_layout=self._panel_layout)
            self._accepted_scene = self.frame_scene
            assert self.scene.canvas_size is not None
            self._resolved_canvas = self.scene.canvas_size.resolve(
                output_dpi=self._reference_dpi, device_scale=1
            )
            self.initial_layout = resolved_frame_layout(
                figure,
                self._panel_layout,
                self.scene.views2d,
                self._resolved_canvas,
                snapshot_id=f"layout:{self.scene.id}:producer:initial",
                panel_ids=self._panel_ids,
            )
            self._current_layout = self.initial_layout
            self.timings["scene_build_s"] = perf_counter() - before
        self._confirmed_views = self.scene.views2d
        self._render_layout = self.initial_layout
        self._source_axes = tuple(figure.axes)
        self._source_artists = artist_map(figure)
        self._published_geometry: Any = None
        self.timings["construction_s"] = perf_counter() - start

    @property
    def route_report(self) -> tuple[dict[str, str], ...]:
        return tuple(dict(item) for item in self._route_report)

    @property
    def startup_report(self) -> dict[str, Any]:
        return dict(self._startup_report)

    @property
    def layout_snapshot(self) -> Any:
        return self._current_layout

    def _require_open(self) -> Any:
        if get_ident() != self._owner:
            raise RuntimeError("Matplotlib bridge requires its owning thread")
        if self._figure is None:
            raise RuntimeError("Matplotlib bridge is closed")
        return self._figure

    def _attach(self, session: Any, *, hosted: bool, block: bool = False) -> Any:
        figure = self._require_open()
        if self._session is not None:
            raise RuntimeError("bridge is already attached to a session")
        if self.updates and FRAME_DATA_UPDATES_CAPABILITY not in session.capabilities.extensions:
            raise TypeError("source updates require GSP scene.frame_data_updates.v1")
        if FRAME_OUTCOMES_CAPABILITY not in session.capabilities.extensions:
            raise TypeError("controller requires GSP scene.frame_outcomes.v1")
        original = SourceState.capture(figure)
        self._attaching = True
        self._session = session
        self._last_status = None
        result = None
        try:
            if self.ownership == "live":
                assert self._baseline_source is not None
                self._baseline_source.apply(figure)
            before = perf_counter()
            if hosted:
                result = session.display(
                    self.frame_scene,
                    layout_snapshot=self._render_layout,
                    frame_preparer=self.prepare_frame,
                    frame_outcome=self.on_frame_outcome,
                    block=False,
                )
                self._subscription = result.frame_subscription
                self.timings["session_display_s"] = perf_counter() - before
            else:
                result = session.render(self.frame_scene, layout_snapshot=self._render_layout)
                self.timings["session_render_s"] = perf_counter() - before
                before = perf_counter()
                self._subscription = session.on_prepare_frame(
                    self.prepare_frame, on_outcome=self.on_frame_outcome, scene_id=self.scene.id
                )
                self.timings["subscription_s"] = perf_counter() - before
            if self._subscription is None:
                raise RuntimeError("hosted display did not return its frame subscription")
            if self._last_status in (FrameOutcomeStatus.FAILED, FrameOutcomeStatus.CANCELLED):
                raise RuntimeError("hosted initial frame was not accepted")
        except BaseException:
            if self._subscription is not None:
                self._subscription.close()
                self._subscription = None
            original.apply(figure)
            self._session = None
            self._pending = None
            raise
        finally:
            self._attaching = False
        self._baseline_source = None
        self._published_geometry = self._geometry_signature(figure)
        self._full_renders += 1
        if hosted and block:
            session.run()
        return result

    def render(self, session: Any) -> Any:
        return self._attach(session, hosted=False)

    def display(self, session: Any, *, block: bool = False) -> Any:
        return self._attach(session, hosted=True, block=block)

    def resize(self, session: Any, width: int, height: int, *, device_scale: float = 1.0) -> Any:
        self._require_open()
        if session is not self._session:
            raise ValueError("resize requires the attached caller-owned session")
        size = CanvasSize.reference_px(width, height, reference_dpi=self._reference_dpi)
        size = size.with_requested_device_scale(device_scale)
        return session.refresh_frame(
            expected_revision=session.scene_revision(self.scene.id),
            source_generation=self._accepted_generation,
            scene_id=self.scene.id,
            canvas_size=size,
            reason=FrameReason.RESIZE,
        )

    @property
    def render_epoch(self) -> int:
        return self._full_renders

    @property
    def accepted_scene(self) -> Any:
        return self._accepted_scene

    @property
    def accepted_generation(self) -> int:
        return self._accepted_generation

    @property
    def source_dirty(self) -> bool:
        figure = self._require_open()
        if self._source_dirty or bool(figure.stale):
            return True
        current = payload_tokens(figure, previous=self._source_tokens)
        return current.keys() != self._source_tokens.keys() or any(
            not token.matches(current[key]) for key, token in self._source_tokens.items()
        )

    @property
    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)

    @staticmethod
    def _geometry_signature(figure: Any) -> Any:
        return (
            tuple(float(v) for v in figure.get_size_inches()),
            float(figure.dpi),
            id(figure.get_layout_engine()),
            tuple((id(ax), tuple(ax.get_position(original=True).bounds)) for ax in figure.axes),
        )

    def invalidate_source(self) -> None:
        self._require_open()
        if not self.updates:
            raise ValueError("source updates were not enabled")
        self._source_dirty = True
        self._payloads_dirty = True

    def add_outcome_listener(self, listener: Any) -> FrameSubscription:
        self._require_open()
        if not callable(listener):
            raise TypeError("outcome listener must be callable")
        self._listeners.append(listener)

        def detach() -> None:
            if self._figure is None:
                return
            self._require_open()
            if self._publishing or self._preparing:
                raise RuntimeError("cannot detach during a frame transaction")
            if listener in self._listeners:
                self._listeners.remove(listener)

        return FrameSubscription(detach)

    def refresh_source(self, *, force: bool = False) -> Any:
        figure = self._require_open()
        if not self.updates:
            raise ValueError("source updates were not enabled")
        if self._preparing or self._publishing or self._attaching:
            raise RuntimeError("controller is busy in a frame transaction")
        if self._session is None:
            raise RuntimeError("source refresh requires an attached session")
        if figure.canvas.device_pixel_ratio != 1:
            raise ValueError("live source canvas requires device_pixel_ratio=1")
        if self._rebuild_pending:
            return self._rebuild_source("retry after failed source rebuild")
        try:
            revision = self._session.scene_revision(self.scene.id)
        except FrameHeldError:
            return self._rebuild_source("frame presentation was held")
        if not force and not self.source_dirty:
            return self._last_receipt
        self._source_dirty = True
        self._payloads_dirty = self._payloads_dirty or force
        if self._rebuild_canvas is not None:
            return self._rebuild_source("source changed during resize")
        if self._geometry_signature(figure) != self._published_geometry:
            return self._rebuild_source("source geometry or DPI changed")
        try:
            return self._session.refresh_frame(
                scene_id=self.scene.id,
                expected_revision=revision,
                source_generation=self._accepted_generation + 1,
                reason=FrameReason.SOURCE,
            )
        except (SourceTopologyChanged, UnsupportedPanelLayout) as error:
            return self._rebuild_source(str(error))
        except FrameHeldError as error:
            return self._rebuild_source(str(error))

    def _rebuild_source(self, reason: str) -> Any:
        figure = self._require_open()
        session = self._session
        original = SourceState.capture(figure)
        try:
            if self._rebuild_canvas is not None:
                c = self._rebuild_canvas.resolve()
                figure.set_size_inches(
                    c.canvas_width_px / self._reference_dpi,
                    c.canvas_height_px / self._reference_dpi,
                    forward=False,
                )
            candidate = MatplotlibController(
                figure, ownership="live", updates=True, fast_layout=self._fast_layout
            )
        except BaseException:
            original.apply(figure)
            raise
        initial_scene, initial_snapshot, initial_layout = (
            self.scene,
            self.snapshot,
            self.initial_layout,
        )
        listeners, diagnostics, renders = self._listeners, self._diagnostics, self._full_renders
        if self._subscription is not None:
            self._subscription.close()
        candidate._render_layout = candidate.initial_layout
        self.__dict__.update(candidate.__dict__)
        self.scene, self.snapshot, self.initial_layout = (
            initial_scene,
            initial_snapshot,
            initial_layout,
        )
        self._listeners, self._diagnostics, self._full_renders = listeners, diagnostics, renders
        self._diagnostics.append(f"source_full_render: {reason}")
        try:
            self._attach(session, hosted=False)
        except BaseException:
            original.apply(figure)
            self._session = session
            self._rebuild_pending = True
            self._source_dirty = True
            self._diagnostics.append("source_full_render_failed: retry refresh_source")
            raise
        self._source_dirty = False
        return None

    @staticmethod
    def _reuse_array(value: Any, previous: Any) -> Any:
        return previous if np.array_equal(value, previous) else value

    def _source_replacements(self, figure: Any, reusable: Any) -> tuple[Any, Any, Any]:
        from gsp.protocol import ImageVisual, PointVisual
        from gsp.updates import prepare_visual_replacements

        if tuple(figure.axes) != self._source_axes:
            raise SourceTopologyChanged("source axes changed")
        current_artists = artist_map(figure)
        if any(
            current_artists.get(key) is not self._source_artists.get(key) for key in self._selected
        ):
            raise SourceTopologyChanged("source artist identity changed")
        snapshot = _extract_figure_reusing(figure, reusable)
        selected, report = _routing(figure, snapshot)
        if selected != self._selected:
            raise SourceTopologyChanged("source routing or style changed")
        # Marker sizes are logical pixels, even when Agg is at physical target DPI.
        retained: dict[str, PointVisual | ImageVisual] = {}
        existing = {v.id: v for v in self._accepted_scene.visuals}
        for axis in snapshot.axes:
            for artist in axis.artists:
                prior = reusable.get(artist.id)
                if (
                    prior is not None
                    and artist.extent == prior.extent
                    and artist.origin == prior.origin
                ):
                    visual_id = f"mpl:{artist.id}"
                    value = existing.get(visual_id)
                    if isinstance(value, (PointVisual, ImageVisual)):
                        retained[visual_id] = value
        candidate = _scene(
            replace(snapshot, dpi=self._reference_dpi), selected, (), reusable=retained
        )
        if candidate.attachments != self._accepted_scene.attachments:
            raise SourceTopologyChanged("source attachment ordering changed")
        existing = {v.id: v for v in self._accepted_scene.visuals}
        changed: list[PointVisual | ImageVisual] = []
        for visual in candidate.visuals:
            if not isinstance(visual, (PointVisual, ImageVisual)):
                raise SourceTopologyChanged("unsupported source visual type")
            old = existing.get(visual.id)
            if visual is old:
                continue
            if type(old) is not type(visual):
                raise SourceTopologyChanged("source representation changed")
            if isinstance(visual, PointVisual):
                assert isinstance(old, PointVisual)
                attrs = {
                    name: self._reuse_array(getattr(visual, name), getattr(old, name))
                    for name in ("positions", "colors", "sizes")
                }
                if all(value is getattr(old, key) for key, value in attrs.items()):
                    continue
                visual = replace(visual, **attrs)
            elif isinstance(visual, ImageVisual):
                assert isinstance(old, ImageVisual)
                image = self._reuse_array(visual.image, old.image)
                if (
                    image is old.image
                    and visual.extent == old.extent
                    and visual.origin == old.origin
                ):
                    continue
                visual = replace(visual, image=image)
            changed.append(visual)
        replacements = tuple(changed)
        try:
            prepare_visual_replacements(self._accepted_scene, replacements)
        except (ValueError, TypeError) as error:
            raise SourceTopologyChanged(str(error)) from error
        return replacements, report, snapshot

    def _shared_views(self, figure: Any, views: tuple[View2D, ...]) -> tuple[View2D, ...]:
        requested = {v.panel_id: v for v in views}
        previous = {v.panel_id: v for v in self._confirmed_views}
        sources = {panel: figure.axes[i] for i, panel in self._panel_ids.items()}
        for dimension in ("x", "y"):
            field = f"{dimension}_range"
            groups: list[set[str]] = []
            for ax in sources.values():
                siblings = getattr(ax, f"get_shared_{dimension}_axes")().get_siblings(ax)
                group = {p for p, source in sources.items() if source in siblings}
                if group in groups:
                    continue
                groups.append(group)
                changed = {
                    getattr(requested[p], field)
                    for p in group
                    if getattr(requested[p], field) != getattr(previous[p], field)
                }
                if len(changed) > 1:
                    raise ValueError("conflicting shared-axis navigation limits")
                if changed:
                    limits = changed.pop()
                    for panel in group:
                        requested[panel] = replace(requested[panel], **{field: limits})
        return tuple(requested[v.panel_id] for v in views)

    def prepare_frame(self, request: Any) -> FrameUpdate | None:
        figure = self._require_open()
        if self._preparing or self._publishing:
            raise RuntimeError("controller is preparing a frame")
        if request.scene_id != self.scene.id:
            raise ValueError("frame request targets a different scene")
        source = request.reason is FrameReason.SOURCE
        if source and not self.updates:
            raise ValueError("controller supports navigation/resize; source changes are deferred")
        if request.reason not in (FrameReason.NAVIGATION, FrameReason.RESIZE, FrameReason.SOURCE):
            raise ValueError("unsupported frame reason")
        if not source and self.updates and self.source_dirty:
            if request.reason is FrameReason.NAVIGATION:
                return None
            self._rebuild_canvas = request.canvas_size
            raise SourceChangedBeforeRefresh("source changed before resize; refresh source first")
        if request.canvas_size.reference_dpi != self._reference_dpi:
            raise ValueError("controller reference DPI cannot change")
        expected_generation = self._accepted_generation + (1 if source else 0)
        if request.source_generation != expected_generation:
            raise ValueError("frame source_generation does not match the controller")
        self._pending = None
        self._preparing = True
        start = perf_counter()
        original = SourceState.capture(figure)
        reusable = {}
        current_tokens = payload_tokens(figure, previous=self._source_tokens) if source else {}
        if source and not self._payloads_dirty:
            artists = artist_map(figure)
            reusable = {
                item.id: item
                for axis in self._source_snapshot.axes
                for item in axis.artists
                if item.eligible
                and item.kind in ("scatter", "image")
                and item.id in artists
                and not artists[item.id].stale
                and artists[item.id] is self._source_artists.get(item.id)
                and item.id in self._source_tokens
                and item.id in current_tokens
                and self._source_tokens[item.id].matches(current_tokens[item.id])
            }
        try:
            views = self._shared_views(figure, request.views2d)
            canvas = request.resolved_canvas
            with source_transaction(figure) as agg:
                # Layout engines such as tight_layout depend on prior subplot
                # parameters. Reflow from a stable seed in both ownership modes.
                assert self._layout_seed is not None
                self._layout_seed.apply(figure)
                figure.set_canvas(agg)
                figure.set_dpi(canvas.output_dpi)
                target = (canvas.framebuffer_width, canvas.framebuffer_height)
                inches = np.array(target) / canvas.output_dpi
                figure.set_size_inches(inches, forward=False)
                # Correct only actual floor-rounding losses. Unconditionally
                # nudging exact sizes moves half-pixel text baselines on MPL 3.10.
                observed = agg.get_width_height()
                if observed != target:
                    inches = np.where(
                        np.array(observed) < target, np.nextafter(inches, np.inf), inches
                    )
                    figure.set_size_inches(inches, forward=False)
                figure.set_layout_engine(self._layout_engine)
                by_panel = {v.panel_id: v for v in views}
                if not source:
                    for i, panel in self._panel_ids.items():
                        ax = figure.axes[i]
                        autox = (
                            ax.get_autoscalex_on()
                            if request.reason is FrameReason.RESIZE
                            else False
                        )
                        autoy = (
                            ax.get_autoscaley_on()
                            if request.reason is FrameReason.RESIZE
                            else False
                        )
                        ax.set_xlim(by_panel[panel].x_range, emit=False, auto=autox)
                        ax.set_ylim(by_panel[panel].y_range, emit=False, auto=autoy)
                draw = prepare_layout(
                    figure,
                    agg,
                    fast_layout=self._fast_layout,
                    unchanged=frozenset(id(artist_map(figure)[key]) for key in reusable),
                )
                if draw.reason != "qualified stock geometry preparation":
                    reusable = {}
                self.timings["last_layout_s"] = draw.elapsed_s
                # Matplotlib may adjust limits for datalim-aspect axes.
                views = tuple(
                    replace(
                        v,
                        x_range=tuple(figure.axes[i].get_xlim()),
                        y_range=tuple(figure.axes[i].get_ylim()),
                    )
                    for v in views
                    for i, p in self._panel_ids.items()
                    if p == v.panel_id
                )
                for view in views:
                    if (
                        max(
                            float32_projection_error_px(view.x_range, canvas.framebuffer_width),
                            float32_projection_error_px(view.y_range, canvas.framebuffer_height),
                        )
                        > 0.25
                    ):
                        error_type = SourceTopologyChanged if source else ValueError
                        raise error_type(
                            "view exceeds float32 precision budget; rebuild with CPU fallback"
                        )
                fresh = resolved_frame_layout(
                    figure,
                    self._panel_layout,
                    views,
                    canvas,
                    snapshot_id=request.layout_snapshot.snapshot_id,
                    panel_ids=self._panel_ids,
                )
                extraction_start = perf_counter()
                replacements, report, source_snapshot = (
                    self._source_replacements(figure, reusable)
                    if source
                    else ((), self._route_report, None)
                )
                self.timings["last_extraction_s"] = perf_counter() - extraction_start
                desired = SourcePublication.capture(figure, resolve_norms=source)
                desired.canvas = original.canvas
                desired.layout.engine = self._layout_engine
                desired.dpi = self._reference_dpi
                desired.size = (
                    np.array([canvas.canvas_width_px, canvas.canvas_height_px])
                    / self._reference_dpi
                )
                bounds = {i: figure.axes[i].bbox.frozen() for i in self._panel_ids}
                layers = raster_layers(figure, agg, self._selected)
                for i, before in bounds.items():
                    if not np.allclose(figure.axes[i].bbox.bounds, before.bounds, rtol=0, atol=0.5):
                        error_type = SourceTopologyChanged if source else ValueError
                        raise error_type("rasterization changed the resolved plot rectangle")
                if any(
                    layer.image.shape[:2] != (canvas.framebuffer_height, canvas.framebuffer_width)
                    for layer in layers
                ):
                    error_type = SourceTopologyChanged if source else ValueError
                    raise error_type(
                        "Agg frame dimensions do not match the resolved physical target"
                    )
                tokens = payload_tokens(figure) if source else None
            update = FrameUpdate.from_request(
                request, layers, views2d=views, layout_snapshot=fresh, visuals=replacements
            )
            self._pending = (request, update, desired, canvas, report, source_snapshot, tokens)
            self.timings["last_decoration_raster_s"] = perf_counter() - start
            return update
        finally:
            self._preparing = False

    def on_frame_outcome(self, outcome: FrameOutcome) -> None:
        figure = self._require_open()
        self._last_status = outcome.status
        pending, self._pending = self._pending, None
        if pending is None or outcome.request is not pending[0]:
            return
        if outcome.status is not FrameOutcomeStatus.COMMITTED:
            return
        _, update, desired, canvas, report, source_snapshot, tokens = pending
        assert outcome.receipt is not None
        changed = {v.id: v for v in update.visuals}
        self._accepted_scene = replace(
            self._accepted_scene,
            visuals=tuple(changed.get(v.id, v) for v in self._accepted_scene.visuals),
            views2d=update.views2d,
            figure_layers=update.layers,
            canvas_size=outcome.request.canvas_size,
        )
        if source_snapshot is not None:
            self._source_snapshot = source_snapshot
            self._source_tokens = tokens
            self._payloads_dirty = False
        self._accepted_generation = outcome.receipt.source_generation
        self._last_receipt = outcome.receipt
        self._confirmed_views = update.views2d
        self._current_layout = update.layout_snapshot
        self._resolved_canvas = canvas
        self._route_report = report
        self._publishing = True
        try:
            if self.ownership == "live":
                previous = SourceState.capture(figure)
                try:
                    desired.apply(figure)
                    self._source_dirty = False
                    self._published_geometry = self._geometry_signature(figure)
                    for ax, xlim, ylim, *_ in previous.axes:
                        for signal, changed_limits in (
                            ("xlim_changed", tuple(ax.get_xlim()) != tuple(xlim)),
                            ("ylim_changed", tuple(ax.get_ylim()) != tuple(ylim)),
                        ):
                            if changed_limits:
                                try:
                                    ax.callbacks.process(signal, ax)
                                except Exception as error:
                                    self._diagnostics.append(
                                        f"source_limit_callback_failed: {error!r}"
                                    )
                except BaseException:
                    previous.apply(figure)
                    raise
            self._confirmed_views = update.views2d
            self._current_layout = update.layout_snapshot
            self._resolved_canvas = canvas
            self._route_report = report
            for listener in tuple(self._listeners):
                try:
                    listener(outcome)
                except Exception as error:
                    self._diagnostics.append(f"outcome_listener_failed: {error!r}")
        finally:
            self._publishing = False

    def close(self) -> None:
        if get_ident() != self._owner:
            raise RuntimeError("Matplotlib bridge requires its owning thread")
        if self._preparing or self._attaching or self._publishing:
            raise RuntimeError("cannot close controller during a frame transaction")
        if self._subscription is not None:
            self._subscription.close()
            self._subscription = None
        self._session = None
        self._pending = None
        self._baseline_source = None
        self._layout_seed = None
        self._source_tokens = {}
        self._source_axes = ()
        self._source_artists = {}
        self._listeners.clear()
        self._figure = None

    def __enter__(self) -> MatplotlibController:
        self._require_open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
