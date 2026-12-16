"""Marker geometry of drawn Matplotlib artists, matched exactly or refused.

Filled markers map to the existing GSP marker shapes. Open markers made of straight strokes
(error-bar caps ``_`` and ``|``, ``x``, ``+``, ticks, tri markers) become data-anchored
screen-space strokes: :func:`compile_strokes` lowers them to one ``SegmentVisual`` whose ends
are pixel offsets around each data position, so width and length do not scale with the view.
Other paths become one vector symbol (marker_symbols.py), or a bounded triangle template
(marker_mesh.py) for the paint that a symbol cannot represent.
"""

from __future__ import annotations

import math
from numbers import Integral, Real
from typing import TYPE_CHECKING, Any

import numpy as np
import numpy.typing as npt

from ._arrays import _frozen, source_rows
from .stock_markers import line_paint, stock_geometry

if TYPE_CHECKING:
    from gsp.protocol import SegmentVisual

    from .extraction import ArtistSnapshot

OPEN_STROKES = "open-strokes"
"""``ArtistSnapshot.marker`` of an open marker; its geometry is ``marker_strokes``."""

_NO_STYLE = (None, "None", "none", "", " ")
_STROKE_CAPS = {"butt": "butt", "projecting": "square", "round": "round"}
_THIN_DIAMOND_RATIO = 0.6
_SQUARE = np.array([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)])
_TRIANGLE_UP = np.array([(0.0, 0.5), (-0.5, -0.5), (0.5, -0.5)])


def _same_points(a: Any, b: Any) -> bool:
    """Order-independent exact match of polygon vertices (within float noise)."""
    if a.shape != b.shape:
        return False
    used = np.zeros(len(b), dtype=bool)
    for point in a:
        hits = np.flatnonzero(~used & np.all(np.abs(b - point) <= 1e-9, axis=1))
        if not hits.size:
            return False
        used[hits[0]] = True
    return True


def _marker_geometry(path: Any) -> tuple[str | None, float, float] | str:
    """Match a unit marker path to the disc or an existing GSP marker shape.

    Returns ``(shape, angle, extent)`` where ``extent`` multiplies the marker
    size to give the painted diameter/side/diagonal, or a refusal reason. Only
    geometry that the existing shapes reproduce exactly is accepted.
    """
    from matplotlib.path import Path

    vertices = np.asarray(path.vertices, dtype=np.float64)
    circle = Path.unit_circle()
    unit = np.asarray(circle.vertices, dtype=np.float64)
    if vertices.shape == unit.shape and np.array_equal(
        np.asarray(path.codes), np.asarray(circle.codes)
    ):
        # Matplotlib's point ('.') uses the same centred circle as 'o', at
        # half its diameter. Match the normalized path so tolerance does not
        # turn a tiny translated/elliptical path into a circle.
        radius = float(np.max(np.abs(vertices)))
        if (
            np.isfinite(radius)
            and radius > 0
            and np.allclose(vertices / radius, unit, rtol=0, atol=1e-12)
        ):
            return None, 0.0, 2.0 * radius
    codes = None if path.codes is None else np.asarray(path.codes)
    if (
        codes is None
        or len(codes) < 4
        or codes[0] != Path.MOVETO
        or codes[-1] != Path.CLOSEPOLY
        or np.any(codes[1:-1] != Path.LINETO)
    ):
        return "marker is not a closed polygon matching an existing native shape"
    polygon = vertices[:-1]
    if _same_points(polygon, _SQUARE):
        return "square", 0.0, 1.0
    if polygon.shape == (4, 2):
        radius = float(np.max(np.abs(polygon)))
        if np.isfinite(radius) and radius > 0:
            # Opposite corners must be antipodal. Matching just the vertex set
            # would also accept a self-intersecting path with the same corners.
            unit = polygon / radius
            if np.allclose(unit[:2], -unit[2:], rtol=0, atol=1e-9):
                for shape, ratio in (("diamond", 1.0), ("thin_diamond", _THIN_DIAMOND_RATIO)):
                    diamond = np.array([(0, -1), (ratio, 0), (0, 1), (-ratio, 0)])
                    if _same_points(unit, diamond):
                        return shape, 0.0, 2.0 * radius
    for quarter in range(4):
        angle = quarter * np.pi / 2
        c, s = round(np.cos(angle)), round(np.sin(angle))
        if _same_points(polygon, _TRIANGLE_UP @ np.array([[c, s], [-s, c]])):
            return "triangle", float(angle), 1.0
    return "marker shape has no exact existing native equivalent"


