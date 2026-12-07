"""Offscreen producer orchestration; all rendering goes through GSP sessions."""

from __future__ import annotations

from dataclasses import replace
from threading import get_ident
from time import perf_counter
from typing import Any

import numpy as np
from gsp import FrameReason, FrameUpdate, Scene
from gsp.protocol import (
    CanvasSize,
    CoordinateSpace,
    ExplicitPanelLayoutV1,
    ImageInterpolation,
    ImageOrigin,
    ImageVisual,
    NormalizedRenderTargetRect,
    Panel,
    PanelPlacement,
    PointVisual,
    View2D,
    VisualAttachment,
)

from .extraction import extract_figure, float32_projection_error_px
from .raster import artist_map, raster_layers, source_transaction
from .startup import initial_draw


def _overlap(a: Any, b: Any) -> bool:
    x, y, w, h = a.bounds
    u, v, s, t = b.bounds
    return bool(x < u + s and u < x + w and y < v + t and v < y + h)


def _routing(figure: Any, snapshot: Any) -> tuple[frozenset[str], tuple[dict[str, str], ...]]:
    """Prove the two-raster painter sandwich, falling back without reordering."""
    from matplotlib.axes import Axes

    sources = artist_map(figure)
    candidates = {a.id for ax in snapshot.axes if ax.eligible for a in ax.artists if a.eligible}
    raster_reasons: dict[str, str] = {}
    for axis in snapshot.axes:
        eligible = [a for a in axis.artists if a.id in candidates]
        if len(eligible) < 2:
            continue
        for artist in eligible:
            if artist.kind == "image" and np.any(artist.image[..., 3] < 255):
                # Native opaque/blended passes do not preserve arbitrary mixed
                # painter order. CPU layers do, while other data can stay typed.
                candidates.remove(artist.id)
                raster_reasons[artist.id] = (
                    "translucent image uses CPU layers to preserve mixed-data painter order"
                )
    global_reason = ""
    axes = snapshot.axes
    for axis in axes:
        x, y, width, height = axis.bounds
        if x < 0 or y < 0 or x + width > 1 or y + height > 1:
            global_reason = "axes outside the render target require a complete CPU figure"
        if type(figure.axes[axis.source_index]) is not Axes:
            global_reason = "custom axes draw behavior requires a complete CPU figure"
    if any(_overlap(a, b) for i, a in enumerate(axes) for b in axes[i + 1 :]):
        global_reason = "overlapping axes require a complete CPU figure"
    if any(not ax.eligible for ax in axes):
        global_reason = "unsupported axes require a complete CPU figure"
    if figure.subfigs:
        global_reason = "subfigures require a complete CPU figure"
    for artist in figure.get_children():
        if artist is figure.patch or artist in figure.axes or not artist.get_visible():
            continue
        if artist.get_zorder() <= max((a.get_zorder() for a in figure.axes), default=0):
            global_reason = "figure-level painter order requires a complete CPU figure"
    reasons: dict[str, str] = {}
    for axis in axes:
        gpu = [a for a in axis.artists if a.id in candidates]
        if not gpu:
            if candidates:
                global_reason = "CPU-only axes require a complete CPU figure"
            continue
        low = min((a.zorder, a.source_index) for a in gpu)
        high = max((a.zorder, a.source_index) for a in gpu)
        source_axis = figure.axes[axis.source_index]
        for j, child in enumerate(source_axis.get_children()):
            key = f"artist:{axis.source_index}:{j}"
            if child is source_axis.patch or key in candidates or not child.get_visible():
                continue
            if low < (child.get_zorder(), j) < high:
                for a in gpu:
                    reasons[a.id] = "CPU artist interleaves accelerated data in painter order"
    if reasons and not global_reason:
        global_reason = "CPU artist interleaves accelerated data in painter order"
    selected = frozenset(a for a in candidates if not global_reason and a not in reasons)
    report = tuple(
        {
            "artist_id": a.id,
            "route": "gpu" if a.id in selected else "cpu",
            "reason": (
                "supported detached data"
                if a.id in selected
                else "; ".join(
                    dict.fromkeys(
                        reason
                        for reason in (
                            global_reason,
                            reasons.get(a.id, ""),
                            raster_reasons.get(a.id, ""),
                            *axis.reasons,
                            *a.reasons,
                        )
                        if reason
                    )
                )
                or "CPU decoration"
            ),
        }
        for axis in axes
        for a in axis.artists
        if a.id in sources
    )
    return selected, report


