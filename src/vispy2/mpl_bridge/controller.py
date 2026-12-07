"""Shared source ownership and complete-frame preparation for Matplotlib figures."""

from __future__ import annotations

from dataclasses import replace
from threading import get_ident
from time import perf_counter
from typing import Any, Literal

import numpy as np
from gsp import FrameOutcome, FrameOutcomeStatus, FrameReason, FrameUpdate
from gsp.frames import FRAME_OUTCOMES_CAPABILITY
from gsp.protocol import CanvasSize, View2D

from .emission import _routing, _scene
from .extraction import extract_figure, float32_projection_error_px
from .layout import UnsupportedPanelLayout, initial_panel_layout, resolved_frame_layout
from .raster import SourceState, raster_layers, source_transaction
from .startup import initial_draw


class MatplotlibController:
    """One fixed-data producer, with snapshot or explicitly live source ownership.

    The caller owns the session. Source data/topology edits require a new
    controller. Source canvas identity and layout policy stay caller-owned.
    """

    def __init__(
        self,
        figure: Any,
        *,
        fast_layout: bool = True,
        ownership: Literal["snapshot", "live"] = "snapshot",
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
        self.ownership = ownership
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
        self._layout_seed: SourceState | None = before_source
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
                    layout_snapshot=self.initial_layout,
                    frame_preparer=self.prepare_frame,
                    frame_outcome=self.on_frame_outcome,
                    block=False,
                )
                self._subscription = result.frame_subscription
                self.timings["session_display_s"] = perf_counter() - before
            else:
                result = session.render(self.frame_scene, layout_snapshot=self.initial_layout)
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
            source_generation=0,
            scene_id=self.scene.id,
            canvas_size=size,
            reason=FrameReason.RESIZE,
        )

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

    def prepare_frame(self, request: Any) -> FrameUpdate:
        figure = self._require_open()
        if self._preparing or self._publishing:
            raise RuntimeError("controller is preparing a frame")
        if request.scene_id != self.scene.id:
            raise ValueError("frame request targets a different scene")
        if request.reason not in (FrameReason.NAVIGATION, FrameReason.RESIZE):
            raise ValueError("controller supports navigation/resize; source changes are deferred")
        if request.canvas_size.reference_dpi != self._reference_dpi:
            raise ValueError("controller reference DPI cannot change")
        if request.source_generation != 0:
            raise ValueError("fixed-source controller requires source_generation=0")
        self._pending = None
        self._preparing = True
        start = perf_counter()
        original = SourceState.capture(figure)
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
                for i, panel in self._panel_ids.items():
                    ax = figure.axes[i]
                    ax.set_xlim(by_panel[panel].x_range, emit=False)
                    ax.set_ylim(by_panel[panel].y_range, emit=False)
                initial_draw(figure, agg, fast_layout=self._fast_layout)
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
                        raise ValueError(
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
                desired = SourceState.capture(figure)
                desired.canvas = original.canvas
                desired.engine = self._layout_engine
                desired.dpi = self._reference_dpi
                desired.size = (
                    np.array([canvas.canvas_width_px, canvas.canvas_height_px])
                    / self._reference_dpi
                )
                bounds = {i: figure.axes[i].bbox.frozen() for i in self._panel_ids}
                layers = raster_layers(figure, agg, self._selected)
                for i, before in bounds.items():
                    if not np.allclose(figure.axes[i].bbox.bounds, before.bounds, rtol=0, atol=0.5):
                        raise ValueError("rasterization changed the resolved plot rectangle")
                if any(
                    layer.image.shape[:2] != (canvas.framebuffer_height, canvas.framebuffer_width)
                    for layer in layers
                ):
                    raise ValueError(
                        "Agg frame dimensions do not match the resolved physical target"
                    )
            update = FrameUpdate.from_request(request, layers, views2d=views, layout_snapshot=fresh)
            self._pending = (request, update, desired, canvas)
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
        _, update, desired, canvas = pending
        self._publishing = True
        try:
            if self.ownership == "live":
                previous = SourceState.capture(figure)
                try:
                    desired.apply(figure)
                    for ax, xlim, ylim, *_ in previous.axes:
                        if tuple(ax.get_xlim()) != tuple(xlim):
                            ax.callbacks.process("xlim_changed", ax)
                        if tuple(ax.get_ylim()) != tuple(ylim):
                            ax.callbacks.process("ylim_changed", ax)
                except BaseException:
                    previous.apply(figure)
                    raise
            self._confirmed_views = update.views2d
            self._current_layout = update.layout_snapshot
            self._resolved_canvas = canvas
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
        self._figure = None

    def __enter__(self) -> MatplotlibController:
        self._require_open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