def _marker_areas(extents: Any, dpi: float) -> Any | str:
    """Square painted point extents only when storage and pixel sizes survive."""
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        areas = np.square(np.asarray(extents, dtype=np.float64))
        pixels = np.asarray(np.asarray(extents) * (dpi / 72.0), dtype=np.float32)
    if (
        not np.all(np.isfinite(areas))
        or np.any(areas <= 0)
        or not np.all(np.isfinite(pixels))
        or np.any(pixels <= 0)
    ):
        return "marker painted extent is not representable as a positive finite pixel size"
    return areas


def _stroke_extent(shape: str | None, extent: Any, width: Any, joinstyle: str) -> Any | str:
    """Return the painted extent of an opaque same-colour stroke, or a reason.

    A centred stroke of width ``w`` grows a disc by ``w`` and, with mitred
    corners, a square by ``w``. At a diamond tip the half-angle has tangent
    width/height, so the vertical diagonal grows by ``w / sin(half_angle)``.
    A stroked triangle grows about its incentre, which moves its centre.
    """
    if shape is None:
        return extent + width
    if shape == "triangle":
        return "stroked triangle markers move the painted centre; set the edge width to 0"
    if joinstyle != "miter":
        return f"{joinstyle}-joined marker edge strokes round the corners; set the edge width to 0"
    if shape == "square":
        return extent + width
    ratio = _THIN_DIAMOND_RATIO if shape == "thin_diamond" else 1.0
    return extent + np.hypot(1.0, 1.0 / ratio) * width


