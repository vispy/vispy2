"""Resolve marker paths to one GSP ``MarkerSymbol`` shared by all the anchors of an artist.

Straight outlines of at most 16 vertices become analytic polygons, stars, polylines or
spokes, and circles become discs. Other filled outlines stay vector paths. Vertices are in
marker sizes around the data anchor, +y up, before the rotation of ``SymbolPaint.angle``.
Every function returns ``None`` when a symbol would not paint what Matplotlib paints.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import numpy.typing as npt

from . import patches
from ._arrays import _frozen
from .markers import _marker_geometry

if TYPE_CHECKING:
    from gsp.protocol import MarkerSymbol, MarkerVisual

Array = npt.NDArray[np.float64]
Points = tuple[tuple[float, float], ...]

_MAX_ANALYTIC_VERTICES = 16
_MAX_PATH_VERTICES = 256
# Contours of a path are compared after flattening at this nominal size in pixels.
_CHECK_PX = 256.0
_CONTACT_PX = 0.25
# A distance field holds a stroke and its antialiasing up to this part of the marker size.
_MAX_PATH_STROKE = 0.6
_NATIVE_MITER_LIMIT = 4.0


@dataclass(frozen=True, slots=True, eq=False)
class SymbolPaint:
    """A symbol with its rotation and centred edge. The artist keeps fills and sizes.

    ``scale`` is the symbol diameter in marker sizes. Spokes have no area: the marker
    colours of their artist are stroke colours.
    """

    symbol: MarkerSymbol
    angle: float = 0.0
    edge: Array | None = None
    width_points: float = 0.0
    scale: float = 1.0


def analytic_axes(ax: Any) -> bool:
    """Whether analytic symbols apply: linear primary data axes without automatic dates."""
    from .date_ticks import automatic_calendar_origin

    return bool(
        ax.name == "rectilinear"
        and ax.get_xscale() == ax.get_yscale() == "linear"
        and len(ax._twinned_axes.get_siblings(ax)) < 2
        and automatic_calendar_origin(ax.xaxis) is None
        and automatic_calendar_origin(ax.yaxis) is None
    )


def rotation(transform: Any) -> float | None:
    """Counter-clockwise angle of a pure rotation about the anchor (0 for no transform)."""
    if transform is None:
        return 0.0
    matrix = np.asarray(transform.get_matrix(), dtype=np.float64)
    c, s = matrix[0, 0], matrix[1, 0]
    expected = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    if not np.allclose(matrix, expected, rtol=0, atol=1e-12) or abs(c * c + s * s - 1) > 1e-12:
        return None
    return float(np.arctan2(s, c))


def upright(style: Any, path: Any) -> tuple[Any, float]:
    """Split a user rotation from the marker path, so that rotated markers share a symbol.

    Any other user transform stays in the vertices of ``path``.
    """
    angle = rotation(style.get_user_transform())
    if not angle:
        return path, 0.0
    return style.get_path().transformed(style._transform), angle


def symbol_paint(
    path: Any,
    sizes: Array,
    faces: Array,
    edges: Array,
    width: float,
    join: str,
    cap: str,
    dpi: float,
    angle: float = 0.0,
    *,
    analytic: bool = True,
) -> tuple[SymbolPaint, Array] | None:
    """Return the symbol paint and the colour of each marker.

    ``faces`` and ``edges`` hold one RGBA row per marker, with alpha 0 for absent paint.
    Without ``analytic`` axes, only curved outlines become symbols, as vector paths.
    """
    if not np.all(np.isfinite(faces)) or not np.all(np.isfinite(edges)):
        return None
    if not np.any(edges[:, 3]):
        width = 0.0
    if not _bounded(sizes, width, dpi) or (width and np.any(edges[:, 3] != 1)):
        return None
    filled = bool(np.any(faces[:, 3] > 0))
    if not filled and not width:
        return None
    matches = bool(width) and np.array_equal(_rgba8(faces), _rgba8(edges))
    uniform = bool(np.all(edges == edges[0]))

    matched = _marker_geometry(path)
    disc = not isinstance(matched, str) and matched[0] is None
    straight = path.codes is None or bool(np.all(np.isin(path.codes, (1, 2, 79))))
    if not analytic and (disc or straight):
        return None
    scale = 1.0
    fields: dict[str, Any] | None = None
    if not isinstance(matched, str) and disc:
        scale = matched[2]
        fields = {"kind": "disc"}
    elif straight:
        fields = _straight(path, filled, width, join, cap, width * dpi / 72)
    if fields is None and filled and (not width or ((matches or uniform) and join == "round")):
        if width and width * dpi / 72 + 1 > _MAX_PATH_STROKE * np.min(sizes) * dpi / 72:
            return None
        fields = _path(path, closed=width > 0)
    if fields is None:
        return None
    if fields["kind"] == "spokes":
        return _spokes_paint(fields, edges, width, angle), edges
    if fields["kind"] == "polyline" and filled:
        fields["kind"] = "open_polygon"
    if width and not (uniform or (matches and fields["kind"] != "polyline")):
        return None
    return _paint(fields, edges[0], width, matches, angle, scale), faces


def spokes(
    strokes: Array, sizes: Array, colors: Array, width: float, cap: str, dpi: float, angle: float
) -> SymbolPaint | None:
    """Independent ``(K, 2, 2)`` strokes painted with the colour of each marker."""
    vertices = strokes.reshape(-1, 2)
    if not _bounded(sizes, width, dpi) or not width or not _analytic(vertices):
        return None
    fields = {"kind": "spokes", "vertices": _points(vertices), "cap": cap}
    return _spokes_paint(fields, colors, width, angle)


def split_disc(
    style: Any,
    sizes: Array,
    face: Array,
    alternate: Array,
    edge: Array,
    width: float,
    join: str,
    dpi: float,
) -> SymbolPaint | None:
    """A half-filled ``o`` or ``.``. Matplotlib also strokes the diameter between halves."""
    scale = {"o": 1.0, ".": 0.5}.get(str(style.get_marker()))
    angle = rotation(style.get_user_transform())
    if (
        scale is None
        or angle is None
        or style.get_fillstyle() not in ("left", "right", "top", "bottom")
        or not np.all(np.isfinite([face, alternate, edge]))
        or not (face[3] > 0 and alternate[3] > 0)
        or not _bounded(sizes, width, dpi)
        or (width and (edge[3] != 1 or join != "round"))
    ):
        return None
    fields = {
        "kind": "disc",
        "split": style.get_fillstyle(),
        "alternate_rgba": tuple(int(c) for c in _rgba8(alternate)),
    }
    return _paint(fields, edge, width, False, angle, scale)


def compile_symbol(
    paint: SymbolPaint,
    visual_id: str,
    positions: Array,
    colors: Array,
    sizes: Array,
    dpi: float,
    source_indices: npt.NDArray[np.int64] | None = None,
) -> tuple[MarkerVisual, ...]:
    """Lower one artist. ``sizes`` are squared marker sizes in points, without the stroke."""
    from gsp.protocol import CoordinateSpace, MarkerVisual

    unit = dpi / 72.0
    fills = _rgba8(colors)
    if paint.symbol.kind in ("spokes", "polyline") and not paint.symbol.edge_matches_face:
        fills = np.zeros_like(fills)
    edge = np.array([0.0, 0.0, 0.0, 1.0]) if paint.edge is None else paint.edge
    visual = MarkerVisual(
        visual_id,
        _frozen(positions, np.float64),
        paint.symbol,
        fill_colors=_frozen(fills, np.uint8),
        sizes=_frozen(np.sqrt(sizes) * paint.scale * unit, np.float32),
        angle=paint.angle,
        stroke_color=_frozen(_rgba8(edge), np.uint8),
        stroke_width=paint.width_points * unit,
        coordinate_space=CoordinateSpace.DATA,
        source_indices=source_indices,
    )
    return (visual,)


def _rgba8(colors: Array) -> npt.NDArray[np.uint8]:
    return np.rint(np.clip(colors, 0, 1) * 255).astype(np.uint8)


def _points(vertices: Array) -> Points:
    return tuple((float(x), float(y)) for x, y in vertices)


def _bounded(sizes: Array, width: float, dpi: float) -> bool:
    return bool(
        len(sizes)
        and np.all((sizes > 0) & (sizes <= 4096))
        and 0 <= width <= 256
        and 0 < dpi <= 2400
    )


def _analytic(vertices: Array) -> bool:
    return len(vertices) <= _MAX_ANALYTIC_VERTICES and bool(np.all(np.abs(vertices) <= 1))


def _paint(
    fields: dict[str, Any], edge: Array, width: float, matches: bool, angle: float, scale: float
) -> SymbolPaint:
    from gsp.protocol import MarkerSymbol

    symbol = MarkerSymbol(**fields, edge_matches_face=matches)
    return SymbolPaint(symbol, angle, _frozen(edge, np.float64) if width else None, width, scale)


def _spokes_paint(fields: dict[str, Any], colors: Array, width: float, angle: float) -> SymbolPaint:
    varied = bool(np.any(colors != colors[0]))
    return _paint(fields, colors[0], width, varied, angle, 1.0)


def _straight(
    path: Any, filled: bool, width: float, join: str, cap: str, width_px: float
) -> dict[str, Any] | None:
    """Analytic fields of one straight contour."""
    errors, contours = patches.flatten_path(path, np.eye(3), np.eye(2))
    if errors or len(contours) != 1:
        return None
    points, closed = contours[0]
    if not _analytic(points):
        return None
    if closed and len(points) % 2 == 0 and np.all(points[1::2] == points[1]):
        # An asterisk goes back to its centre after each tip. It has no area, and only
        # round joins equal round caps on independent spokes.
        if not width or join != "round":
            return None
        ends = np.stack([points[1::2], points[::2]], axis=1).reshape(-1, 2)
        return {"kind": "spokes", "vertices": _points(ends), "cap": "round"}

    # Agg closes the fill of an open outline but leaves its stroke open.
    ring = points[:-1] if np.array_equal(points[0], points[-1]) else points
    if (filled or closed) and not _simple_area(ring):
        return None
    if closed or not width:
        points, closed = ring, True
    painted = _join(points, closed, join, width_px) if width else "round"
    if painted is None:
        return None
    if not closed:
        kind = "polyline"
    else:
        kind = "star" if _is_star(points) else "polygon"
        cap = "butt"
    return {"kind": kind, "vertices": _points(points), "join": painted, "cap": cap}


def _simple_area(ring: Array) -> bool:
    return len(ring) >= 3 and not patches._collinear(ring) and patches.is_simple(ring)


def _join(points: Array, closed: bool, join: str, width_px: float) -> str | None:
    """The join that all corners paint, or None when they differ or reverse.

    Agg bevels the corners whose miter is longer than the stroke width in pixels, in half
    widths. This cuts every corner of a thin outline.
    """
    if join == "round":
        return join
    sides = np.roll(points, -1, axis=0) - points if closed else np.diff(points, axis=0)
    sides = sides / np.linalg.norm(sides, axis=1, keepdims=True)
    before, after = (np.roll(sides, 1, axis=0), sides) if closed else (sides[:-1], sides[1:])
    opening = 1 + np.sum(before * after, axis=1)
    opening = opening[opening < 2 - 1e-9]  # Straight vertices have no join.
    if join not in ("miter", "bevel") or np.any(opening < 1e-9):
        return None
    length = np.sqrt(2 / opening)
    if join == "bevel" or np.all(length > max(1.0, width_px)):
        return "bevel"
    return "miter" if np.all(length <= min(width_px, _NATIVE_MITER_LIMIT)) else None


def _is_star(points: Array) -> bool:
    """Regular star: equal turns around the anchor with two alternating radii."""
    count = len(points)
    if count < 6 or count % 2:
        return False
    z = points[:, 0] + 1j * points[:, 1]
    outer, inner = z[::2], z[1::2]
    if np.any(np.abs(z) < 1e-9) or np.isclose(abs(outer[0]), abs(inner[0]), rtol=0, atol=1e-9):
        return False
    step = np.roll(z, -1) / z
    angle = np.angle(step)
    return bool(
        np.ptp(np.abs(outer)) < 1e-9
        and np.ptp(np.abs(inner)) < 1e-9
        and np.ptp(angle) < 1e-9
        and abs(abs(angle[0]) - 2 * np.pi / count) < 1e-9
    )


def _path(path: Any, *, closed: bool) -> dict[str, Any] | None:
    """Vector path fields of filled contours, each closed explicitly.

    With ``closed``, the source must close every contour itself: Agg leaves the stroke
    of the other ones open, which a uniform growth of the filled area would not show.
    """
    vertices = np.asarray(path.vertices, dtype=np.float64)
    if len(vertices) > _MAX_PATH_VERTICES:
        return None
    errors, contours = patches.flatten_path(path, np.diag([_CHECK_PX, _CHECK_PX, 1]), np.eye(2))
    if errors or not contours or (closed and not all(done for _, done in contours)):
        return None
    rings = [p[:-1] if np.array_equal(p[0], p[-1]) else p for p, _ in contours]
    if not all(_simple_area(ring) for ring in rings) or _contours_cross(rings):
        return None

    codes = [1] + [2] * (len(vertices) - 1) if path.codes is None else [int(c) for c in path.codes]
    out: list[tuple[float, float]] = []
    kept: list[int] = []
    start: tuple[float, float] | None = None
    drawn = False
    i = 0
    while i < len(codes):
        code = codes[i]
        count = {1: 1, 2: 1, 3: 2, 4: 3, 79: 1}.get(code, 0)
        if not count or codes[i : i + count] != [code] * count:
            return None
        points = _points(vertices[i : i + count])
        i += count
        if code in (1, 79):
            if drawn and start is not None:
                out.append(start)
                kept.append(79)
            drawn = False
            start = points[0] if code == 1 else start
            continue
        if start is None:
            return None
        if code == 2 and points[0] == (out[-1] if drawn else start):
            continue
        if not drawn:
            out.append(start)
            kept.append(1)
            drawn = True
        out.extend(points)
        kept.extend([code] * count)
    if drawn and start is not None:
        out.append(start)
        kept.append(79)
    return {"kind": "path", "vertices": tuple(out), "codes": tuple(kept)}


def _contours_cross(rings: list[Array]) -> bool:
    """Whether two contours cross or share part of an edge.

    Nested and separate contours are exact under the nonzero rule, also when they touch
    at isolated points, as the tips of a star cut out of its circle.
    """
    samples = [_resample(ring) for ring in rings]
    for i, ring in enumerate(rings):
        for j, points in enumerate(samples):
            if i == j or np.any(points.max(axis=0) < ring.min(axis=0)):
                continue
            if np.any(points.min(axis=0) > ring.max(axis=0)):
                continue
            depth = _depth(points, ring)
            near = np.abs(depth) <= _CONTACT_PX
            if np.any(near & np.roll(near, -1)):
                return True
            if np.any(depth > _CONTACT_PX) and np.any(depth < -_CONTACT_PX):
                return True
    return False


def _resample(ring: Array) -> Array:
    """Points at most two check pixels apart along a closed ring, with its vertices."""
    sides = np.roll(ring, -1, axis=0) - ring
    counts = np.maximum(1, np.ceil(np.linalg.norm(sides, axis=1) / 2)).astype(np.int64)
    index = np.repeat(np.arange(len(ring)), counts)
    step = np.arange(len(index)) - np.repeat(np.cumsum(counts) - counts, counts)
    result: Array = ring[index] + sides[index] * (step / counts[index])[:, None]
    return result


def _depth(points: Array, ring: Array) -> Array:
    """Distance of each point to a ring, positive inside."""
    sides = np.roll(ring, -1, axis=0) - ring
    offset = points[:, None] - ring
    along = np.clip(np.sum(offset * sides, axis=2) / np.sum(sides * sides, axis=1), 0, 1)
    gap = np.min(np.linalg.norm(offset - along[..., None] * sides, axis=2), axis=1)
    below = offset[..., 1] < 0
    crossed = below != np.roll(below, -1, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        left = offset[..., 0] < offset[..., 1] * sides[:, 0] / sides[:, 1]
    inside = np.count_nonzero(crossed & left, axis=1) % 2 == 1
    result: Array = np.where(inside, gap, -gap)
    return result