def _scene(snapshot: Any, selected: frozenset[str], layers: Any) -> Scene:
    panels, placements, views, visuals, attachments = [], [], [], [], []
    for axis in snapshot.axes:
        routed = [a for a in axis.artists if a.id in selected]
        if not routed:
            continue
        panel_id = f"mpl:{axis.id}"
        view_id = f"mpl:view:{axis.source_index}"
        panels.append(Panel(panel_id))
        placements.append(PanelPlacement(panel_id, NormalizedRenderTargetRect(*axis.bounds)))
        views.append(View2D(view_id, panel_id, axis.xlim, axis.ylim))
        for order, artist in enumerate(sorted(routed, key=lambda a: (a.zorder, a.source_index))):
            visual_id = f"mpl:{artist.id}"
            visual: PointVisual | ImageVisual
            if artist.kind == "scatter":
                colors = np.rint(np.clip(artist.colors, 0, 1) * 255).astype(np.uint8)
                sizes = np.sqrt(artist.sizes) * snapshot.dpi / 72.0
                visual = PointVisual(
                    visual_id,
                    artist.positions,
                    colors=colors,
                    sizes=sizes,
                    coordinate_space=CoordinateSpace.DATA,
                )
            else:
                visual = ImageVisual(
                    visual_id,
                    artist.image,
                    extent=artist.extent,
                    origin=ImageOrigin(artist.origin),
                    interpolation=ImageInterpolation.NEAREST,
                    coordinate_space=CoordinateSpace.DATA,
                )
            visuals.append(visual)
            attachments.append(VisualAttachment(visual_id, panel_id, view_id, z_order=order))
    if not panels:
        panels.append(Panel("mpl:cpu"))
        placements.append(PanelPlacement("mpl:cpu", NormalizedRenderTargetRect(0, 0, 1, 1)))
    return Scene(
        id="mpl:figure",
        panels=tuple(panels),
        panel_layout=ExplicitPanelLayoutV1(tuple(placements)),
        visuals=tuple(visuals),
        views2d=tuple(views),
        attachments=tuple(attachments),
        canvas_size=CanvasSize.reference_px(
            snapshot.width_px, snapshot.height_px, reference_dpi=snapshot.dpi
        ),
        figure_layers=layers,
    )