def _marker_rows(count: int, every: Any) -> Any:
    """Apply Line2D index selectors to original vertex indices, including gap sentinels."""
    rows = np.arange(count)
    if isinstance(every, Integral):
        every = (0, every)
    if isinstance(every, tuple):
        if len(every) != 2:
            raise ValueError("markevery requires a (start, step) pair")
        start, step = every
        if isinstance(step, Integral) and isinstance(start, Integral):
            every = slice(start, None, step)
        elif isinstance(step, Real) and not isinstance(step, Integral):
            raise ValueError("display-distance markevery is unsupported")
        else:
            raise ValueError("markevery requires integer start and step")
    elif isinstance(every, Real):
        raise ValueError("display-distance markevery is unsupported")

    try:
        if isinstance(every, slice):
            return rows[every]
        if isinstance(every, range) and len(every) > 2 * count:
            raise IndexError  # A range cannot repeat any of the valid signed indices.
        if isinstance(every, (list, range)) and not len(every):
            return rows[:0]
        indices = np.asarray(every)
        if indices.ndim != 1 or indices.dtype.kind not in "biu":
            raise ValueError
        if indices.dtype.kind == "b":
            if len(indices) != count:
                raise ValueError
        elif np.any(indices >= count) or np.any(indices < -count):
            # Check before NumPy converts unsigned indices to signed pointer width.
            raise IndexError
        return rows[indices]
    except (IndexError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid markevery slice, indices or boolean mask") from exc


def _painted_rows(artist: Any, xy: Any) -> tuple[str | None, Any]:
    """Return a refusal reason, and the painted vertex indices (``None``: validly none)."""
    every = artist.get_markevery()
    if every is not None:
        if xy.shape[1] != 2 or artist.get_drawstyle() != "default":
            return "markevery requires an ordinary 2D line", None
        try:
            selected = _marker_rows(len(xy), every)
        except ValueError as exc:
            return str(exc), None
    else:
        selected = np.arange(len(xy))
    rows = selected[np.all(np.isfinite(xy[selected]), axis=1)]
    if len(rows):
        return None, rows
    if every is not None and np.isfinite(xy).all(axis=1).any():
        return None, None  # Valid selection with no painted markers.
    if every is None and xy.shape[1] == 2 and artist.get_linestyle() in _NO_STYLE:
        # Marker-only series may be deliberately masked at every sample.
        # Require explicit source masks as well as no drawable XY pair.
        masks = [
            np.ma.getmaskarray(getter(orig=True)) for getter in (artist.get_xdata, artist.get_ydata)
        ]
        if all(m.shape == (len(xy),) for m in masks) and np.all(masks[0] | masks[1]):
            return None, None
    return "line has no finite marker positions", None


def _edge_rgba(artist: Any, face_alpha: float) -> npt.NDArray[np.float64]:
    """Resolve the marker edge as ``Line2D.draw``: an automatic edge takes the face alpha."""
    from matplotlib.colors import to_rgba

    edge = np.asarray(to_rgba(artist.get_markeredgecolor(), artist.get_alpha()), dtype=np.float64)
    if (
        isinstance(artist._markeredgecolor, str)
        and artist._markeredgecolor == "auto"
        and not (
            isinstance(artist.get_markerfacecolor(), str)
            and artist.get_markerfacecolor().lower() == "none"
        )
    ):
        edge[3] = face_alpha
    return edge


def _open_strokes(path: Any) -> npt.NDArray[np.float64] | None:
    """Return ``(K, 2, 2)`` unit strokes of a marker path of separate straight lines.

    Such a path has no area, so a face colour paints nothing.
    """
    from matplotlib.path import Path

    vertices = np.asarray(path.vertices, dtype=np.float64)
    count = len(vertices) // 2
    codes = [Path.MOVETO, Path.LINETO] if path.codes is None else path.codes
    if (
        not count
        or len(vertices) != 2 * count  # A caret is one joined polyline.
        or not np.array_equal(codes, [Path.MOVETO, Path.LINETO] * count)
    ):
        return None
    strokes = vertices.reshape(count, 2, 2)
    if not np.all(np.isfinite(strokes)) or np.any(np.all(strokes[:, 0] == strokes[:, 1], axis=1)):
        return None
    return strokes


def _stroke_style(
    artist: Any,
    strokes: npt.NDArray[np.float64],
    sizes: npt.NDArray[np.float64],
    colors: npt.NDArray[np.float64],
    width: float,
    capstyle: str,
    upright: tuple[npt.NDArray[np.float64], float] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Check the shared open-marker profile and return its snapshot fields.

    ``upright`` optionally gives the strokes before a rotation, with its angle.
    """
    if artist.axes is None or artist.axes.name != "rectilinear":
        return ["open stroked markers require rectilinear axes"], {}
    reasons = []
    if capstyle not in _STROKE_CAPS:
        reasons.append("unsupported open marker cap style")
    if not np.all(np.isfinite(colors)):
        reasons.append("nonfinite marker edge colour")
    elif width == 0 or not np.any(colors[:, 3]):
        reasons.append("markers with no face and no edge paint nothing")
    elif len(strokes) > 1 and np.any(colors[:, 3] != 1):
        # Agg blends the whole path once; separate strokes would blend twice where they cross.
        reasons.append("translucent open markers with crossing strokes are unsupported")
    if not np.isfinite(width) or width < 0:
        reasons.append("invalid marker edge width")
    elif width > 0 and isinstance(
        areas := _marker_areas(np.append(sizes, width), float(artist.figure.dpi)), str
    ):
        reasons.append(areas)
    if reasons:
        return reasons, {}
    if capstyle == "round":
        from .marker_mesh import round_strokes
        from .marker_symbols import analytic_axes, spokes

        dpi = float(artist.figure.dpi)
        if analytic_axes(artist.axes):
            lines, angle = upright or (strokes, 0.0)
            paint = spokes(lines, sizes, colors, width, capstyle, dpi, angle)
            if paint is not None:
                return [], {"marker": "spokes", "marker_symbol": paint}
        if np.all(sizes == sizes[0]):
            mesh = round_strokes(strokes, float(sizes[0]), width, colors, dpi)
            if mesh is not None:
                return [], {"marker": "mesh", "marker_mesh": mesh}
        return ["round-capped open markers require one bounded template"], {}
    return [], {
        "marker": OPEN_STROKES,
        "marker_stroke_width": width,
        "marker_strokes": _frozen(strokes, np.float64),
        "marker_stroke_cap": _STROKE_CAPS[capstyle],
    }


def _stroked_line_markers(
    artist: Any, xy: Any, style: Any, strokes: npt.NDArray[np.float64]
) -> tuple[list[str], dict[str, Any]]:
    """Extract the open markers of a Line2D as strokes around each painted position."""
    from matplotlib.colors import to_rgba

    from .marker_symbols import upright

    size = float(artist.get_markersize())
    if not np.isfinite(size) or size <= 0:
        return ["marker size must be finite and positive"], {}
    edge = _edge_rgba(artist, to_rgba(artist.get_markerfacecolor(), artist.get_alpha())[3])
    reason, rows = _painted_rows(artist, xy)
    colors = _frozen(np.tile(edge, (len(rows) if rows is not None else 1, 1)), np.float64)
    source, angle = upright(style, style.get_path().transformed(style.get_transform()))
    unrotated = _open_strokes(source)
    reasons, data = _stroke_style(
        artist,
        strokes,
        np.array([size]),
        colors,
        float(artist.get_markeredgewidth()),
        str(style.get_capstyle()),
        None if unrotated is None else (unrotated, angle),
    )
    if artist.get_drawstyle() != "default":
        reasons.append("markers on step drawstyles are unsupported")
    if reason is not None:
        reasons.append(reason)
    if reasons or rows is None:
        return reasons, {}
    return [], data | {
        "marker_positions": _frozen(xy[rows], np.float64),
        "marker_indices": source_rows(rows),
        "marker_colors": colors,
        "marker_sizes": _frozen(np.full(len(rows), size**2), np.float64),
    }


def _stroked_scatter(
    artist: Any, valid: npt.NDArray[np.bool_], strokes: npt.NDArray[np.float64]
) -> tuple[list[str], dict[str, Any]]:
    """Extract the open markers of a scatter; ``valid`` selects the painted offsets."""
    if artist.colorbar is not None:
        return ["open scatter markers cannot be linked to a colorbar"], {}
    count = len(valid)
    edges = np.asarray(artist.get_edgecolor(), dtype=np.float64)
    if not edges.size:
        return ["markers with no face and no edge paint nothing"], {}
    # Matplotlib can give a list of masked scalars for the omitted offsets.
    raw_widths = [np.nan if w is np.ma.masked else w for w in artist.get_linewidth()]
    widths = np.resize(np.asarray(raw_widths, dtype=np.float64), count)[valid]
    if not np.all(widths == widths[0]):
        return ["open scatter markers require one finite stroke width"], {}
    if any(dashes is not None for _, dashes in artist.get_linestyle()):
        return ["dashed edge stroke"], {}
    colors = np.resize(edges, (count, 4))[valid]
    areas = np.resize(np.ma.asarray(artist.get_sizes(), dtype=np.float64).data, count)[valid]
    reasons, data = _stroke_style(
        artist,
        strokes,
        np.sqrt(areas),
        colors,
        float(widths[0]),
        str(artist.get_capstyle() or "butt"),
    )
    if reasons:
        return reasons, {}
    return [], data | {
        "colors": _frozen(colors, np.float64),
        "sizes": _frozen(areas, np.float64),
    }


def compile_strokes(artist: ArtistSnapshot, visual_id: str, dpi: float) -> SegmentVisual:
    """Lower an open marker snapshot to data-anchored strokes, marker by marker."""
    from gsp.protocol import CoordinateSpace, SegmentVisual, StrokeCap

    positions, rgba, sizes = (
        (artist.positions, artist.colors, artist.sizes)
        if artist.kind == "scatter"
        else (artist.marker_positions, artist.marker_colors, artist.marker_sizes)
    )
    assert positions is not None and rgba is not None and sizes is not None
    assert artist.marker_strokes is not None
    per_marker = len(artist.marker_strokes)
    anchors = _frozen(np.repeat(positions, per_marker, axis=0), np.float64)
    colors = np.rint(np.clip(rgba, 0, 1) * 255)
    scale = np.sqrt(sizes) * dpi / 72.0
    offsets = (scale[:, None, None, None] * artist.marker_strokes[None]).reshape(-1, 2, 2)
    return SegmentVisual(
        visual_id,
        anchors,
        anchors,
        _frozen(np.repeat(colors, per_marker, axis=0), np.uint8),
        float(artist.marker_stroke_width * dpi / 72.0),
        cap=StrokeCap(artist.marker_stroke_cap),
        coordinate_space=CoordinateSpace.DATA,
        start_offsets_px=_frozen(offsets[:, 0], np.float64),
        end_offsets_px=_frozen(offsets[:, 1], np.float64),
    )


def _line_markers(artist: Any, xy: Any) -> tuple[list[str], dict[str, Any]]:
    """Extract Line2D markers at selected finite vertices, or refuse them explicitly."""
    from matplotlib.colors import to_rgba

    from matplotlib.markers import MarkerStyle

    # Line2D has no public accessor for its resolved MarkerStyle (including any
    # user marker transform); get_marker() returns only the original spec.
    style = getattr(artist, "_marker", None)
    if not isinstance(style, MarkerStyle):
        return ["marker style is unavailable"], {}
    planar = xy.shape[1] == 2
    if (
        not planar
        and artist.get_marker() in ("_", "|", 2, 3)
        and artist.get_linestyle() in _NO_STYLE
    ):
        return ["3D error-bar caps are pixel-sized markers and are unsupported; use capsize=0"], {}
    reasons = []
    fillstyle = artist.get_fillstyle()
    if not planar and fillstyle != "full":
        return ["unfilled or partially filled markers are unsupported"], {}
    key = artist.get_marker()
    if (
        type(key) is str
        and key in ("+", "^", "<", "v", ">", "o", ".")
        and not stock_geometry(style, key)
    ):
        return ["unsupported marker path or affine override"], {}
    if type(key) is str and key in ("+", "^", "<", "v", ">"):
        data = line_paint(artist, xy)
        if data is not None:
            return [], data
    path = style.get_path().transformed(style.get_transform())
    if fillstyle not in ("full", "none") and style.get_alt_path() is not None:
        if planar and (alternative := _line_template(artist, xy, style, path)) is not None:
            return [], alternative
        return ["partially filled markers require two visible vector fills"], {}
    strokes = _open_strokes(path) if planar else None
    if strokes is not None:
        return _stroked_line_markers(artist, xy, style, strokes)
    if not style.is_filled() and fillstyle != "none":
        reasons.append("unfilled or partially filled markers are unsupported")
    if artist.get_drawstyle() != "default":
        reasons.append("markers on step drawstyles are unsupported")
    pixel = isinstance(artist.get_marker(), str) and artist.get_marker() == ","
    if pixel and style.get_user_transform() is not None:
        return ["transformed pixel markers are unsupported"], {}
    # MarkerStyle offsets the unit square slightly to control pixel snapping.
    geometry = ("square", 0.0, 1.0) if pixel else _marker_geometry(path)
    if isinstance(geometry, str):
        if planar and (alternative := _line_template(artist, xy, style, path)) is not None:
            return [], alternative
        return [*reasons, geometry], {}
    shape, angle, factor = geometry
    size = float(artist.get_markersize())
    if not np.isfinite(size) or size <= 0:
        reasons.append("marker size must be finite and positive")
    face = np.asarray(to_rgba(artist.get_markerfacecolor(), artist.get_alpha()), dtype=np.float64)
    if not np.all(np.isfinite(face)):
        reasons.append("nonfinite marker face colour")
    extent = size * factor
    width = float(artist.get_markeredgewidth())
    # Line2D draws the pixel marker without edge paint or point scaling.
    if pixel:
        extent = 72.0 / float(artist.figure.dpi)
        width = 0.0
    edge = _edge_rgba(artist, face[3])
    stroke = None
    if not np.isfinite(width) or width < 0:
        reasons.append("invalid marker edge width")
    elif width > 0 and edge[3] != 0:
        grown = _stroke_extent(shape, extent, width, str(style.get_joinstyle()))
        if isinstance(grown, str):
            if (
                planar
                and not reasons
                and (alternative := _line_template(artist, xy, style, path)) is not None
            ):
                return [], alternative
            reasons.append(grown)
        elif face[3] == 1 and np.allclose(edge, face, rtol=0, atol=1e-6):
            extent = float(grown)  # an opaque same-colour stroke is a larger marker
        elif edge[3] != 1:
            if not reasons and shape is None:
                data = line_paint(artist, xy)
                if data is not None:
                    return [], data
            reasons.append("translucent marker edges are unsupported")
        else:
            # Agg centres the edge on the outline; GSP-VIS-008 insets it within the
            # outer extent, so the outer extent and inner edge both match.
            extent, stroke = float(grown), edge
    elif face[3] == 0:
        reasons.append("markers with no face and no edge paint nothing")
    reason, rows = _painted_rows(artist, xy)
    if reason is not None:
        reasons.append(reason)
    if rows is None:
        return reasons, {}
    areas = _marker_areas(extent, float(artist.figure.dpi))
    if isinstance(areas, str):
        reasons.append(areas)
    if reasons:
        return reasons, {}
    return [], {
        "marker": shape,
        "marker_angle": angle,
        "marker_positions": _frozen(xy[rows], np.float64),
        "marker_indices": source_rows(rows),
        "marker_colors": _frozen(np.tile(face, (len(rows), 1)), np.float64),
        "marker_sizes": _frozen(np.full(len(rows), areas), np.float64),
        "marker_stroke_color": None if stroke is None else _frozen(stroke, np.float64),
        "marker_stroke_width": 0.0 if stroke is None else width,
    }


def _line_template(artist: Any, xy: Any, style: Any, path: Any) -> dict[str, Any] | None:
    from matplotlib.colors import to_rgba
    from .marker_mesh import template, two_tone
    from .marker_symbols import analytic_axes, split_disc, symbol_paint, upright

    if (
        artist.axes.name != "rectilinear"
        or artist.get_snap()
        or not artist.get_antialiased()
        or artist.get_drawstyle() != "default"
    ):
        return None
    reason, rows = _painted_rows(artist, xy)
    if reason is not None or rows is None:
        return None
    face = np.asarray(to_rgba(artist.get_markerfacecolor(), artist.get_alpha()))
    edge = _edge_rgba(artist, face[3])
    width = float(artist.get_markeredgewidth()) if edge[3] else 0
    size = float(artist.get_markersize())
    count = len(rows)
    dpi = float(artist.figure.dpi)
    join, cap = str(style.get_joinstyle()), str(style.get_capstyle())
    faces, edges = np.tile(face, (count, 1)), np.tile(edge, (count, 1))
    data: dict[str, Any] = {
        "marker_positions": _frozen(xy[rows], np.float64),
        "marker_indices": source_rows(rows),
        "marker_colors": _frozen(faces, np.float64),
        "marker_sizes": _frozen(np.full(count, size**2), np.float64),
    }
    alt = style.get_alt_path()
    analytic = analytic_axes(artist.axes)
    if alt is None:
        source, angle = upright(style, path)
        sizes = np.full(count, size)
        found = symbol_paint(
            source, sizes, faces, edges, width, join, cap, dpi, angle, analytic=analytic
        )
        if found is not None:
            paint, colors = found
            data["marker_colors"] = _frozen(colors, np.float64)
            return data | {"marker": paint.symbol.kind, "marker_symbol": paint}
    else:
        color = np.asarray(to_rgba(artist.get_markerfacecoloralt(), artist.get_alpha()))
        split = split_disc(style, np.array([size]), face, color, edge, width, join, dpi)
        if split is not None and analytic:
            return data | {"marker": "split disc", "marker_symbol": split}
    if cap != "butt":
        return None
    # Line2D passes the resolved face paint even for open paths such as
    # carets. Fill closes the path implicitly, while its outline stays open.
    mesh = template(path, size, width, join, edges, bool(face[3] > 0), dpi)
    if mesh is None:
        return None
    if alt is not None:
        if not face[3] or not color[3] or not np.isfinite(color).all():
            return None
        other = alt.transformed(style.get_alt_transform())
        second = template(other, size, width, join, mesh.edges, True, dpi)
        if second is None or (mesh := two_tone(mesh, second, color)) is None:
            return None
    return data | {"marker": "mesh", "marker_mesh": mesh}


def scatter_template(
    artist: Any, path: Any, positions: Any, valid: Any, sizes: Any, faces: Any
) -> dict[str, Any] | None:
    """One reusable symbol or mesh; properties cycle by original index including masked rows."""
    from .marker_mesh import template
    from .marker_symbols import analytic_axes, symbol_paint

    if artist.axes.name != "rectilinear" or any(
        dash is not None for _, dash in artist.get_linestyles()
    ):
        return None
    count = len(valid)
    # Matplotlib can give a list of masked scalars for the omitted offsets.
    raw_widths = [np.nan if w is np.ma.masked else w for w in artist.get_linewidths()]
    if not raw_widths:
        return None
    widths = np.resize(np.asarray(raw_widths, dtype=np.float64), count)[valid]
    sizes = np.resize(np.asarray(sizes, dtype=np.float64).ravel(), count)[valid]
    if not np.all(widths == widths[0]):
        return None
    width = float(widths[0])
    filled = faces.size > 0
    faces = np.resize(faces, (count, 4))[valid] if filled else np.zeros((len(positions), 4))
    edges = np.asarray(artist.get_edgecolors())
    if not edges.size:
        edges = np.zeros((len(positions), 4))
        width = 0
    else:
        edges = np.resize(edges, (count, 4))[valid]
    if not np.all(np.isfinite(faces)) or not np.all(np.isfinite(edges)):
        return None
    join, cap = str(artist.get_joinstyle() or "round"), str(artist.get_capstyle() or "butt")
    dpi = float(artist.figure.dpi)
    data: dict[str, Any] = {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(faces, np.float64),
        "sizes": _frozen(sizes, np.float64),
    }
    analytic = analytic_axes(artist.axes)
    found = symbol_paint(
        path, np.sqrt(sizes), faces, edges, width, join, cap, dpi, analytic=analytic
    )
    if found is not None:
        paint, colors = found
        data["colors"] = _frozen(colors, np.float64)
        return data | {"marker": paint.symbol.kind, "marker_symbol": paint}
    if cap != "butt" or not np.all(sizes == sizes[0]):
        return None
    mesh = template(path, math.sqrt(float(sizes[0])), width, join, edges, filled, dpi)
    if mesh is None:
        return None
    return data | {"marker": "mesh", "marker_mesh": mesh}
