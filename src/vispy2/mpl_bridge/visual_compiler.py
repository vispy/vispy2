"""Lower drawn artist snapshots to GSP visuals in painter order."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from gsp.protocol import StockMarkerBatchV1

import numpy as np
from gsp.protocol import (
    ColorbarExtend,
    ColorScale,
    CoordinateSpace,
    FontRole,
    ImageInterpolation,
    ImageOrigin,
    ImageVisual,
    MarkerShape,
    MarkerVisual,
    SegmentVisual,
    PointVisual,
    PathVisual,
    ScalarColorDomain,
    ScalarColorEncoding,
    ScalarColorSlot,
    PrimitiveTopology,
    PrimitiveVisual,
    StrokeCap,
    StrokeDash,
    StrokeJoin,
    TextAnchorX,
    TextAnchorY,
    TextMarkup,
    TextVisual,
)

from .extraction import (
    MAX_PROJECTION_ERROR_PX,
    AxisScaleSnapshot,
    FigureSnapshot,
    AxesSnapshot,
    ArtistSnapshot,
    scaled_projection_error_px,
)
from ._arrays import _frozen
from .diagnostics import (
    _reject,
)


if TYPE_CHECKING:
    _Visual = (
        PointVisual
        | MarkerVisual
        | SegmentVisual
        | ImageVisual
        | PathVisual
        | TextVisual
        | PrimitiveVisual
        | StockMarkerBatchV1
    )


_FILLED = ("bar", "patch")


def _outline_style(artist: Any) -> tuple[str, str, Any]:
    """Stroke (cap, join, dash in points) of a bar or patch edge."""
    dash = artist.run_dashes[0] if artist.run_dashes else None
    if artist.kind == "bar" and dash is None:
        # A closed rectangle loop uses square caps (an exact mitred closure); a
        # zero-height rectangle is one butt-capped band.
        return ("square" if len(artist.outline) == 5 else "butt", "miter", None)
    if artist.kind == "bar":
        # A dashed loop starts at Matplotlib's first corner with the patch cap.
        return (artist.cap, "miter", dash)
    return (artist.cap, artist.join, dash)


def _stroke_dash(dash: Any, dpi: float) -> StrokeDash | None:
    """GSP-VIS-022 logical-pixel dash from Matplotlib points (``dpi / 72``, like widths)."""
    if dash is None:
        return None
    offset, pattern = dash
    scale = dpi / 72.0
    return StrokeDash(tuple(length * scale for length in pattern), offset * scale)


def _consecutive(keys: list[Any]) -> list[list[int]]:
    """Indices grouped into runs of equal consecutive keys (painter order kept)."""
    groups: list[list[int]] = []
    for index, key in enumerate(keys):
        if groups and keys[groups[-1][0]] == key:
            groups[-1].append(index)
        else:
            groups.append([index])
    return groups


def _paint_box(artist: Any) -> tuple[float, float, float, float] | None:
    if artist.positions is None:
        return None
    low, high = np.min(artist.positions, axis=0), np.max(artist.positions, axis=0)
    return (float(low[0]), float(low[1]), float(high[0]), float(high[1]))


def _boxes_meet(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _mergeable(group: list[Any], artist: Any) -> bool:
    """Whether ``artist`` can join ``group`` without changing what is painted.

    A group paints all faces, then all edges, in painter order. That equals
    Matplotlib's order (each edge right after its own face) when every edge
    shares one cap/join style and the new face either cannot reach the stroke
    box of an earlier edge or has exactly that edge's opaque colour (source-over
    blending of one colour commutes, antialiased coverage included).
    """
    edges = [a for a in group if a.outline is not None]
    # Keep translucent strokes in separate paths, in source order even
    # after zooming out makes previously disjoint edges touch.
    if any(e.outline_color[3] < 1 for e in edges) or (
        artist.outline is not None and artist.outline_color[3] < 1
    ):
        return False
    if artist.outline is not None and edges:
        if _outline_style(edges[0]) != _outline_style(artist):
            return False
    face = _paint_box(artist)
    if face is None:
        return True
    colour = artist.colors[0]
    if not np.all(artist.colors == colour):
        return False
    return all(
        e.outline_extent is not None
        and (not _boxes_meet(face, e.outline_extent) or np.array_equal(e.outline_color, colour))
        for e in edges
    )


def _bar_groups(artists: list[Any], *, merge: bool = True) -> list[list[Any]]:
    """Group painter-adjacent rectangles and patches; others start a new group.

    Each group becomes one DATA triangle list of faces and one path of edges
    (see ``_mergeable``), which keeps the scene's visual count bounded. ``merge=False``
    (polar axes) keeps one group per artist: a subdivided fill is many triangles, and
    one single-colour list per bar keeps translucent bars seam-free and in painter
    order on every adapter.
    """
    groups: list[list[Any]] = []
    for artist in artists:
        if (
            merge
            and artist.kind in _FILLED
            and groups
            and groups[-1][0].kind in _FILLED
            and artist.coordinate_mapping is None
            and groups[-1][0].coordinate_mapping is None
            and _mergeable(groups[-1], artist)
        ):
            groups[-1].append(artist)
        else:
            groups.append([artist])
    return groups


def _outlined_bands(snapshot: Any, artist: Any, visual_id: str) -> tuple[Any, ...]:
    """A collection paints each fill and its own edge before the next fill."""
    result: list[Any] = []
    face_start = edge_start = 0
    for i, (n, m) in enumerate(zip(artist.path_lengths, artist.outline_lengths, strict=True)):
        name = visual_id if i == 0 else f"{visual_id}:band:{i}"
        face = slice(face_start, face_start + n)
        result.append(
            PrimitiveVisual(
                name,
                PrimitiveTopology.TRIANGLE_LIST,
                _frozen(artist.positions[face], np.float64),
                _frozen(np.rint(np.clip(artist.colors[face], 0, 1) * 255), np.uint8),
                coordinate_space=CoordinateSpace.DATA,
                coordinate_mapping=artist.coordinate_mapping,
            )
        )
        face_start += n
        if m:
            width = float(artist.widths[i]) * snapshot.dpi / 72.0
            result.append(
                PathVisual(
                    f"{name}:outline",
                    _frozen(artist.outline[edge_start : edge_start + m], np.float64),
                    (m,),
                    _frozen(
                        np.rint(np.clip(artist.outline_color[i : i + 1], 0, 1) * 255), np.uint8
                    ),
                    width,
                    cap=StrokeCap(artist.cap),
                    join=StrokeJoin(artist.join),
                    miter_limit=_agg_miter_limit(np.array([width]), artist.join),
                    coordinate_space=CoordinateSpace.DATA,
                    coordinate_mapping=artist.coordinate_mapping,
                )
            )
            edge_start += m
    return tuple(result)


def _compile_bars(snapshot: Any, artists: list[Any]) -> list[PrimitiveVisual | PathVisual]:
    """Concatenate faces in painter order as one triangle list, then all edges."""
    visuals: list[PrimitiveVisual | PathVisual] = []
    filled = [a for a in artists if a.positions is not None]
    if filled:
        visuals.append(
            PrimitiveVisual(
                f"mpl:bars:{artists[0].id}",
                PrimitiveTopology.TRIANGLE_LIST,
                _frozen(np.concatenate([a.positions for a in filled]), np.float64),
                _frozen(
                    np.rint(np.clip(np.concatenate([a.colors for a in filled]), 0, 1) * 255),
                    np.uint8,
                ),
                coordinate_space=CoordinateSpace.DATA,
                coordinate_mapping=artists[0].coordinate_mapping,
            )
        )
    edged = [a for a in artists if a.outline is not None]
    if edged:
        cap, join, dash = _outline_style(edged[0])
        lengths = [a.outline_lengths or (len(a.outline),) for a in edged]
        colors = np.concatenate(
            [np.tile(a.outline_color, (len(n), 1)) for a, n in zip(edged, lengths)]
        )
        widths = np.concatenate([np.full(len(n), a.outline_width) for a, n in zip(edged, lengths)])
        visuals.append(
            PathVisual(
                f"mpl:{edged[0].id}:outline"
                if len(edged) == 1
                else f"mpl:bars:{artists[0].id}:outline",
                _frozen(np.concatenate([a.outline for a in edged]), np.float64),
                tuple(n for run in lengths for n in run),
                _frozen(np.rint(np.clip(colors, 0, 1) * 255), np.uint8),
                float(widths[0]) * snapshot.dpi / 72.0
                if np.all(widths == widths[0])
                else _frozen(widths * snapshot.dpi / 72.0, np.float64),
                cap=StrokeCap(cap),
                join=StrokeJoin(join),
                miter_limit=_agg_miter_limit(widths * snapshot.dpi / 72.0, join),
                coordinate_space=CoordinateSpace.DATA,
                coordinate_mapping=artists[0].coordinate_mapping,
                dash=_stroke_dash(dash, snapshot.dpi),
            )
        )
    return visuals


def _agg_miter_limit(widths_px: Any, join: str | StrokeJoin) -> float:
    """Agg's miter limit for strokes of these pixel widths, as a GSP (SVG) ratio.

    Matplotlib's Agg backend sets the miter limit to the line width in pixels, so a
    miter join falls back to bevel once ``1 / sin(angle / 2)`` exceeds the width. A
    visual whose runs have different widths uses the thinnest run's limit (GSP has one
    limit per visual): thicker runs may bevel slightly earlier than Agg on very sharp
    corners. Round and bevel joins keep the GSP default, which they ignore.
    """
    if StrokeJoin(join) is not StrokeJoin.MITER:
        return 4.0
    return max(float(np.min(widths_px)), 1.0)


def _gsp_scale(scale: AxisScaleSnapshot) -> Any:
    assert scale.kind in ("log", "symlog"), scale
    return scale.gsp()


def _snapshot_axes_error_px(snapshot: Any, axis: Any, index: int, values: Any = ()) -> float:
    """Projection error along ``index`` (0 x, 1 y) at the whole reference target size."""
    origin = getattr(axis, "calendar_origins", (None, None))[index]
    if origin is not None:
        limits = (axis.xlim, axis.ylim)[index]
        pixels = (snapshot.width_px, snapshot.height_px)[index]
        return scaled_projection_error_px(
            (axis.x_scale, axis.y_scale)[index],
            (limits[0] - origin, limits[1] - origin),
            pixels,
            np.asarray(values, dtype=float) - origin,
        )
    if index == 0:
        return scaled_projection_error_px(axis.x_scale, axis.xlim, snapshot.width_px, values)
    return scaled_projection_error_px(axis.y_scale, axis.ylim, snapshot.height_px, values)


def _mixed_precision(snapshot: Any, axis: Any, artist: Any) -> None:
    """Check each source component in its own coordinate system at target size."""
    mapping = artist.coordinate_mapping
    i, j = mapping.data_axis, mapping.fraction_axis
    size = (snapshot.width_px, snapshot.height_px)[j]
    for vertices in (artist.positions, artist.outline):
        if vertices is None:
            continue
        fraction = vertices[:, j]
        delta = np.max(np.abs(fraction - fraction.astype(np.float32).astype(np.float64)))
        if (
            delta * size > MAX_PROJECTION_ERROR_PX
            or _snapshot_axes_error_px(snapshot, axis, i, vertices[:, i]) > MAX_PROJECTION_ERROR_PX
        ):
            _reject(
                f"{artist.id}: mixed vertices exceed float32 precision at native allocation size"
            )


def _check_precision(snapshot: Any, axis: Any, artist_id: str, positions: Any) -> None:
    for index in (0, 1):
        if (
            _snapshot_axes_error_px(snapshot, axis, index, positions[:, index])
            > MAX_PROJECTION_ERROR_PX
        ):
            _reject(f"{artist_id}: vertices exceed float32 precision at native allocation size")


def _compile_stock(
    snapshot: FigureSnapshot,
    axis: AxesSnapshot,
    artist: ArtistSnapshot,
    visual_id: str,
    positions: Any,
    colors: Any,
) -> StockMarkerBatchV1:
    from gsp.protocol import StockMarkerBatchV1, StockMarkerProfile, StockMarkerStyleV1

    paint = artist.stock_paint
    assert paint is not None
    if (
        axis.colorbar is not None
        or any(
            artist.id in entry["artist_ids"]
            for legend in axis.legends
            for entry in legend["entries"]
        )
        or axis.calendar_origins != (None, None)
        or artist.coordinate_mapping is not None
    ):
        _reject(
            f"{artist.id}: stock markers require Cartesian data without a colorbar or linked legend entry"
        )
    _check_precision(snapshot, axis, artist.id, positions)
    scale = snapshot.dpi / 72.0
    style = StockMarkerStyleV1(
        StockMarkerProfile(paint.profile),
        quarter_turns=paint.quarter_turns,
        stroke_width_px=paint.width_points * scale,
    )
    return StockMarkerBatchV1(
        visual_id,
        positions,
        paint.source_indices,
        paint.nominal_points * scale,
        style,
        paint.source_count,
        face_rgba8=None if paint.profile == "open-plus" else np.rint(colors * 255).astype(np.uint8),
        edge_rgba8=np.rint(paint.edge_colors * 255).astype(np.uint8),
        order=float(artist.zorder),
    )


def _pack_marker_colors(source: np.ndarray) -> np.ndarray:
    """Clip and round RGBA without multiple full-size floating point temporaries."""
    packed = np.empty(source.shape, dtype=np.uint8)
    # Bound scratch space even for million-point scatters. Never mutate the snapshot.
    block = 16384
    scratch = np.empty_like(source[:block])
    for start in range(0, len(source), block):
        colors = source[start : start + block]
        work = scratch[: len(colors)]
        np.clip(colors, 0, 1, out=work)
        np.multiply(work, 255, out=work)
        np.rint(work, out=work)
        packed[start : start + block] = work
    return packed


def _compile_markers(
    snapshot: Any,
    visual_id: str,
    shape: str | None,
    angle: float,
    positions: Any,
    colors: Any,
    sizes: Any,
    stroke_color: Any = None,
    stroke_width: float = 0.0,
    encoding: ScalarColorEncoding | None = None,
    source_indices: Any = None,
) -> PointVisual | MarkerVisual:
    """Use points for plain discs and markers for outlined discs or other shapes.

    GSP-VIS-008 insets the stroke. ``sizes`` stores the squared outer painted extent.
    """
    # Convert broadcast styles once, then materialize the compact GPU dtype.
    rgba = None
    if encoding is None:
        uniform = colors.ndim == 2 and colors.strides[0] == 0
        source = colors[:1] if uniform else colors
        packed = _pack_marker_colors(source)
        rgba = _frozen(np.broadcast_to(packed, colors.shape) if uniform else packed, np.uint8)
    uniform_size = sizes.ndim == 1 and sizes.strides[0] == 0
    extent = np.sqrt(sizes[:1] if uniform_size else sizes) * snapshot.dpi / 72.0
    if uniform_size:
        extent = np.broadcast_to(extent.astype(np.float32), sizes.shape)
    pixels = _frozen(extent, np.float32)
    if stroke_color is not None:
        return MarkerVisual(
            visual_id,
            _frozen(positions, np.float64),
            MarkerShape(shape or "disc"),
            fill_colors=rgba,
            fill_color_encoding=encoding,
            sizes=pixels,
            angle=float(angle),
            stroke_color=_frozen(np.rint(np.clip(stroke_color, 0, 1) * 255), np.uint8),
            stroke_width=float(stroke_width * snapshot.dpi / 72.0),
            coordinate_space=CoordinateSpace.DATA,
            source_indices=source_indices,
        )
    if shape is None:
        return PointVisual(
            visual_id,
            _frozen(positions, np.float64),
            colors=rgba,
            color_encoding=encoding,
            sizes=pixels,
            coordinate_space=CoordinateSpace.DATA,
            source_indices=source_indices,
        )
    return MarkerVisual(
        visual_id,
        _frozen(positions, np.float64),
        MarkerShape(shape),
        fill_colors=rgba,
        sizes=pixels,
        angle=float(angle),
        coordinate_space=CoordinateSpace.DATA,
        source_indices=source_indices,
    )


def _panel_clipped_texts(
    snapshot: Any, axis: Any, allocation: tuple[float, float, float, float]
) -> frozenset[str]:
    """Visual ids of unclipped texts past the plot; refuse ones past the panel."""
    x, y, w, h = allocation  # normalized, top-left origin
    width, height = float(snapshot.width_px), float(snapshot.height_px)
    clipped = set()
    for artist in axis.artists:
        box = (artist.text or {}).get("unclipped_box_px") if artist.kind == "text" else None
        if artist.invisible or box is None:
            continue
        x0, y0, x1, y1 = box  # display pixels, bottom-left origin
        left, right = x0 / width, x1 / width
        top, bottom = 1.0 - y1 / height, 1.0 - y0 / height
        eps = 1e-12  # Only allow roundoff in normalized coordinates.
        if not (
            x - eps <= left <= right <= x + w + eps and y - eps <= top <= bottom <= y + h + eps
        ):
            _reject(f"{artist.id}: text extends outside its native panel allocation")
        clipped.add(f"mpl:{artist.id}")
    return frozenset(clipped)


def _compile_text(snapshot: Any, axis: Any, artist: Any) -> TextVisual:
    from gsp.protocol.text_box import TextArrow, TextBox

    item = artist.text
    box, arrow = item.get("box"), item.get("arrow")
    axes_space = item.get("coordinate_space") == "axes"
    if not axes_space:
        _check_precision(snapshot, axis, artist.id, artist.positions)
    offsets = item["offsets_px"]
    return TextVisual(
        f"mpl:{artist.id}",
        tuple(item["strings"]),
        _frozen(artist.positions, np.float64),
        CoordinateSpace.AXES if axes_space else CoordinateSpace.DATA,
        rgba=_frozen(np.rint(np.clip(item["rgba"], 0, 1) * 255), np.uint8),
        font_size_px=item["size_px"],
        anchor_x=TextAnchorX(item["anchor_x"]),
        anchor_y=TextAnchorY(item["anchor_y"]),
        rotation_rad=float(np.deg2rad(item["rotation_deg"])),
        font_role=FontRole(item["font_role"]),
        markup=TextMarkup(item.get("markup", TextMarkup.PLAIN)),
        offset_px=None
        if all(offset == (0.0, 0.0) for offset in offsets)
        else _frozen(offsets, np.float64),
        box=None if box is None else TextBox(**box),
        arrow=None if arrow is None else TextArrow(**arrow),
    )


def _mesh_with_outline(
    snapshot: Any, artist: Any, visual_id: str, fill: PrimitiveVisual
) -> tuple[Any, ...]:
    """The producer verified one independent stroke per disjoint DATA cell."""
    width_px = artist.outline_width * snapshot.dpi / 72.0
    encoding = None
    if artist.outline_scalar_values is not None:  # These edges share the faces' scale.
        assert fill.color_encoding is not None
        encoding = ScalarColorEncoding(
            ScalarColorSlot.COLOR,
            artist.outline_scalar_values,
            fill.color_encoding.color_scale_id,
            domain=ScalarColorDomain.ITEM,
        )
    colors = np.broadcast_to(artist.outline_color, (len(artist.outline_lengths), 4))
    return (
        fill,
        PathVisual(
            f"{visual_id}:outline",
            _frozen(artist.outline, np.float64),
            artist.outline_lengths,
            None
            if encoding is not None
            else _frozen(np.rint(np.clip(colors, 0, 1) * 255), np.uint8),
            width_px,
            cap=StrokeCap(artist.cap),
            join=StrokeJoin(artist.join),
            miter_limit=_agg_miter_limit(np.array([width_px]), artist.join),
            coordinate_space=CoordinateSpace.DATA,
            color_encoding=encoding,
        ),
    )


def _compile_visuals(snapshot: Any, axis: Any, artist: Any) -> tuple[_Visual, ...]:
    """Compile one artist in its own painter order: a line before its markers."""
    from .markers import compile_strokes
    from .marker_mesh import compile_mesh
    from .marker_symbols import compile_symbol

    if artist.kind == "text":
        return (_compile_text(snapshot, axis, artist),)
    visual_id = f"mpl:{artist.id}"
    visual: PointVisual | MarkerVisual | ImageVisual | PathVisual
    if artist.kind == "quiver":
        _check_precision(snapshot, axis, artist.id, artist.positions)
        return (
            PrimitiveVisual(
                visual_id,
                PrimitiveTopology.TRIANGLE_LIST,
                artist.positions,
                colors=_frozen(np.rint(artist.colors * 255), np.uint8),
                coordinate_space=CoordinateSpace.DATA,
                offsets_px=artist.quiver_offsets_px,
            ),
        )
    if artist.kind == "scatter":
        assert artist.positions is not None
        assert artist.colors is not None
        assert artist.sizes is not None
        if artist.marker_symbol is not None:
            _check_precision(snapshot, axis, artist.id, artist.positions)
            return compile_symbol(
                artist.marker_symbol,
                visual_id,
                artist.positions,
                artist.colors,
                artist.sizes,
                snapshot.dpi,
                artist.marker_indices,
            )
        if artist.marker_mesh is not None:
            _check_precision(snapshot, axis, artist.id, artist.positions)
            return (compile_mesh(artist.marker_mesh, visual_id, artist.positions, artist.colors),)
        if artist.marker_strokes is not None:
            _check_precision(snapshot, axis, artist.id, artist.positions)
            if artist.color_scale is not None:
                _reject(f"{artist.id}: scalar-coloured marker strokes require an explicit encoding")
            return (compile_strokes(artist, visual_id, snapshot.dpi),)
        if artist.stock_paint is not None:
            return (
                _compile_stock(snapshot, axis, artist, visual_id, artist.positions, artist.colors),
            )
        encoding = None
        if artist.color_scale is not None:
            _check_precision(snapshot, axis, artist.id, artist.positions)
            slot = (
                ScalarColorSlot.FILL
                if artist.marker_stroke_color is not None
                else ScalarColorSlot.COLOR
            )
            encoding = ScalarColorEncoding(
                slot,
                _frozen(artist.scalar_values, np.float64),
                _scale_id(axis),
                domain=ScalarColorDomain.ITEM,
            )
        return (
            _compile_markers(
                snapshot,
                visual_id,
                artist.marker,
                artist.marker_angle,
                artist.positions,
                artist.colors,
                artist.sizes,
                artist.marker_stroke_color,
                artist.marker_stroke_width,
                encoding,
                artist.marker_indices,
            ),
        )
    if artist.kind in ("mesh", "triangles", "contour-fill") and artist.color_scale is not None:
        bands_id = None
        ordinals = None
        if artist.kind == "contour-fill":
            _check_precision(snapshot, axis, artist.id, artist.positions)
            bands_id = f"mpl:bands:{axis.source_index}"
            # NumPy repeat counts are pointer-sized, including on wasm32.
            lengths = np.asarray(artist.contour_interval_lengths, dtype=np.intp)
            low = axis.colorbar["ends"].side in (ColorbarExtend.MIN, ColorbarExtend.BOTH)
            ordinals = np.repeat(np.arange(len(lengths), dtype=np.int64) - int(low), lengths // 3)
        assert artist.positions is not None and artist.scalar_values is not None
        if not hasattr(ScalarColorDomain, "VERTEX"):
            _reject(f"{artist.id}: mesh colorbars require GSP vertex scalar colour support")
        fill = PrimitiveVisual(
            visual_id,
            PrimitiveTopology.TRIANGLE_LIST,
            artist.positions,
            colors=None,
            coordinate_space=CoordinateSpace.DATA,
            color_encoding=ScalarColorEncoding(
                ScalarColorSlot.COLOR,
                artist.scalar_values,
                _scale_id(axis),
                domain=ScalarColorDomain.VERTEX,
                bands_id=bands_id,
                band_ordinals=ordinals,
                source_cell_ids=artist.source_cell_ids,
            ),
        )
        if artist.outline is not None:
            return _mesh_with_outline(snapshot, artist, visual_id, fill)
        return (fill,)
    if artist.kind == "band" and (
        artist.outline is not None or artist.coordinate_mapping is not None
    ):
        return _outlined_bands(snapshot, artist, visual_id)
    if artist.kind in ("mesh", "band", "steps-fill", "triangles", "contour-fill"):
        assert artist.positions is not None and artist.colors is not None
        if artist.kind == "contour-fill":
            _check_precision(snapshot, axis, artist.id, artist.positions)
        fill = PrimitiveVisual(
            visual_id,
            PrimitiveTopology.TRIANGLE_LIST,
            _frozen(artist.positions, np.float64),
            _frozen(np.rint(np.clip(artist.colors, 0, 1) * 255), np.uint8),
            coordinate_space=CoordinateSpace.DATA,
        )
        if artist.outline is not None and artist.outline_lengths:
            return _mesh_with_outline(snapshot, artist, visual_id, fill)
        if artist.kind != "triangles" or artist.outline is None:
            return (fill,)
        # Face-coloured rectangle edges (one colour, so fills-then-outlines is exact).
        return (
            fill,
            PathVisual(
                f"{visual_id}:outline",
                _frozen(artist.outline, np.float64),
                artist.path_lengths,
                _frozen(
                    np.rint(
                        np.clip(np.tile(artist.outline_color, (len(artist.path_lengths), 1)), 0, 1)
                        * 255
                    ),
                    np.uint8,
                ),
                artist.outline_width * snapshot.dpi / 72.0,
                cap=StrokeCap.ROUND,
                join=StrokeJoin.ROUND,
                coordinate_space=CoordinateSpace.DATA,
            ),
        )
    if artist.kind == "contour":
        assert artist.positions is not None and artist.colors is not None
        assert artist.widths is not None
        _check_precision(snapshot, axis, artist.id, artist.positions)
        colors = _frozen(np.rint(np.clip(artist.colors, 0, 1) * 255), np.uint8)
        widths = np.asarray(artist.widths) * snapshot.dpi / 72.0
        starts = np.concatenate([[0], np.cumsum(artist.path_lengths)])
        dashes = artist.run_dashes or (None,) * len(artist.path_lengths)

        # Consecutive runs of the same kind and dash share one PathVisual; solid
        # closed loops use round caps, which equal the round join Agg paints at the
        # closure. A dashed loop restarts at its first vertex with the contour cap.
        def contour_paths(
            suffix: str, run_colors: Any, run_dashes: tuple[Any, ...], keep: list[int]
        ) -> list[PathVisual]:
            keys = [(artist.closed[r], run_dashes[r]) for r in keep]
            groups = [[keep[i] for i in group] for group in _consecutive(keys)]
            return [
                PathVisual(
                    f"{visual_id}{suffix}" if len(groups) == 1 else f"{visual_id}{suffix}:{index}",
                    _frozen(
                        np.concatenate([artist.positions[starts[r] : starts[r + 1]] for r in runs]),
                        np.float64,
                    ),
                    tuple(artist.path_lengths[r] for r in runs),
                    _frozen(run_colors[runs], np.uint8),
                    _frozen(widths[runs], np.float32),
                    cap=StrokeCap.ROUND
                    if artist.closed[runs[0]] and run_dashes[runs[0]] is None
                    else StrokeCap(artist.cap),
                    join=StrokeJoin(artist.join),
                    miter_limit=_agg_miter_limit(widths[runs], artist.join),
                    coordinate_space=CoordinateSpace.DATA,
                    dash=_stroke_dash(run_dashes[runs[0]], snapshot.dpi),
                )
                for index, runs in enumerate(groups)
            ]

        visuals = []
        if artist.gap_colors is not None:  # Matplotlib paints every gap stroke first.
            gap_colors = _frozen(np.rint(np.clip(artist.gap_colors, 0, 1) * 255), np.uint8)
            keep = [r for r, d in enumerate(artist.run_gap_dashes) if d is not None]
            visuals += contour_paths(":gaps", gap_colors, artist.run_gap_dashes, keep)
        visuals += contour_paths("", colors, dashes, list(range(len(artist.path_lengths))))
        return tuple(visuals)
    if artist.kind in ("line", "segments", "outline"):
        markers: tuple[
            PointVisual | MarkerVisual | StockMarkerBatchV1 | SegmentVisual | PrimitiveVisual, ...
        ] = ()
        if artist.marker_symbol is not None:
            _check_precision(snapshot, axis, artist.id, artist.marker_positions)
            markers = compile_symbol(
                artist.marker_symbol,
                f"{visual_id}:markers",
                artist.marker_positions,
                artist.marker_colors,
                artist.marker_sizes,
                snapshot.dpi,
                artist.marker_indices,
            )
        elif artist.marker_mesh is not None:
            _check_precision(snapshot, axis, artist.id, artist.marker_positions)
            markers = (
                compile_mesh(
                    artist.marker_mesh,
                    f"{visual_id}:markers",
                    artist.marker_positions,
                    artist.marker_colors,
                ),
            )
        elif artist.marker_strokes is not None:
            _check_precision(snapshot, axis, artist.id, artist.marker_positions)
            markers = (compile_strokes(artist, f"{visual_id}:markers", snapshot.dpi),)
        elif artist.stock_paint is not None:
            markers = (
                _compile_stock(
                    snapshot,
                    axis,
                    artist,
                    f"{visual_id}:markers",
                    artist.marker_positions,
                    artist.marker_colors,
                ),
            )
        elif artist.marker_positions is not None:
            _check_precision(snapshot, axis, artist.id, artist.marker_positions)
            markers = (
                _compile_markers(
                    snapshot,
                    f"{visual_id}:markers",
                    artist.marker,
                    artist.marker_angle,
                    artist.marker_positions,
                    artist.marker_colors,
                    artist.marker_sizes,
                    artist.marker_stroke_color,
                    artist.marker_stroke_width,
                    source_indices=artist.marker_indices,
                ),
            )
        if artist.positions is None:
            return markers
        assert artist.colors is not None
        for index in (0, 1):
            if (
                artist.coordinate_mapping is None
                and _snapshot_axes_error_px(snapshot, axis, index, artist.positions[:, index])
                > MAX_PROJECTION_ERROR_PX
            ):
                _reject(
                    f"{artist.id}: line vertices exceed float32 precision at native allocation size"
                )
        encoding = None
        if artist.color_scale is not None:  # Colorbar-linked segments: one scalar each.
            assert artist.kind == "segments" and artist.scalar_values is not None
            encoding = ScalarColorEncoding(
                ScalarColorSlot.COLOR,
                _frozen(artist.scalar_values, np.float64),
                _scale_id(axis),
                domain=ScalarColorDomain.ITEM,
            )
        strokes = _line_strokes(snapshot, artist, visual_id, encoding)
        return (*strokes, *markers)
    else:
        assert artist.extent is not None
        for index, coordinates in ((0, artist.extent[:2]), (1, artist.extent[2:])):
            if (
                _snapshot_axes_error_px(snapshot, axis, index, coordinates)
                > MAX_PROJECTION_ERROR_PX
            ):
                _reject(
                    f"{artist.id}: image extent exceeds float32 precision at native allocation size"
                )
        if artist.color_scale is not None:
            assert artist.scalar_values is not None
            visual = ImageVisual(
                visual_id,
                _frozen(artist.scalar_values, np.float64),
                extent=artist.extent,
                origin=ImageOrigin(artist.origin),
                interpolation=_image_interpolation(artist),
                coordinate_space=CoordinateSpace.DATA,
                color_scale_id=_scale_id(axis),
                valid=artist.scalar_valid,
                invalid_reasons=artist.invalid_reasons,
            )
            return (visual,)
        visual = ImageVisual(
            visual_id,
            _frozen(artist.image, np.uint8),
            extent=artist.extent,
            origin=ImageOrigin(artist.origin),
            interpolation=_image_interpolation(artist),
            coordinate_space=CoordinateSpace.DATA,
        )
    return (visual,)


def _line_strokes(
    snapshot: Any, artist: Any, visual_id: str, encoding: ScalarColorEncoding | None
) -> list[PathVisual]:
    """Stroke a line, segment collection or outline as GSP-VIS-022 paths.

    Consecutive runs sharing one dash share a PathVisual, so painter order is kept;
    gap strokes (Matplotlib ``gapcolor``) are painted first, as Matplotlib does. A
    solid artist keeps its single ``visual_id`` path.
    """
    count = len(artist.path_lengths)
    starts = np.concatenate([[0], np.cumsum(artist.path_lengths)])
    widths = None if artist.widths is None else np.asarray(artist.widths)
    rgba8 = _frozen(np.rint(np.clip(artist.colors, 0, 1) * 255), np.uint8)

    def strokes(
        suffix: str, colors: Any, dashes: tuple[Any, ...], keep: list[int]
    ) -> list[PathVisual]:
        groups = [[keep[i] for i in g] for g in _consecutive([dashes[r] for r in keep])]
        visuals = []
        for index, runs in enumerate(groups):
            whole = len(runs) == count
            run_widths = None if widths is None else widths[runs]
            run_encoding = None if colors is not None else encoding
            if colors is None and not whole:
                if encoding is None:
                    _reject("missing scalar encoding for stroke runs")
                run_encoding = replace(
                    encoding, values=_frozen(np.asarray(encoding.values)[runs], np.float64)
                )
            visuals.append(
                PathVisual(
                    f"{visual_id}{suffix}" if len(groups) == 1 else f"{visual_id}{suffix}:{index}",
                    _frozen(
                        artist.positions
                        if whole
                        else np.concatenate(
                            [artist.positions[starts[r] : starts[r + 1]] for r in runs]
                        ),
                        np.float64,
                    ),
                    tuple(artist.path_lengths[r] for r in runs),
                    None if colors is None else _frozen(colors[runs], np.uint8),
                    artist.width * snapshot.dpi / 72.0
                    if run_widths is None
                    else _frozen(run_widths * snapshot.dpi / 72.0, np.float32),
                    cap=StrokeCap(artist.cap),
                    join=StrokeJoin(artist.join),
                    miter_limit=_agg_miter_limit(
                        (artist.width if run_widths is None else run_widths) * snapshot.dpi / 72.0,
                        artist.join,
                    ),
                    coordinate_space=CoordinateSpace.DATA,
                    coordinate_mapping=artist.coordinate_mapping,
                    infinite_line=artist.infinite_line,
                    color_encoding=run_encoding,
                    dash=_stroke_dash(dashes[runs[0]], snapshot.dpi),
                )
            )
        return visuals

    visuals: list[PathVisual] = []
    if artist.gap_colors is not None:
        gaps = _frozen(np.rint(np.clip(artist.gap_colors, 0, 1) * 255), np.uint8)
        keep = [r for r, dash in enumerate(artist.run_gap_dashes) if dash is not None]
        visuals += strokes(":gaps", gaps, artist.run_gap_dashes, keep)
    dashes = artist.run_dashes or (None,) * count
    visuals += strokes("", None if encoding is not None else rgba8, dashes, list(range(count)))
    return visuals


def _scale_id(axis: Any) -> str:
    return f"mpl:scale:{axis.source_index}"


def _image_interpolation(artist: Any) -> ImageInterpolation:
    return {
        "linear": ImageInterpolation.LINEAR,
        "hanning": ImageInterpolation.HANNING,
    }.get(artist.interpolation, ImageInterpolation.NEAREST)


def _color_scale(axis: Any, artist: Any) -> ColorScale:
    scale: ColorScale = artist.color_scale
    return replace(scale, id=_scale_id(axis))
