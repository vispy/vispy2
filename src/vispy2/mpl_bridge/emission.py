"""Offscreen producer orchestration; all rendering goes through GSP sessions."""

from __future__ import annotations

from typing import Any

import numpy as np
from gsp import Scene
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

from .raster import artist_map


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


def _scene(
    snapshot: Any,
    selected: frozenset[str],
    layers: Any,
    *,
    reusable: dict[str, PointVisual | ImageVisual] | None = None,
) -> Scene:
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
            retained = (reusable or {}).get(visual_id)
            if retained is not None:
                visual = retained
            elif artist.kind == "scatter":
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