class MatplotlibBridge:
    """Own one fixed-source offscreen figure and synchronous navigation producer.

    Construct and use on the source figure's owning thread. Close the bridge
    before the caller-owned GSP session. Source data mutation, GUI hosting and
    resizing are intentionally outside this experimental API's contract.
    """

    def __init__(self, figure: Any, *, fast_layout: bool = True) -> None:
        from matplotlib.figure import Figure

        if not isinstance(figure, Figure):
            raise TypeError("bridge_figure requires a Matplotlib Figure")
        if type(fast_layout) is not bool:
            raise TypeError("fast_layout must be a bool")
        self._owner = get_ident()
        self._figure: Any = figure
        self._subscription: Any = None
        self._pending: Any = None
        self._confirmed_views: Any = None
        self.timings: dict[str, float] = {}
        start = perf_counter()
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
            self.timings["routing_s"] = perf_counter() - before
            before = perf_counter()
            layers = raster_layers(figure, canvas, self._selected)
            self.timings["initial_decoration_raster_s"] = perf_counter() - before
            before = perf_counter()
            self.scene = _scene(self.snapshot, self._selected, layers)
            self.timings["scene_build_s"] = perf_counter() - before
        self._confirmed_views = self.scene.views2d
        self.timings["construction_s"] = perf_counter() - start

    @property
    def route_report(self) -> tuple[dict[str, str], ...]:
        return tuple(dict(item) for item in self._route_report)

    @property
    def startup_report(self) -> dict[str, Any]:
        """Explain initial layout selection independently of data routing."""
        return dict(self._startup_report)

    def _require_open(self) -> Any:
        if get_ident() != self._owner:
            raise RuntimeError("Matplotlib bridge requires its owning thread")
        if self._figure is None:
            raise RuntimeError("Matplotlib bridge is closed")
        return self._figure

    def render(self, session: Any) -> Any:
        """Render once and subscribe, without taking ownership of the session."""
        self._require_open()
        if self._subscription is not None:
            raise RuntimeError("bridge is already attached to a session")
        if not callable(getattr(session, "on_prepare_frame", None)):
            raise TypeError("bridge requires a GSP FrameUpdateSession")
        before = perf_counter()
        result = session.render(self.scene)
        self.timings["session_render_s"] = perf_counter() - before
        before = perf_counter()
        self._subscription = session.on_prepare_frame(self.prepare_frame, scene_id=self.scene.id)
        self.timings["subscription_s"] = perf_counter() - before
        return result

    def prepare_frame(self, request: Any) -> FrameUpdate:
        """Prepare coherent eager decorations and complete shared-axis limits."""
        figure = self._require_open()
        if request.scene_id != self.scene.id:
            raise ValueError("frame request targets a different scene")
        if request.reason is not FrameReason.NAVIGATION:
            raise ValueError(
                "bridge supports navigation only; source changes and resize are deferred"
            )
        size = request.resolved_canvas
        if (size.framebuffer_width, size.framebuffer_height) != (
            self.snapshot.width_px,
            self.snapshot.height_px,
        ):
            raise ValueError("bridge navigation requires the original physical canvas size")
        baseline = self._confirmed_views
        if self._pending is not None and request.expected_revision >= self._pending[0]:
            baseline = self._pending[1]
            self._confirmed_views = baseline
        requested = {v.panel_id: v for v in request.views2d}
        previous = {v.panel_id: v for v in baseline}
        source_axes = {
            f"mpl:{ax.id}": figure.axes[ax.source_index]
            for ax in self.snapshot.axes
            if f"mpl:{ax.id}" in requested
        }
        for dimension in ("x", "y"):
            range_name = f"{dimension}_range"
            groups: list[set[str]] = []
            for panel_id, ax in source_axes.items():
                siblings = getattr(ax, f"get_shared_{dimension}_axes")().get_siblings(ax)
                group = {p for p, source in source_axes.items() if source in siblings}
                if group in groups:
                    continue
                groups.append(group)
                changed = {
                    getattr(requested[p], range_name)
                    for p in group
                    if getattr(requested[p], range_name) != getattr(previous[p], range_name)
                }
                if len(changed) > 1:
                    raise ValueError("conflicting shared-axis navigation limits")
                if changed:
                    limits = changed.pop()
                    for p in group:
                        requested[p] = replace(requested[p], **{range_name: limits})
        views = tuple(requested[v.panel_id] for v in request.views2d)
        # A zoom can make float32 loss visible even when the initial view was safe.
        for view in views:
            if (
                max(
                    float32_projection_error_px(view.x_range, size.framebuffer_width),
                    float32_projection_error_px(view.y_range, size.framebuffer_height),
                )
                > 0.25
            ):
                raise ValueError(
                    "navigation exceeds float32 precision budget; rebuild with CPU fallback"
                )
        start = perf_counter()
        with source_transaction(figure) as canvas:
            figure.set_layout_engine("none")
            for axis in self.snapshot.axes:
                ax = figure.axes[axis.source_index]
                x, y, width, height = axis.bounds
                ax.set_position((x, 1 - y - height, width, height))
            for panel_id, ax in source_axes.items():
                view = requested[panel_id]
                ax.set_xlim(view.x_range, emit=False)
                ax.set_ylim(view.y_range, emit=False)
            layers = raster_layers(figure, canvas, self._selected)
        self.timings["last_decoration_raster_s"] = perf_counter() - start
        update = FrameUpdate.from_request(request, layers, views2d=views)
        self._pending = (request.expected_revision + 1, views)
        return update

    def close(self) -> None:
        if get_ident() != self._owner:
            raise RuntimeError("Matplotlib bridge requires its owning thread")
        if self._subscription is not None:
            self._subscription.close()
            self._subscription = None
        self._figure = None

    def __enter__(self) -> MatplotlibBridge:
        self._require_open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def bridge_figure(figure: Any, *, fast_layout: bool = True) -> MatplotlibBridge:
    """Create an experimental producer without selecting or importing a backend."""
    return MatplotlibBridge(figure, fast_layout=fast_layout)
