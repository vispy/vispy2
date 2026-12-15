"""Detached extraction of a drawn Matplotlib figure for bounded semantic compilation.

Provenance: independent implementation, informed by the Matplotlib-compatibility
study at commit 670b2874a03897ad4f9fd0d056b90860bdf44951,
``experiments/matplotlib_compat/TAKEOVER.md`` (blob
c317012a6efbb4a441a44272fffde8337e942bb3). No research code was copied or adapted.

The scope is linear rectilinear scatter and image. Anything not demonstrably
representable is reported as ineligible with reasons, never approximated or
dropped. Importing this module does not import Matplotlib.

Conventions of the returned records:

* ``AxesSnapshot.bounds`` is ``(x, y, width, height)`` as fractions of the
  integer Agg canvas, with a TOP-LEFT origin.
* ``xlim``/``ylim`` and ``extent`` keep Matplotlib's order, so inversion survives.
  ``extent`` is ``(left, right, bottom, top)``; ``origin="upper"`` puts image row
  zero at ``top``, ``"lower"`` at ``bottom``.
* ``colors`` is ``(N, 4)`` straight RGBA float64 in [0, 1]. ``image`` is
  ``(H, W, 4)`` straight RGBA uint8 with cmap, norm and alpha already applied.
* ``sizes`` is the squared painted marker extent in points^2: the painted
  diameter (disc), side (square, triangle) or vertical diagonal (both diamonds) is
  ``sqrt(sizes)``. It includes an opaque same-colour edge stroke when that
  stroke is exactly a larger marker of the same shape.
* ``marker`` is ``None`` for the qualified disc, otherwise one of the existing
  GSP shapes ``"square"``, ``"triangle"``, ``"diamond"`` or ``"thin_diamond"``, matched exactly
  from the source marker path. ``marker_angle`` is counter-clockwise radians on
  screen. Line2D markers use ``marker_positions``/``marker_colors``/``marker_sizes``
  with the same conventions; their line part, if any, uses ``positions``.
* ``draw_index`` is the rank in a stable zorder sort of all axes children except
  the background patch, including hidden children and axes infrastructure, as
  ``Axes.draw`` orders them. Values are comparable within one axes only.

Eligibility is per axes and per artist. Overlap between axes and interleaving of
CPU and GPU artists are for the caller to decide.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, replace
from numbers import Integral, Real
from typing import TYPE_CHECKING, Any
from collections.abc import Callable, Iterable

import numpy as np
import numpy.typing as npt

from . import dashes as _dashes
from .stock_markers import StockPaint, collection_paint, line_paint, stock_geometry

if TYPE_CHECKING:
    from gsp.protocol import ColorScale, CoordinateMapping2D
    from matplotlib.artist import Artist
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

MAX_PROJECTION_ERROR_PX = 0.25
MAX_IMAGE_SIDE = 4096


@dataclass(frozen=True, slots=True)
class AxisScaleSnapshot:
    """A Matplotlib axis scale the importer represents (GSP-SCENE-029, contract C-SCALE).

    ``kind`` is ``"linear"`` or ``"log"``. Positions, limits and ticks stay in DATA
    units; the engine applies the scale (stage A) before the affine view mapping, so
    the importer never pre-transforms data. Geometry that is not vertex-wise (curves,
    fills, images) must be built in scaled space and is refused on log axes until it is.
    """

    kind: str = "linear"
    base: float = 10.0
    nonpositive: str = "clip"  # log only: "clip" (x <= 0 -> -1000) or "mask" (NaN)
    linthresh: float = 2.0  # symlog only
    linscale: float = 1.0  # symlog only

    @property
    def linear(self) -> bool:
        return self.kind == "linear"

    def gsp(self) -> Any:
        """The GSP-SCENE-029 ``AxisScale``."""
        from gsp.protocol import AxisScale

        if self.kind == "log":
            return AxisScale.log(self.base, self.nonpositive)
        if self.kind == "symlog":
            return AxisScale.symlog(self.base, self.linthresh, self.linscale)
        return AxisScale()


LINEAR_SCALE = AxisScaleSnapshot()
# Matplotlib 3.11 LogTransform: x <= 0 maps to -1000 log-base units under "clip".
_LOG_CLIP_SENTINEL = -1000.0


def axis_scale(axis: Any) -> AxisScaleSnapshot | None:
    """The represented scale of a Matplotlib ``Axis``, or None if it is unsupported.

    Only stock ``LinearScale``, ``LogScale`` and ``SymmetricalLogScale`` (approved
    log/symlog support) are represented; logit, asinh, function and custom scales stay
    refused.
    """
    from matplotlib.scale import (
        LinearScale,
        LogScale,
        LogTransform,
        SymmetricalLogScale,
        SymmetricalLogTransform,
    )

    scale = getattr(axis, "_scale", None)
    if type(scale) is LinearScale:
        return LINEAR_SCALE
    if type(scale) is LogScale and type(axis.get_transform()) is LogTransform:
        transform = axis.get_transform()
        base = float(transform.base)
        if not (math.isfinite(base) and base > 1.0):
            return None
        return AxisScaleSnapshot("log", base, "clip" if transform._clip else "mask")
    if type(scale) is SymmetricalLogScale and type(axis.get_transform()) is SymmetricalLogTransform:
        transform = axis.get_transform()
        values = (float(transform.base), float(transform.linthresh), float(transform.linscale))
        if not (all(math.isfinite(v) for v in values) and values[0] > 1.0 and min(values) > 0.0):
            return None
        return AxisScaleSnapshot("symlog", values[0], linthresh=values[1], linscale=values[2])
    return None


def scaled_coordinates(scale: AxisScaleSnapshot, values: Any) -> npt.NDArray[np.float64]:
    """DATA values in scaled space (Matplotlib's LogTransform in log-``base`` units)."""
    data = np.asarray(values, dtype=np.float64)
    if scale.linear:
        return data
    if scale.kind == "symlog":
        return np.asarray(scale.gsp().forward(data), dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        exact = {math.e: np.log, 2.0: np.log2, 10.0: np.log10}.get(scale.base)
        out = exact(data) if exact is not None else np.log(data) / math.log(scale.base)
    nonpositive = data <= 0.0
    return np.where(nonpositive, _LOG_CLIP_SENTINEL if scale.nonpositive == "clip" else np.nan, out)


def unscaled_coordinates(scale: AxisScaleSnapshot, values: Any) -> npt.NDArray[np.float64]:
    """Inverse of ``scaled_coordinates`` (the clip sentinel maps back to about 0)."""
    data = np.asarray(values, dtype=np.float64)
    if scale.linear:
        return data
    if scale.kind == "symlog":
        return np.asarray(scale.gsp().inverse(data), dtype=np.float64)
    with np.errstate(over="ignore", under="ignore"):
        return np.power(scale.base, data)


def _float_pair(values: Iterable[float]) -> tuple[float, float]:
    first, second = map(float, values)
    return first, second


def scaled_projection_error_px(
    scale: AxisScaleSnapshot, limits: tuple[float, float], pixels: float, values: Any = ()
) -> float:
    """``float32_projection_error_px`` evaluated where the engine's float32 stage works.

    On a log axis that is scaled space: the engine applies the scale in float64 and
    the affine view mapping to scaled float32 values. Nonpositive values are excluded:
    they map to the off-view clip sentinel or to NaN (mask), never to a visible point.
    """
    values = np.asarray(values, dtype=np.float64).ravel()
    if scale.linear:
        if not values.size:
            return float32_projection_error_px(limits, pixels)
        return float32_projection_error_px(limits, pixels, float(np.max(np.abs(values))))
    if scale.kind == "symlog":  # Defined everywhere: no sentinel, no excluded values.
        finite = values[np.isfinite(values)]
        symlog_limits = _float_pair(scaled_coordinates(scale, limits))
        scaled = scaled_coordinates(scale, finite)
        extent = (float(np.max(np.abs(scaled))),) if scaled.size else ()
        return float32_projection_error_px(symlog_limits, pixels, *extent)
    if not all(float(v) > 0.0 and math.isfinite(float(v)) for v in limits):
        return float("inf")
    scaled_limits = _float_pair(scaled_coordinates(scale, limits))
    positive = values[values > 0.0]
    extra = scaled_coordinates(scale, positive)
    extra = extra[np.isfinite(extra)]
    if extra.size < positive[np.isfinite(positive)].size:
        return float("inf")
    coordinates = (float(np.max(np.abs(extra))),) if extra.size else ()
    return float32_projection_error_px(scaled_limits, pixels, *coordinates)


def _scales(ax: Axes) -> tuple[AxisScaleSnapshot, AxisScaleSnapshot]:
    from .polar import is_polar
    from .static_xform import static_transform_name

    if is_polar(ax):
        # ARCH-POLAR-1 P7: a linear angle and the represented radius scale.
        return LINEAR_SCALE, axis_scale(ax.yaxis) or LINEAR_SCALE
    if static_transform_name(ax) is not None:
        # ARCH-XFORM-1 X5: positions are mapped into the projected plane, where the
        # panel's View2D is linear (see static_xform.project_snapshot).
        return LINEAR_SCALE, LINEAR_SCALE
    x, y = axis_scale(ax.xaxis), axis_scale(ax.yaxis)
    assert x is not None and y is not None, "unsupported scales are refused by _axes_reasons"
    return x, y


def _axis_error_px(ax: Axes, index: int, values: Any = ()) -> float:
    """Projection error along axis ``index`` (0 x, 1 y) of ``ax`` for DATA ``values``."""
    from .polar import PolarImportError, is_polar, polar_frame, precision_error_px

    if is_polar(ax):
        try:
            frame = polar_frame(ax)
        except PolarImportError:
            return float("inf")
        return precision_error_px(frame, **{"theta" if index == 0 else "r": values})
    scale = _scales(ax)[index]
    limits = ax.get_xlim() if index == 0 else ax.get_ylim()
    pixels = ax.bbox.width if index == 0 else ax.bbox.height
    from .date_ticks import automatic_calendar_origin

    origin = automatic_calendar_origin((ax.xaxis, ax.yaxis)[index])
    if origin is not None:
        limits = (limits[0] - origin, limits[1] - origin)
        values = np.asarray(values, dtype=float) - origin
    return scaled_projection_error_px(scale, limits, pixels, values)


@dataclass(frozen=True, slots=True, eq=False)
class ArtistSnapshot:
    id: str
    source_index: int
    kind: str
    zorder: float
    draw_index: int
    eligible: bool
    reasons: tuple[str, ...]
    positions: npt.NDArray[np.float64] | None = None
    colors: npt.NDArray[np.float64] | None = None
    sizes: npt.NDArray[np.float64] | None = None
    image: npt.NDArray[np.uint8] | None = None
    extent: tuple[float, float, float, float] | None = None
    origin: str | None = None
    # Image sampling: "nearest", or "linear"/"hanning" for Matplotlib's rgba-stage filters.
    interpolation: str = "nearest"
    path_lengths: tuple[int, ...] = ()
    # Opaque filled rectangle: ``positions`` holds two DATA-space triangles.
    width: float = 1.0
    # Per-subpath stroke widths in points (segment collections and band outlines).
    widths: npt.NDArray[np.float64] | None = None
    cap: str = "butt"
    join: str = "miter"
    marker: str | None = None
    marker_angle: float = 0.0
    marker_positions: npt.NDArray[np.float64] | None = None
    marker_colors: npt.NDArray[np.float64] | None = None
    marker_sizes: npt.NDArray[np.float64] | None = None
    # Distinct opaque marker edge (GSP-VIS-008 inset stroke), RGBA and width in points.
    # Scatter ``sizes`` and line ``marker_sizes`` store the outer painted extent squared.
    marker_stroke_color: npt.NDArray[np.float64] | None = None
    marker_stroke_width: float = 0.0
    # Rectangle edge stroke: a closed DATA loop (5 vertices), opaque RGBA, points.
    outline: npt.NDArray[np.float64] | None = None
    outline_color: npt.NDArray[np.float64] | None = None
    outline_width: float = 0.0
    # General patch edge (kind "patch"): subpath lengths of ``outline`` (stroked
    # with ``cap``/``join``), and the DATA box (x0, y0, x1, y1) the stroke may paint,
    # widened for painter-order merging (see ``_edge_box``). Bars set the box too.
    outline_lengths: tuple[int, ...] = ()
    outline_extent: tuple[float, float, float, float] | None = None
    # Contour runs: True for closed loops (stroked with round caps and joins).
    closed: tuple[bool, ...] = ()
    # Filled contours retain every source interval, including empty levels and extensions.
    contour_boundaries: npt.NDArray[np.float64] | None = None
    contour_values: npt.NDArray[np.float64] | None = None
    contour_interval_lengths: tuple[int, ...] = ()
    # GSP-VIS-022: resolved dash per stroked subpath (``path_lengths``, or
    # ``outline_lengths`` / the single ``outline`` of patch edges) as ``dashes``
    # ``(offset, pattern)`` in points; empty or None entries are solid. Gap strokes
    # (Matplotlib ``gapcolor``) paint ``run_gap_dashes`` in ``gap_colors`` first.
    run_dashes: tuple[Any, ...] = ()
    gap_colors: npt.NDArray[np.float64] | None = None
    run_gap_dashes: tuple[Any, ...] = ()
    # Line2D with neither line style nor markers: Matplotlib paints nothing.
    invisible: bool = False
    # ARCH-POLAR-1 P7: Matplotlib's ``_interpolation_steps`` of the drawn path (> 1: the
    # strokes follow the projection, attached with ``interpolation=DATA``).
    interpolation_steps: int = 1
    # Colour-mapped segments: Matplotlib's resolved RGBA, no live colour scale.
    baked_scalar: bool = False
    # Colorbar-linked scalars per point, texel, segment or emitted mesh vertex
    # and an immutable detached color scale.
    scalar_values: npt.NDArray[np.float64] | None = None
    source_cell_ids: npt.NDArray[np.int64] | None = None
    scalar_valid: npt.NDArray[np.bool_] | None = None
    invalid_reasons: npt.NDArray[np.uint8] | None = None
    color_scale: ColorScale | None = None
    # Axes Text/Annotation in DATA coordinates (see ``_text_item``): string,
    # position, offset_px (canvas px, +y up), rgba, size_px, anchor_x/y, rotation_deg.
    text: dict[str, Any] | None = None
    coordinate_mapping: CoordinateMapping2D | None = None
    stock_paint: StockPaint | None = None
    # Matplotlib AxLine: ``positions`` hold Matplotlib's segment for the source view.
    infinite_line: Any = None


@dataclass(frozen=True, slots=True, eq=False)
class AxesSnapshot:
    id: str
    source_index: int
    bounds: tuple[float, float, float, float]
    xlim: tuple[float, float]
    ylim: tuple[float, float]
    artists: tuple[ArtistSnapshot, ...]
    eligible: bool
    reasons: tuple[str, ...]
    # Vertical right-hand colorbar: ticks, labels, label and the linked artist id.
    colorbar: dict[str, Any] | None = None
    # Top-level GridSpec cell span: (grid key, (r0, r1), (c0, c1), column
    # (left, right) edges, row (top, bottom) edges), all top-origin fractions.
    grid: tuple[Any, ...] | None = None
    # The same cell record at every GridSpec level of a nested layout, outermost
    # (top-level GridSpec) first and the axes' own GridSpec last; None when a level is
    # not a stock GridSpec/GridSpecFromSubplotSpec.
    grid_levels: tuple[tuple[Any, ...], ...] | None = None
    # Stock axes legend as a ``guide.legend.v1`` record (see legends.py).
    legend: dict[str, Any] | None = None
    # Represented per-axis scales; unsupported scales make the axes ineligible.
    x_scale: AxisScaleSnapshot = LINEAR_SCALE
    y_scale: AxisScaleSnapshot = LINEAR_SCALE
    # ``draw_index`` ranks of the x and y axes (their grid lines draw with them) and of
    # the axes legend when there is one, in the same sort as the artists.
    guide_draw_index: dict[str, int] | None = None
    # ARCH-XFORM-1 X5: detached static frame; limits and positions are then projected.
    static: Any = None
    # ARCH-POLAR-1 P7: detached polar frame (``polar.PolarFrame``); positions stay DATA.
    polar: Any = None
    calendar_origins: tuple[float | None, float | None] = (None, None)


@dataclass(frozen=True, slots=True, eq=False)
class FigureSnapshot:
    width_px: int
    height_px: int
    dpi: float
    axes: tuple[AxesSnapshot, ...]


def float32_projection_error_px(
    limits: tuple[float, float], pixels: float, *coordinates: float
) -> float:
    """Bound the on-screen error of float32 coordinates along one view axis.

    The bound is one float32 spacing at the largest magnitude among the view
    limits and ``coordinates``, expressed in pixels. Visible points lie within
    the limits, so they need no separate pass. Re-evaluate after navigation.
    """
    magnitude = max(abs(float(v)) for v in (*limits, *coordinates))
    span = abs(float(limits[1]) - float(limits[0]))
    if not (span > 0 and np.isfinite(span) and magnitude <= float(np.finfo(np.float32).max)):
        return float("inf")
    return float(np.spacing(np.float32(magnitude))) / span * float(pixels)


def _frozen(array: Any, dtype: type[np.generic]) -> Any:
    """Return an owned array backed by immutable bytes."""
    data = np.asarray(array, dtype=dtype)
    return np.frombuffer(data.tobytes(), dtype=dtype).reshape(data.shape)


def _effect_reasons(artist: Artist) -> list[str]:
    reasons = []
    if artist.get_animated():
        reasons.append("animated")
    if artist.get_path_effects():
        reasons.append("path effects")
    if artist.get_agg_filter() is not None:
        reasons.append("agg filter")
    if artist.get_sketch_params() is not None:
        reasons.append("sketch effect")
    return reasons


def _clip_reasons(artist: Artist, ax: Axes) -> list[str]:
    box = artist.get_clip_box()
    if not artist.get_clip_on():
        return ["clipping disabled"]
    if artist.get_clip_path() is not None:
        return ["custom clip path"]
    if box is None or not np.allclose(box.extents, ax.bbox.extents, rtol=0, atol=0.01):
        return ["clip is not the axes rectangle"]
    return []


def _axes_reasons(fig: Figure, ax: Axes) -> list[str]:
    from matplotlib.patches import Rectangle

    reasons = []
    if not ax.get_visible():
        reasons.append("invisible axes")
    if ax.figure is not fig:
        reasons.append("SubFigure axes")
    from .polar import is_polar, polar_axes_reasons
    from .static_xform import static_transform_name

    if is_polar(ax):
        # ARCH-POLAR-1 P7: a polar projected view; artists are checked in _snapshot_axes.
        return reasons + polar_axes_reasons(ax) + _effect_reasons(ax) + _effect_reasons(fig)
    if static_transform_name(ax) is not None:
        # ARCH-XFORM-1 X5: a static panel; its frame and families are checked in
        # _snapshot_axes (static_xform.static_frame / project_snapshot).
        return reasons + _effect_reasons(ax) + _effect_reasons(fig)
    if ax.name != "rectilinear":
        return [*reasons, f"unsupported projection: {ax.name}"]
    if type(ax.patch) is not Rectangle:
        reasons.append("non-rectangular axes patch")
    x_scale, y_scale = axis_scale(ax.xaxis), axis_scale(ax.yaxis)
    if x_scale is None or y_scale is None:
        return [*reasons, f"nonlinear scale: {ax.get_xscale()}/{ax.get_yscale()}"]
    reasons += _effect_reasons(ax) + _effect_reasons(fig)

    scales = x_scale, y_scale
    (x0, x1), (y0, y1), box = ax.get_xlim(), ax.get_ylim(), ax.bbox
    if not all(
        s.kind != "log" or (a > 0 and b > 0) for s, (a, b) in zip(scales, ((x0, x1), (y0, y1)))
    ):
        return [*reasons, "log axis limits must be positive"]
    # Corners pin the affine part; on a log axis the scaled midpoint must land on the
    # box centre, which pins the per-axis function to the represented scale.
    mx, my = (
        float(unscaled_coordinates(s, scaled_coordinates(s, lim).mean()))
        for s, lim in zip(scales, ((x0, x1), (y0, y1)))
    )
    mapped = ax.transData.transform([(x0, y0), (x1, y1), (x1, y0), (x0, y1), (mx, my)])
    expected = [
        (box.x0, box.y0),
        (box.x1, box.y1),
        (box.x1, box.y0),
        (box.x0, box.y1),
        ((box.x0 + box.x1) / 2.0, (box.y0 + box.y1) / 2.0),
    ]
    linear = all(s.linear for s in scales)
    if (linear and not ax.transData.is_affine) or not np.allclose(
        mapped, expected, rtol=0, atol=0.01
    ):
        reasons.append("non-standard data transform")
    for name, index in (("x", 0), ("y", 1)):
        if _axis_error_px(ax, index) > MAX_PROJECTION_ERROR_PX:
            reasons.append(f"{name} limits exceed float32 precision")
    return reasons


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


def _scatter(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    from matplotlib.transforms import IdentityTransform

    reasons = []
    if artist.get_offset_transform() is not ax.transData:
        reasons.append("offsets are not in data coordinates")
    transform = artist.get_transform()
    if not isinstance(transform, IdentityTransform) and not (
        transform.is_affine and np.array_equal(transform.get_affine().get_matrix(), np.eye(3))
    ):
        reasons.append("non-standard marker transform")
    paths = artist.get_paths()
    geometry = _marker_geometry(paths[0]) if len(paths) == 1 else "multiple marker paths"
    if isinstance(geometry, str):
        reasons.append(geometry)
        shape, angle, factor = None, 0.0, 1.0
    else:
        shape, angle, factor = geometry
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    if not np.all(artist.get_antialiased()):
        reasons.append("antialiasing disabled")

    offsets = np.ma.asarray(artist.get_offsets(), dtype=np.float64)
    if offsets.size == 0:
        return [*reasons, "empty scatter"], {}
    if offsets.ndim != 2 or offsets.shape[1] != 2:
        return [*reasons, "offsets are not (N, 2)"], {}
    # Matplotlib skips points whose offset is masked or nonfinite, while every
    # per-point property keeps cycling by the original index (_iter_collection).
    valid = ~np.ma.getmaskarray(offsets).any(axis=1) & np.all(np.isfinite(offsets.data), axis=1)
    if not valid.any():
        return [*reasons, "scatter has no finite positions"], {}
    positions = offsets.data[valid]
    if np.abs(positions).max() > np.finfo(np.float32).max:
        reasons.append("positions overflow float32")
    count = len(offsets)

    sizes = np.ma.asarray(artist.get_sizes(), dtype=np.float64)
    faces = np.asarray(artist.get_facecolor(), dtype=np.float64)
    if sizes.size == 0 or np.ma.is_masked(sizes) or not np.all(np.isfinite(sizes.data)):
        return [*reasons, "missing, masked or nonfinite sizes"], {}
    if np.any(sizes.data <= 0):
        return [*reasons, "nonpositive sizes"], {}
    if sizes.size > count:
        # Collection draw count is max(number of offsets, number of transforms).
        # Extra transforms repeat offsets and cannot be truncated to source rows.
        return [*reasons, "more marker size transforms than scatter offsets"], {}
    if faces.size == 0:
        return [*reasons, "unfilled markers"], {}
    if not np.all(np.isfinite(faces)):
        return [*reasons, "nonfinite colors"], {}
    # Matplotlib cycles shorter (and truncates longer) property sequences.
    extents = np.sqrt(np.resize(np.asarray(sizes.data, dtype=np.float64).ravel(), count)[valid])
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        areas = _marker_areas(extents * factor, float(ax.figure.dpi))
    if isinstance(areas, str):
        return [*reasons, areas], {}
    faces = np.resize(faces, (count, 4))[valid]
    # GSP-SCENE-031: translucent faces composite in source order, marker by marker.
    translucent = bool(np.any(faces[:, 3] != 1.0))

    stroke = None
    stroke_width = 0.0
    edges = np.asarray(artist.get_edgecolor(), dtype=np.float64)
    raw_widths = artist.get_linewidth()
    if not valid.all():
        # Matplotlib can give a list of masked scalars for the omitted offsets.
        raw_widths = [np.nan if w is np.ma.masked else w for w in raw_widths]
    widths = np.atleast_1d(np.asarray(raw_widths, dtype=np.float64))
    if edges.size and widths.size:
        edges = np.resize(edges, (count, 4))[valid]
        widths = np.resize(widths, count)[valid]
        stroked = (widths != 0) & (edges[:, 3] != 0)
        if stroked.any():
            if not reasons and (
                shape == "triangle"
                or (shape is None and (translucent or np.any(edges[stroked, 3] != 1)))
            ):
                paint = collection_paint(artist, valid, extents, faces, edges, widths)
                if paint is not None:
                    return [], {
                        "positions": _frozen(positions, np.float64),
                        "colors": _frozen(faces, np.float64),
                        "sizes": _frozen(areas, np.float64),
                        "marker": paint.profile,
                        "stock_paint": paint,
                    }
            if translucent:
                # Agg paints the edge over the face: its inner half is blended twice.
                reasons.append("translucent markers with an edge stroke are unsupported")
            elif not np.all(np.isfinite(widths)) or np.any(widths < 0):
                reasons.append("invalid edge widths")
            elif any(dashes is not None for _, dashes in artist.get_linestyle()):
                reasons.append("dashed edge stroke")
            elif not np.all(np.isfinite(edges[stroked])) or np.any(edges[stroked, 3] != 1):
                reasons.append("scatter edge strokes must be finite and opaque")
            elif not np.allclose(edges[stroked], faces[stroked], rtol=0, atol=1e-6):
                if shape is not None:
                    reasons.append("edge stroke differs from face on a non-disc scatter")
                elif not np.all(widths == widths[0]) or not np.all(edges == edges[0]):
                    reasons.append("distinct scatter edges require one uniform colour and width")
                else:
                    # Agg centres the stroke on diameter d. GSP insets it from d + w.
                    stroke = _frozen(edges[0], np.float64)
                    stroke_width = float(widths[0])
                    areas = _marker_areas(np.sqrt(areas) + stroke_width, float(ax.figure.dpi))
                    if isinstance(areas, str):
                        return [*reasons, areas], {}
            else:
                # An opaque solid edge in the face colour only grows the marker.
                grown = _stroke_extent(
                    shape, np.sqrt(areas), widths, str(artist.get_joinstyle() or "round")
                )
                if isinstance(grown, str):
                    reasons.append(grown)
                else:
                    grown_areas = _marker_areas(grown, float(ax.figure.dpi))
                    if isinstance(grown_areas, str):
                        return [*reasons, grown_areas], {}
                    areas = np.where(stroked, grown_areas, areas)

    if reasons:
        return reasons, {}
    return [], {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(faces, np.float64),
        "sizes": _frozen(areas, np.float64),
        "marker": shape,
        "marker_stroke_color": stroke,
        "marker_stroke_width": stroke_width,
        "marker_angle": angle,
    }


def _resolved_auto_interpolation(artist: Any) -> str:
    """Resolve Matplotlib's ``'auto'``/``'antialiased'`` image interpolation exactly.

    This mirrors ``matplotlib.image._resample`` (3.11): the image is drawn with
    ``'nearest'`` when both display sides are upsampled by more than 3x or by exactly
    1x or 2x, and with a Hanning anti-aliasing filter otherwise. The display size is
    taken from the drawn figure's own data transform, so the decision is Matplotlib's.
    """
    data = artist.get_array()
    if data is None or data.ndim < 2 or data.size == 0:
        return "hanning"
    rows, columns = data.shape[:2]
    left, right, bottom, top = (float(v) for v in artist.get_extent())
    corners = np.array([[left, bottom], [right, top]])
    disp = artist.get_transform().transform(corners)
    dispx = float(np.abs(np.diff(disp[:, 0]))[0])
    dispy = float(np.abs(np.diff(disp[:, 1]))[0])
    if (dispx > 3 * columns or dispx == columns or dispx == 2 * columns) and (
        dispy > 3 * rows or dispy == rows or dispy == 2 * rows
    ):
        return "nearest"
    return "hanning"


def image_alpha_refusal(artist: Any) -> str | None:
    """Fail before Matplotlib tries to combine or resample invalid alpha arrays."""
    import matplotlib

    alpha = artist.get_alpha()
    if alpha is None or np.ndim(alpha) == 0:
        return None
    data = artist.get_array()
    if data is None or alpha.shape != data.shape[:2]:
        return "per-pixel alpha must match the image rows and columns"
    if (
        np.ma.is_masked(alpha)
        or alpha.dtype.kind not in "buif"
        or not np.isfinite(alpha).all()
        or np.any((alpha < 0) | (alpha > 1))
    ):
        return "per-pixel alpha must be finite and unmasked in [0, 1]"
    # In 3.10, and for scalar data-stage images, Matplotlib passes alpha
    # directly to the image sampler. Other array dtypes can fail at draw time.
    separate = matplotlib.__version_info__[:2] < (3, 11) or (
        data.ndim == 2 and artist.get_interpolation_stage() != "rgba"
    )
    if separate and alpha.dtype not in (
        np.uint8,
        np.int8,
        np.uint16,
        np.int16,
        np.float32,
        np.float64,
    ):
        return "unsupported per-pixel alpha dtype for separate alpha sampling"
    return None


def _texel_scale(artist: Any, data: Any) -> float:
    """Minimum display pixels per source texel, as in Matplotlib's auto stage."""
    rows, columns = data.shape[:2]
    left, right, bottom, top = artist.get_extent()
    disp = artist.get_transform().transform(np.array([[left, bottom], [right, top]]))
    return float(min(abs(disp[1, 0] - disp[0, 0]) / columns, abs(disp[1, 1] - disp[0, 1]) / rows))


def _data_stage(artist: Any, data: Any) -> bool:
    if data.ndim != 2:
        return False
    stage: str = artist.get_interpolation_stage()
    if stage in ("auto", "antialiased"):
        return _texel_scale(artist, data) >= 3
    return stage == "data"


def _data_stage_texels(artist: Any, data: Any) -> Any:
    """Match the scalar sampler's input precision without resampling the grid."""
    from matplotlib.colors import NoNorm

    if data.dtype.kind == "f":
        double = data.dtype.itemsize > 4
    else:
        double = not np.ma.getmaskarray(data).all() and (
            float(data.max()) - float(data.min()) > 1e8
        )
    values = data.astype(np.float64 if double else np.float32, copy=False)
    return values.astype(data.dtype) if isinstance(artist.norm, NoNorm) else values


def _rgba_array_alpha(values: Any, alpha: Any) -> Any:
    """Apply array alpha to source texels using _ImageBase._make_image semantics."""
    import matplotlib

    if matplotlib.__version_info__[:2] < (3, 11):
        # Matplotlib 3.10 assigns the replacement channel in the RGB dtype,
        # including the direct float-to-byte cast for uint8 RGB(A).
        result = np.empty((*values.shape[:2], 4), dtype=values.dtype)
        result[..., :3] = values[..., :3]
        result[..., 3] = alpha
        return result if result.dtype == np.uint8 else (result * 255).astype(np.uint8)

    if values.dtype == np.uint8:
        values = np.divide(values, 255, dtype=np.float32)
    if values.shape[2] == 4:
        alpha = values[..., 3] * alpha
    result = np.dstack((values[..., :3], alpha))
    # Nearest sampling preserves each texel. Follow 3.11's premultiplied
    # round trip, including zero RGB at zero opacity and byte rounding.
    opacity = result[..., 3:]
    result[..., :3] *= opacity
    np.divide(result[..., :3], opacity, out=result[..., :3], where=opacity != 0)
    result *= 255
    return result.astype(np.uint8)


def _image(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    from matplotlib.colors import Colormap

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("image is not in data coordinates")
    interpolation = artist.get_interpolation()
    if interpolation in ("auto", "antialiased"):
        interpolation = _resolved_auto_interpolation(artist)
    bilinear = interpolation == "bilinear"
    hanning = interpolation == "hanning"
    if not (bilinear or hanning) and interpolation not in ("nearest", "none"):
        reasons.append(f"unsupported interpolation: {artist.get_interpolation()}")
        if interpolation != artist.get_interpolation():
            reasons[-1] += f" (resolves to {interpolation})"
    if artist.origin not in ("upper", "lower"):
        reasons.append("unknown origin")
    extent = tuple(float(v) for v in artist.get_extent())
    left, right, bottom, top = extent
    if not np.all(np.isfinite(extent)) or left >= right or bottom == top:
        reasons.append("degenerate, nonfinite or horizontally flipped extent")
    else:
        for name, limits, pixels, corners in (
            ("x", ax.get_xlim(), ax.bbox.width, (left, right)),
            ("y", ax.get_ylim(), ax.bbox.height, (bottom, top)),
        ):
            if float32_projection_error_px(limits, pixels, *corners) > MAX_PROJECTION_ERROR_PX:
                reasons.append(f"{name} extent exceeds float32 precision")

    data = artist.get_array()
    if data is None or data.size == 0:
        return [*reasons, "empty image"], {}
    if max(data.shape[:2]) > MAX_IMAGE_SIDE:
        return [*reasons, f"image side exceeds {MAX_IMAGE_SIDE}"], {}
    alpha = artist.get_alpha()
    array_alpha = alpha is not None and np.ndim(alpha) != 0
    if array_alpha and (reason := image_alpha_refusal(artist)):
        return [*reasons, reason], {}
    if reasons:
        return reasons, {}

    if data.ndim == 2:
        if not isinstance(artist.get_cmap(), Colormap):
            return ["unsupported colormap type"], {}
        if artist.norm.vmin is None or artist.norm.vmax is None:
            return ["norm limits are unresolved"], {}  # to_rgba would autoscale the source.
        if array_alpha and not _data_stage(artist, data):
            rgba = _rgba_array_alpha(artist.to_rgba(data), alpha)
        else:
            values = _data_stage_texels(artist, data) if array_alpha else data
            rgba = np.array(artist.to_rgba(values, bytes=True, norm=True), dtype=np.uint8)
            if alpha is not None:
                # The data stage scales the colormap's *byte* alpha via a float32 mask.
                opacity = alpha.astype(np.float32) if array_alpha else alpha
                rgba[..., 3] = (rgba[..., 3].astype(np.float32) * opacity).astype(np.uint8)
    elif data.ndim == 3 and data.shape[2] in (3, 4):
        values = np.ma.getdata(data)
        if np.ma.is_masked(data) or not np.all(np.isfinite(values)):
            return ["masked or nonfinite RGB(A) image"], {}
        if values.dtype == np.uint8:
            unit = None
        elif values.dtype.kind == "f" and values.min() >= 0 and values.max() <= 1:
            unit = values
        else:
            return ["unsupported RGB(A) dtype or range"], {}
        if array_alpha:
            rgba = _rgba_array_alpha(values, alpha)
        else:
            rgba = np.full((*values.shape[:2], 4), 255, dtype=np.uint8)
            rgba[..., : values.shape[2]] = values if unit is None else (unit * 255).astype(np.uint8)
            if alpha is not None:
                # Scalar alpha replaces missing alpha and multiplies an existing channel.
                base: Any = 1.0
                if values.shape[2] == 4:
                    base = values[..., 3] / 255.0 if unit is None else unit[..., 3]
                rgba[..., 3] = (base * alpha * 255).astype(np.uint8)
    else:
        return ["unsupported image shape"], {}
    if bilinear:
        refusal = _bilinear_refusal(artist, data, rgba)
        if refusal:
            return [refusal], {}
    if hanning:
        refusal = _hanning_refusal(artist, data, rgba)
        if refusal:
            return [refusal], {}
    return [], {
        "image": _frozen(rgba, np.uint8),
        "extent": extent,
        "origin": artist.origin,
        "interpolation": "linear" if bilinear else ("hanning" if hanning else "nearest"),
    }


# Below this many display pixels per texel, the Datoviz Hanning kernel was not measured
# within a few levels of Agg (7.5x downsampling reached 8/255 on edge rows).
MIN_HANNING_PIXELS_PER_TEXEL = 0.25


def _hanning_refusal(artist: Any, data: Any, rgba: Any) -> str | None:
    """Qualify Matplotlib Hanning as GSP-VIS-021 HANNING (opaque, rgba stage).

    'auto'/'antialiased' resolve to Hanning only below 3x upsampling, where the 'auto'
    stage is rgba. An explicit 'hanning' with a data stage (scalar values filtered
    before colour mapping) differs and stays refused, as do translucent texels (Agg
    blends straight alpha) and very strong downsampling.
    """
    if np.any(rgba[..., 3] != 255):
        return "Hanning sampling of translucent images is unsupported"
    if _texel_scale(artist, data) < MIN_HANNING_PIXELS_PER_TEXEL:
        return "Hanning images downsampled more than 4x are unsupported"
    if _data_stage(artist, data):
        return (
            "Hanning interpolation of scalar data before colour mapping "
            "(interpolation_stage 'data') is unsupported"
        )
    return None


def _bilinear_refusal(artist: Any, data: Any, rgba: Any) -> str | None:
    """Qualify Matplotlib bilinear as GSP LINEAR (rgba-stage, texel-centre, clamped edges).

    When upsampling, Agg's rgba-stage bilinear matches clamped texel-centre bilinear
    sampling of the colour-mapped RGBA texture (within rounding), which is what both
    GSP adapters do for ``ImageInterpolation.LINEAR``. Downsampling (Agg area-filters),
    straight-alpha blending of translucent texels and the ``'data'`` stage for scalar
    images (interpolate values, then colour-map) differ, so they stay refused. The stage
    is resolved like ``matplotlib.image._ImageBase._make_image`` (3.11).
    """
    if np.any(rgba[..., 3] != 255):
        return "bilinear sampling of translucent images is unsupported"
    if _texel_scale(artist, data) < 1:
        return "bilinear images must be upsampled (each texel at least 1 display pixel)"
    if _data_stage(artist, data):
        return (
            "bilinear interpolation of scalar data before colour mapping "
            "(interpolation_stage 'data') is unsupported"
        )
    return None


_NO_STYLE = (None, "None", "none", "", " ")


def _marker_vertices(xy: Any, every: Any) -> Any:
    """Apply Line2D index selectors to original vertices, including gap sentinels."""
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
            return xy[every]
        if isinstance(every, range) and len(every) > 2 * len(xy):
            raise IndexError  # A range cannot repeat any of the valid signed indices.
        if isinstance(every, (list, range)) and not len(every):
            return xy[:0]
        indices = np.asarray(every)
        if indices.ndim != 1 or indices.dtype.kind not in "biu":
            raise ValueError
        if indices.dtype.kind == "b":
            if len(indices) != len(xy):
                raise ValueError
        elif np.any(indices >= len(xy)) or np.any(indices < -len(xy)):
            # Check before NumPy converts unsigned indices to signed pointer width.
            raise IndexError
        return xy[indices]
    except (IndexError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid markevery slice, indices or boolean mask") from exc


def _line_markers(artist: Any, xy: Any) -> tuple[list[str], dict[str, Any]]:
    """Extract Line2D markers at selected finite vertices, or refuse them explicitly."""
    from matplotlib.colors import to_rgba

    from matplotlib.markers import MarkerStyle

    # Line2D has no public accessor for its resolved MarkerStyle (including any
    # user marker transform); get_marker() returns only the original spec.
    style = getattr(artist, "_marker", None)
    if not isinstance(style, MarkerStyle):
        return ["marker style is unavailable"], {}
    if artist.get_marker() in ("_", "|", 2, 3) and artist.get_linestyle() in _NO_STYLE:
        return ["error-bar caps are pixel-sized markers and are unsupported; use capsize=0"], {}
    reasons = []
    if artist.get_fillstyle() != "full":
        return ["unfilled or partially filled markers are unsupported"], {}
    key = artist.get_marker()
    if (
        type(key) is str
        and key in ("+", "^", "<", "v", ">", "o")
        and not stock_geometry(style, key)
    ):
        return ["unsupported marker path or affine override"], {}
    if type(key) is str and key in ("+", "^", "<", "v", ">"):
        data = line_paint(artist, xy)
        if data is not None:
            return [], data
    if not style.is_filled():
        reasons.append("unfilled or partially filled markers are unsupported")
    if artist.get_drawstyle() != "default":
        reasons.append("markers on step drawstyles are unsupported")
    geometry = _marker_geometry(style.get_path().transformed(style.get_transform()))
    if isinstance(geometry, str):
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
    edge = np.asarray(to_rgba(artist.get_markeredgecolor(), artist.get_alpha()), dtype=np.float64)
    if (
        isinstance(artist._markeredgecolor, str)
        and artist._markeredgecolor == "auto"
        and not (
            isinstance(artist.get_markerfacecolor(), str)
            and artist.get_markerfacecolor().lower() == "none"
        )
    ):
        edge[3] = face[3]
    stroke = None
    if not np.isfinite(width) or width < 0:
        reasons.append("invalid marker edge width")
    elif width > 0 and edge[3] != 0:
        grown = _stroke_extent(shape, extent, width, str(style.get_joinstyle()))
        if isinstance(grown, str):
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
    every = artist.get_markevery()
    if every is not None:
        if xy.shape[1] != 2 or artist.get_drawstyle() != "default":
            return [*reasons, "markevery requires an ordinary 2D line"], {}
        try:
            selected = _marker_vertices(xy, every)
        except ValueError as exc:
            return [*reasons, str(exc)], {}
    else:
        selected = xy
    points = selected[np.all(np.isfinite(selected), axis=1)]
    if not len(points):
        if every is not None and np.isfinite(xy).all(axis=1).any():
            return reasons, {}  # Valid selection with no painted markers.
        if every is None and xy.shape[1] == 2 and artist.get_linestyle() in _NO_STYLE:
            # Marker-only series may be deliberately masked at every sample.
            # Require explicit source masks as well as no drawable XY pair.
            masks = [
                np.ma.getmaskarray(getter(orig=True))
                for getter in (artist.get_xdata, artist.get_ydata)
            ]
            if all(m.shape == (len(xy),) for m in masks) and np.all(masks[0] | masks[1]):
                return reasons, {}
        reasons.append("line has no finite marker positions")
    areas = _marker_areas(extent, float(artist.figure.dpi))
    if isinstance(areas, str):
        reasons.append(areas)
    if reasons:
        return reasons, {}
    return [], {
        "marker": shape,
        "marker_angle": angle,
        "marker_positions": _frozen(points, np.float64),
        "marker_colors": _frozen(np.tile(face, (len(points), 1)), np.float64),
        "marker_sizes": _frozen(np.full(len(points), areas), np.float64),
        "marker_stroke_color": None if stroke is None else _frozen(stroke, np.float64),
        "marker_stroke_width": 0.0 if stroke is None else width,
    }


def _mixed_mapping(ax: Axes, transform: Any) -> CoordinateMapping2D | None:
    """Identify a stock Cartesian blend by identity before interpreting source vertices."""
    from matplotlib.axes import Axes
    from matplotlib.transforms import BlendedGenericTransform
    from gsp.protocol import CoordinateChannel, CoordinateMapping2D

    if (
        type(ax) is not Axes
        or transform is ax.transData
        or type(transform) is not BlendedGenericTransform
        or any(
            name in vars(transform)
            for name in ("transform", "transform_affine", "transform_non_affine", "get_affine")
        )
    ):
        return None
    data = CoordinateChannel.DATA
    fraction = CoordinateChannel.PLOT_FRACTION
    if (
        transform is ax.get_xaxis_transform()
        and getattr(transform, "_x") is ax.transData
        and getattr(transform, "_y") is ax.transAxes
    ):
        return CoordinateMapping2D(data, fraction)
    if (
        transform is ax.get_yaxis_transform()
        and getattr(transform, "_x") is ax.transAxes
        and getattr(transform, "_y") is ax.transData
    ):
        return CoordinateMapping2D(fraction, data)
    return None


def _position_error_px(
    ax: Axes, index: int, values: Any, mapping: CoordinateMapping2D | None
) -> float:
    """A plot fraction bypasses the underlying data scale, including log and inversion."""
    from gsp.protocol import CoordinateChannel

    if mapping is None or (mapping.x, mapping.y)[index] is CoordinateChannel.DATA:
        if mapping is not None and _scales(ax)[index].kind == "log" and np.any(values <= 0):
            return float("inf")
        return _axis_error_px(ax, index, values)
    pixels = ax.bbox.width if index == 0 else ax.bbox.height
    if np.max(np.abs(values)) > np.finfo(np.float32).max:
        return float("inf")
    return float(np.max(np.abs(values - values.astype(np.float32).astype(np.float64)))) * pixels


def _line(artist: Any, ax: Axes, *, style_only: bool = False) -> tuple[list[str], dict[str, Any]]:
    """Extract solid Line2D runs and markers; gaps remain explicit semantic subpaths.

    ``style_only`` (AxLine): skip the transform check; the caller replaces the geometry.
    """
    from matplotlib.colors import to_rgba

    reasons = []
    transform = ax.transData if style_only else artist.get_transform()
    mapping = _mixed_mapping(ax, transform)
    if transform is not ax.transData and mapping is None:
        reasons.append("line is not in data coordinates")
    if mapping is not None and artist.get_marker() not in _NO_STYLE:
        reasons.append("mixed-coordinate markers are unsupported")
    has_line = artist.get_linestyle() not in _NO_STYLE
    has_markers = artist.get_marker() not in _NO_STYLE
    rgba = np.asarray(to_rgba(artist.get_color(), artist.get_alpha()), dtype=np.float64)
    dash = gap = gap_dash = None
    if has_line:
        found, dash, gap, gap_dash = _stroke_dashes(
            artist._dash_pattern,  # noqa: SLF001 - resolved, width-scaled (offset, dashes)
            None
            if artist.get_gapcolor() is None
            else to_rgba(artist.get_gapcolor(), artist.get_alpha()),
        )
        reasons += found
        if dash == _dashes.INVISIBLE:
            # Every dash has zero length: Agg paints only the gap stroke, if any.
            rgba, dash, gap, gap_dash = (
                (gap, gap_dash, None, None) if gap is not None else (rgba, None, None, None)
            )
            has_line = gap_dash is not None or dash is not None
    if not has_line and not has_markers:
        # Matplotlib draws nothing for such a line (e.g. triplot's marker line).
        return [], {"invisible": True}
    if len(artist.get_xydata()) == 0:
        # A line with no vertices at all (e.g. boxplot fliers without outliers)
        # paints nothing; all-nonfinite data is still refused below.
        return [], {"invisible": True}
    drawstyle = artist.get_drawstyle()
    # "steps" is Matplotlib's alias of "steps-pre"; get_path() expands it identically.
    if drawstyle not in ("default", "steps", "steps-pre", "steps-post", "steps-mid"):
        reasons.append("unsupported line drawstyle")
    if not artist.get_antialiased():
        reasons.append("antialiasing disabled")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    width = float(artist.get_linewidth())
    if not np.isfinite(width) or width <= 0:
        reasons.append("line width must be finite and positive")
    rgba = np.asarray(rgba, dtype=np.float64)
    if has_line and (not np.all(np.isfinite(rgba)) or np.any((rgba < 0) | (rgba > 1))):
        reasons.append("invalid line colour")
    translucent = has_line and rgba[3] != 1
    if translucent and (style_only or mapping is not None or gap is not None or rgba[3] == 0):
        reasons.append("transparent lines require ordinary visible DATA strokes")
    # Matplotlib's public path already expands step corners in data space and
    # retains gap sentinels. Do not interpolate across missing samples ourselves.
    geometry = artist.get_xydata() if drawstyle == "default" else artist.get_path().vertices
    xy = np.ma.asarray(geometry, dtype=np.float64).filled(np.nan)
    if xy.ndim != 2 or xy.shape[1] != 2:
        return [*reasons, "line data is not (N, 2)"], {}
    finite = np.all(np.isfinite(xy), axis=1)
    edges = np.diff(np.r_[False, finite, False].astype(np.int8))
    runs = [
        xy[a:b]
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))
        if b - a >= 2
    ]
    if translucent and runs:
        # A self-crossing native path can composite twice at an intersection.
        # Admit a single run with a strictly monotone coordinate.
        delta = np.diff(runs[0], axis=0)
        if len(runs) != 1 or not (np.all(delta > 0, axis=0) | np.all(delta < 0, axis=0)).any():
            reasons.append("transparent lines require a single strictly monotone run")
    markers: dict[str, Any] = {}
    if has_markers:
        found, markers = _line_markers(
            artist, np.ma.asarray(artist.get_xydata(), dtype=np.float64).filled(np.nan)
        )
        reasons += found
    if not has_line:
        runs = []
    elif not runs and not has_markers:
        return [*reasons, "line has no finite run with at least two vertices"], {}
    checked = [*runs, markers["marker_positions"]] if markers else runs
    if not checked:
        return reasons, {} if reasons else {"invisible": True}
    positions = np.concatenate(checked)
    if np.abs(positions).max() > np.finfo(np.float32).max:
        reasons.append("line positions overflow float32")
    for i in (0, 1):
        if _position_error_px(ax, i, positions[:, i], mapping) > MAX_PROJECTION_ERROR_PX:
            reasons.append(
                "line positions exceed float32 precision"
                if mapping is None
                else "mixed line positions exceed float32 precision or scale domain"
            )
    if reasons:
        return reasons, {}
    if not runs:
        return [], markers
    # Matplotlib strokes a dashed line with its dash cap and join styles. Gaps in
    # the data restart the pattern: each finite run is its own subpath, as in Agg.
    dashed = dash is not None
    data = {
        "positions": _frozen(np.concatenate(runs), np.float64),
        "colors": _frozen(np.tile(rgba, (len(runs), 1)), np.float64),
        "path_lengths": tuple(len(run) for run in runs),
        "width": width,
        "cap": _CAPS[str(artist.get_dash_capstyle() if dashed else artist.get_solid_capstyle())],
        "join": str(artist.get_dash_joinstyle() if dashed else artist.get_solid_joinstyle()),
    }
    if dashed:
        data["run_dashes"] = (dash,) * len(runs)
    if gap is not None:
        data["gap_colors"] = _frozen(np.tile(gap, (len(runs), 1)), np.float64)
        data["run_gap_dashes"] = (gap_dash,) * len(runs)
    if mapping is not None:
        data["coordinate_mapping"] = mapping
    return [], markers | data


def _axline_witness(artist: Any) -> npt.NDArray[np.float64] | None:
    """A2: Matplotlib's own segment, read from the transform AxLine builds (no recompute).

    ``AxLine.get_transform()`` is ``BboxTransformTo(Bbox([start, stop])) + transLimits +
    transAxes``; any other class chain returns None (refused).
    """
    from matplotlib import transforms as mt

    t = artist.get_transform()
    if (
        type(t) is not mt.CompositeGenericTransform
        or type(getattr(t, "_a")) is not mt.CompositeGenericTransform
    ):
        return None
    inner = getattr(t, "_a")._a  # noqa: SLF001 - the class chain is checked above
    if type(inner) is not mt.BboxTransformTo:
        return None
    points = np.array(getattr(inner, "_boxout").get_points(), dtype=np.float64)  # noqa: SLF001
    return points if points.shape == (2, 2) else None


def _axline(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Matplotlib AxLine on a linear Cartesian axes, as a GSP infinite line (A1-A8 profile)."""
    from gsp.protocol import InfiniteLineSpace, InfiniteLineSpec

    reasons = []
    if any(name in vars(artist) for name in ("get_transform", "draw", "get_path")):
        reasons.append("axline: overridden methods")
    if ax.name != "rectilinear":
        reasons.append(f"axline: {ax.name} axes are unsupported")
    if not all(s.linear for s in _scales(ax)):
        reasons.append("axline: non-linear scales are unsupported")
    user = artist._transform  # noqa: SLF001 - the transform passed to axline (or transData)
    if user is ax.transData:
        space = InfiniteLineSpace.DATA
    elif user is ax.transAxes:
        space = InfiniteLineSpace.PLOT_FRACTION
    else:
        reasons.append("axline: transform is neither transData nor transAxes")
        space = None
    label = artist.get_label()
    if label and not str(label).startswith("_"):
        reasons.append("axline: labelled AxLines are unsupported")
    if artist.get_marker() not in _NO_STYLE:
        reasons.append("axline: markers are unsupported")
    xy1, xy2, slope = artist.get_xy1(), artist.get_xy2(), artist.get_slope()
    try:
        spec = (
            None
            if space is None
            else InfiniteLineSpec(
                _float_pair(xy1),
                space,
                through=None if xy2 is None else _float_pair(xy2),
                slope=None if slope is None else float(slope),
            )
        )
    except (TypeError, ValueError) as error:
        reasons.append(f"axline: {error}")
        spec = None
    if reasons:
        return reasons, {}
    witness = _axline_witness(artist)
    if witness is None:
        return ["axline: unexpected AxLine transform classes"], {}
    if not np.all(np.isfinite(witness)):
        return ["axline: Matplotlib's segment is not finite"], {}
    # Style through the Line2D importer: its dummy data and transform are not used.
    found, data = _line(artist, ax, style_only=True)
    if found:
        return [f"axline: {r}" for r in found], {}
    if not data or data.get("invisible"):
        return [], data
    if np.abs(witness).max() > np.finfo(np.float32).max:
        return ["axline: segment overflows float32"], {}
    for i in (0, 1):
        if _position_error_px(ax, i, witness[:, i], None) > MAX_PROJECTION_ERROR_PX:
            return ["axline: segment exceeds float32 precision"], {}
    data["positions"] = _frozen(witness, np.float64)
    data["path_lengths"] = (2,)
    data["colors"] = _frozen(np.asarray(data["colors"])[:1], np.float64)
    if "run_dashes" in data:
        data["run_dashes"] = data["run_dashes"][:1]
    if "gap_colors" in data:
        data["gap_colors"] = _frozen(np.asarray(data["gap_colors"])[:1], np.float64)
        data["run_gap_dashes"] = data["run_gap_dashes"][:1]
    data["infinite_line"] = spec
    return [], data


def _stroke_dashes(pattern: Any, gapcolor: Any) -> tuple[list[str], Any, Any, Any]:
    """GSP-VIS-022 dash, gap colour and gap dash of one resolved Matplotlib pattern.

    ``pattern`` is ``(offset, dashes)`` in points as Matplotlib resolved it (offset
    reduced, lengths scaled by the width); ``gapcolor`` an RGBA tuple or ``None``.
    A gap colour on a solid line paints nothing (Matplotlib ignores it).
    """
    offset, sequence = pattern
    reasons, dash = _dashes.resolve(offset, sequence)
    if dash is None or gapcolor is None:
        return reasons, dash, None, None
    gap = np.asarray(gapcolor, dtype=np.float64)
    if not np.all(np.isfinite(gap)) or gap[3] != 1:
        reasons.append("transparent gap colours are unsupported")
    found, gap_dash = _dashes.resolve_gaps(offset, sequence)
    reasons += found
    if gap_dash == _dashes.INVISIBLE:  # Zero-length gaps: nothing to paint.
        return reasons, dash, None, None
    return reasons, dash, gap, gap_dash


_TransformMethods = tuple[dict[type, tuple[str, ...]], tuple[tuple[type, str, object, object], ...]]
_collection_transform_methods: _TransformMethods | None = None


def _pin_collection_transform_methods() -> _TransformMethods:
    """Snapshot class dispatch before pyplot can evaluate gallery code."""
    from inspect import getattr_static
    from matplotlib import transforms as tr
    from matplotlib.axes import Axes
    from matplotlib.collections import LineCollection
    from matplotlib.scale import LogTransform, SymmetricalLogTransform

    global _collection_transform_methods
    if _collection_transform_methods is None:
        # The nested scene graph is closed. Freeze dispatch separately for each
        # class so that an override on a child cannot hide behind its parent.
        children: dict[type, tuple[str, ...]] = {
            tr.BlendedGenericTransform: ("_x", "_y", "_affine"),
            tr.BlendedAffine2D: ("_x", "_y"),
            tr.CompositeGenericTransform: ("_a", "_b"),
            tr.TransformWrapper: ("_child",),
            tr.BboxTransformFrom: ("_boxin",),
            tr.BboxTransformTo: ("_boxout",),
            tr.TransformedBbox: ("_bbox", "_transform"),
            tr.Bbox: (),
            tr.IdentityTransform: (),
            tr.Affine2D: (),
            SymmetricalLogTransform: (),
            LogTransform: (),
        }
        records = []
        names: tuple[str, ...]
        for cls in (*children, Axes, LineCollection):
            if cls is LineCollection:
                names = (
                    "draw",
                    "_prepare_points",
                    "get_transform",
                    "get_offset_transform",
                    "get_offsets",
                )
            elif cls is Axes:
                names = ("get_xaxis_transform", "get_yaxis_transform")
            else:
                names = tuple(
                    name
                    for name in (
                        "frozen",
                        "transform",
                        "transform_non_affine",
                        "transform_affine",
                        "transform_path",
                        "transform_path_non_affine",
                        "transform_path_affine",
                        "get_affine",
                        "get_matrix",
                        "get_points",
                        "inverted",
                        "is_affine",
                    )
                    if getattr_static(cls, name, None) is not None
                )
            for name in names:
                descriptor = getattr_static(cls, name)
                fn = descriptor.fget if type(descriptor) is property else descriptor
                records.append((cls, name, descriptor, getattr(fn, "__code__", None)))
        _collection_transform_methods = children, tuple(records)
    return _collection_transform_methods


def _collection_transform_preflight(source: Any) -> bool:
    """Check raw collection edges before findobj() can instantiate any ticks."""
    from matplotlib.axes import Axes
    from matplotlib.collections import LineCollection
    from matplotlib.transforms import BlendedGenericTransform, BlendedAffine2D

    for ax in vars(source).get("_localaxes", ()):
        if type(ax) is not Axes:
            continue
        for artist in vars(ax).get("_children", ()):
            if type(artist) is not LineCollection:
                continue
            transform = vars(artist).get("_transform")
            if (
                transform is not None
                and (
                    isinstance(transform, (BlendedGenericTransform, BlendedAffine2D))
                    or transform is vars(ax).get("_xaxis_transform")
                    or transform is vars(ax).get("_yaxis_transform")
                )
                and not _stock_collection_transforms(artist, ax, raw_only=True)
            ):
                return False
    return True


def _stock_collection_transforms(artist: Any, ax: Axes, *, raw_only: bool = False) -> bool:
    """Check stock dispatch and bindings before any collection layout callbacks."""
    from inspect import getattr_static
    from types import MethodType
    from matplotlib import transforms as tr
    from matplotlib.axes import Axes
    from matplotlib.collections import LineCollection

    graph, methods = _pin_collection_transform_methods()
    if type(artist) is not LineCollection or type(ax) is not Axes:
        return False
    for cls, name, descriptor, code in methods:
        if getattr_static(cls, name, None) is not descriptor:
            return False
        fn = descriptor.fget if type(descriptor) is property else descriptor
        if code is not None and (
            getattr(fn, "__code__", None) is not code
            or not getattr(fn, "__module__", "").startswith("matplotlib.")
        ):
            return False
        if cls is Axes and name in vars(ax) or cls is LineCollection and name in vars(artist):
            return False

    blend = vars(artist).get("_transform")
    offset = vars(artist).get("_offset_transform")
    data = vars(ax).get("transData")
    axes = vars(ax).get("transAxes")
    if (
        type(blend) is not tr.BlendedGenericTransform
        or type(data) is not tr.CompositeGenericTransform
        or type(axes) is not tr.BboxTransformTo
        or offset is not None
        and type(offset) is not tr.IdentityTransform
    ):
        return False
    if (
        blend is vars(ax).get("_xaxis_transform")
        and getattr(blend, "_x") is data
        and getattr(blend, "_y") is axes
    ):
        fraction = 1
    elif (
        blend is vars(ax).get("_yaxis_transform")
        and getattr(blend, "_x") is axes
        and getattr(blend, "_y") is data
    ):
        fraction = 0
    else:
        return False

    def stock(node: object, depth: int = 0) -> bool:
        cls = type(node)
        if depth > 16 or not any(cls is candidate for candidate in graph):
            return False
        fields = vars(node)
        if cls is tr.TransformWrapper and not all(
            key in fields
            for key in (
                "transform",
                "transform_affine",
                "transform_non_affine",
                "transform_path",
                "transform_path_affine",
                "transform_path_non_affine",
                "get_matrix",
                "get_affine",
                "inverted",
            )
        ):
            return False
        for key in graph[cls]:
            child = fields.get(key)
            if child is None and key == "_affine":
                continue
            if not stock(child, depth + 1):
                return False
        # TransformWrapper intentionally aliases the current child's methods.
        # Compare receiver and dispatch without invoking a replaced attribute.
        for key, value in fields.items():
            if not callable(getattr_static(cls, key, None)):
                continue
            if cls is not tr.TransformWrapper or type(value) is not MethodType:
                return False
            child = fields["_child"]
            if value.__self__ is not child or value.__func__ is not getattr_static(
                type(child), key, None
            ):
                return False
        return True

    if not stock(blend) or offset is not None and not stock(offset):
        return False
    # Resolve layout through the actual owner objects. A stock transform class
    # wired to a different scale or bounds would still move the source geometry.
    parts = vars(ax)
    limits = parts.get("transLimits")
    wrapper = parts.get("transScale")
    target = parts.get("bbox")
    if (
        data._a is not wrapper
        or type(wrapper) is not tr.TransformWrapper
        or type(data._b) is not tr.CompositeGenericTransform
        or getattr(data, "_b")._a is not limits
        or getattr(data, "_b")._b is not axes
        or type(limits) is not tr.BboxTransformFrom
        or type(getattr(limits, "_boxin")) is not tr.TransformedBbox
        or getattr(limits, "_boxin")._bbox is not parts.get("_viewLim")
        or getattr(limits, "_boxin")._transform is not wrapper
        or getattr(axes, "_boxout") is not target
        or type(target) is not tr.TransformedBbox
        or getattr(target, "_bbox") is not parts.get("_position")
        or getattr(target, "_transform")
        is not vars(getattr(ax, "_parent_figure")).get("transSubfigure")
        or type(getattr(wrapper, "_child")) not in (tr.BlendedAffine2D, tr.BlendedGenericTransform)
    ):
        return False
    from matplotlib.scale import LinearScale, LogScale, SymmetricalLogScale

    for name, child in (
        ("xaxis", getattr(wrapper, "_child")._x),
        ("yaxis", getattr(wrapper, "_child")._y),
    ):
        scale = vars(parts[name])["_scale"]
        if type(scale) is LinearScale:
            if type(child) is not tr.IdentityTransform:
                return False
        elif type(scale) not in (LogScale, SymmetricalLogScale) or child is not scale._transform:
            return False
    if raw_only:
        return True
    if offset is not None and not np.array_equal(offset.get_matrix(), np.eye(3)):
        return False
    assert blend is not None
    affine = blend.get_affine()
    if type(affine) is not tr.Affine2D or any(
        callable(getattr(type(affine), name, None)) for name in vars(affine)
    ):
        return False
    expected = ax.transData.get_affine().get_matrix().copy()
    expected[fraction] = ax.transAxes.get_matrix()[fraction]
    return np.array_equal(affine.get_matrix(), expected)


def _segments(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract an opaque solid LineCollection; each segment stays a separate subpath.

    Used by ``errorbar`` (uncapped bars), ``hlines``/``vlines`` and direct
    collections. Vertices retain their source coordinates; nothing is
    joined, resampled or clipped here.
    """
    from matplotlib.collections import LineCollection
    from matplotlib.transforms import IdentityTransform

    reasons = []
    transform = artist.get_transform()
    mapping = _mixed_mapping(ax, transform) if type(artist) is LineCollection else None
    if transform is not ax.transData and mapping is None:
        reasons.append("segments are not in data coordinates")
    offsets = np.asarray(artist.get_offsets(), dtype=np.float64)
    if offsets.size and np.any(offsets != 0):
        reasons.append("segment offsets are unsupported")
    if offsets.size and not isinstance(artist.get_offset_transform(), IdentityTransform):
        reasons.append("segment offsets are unsupported")
    baked = artist.get_array() is not None
    if mapping is not None:
        # Keep each authored run on an ordinary PathVisual. Explicit offsets,
        # additional transforms and scalar bindings need separate qualification.
        if not _stock_collection_transforms(artist, ax):
            reasons.append("mixed path collections require stock offset and path transforms")
        if artist._offsets is not None or len(artist.get_transforms()):
            reasons.append("mixed path collections require untransformed runs without offsets")
        if baked:
            reasons.append("colour-mapped mixed path collections are unsupported")
    if baked and (artist.norm.vmin is None or artist.norm.vmax is None):
        reasons.append("colour-mapped segments need resolved norm limits")
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    if not np.all(artist.get_antialiased()):
        reasons.append("antialiasing disabled")
    faces = np.asarray(artist.get_facecolor(), dtype=np.float64).reshape(-1, 4)
    if faces.size and np.any(faces[:, 3] != 0):
        reasons.append("filled segment collections are unsupported")
    from matplotlib.path import Path

    # Paths keep nonfinite vertices; get_segments() would silently drop them.
    paths = artist.get_paths()
    if not paths:
        return [*reasons, "empty segment collection"], {}
    if any(
        p.codes is not None
        and np.any((p.codes != Path.MOVETO) & (p.codes != Path.LINETO))
        or p.codes is not None
        and np.count_nonzero(p.codes == Path.MOVETO) > 1
        for p in paths
    ):
        return [
            *reasons,
            "segment paths with curves, closures or multiple moves are unsupported",
        ], {}
    segments = [np.ma.asarray(p.vertices, dtype=np.float64).filled(np.nan) for p in paths]
    if any(s.ndim != 2 or s.shape[1] != 2 or len(s) < 2 for s in segments):
        return [*reasons, "segments must have at least two 2D vertices"], {}
    positions = np.concatenate(segments)
    if mapping is not None and any(len(run) != 2 for run in segments):
        reasons.append("mixed path collections require two-vertex runs")
    if mapping is not None and any(np.array_equal(run[0], run[-1]) for run in segments):
        reasons.append("mixed path collections require distinct endpoints")
    if not np.all(np.isfinite(positions)):
        return [*reasons, "masked or nonfinite segment vertices"], {}
    count = len(segments)
    colors = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidths(), dtype=np.float64))
    if not colors.size or not widths.size:
        return [*reasons, "missing segment colors or widths"], {}
    # Matplotlib cycles shorter property sequences across segments.
    colors, widths = np.resize(colors, (count, 4)), np.resize(widths, count)
    if not np.all(np.isfinite(colors)) or np.any(colors[:, 3] != 1):
        reasons.append("transparent segments are unsupported")
    if not np.all(np.isfinite(widths)) or np.any(widths <= 0):
        reasons.append("segment widths must be finite and positive")
    if np.abs(positions).max() > np.finfo(np.float32).max:
        reasons.append("segment positions overflow float32")
    for i in (0, 1):
        if _position_error_px(ax, i, positions[:, i], mapping) > MAX_PROJECTION_ERROR_PX:
            reasons.append(
                "segment positions exceed float32 precision"
                if mapping is None
                else "mixed segment positions exceed float32 precision or scale domain"
            )
    # Collections without explicit styles use the renderer defaults: butt caps, round joins.
    cap = artist.get_capstyle() or "butt"
    join = artist.get_joinstyle() or "round"
    found, styles = _collection_dashes(artist, count)
    reasons += found
    if reasons:
        return reasons, {}
    if all(style is None for style in styles):
        return [], {"invisible": True}  # Every segment has only zero-length dashes.
    if any(style is None for style in styles):
        return ["line collections mixing visible and zero-length-dash segments"], {}
    if mapping is not None and any(style[0] is not None for style in styles):
        return ["mixed path collections require solid strokes"], {}
    return [], {
        "coordinate_mapping": mapping,
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(colors, np.float64),
        "path_lengths": tuple(len(s) for s in segments),
        "width": float(widths[0]),
        # Always per segment, so retained width edits never change storage kind.
        "widths": _frozen(widths, np.float64),
        "cap": {"projecting": "square", "butt": "butt", "round": "round"}[str(cap)],
        "join": str(join),
        "baked_scalar": baked,
    } | _run_dash_fields(styles)


def _collection_dashes(artist: Any, count: int) -> tuple[list[str], list[Any]]:
    """Per-path ``(dash, gap_rgba, gap_dash)`` of a line collection, cycled like Agg.

    ``get_linestyles()`` is already broadcast against the widths and scaled by
    them. An entry is ``None`` when the path paints nothing (zero-length dashes
    and no gap colour).
    """
    patterns = artist.get_linestyles()
    gapcolor = getattr(artist, "get_gapcolor", lambda: None)()
    gaps = None if gapcolor is None else np.asarray(gapcolor, dtype=np.float64).reshape(-1, 4)
    reasons: list[str] = []
    styles: list[Any] = []
    for i in range(count):
        found, dash, gap, gap_dash = _stroke_dashes(
            patterns[i % len(patterns)], None if gaps is None else gaps[i % len(gaps)]
        )
        reasons += [r for r in found if r not in reasons]
        if dash == _dashes.INVISIBLE:
            dash, gap, gap_dash = gap_dash, None, None
            if dash is None:
                styles.append(None)
                continue
            # Only the gap stroke paints: it replaces the line colour (unsupported).
            reasons.append("gap-coloured collections with zero-length dashes are unsupported")
        styles.append((dash, gap, gap_dash))
    return reasons, styles


def _run_dash_fields(styles: list[Any]) -> dict[str, Any]:
    """Snapshot dash fields for per-run ``(dash, gap_rgba, gap_dash)`` styles."""
    data: dict[str, Any] = {}
    if any(dash is not None for dash, _, _ in styles):
        data["run_dashes"] = tuple(dash for dash, _, _ in styles)
    if any(gap is not None for _, gap, _ in styles):
        # Gap strokes paint first; a solid or gapless run paints no gap stroke.
        data["gap_colors"] = _frozen(
            np.array([(0.0, 0.0, 0.0, 0.0) if gap is None else gap for _, gap, _ in styles]),
            np.float64,
        )
        data["run_gap_dashes"] = tuple(gap_dash for _, _, gap_dash in styles)
    return data


def _contour_cycles(ring: Any) -> list[Any]:
    """Split an oriented closed walk at exact repeated vertices.

    A level through a grid vertex can produce point contacts or a retraced
    spur. Every directed edge belongs to one cycle. A two-edge backtrack has
    zero winding everywhere. The other cycles still require all simplicity,
    containment, non-overlap and precision checks together for this interval.
    """
    cycles = []
    stack: list[Any] = []
    indices: dict[tuple[float, float], int] = {}
    for vertex in (*ring, ring[0]):
        key = (float(vertex[0]), float(vertex[1]))
        start = indices.get(key)
        if start is None:
            indices[key] = len(stack)
            stack.append(vertex)
            continue
        if len(stack) - start >= 3:
            cycles.append(np.asarray(stack[start:]))
        for old in stack[start + 1 :]:
            del indices[(float(old[0]), float(old[1]))]
        del stack[start + 1 :]
    return cycles


def _positive_contour_faces(vertices: np.ndarray) -> bool:
    tri = vertices.reshape(-1, 3, 2)
    a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    areas = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    return bool(np.all(np.isfinite(areas) & (areas > 0)))


def _contour_boundary(vertices: np.ndarray) -> Counter[tuple[tuple[float, ...], tuple[float, ...]]]:
    """Cancel only opposing edges. Keep multiplicity and orientation, including holes."""
    end = np.roll(vertices.reshape(-1, 3, 2), -1, axis=1).reshape(-1, 2)
    edges = Counter((tuple(a), tuple(b)) for a, b in zip(vertices, end, strict=True))
    return edges - Counter({(b, a): n for (a, b), n in edges.items()})


def _alternate_contour_faces(
    rings: list[np.ndarray], source: np.ndarray, native: np.ndarray
) -> np.ndarray | None:
    """Lift a verified native tessellation to the exact original ring coordinates.

    A source diagonal can yield an inverted sliver after rounding even when all
    rings are still simple. Accept a different diagonal only if the two oriented
    triangulations have the same directed boundary, hence the same winding in
    every region. Never snap source vertices, merge them or discard a face.
    """
    if source.shape != native.shape or not _positive_contour_faces(native):
        return None
    vertices = {tuple(p) for ring in rings for p in ring}
    lookup = {tuple(np.asarray(p, dtype=np.float32)): p for p in vertices}
    if len(lookup) != len(vertices):
        return None
    try:
        lifted = np.asarray([lookup[tuple(p)] for p in native], dtype=np.float64)
    except KeyError:
        return None
    if not _positive_contour_faces(lifted):
        return None
    if {tuple(p) for p in lifted} != {tuple(p) for p in source}:
        return None
    if _contour_boundary(lifted) != _contour_boundary(source):
        return None
    return lifted


def _contour_filled(
    artist: Any, ax: Axes, *, plane_paths: list[Any] | None = None
) -> tuple[list[str], dict[str, Any]]:
    """Resolve opaque contour intervals using verified nonzero ring filling.

    Paths already incorporate masks, corner_mask, interpolation and origin. Each
    interval is tessellated independently, so holes and disconnected components
    retain their winding and empty levels never shift the colour mapping.
    """
    from matplotlib.path import Path

    from .patches import _collinear, fill_triangles, flatten_path, signed_area

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("filled contours are not in data coordinates")
    if np.any(np.asarray(artist.get_offsets()) != 0):
        reasons.append("filled contour offsets are unsupported")
    if any(h is not None for h in artist.hatches) or artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    if np.any(artist.get_antialiased()):
        reasons.append("antialiased filled contours are unsupported")
    edges = np.asarray(artist.get_edgecolor()).reshape(-1, 4)
    if edges.size and np.any(edges[:, 3] != 0) and np.any(artist.get_linewidths()):
        reasons.append("filled contour edges are unsupported")
    # Collection3D.get_paths() contains the projected display geometry after draw.
    paths = artist.get_paths() if plane_paths is None else plane_paths
    colors = np.asarray(artist.get_facecolor(), dtype=np.float64).reshape(-1, 4)
    source_values = np.asarray(artist.cvalues)
    values = np.asarray(source_values, dtype=np.float64)
    boundaries = np.asarray(artist._levels, dtype=np.float64)
    if len(colors) != len(paths) or len(values) != len(paths) or len(boundaries) != len(paths) + 1:
        reasons.append("filled contour intervals and colours do not align")
    elif not np.all(np.isfinite(colors)) or np.any(colors[:, 3] != 1):
        reasons.append("transparent filled contours are unsupported")
    elif not np.allclose(
        artist.to_rgba(source_values, alpha=artist.get_alpha()), colors, rtol=0, atol=1e-14
    ):
        reasons.append("filled contour scalar mapping differs from resolved colours")
    if not np.all(np.isfinite(values)) or not np.all(np.isfinite(boundaries)):
        reasons.append("nonfinite filled contour interval metadata")
    if reasons:
        return reasons, {}
    positions, rgba, lengths = [], [], []
    for path, color in zip(paths, colors, strict=True):
        if path.codes is not None and np.any(
            ~np.isin(path.codes, [Path.MOVETO, Path.LINETO, Path.CLOSEPOLY])
        ):
            return ["curved filled contour paths are unsupported"], {}
        found, subpaths = flatten_path(path, np.eye(3), np.eye(2))
        if found:
            return found, {}
        if any(not closed for _, closed in subpaths):
            return ["open filled contour rings are unsupported"], {}
        rings = [ring for ring, _ in subpaths]
        # Pairwise contact tests use a dense matrix; cap the entire interval, not
        # merely each individual ring. Larger workloads remain explicit refusals.
        if sum(len(ring) for ring in rings) > 2048:
            return ["filled contour interval exceeds 2048 vertices"], {}
        rings = [cycle for ring in rings for cycle in _contour_cycles(ring)]
        # The patch tessellator ignores near-collinear rings. At large DATA
        # offsets its tolerance can also hide a distinct island or hole.
        # Check both representations with a local origin before dropping any.
        rounded = [ring.astype(np.float32).astype(np.float64) for ring in rings]
        for ring in (*rings, *rounded):
            if len(ring) >= 3 and _collinear(ring) and signed_area(ring - ring[0]) != 0:
                return ["filled contour ring cannot be distinguished from a line"], {}
        found, triangles = fill_triangles(rings)
        if found:
            return found, {}
        # Revalidate topology after float32 allocation; no silently collapsed holes.
        if any(
            signed_area(ring) * signed_area(native_ring) <= 0
            for ring, native_ring in zip(rings, rounded, strict=True)
            if signed_area(ring) != 0
        ):
            return ["filled contour ring collapses at float32 precision"], {}
        found, native = fill_triangles(rounded)
        if found or bool(len(native)) != bool(len(triangles)):
            return ["filled contour topology changes at float32 precision"], {}
        if len(triangles):
            if not _positive_contour_faces(triangles.astype(np.float32).astype(np.float64)):
                alternate = _alternate_contour_faces(rings, triangles, native)
                if alternate is None:
                    return ["filled contour triangles collapse at float32 precision"], {}
                triangles = alternate
            positions.append(triangles)
            rgba.append(np.tile(color, (len(triangles), 1)))
        lengths.append(len(triangles))
    if not positions:
        return ["filled contour set paints no area"], {}
    return [], {
        "positions": _frozen(np.concatenate(positions), np.float64),
        "colors": _frozen(np.concatenate(rgba), np.float64),
        "contour_boundaries": _frozen(boundaries, np.float64),
        "contour_values": _frozen(values, np.float64),
        "contour_interval_lengths": tuple(lengths),
    }


def _contour_lines(
    artist: Any, ax: Axes, *, paths3d: list[tuple[Any, Any]] | None = None
) -> tuple[list[str], dict[str, Any]]:
    """Extract unlabelled, unfilled, opaque solid contour lines.

    Each level path splits at MOVETO into runs. A CLOSEPOLY run is a closed
    loop: Agg strokes it with joins only, which for round joins equals an open
    run that repeats its first vertex with round caps (a cap is the same disc as
    the join). Runs keep level order; within one level (one colour and width)
    open and closed runs are grouped, which cannot change the painted pixels.
    """
    from matplotlib.path import Path

    reasons = []
    if artist.filled:
        reasons.append("filled contours are unsupported")
    # clabel() labels are ordinary axes Text artists, imported with the other axes
    # text; inline labelling has already cut the gaps into these contour paths.
    if artist.get_transform() is not ax.transData:
        reasons.append("contours are not in data coordinates")
    offsets = np.asarray(artist.get_offsets(), dtype=np.float64)
    if offsets.size and np.any(offsets != 0):
        reasons.append("contour offsets are unsupported")
    if any(h is not None for h in artist.hatches) or artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    if not np.all(artist.get_antialiased()):
        reasons.append("antialiasing disabled")
    join = str(artist.get_joinstyle() or "round")
    cap = {"projecting": "square", "butt": "butt", "round": "round"}[
        str(artist.get_capstyle() or "butt")
    ]
    # mplot3d's get_paths() contains the camera projection after a draw.
    # Its original DATA vertices have the same per-level path codes.
    paths = [(p.vertices, p.codes) for p in artist.get_paths()] if paths3d is None else paths3d
    count = len(paths)
    colors = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidths(), dtype=np.float64))
    if not count or not colors.size or not widths.size:
        return [*reasons, "empty contour set"], {}
    colors, widths = np.resize(colors, (count, 4)), np.resize(widths, count)
    if not np.all(np.isfinite(colors)) or np.any(colors[:, 3] != 1):
        reasons.append("transparent contours are unsupported")
    if not np.all(np.isfinite(widths)) or np.any(widths <= 0):
        reasons.append("contour widths must be finite and positive")
    # Monochrome contours dash negative levels (contour.negative_linestyle).
    found, level_styles = _collection_dashes(artist, count)
    reasons += found
    closed: list[bool] = []
    runs, run_colors, run_widths, run_styles = [], [], [], []
    for level, (points, codes) in enumerate(paths):
        if level_styles[level] is None:
            continue  # Only zero-length dashes: Agg paints nothing for this level.
        vertices = np.ma.asarray(points, dtype=np.float64).filled(np.nan)
        if not len(vertices):
            continue
        if codes is None:
            codes = np.full(len(vertices), Path.LINETO, dtype=np.uint8)
            codes[0] = Path.MOVETO
        if np.any((codes != Path.MOVETO) & (codes != Path.LINETO) & (codes != Path.CLOSEPOLY)):
            return [*reasons, "curved contour paths are unsupported"], {}
        starts = np.flatnonzero(codes == Path.MOVETO)
        if not len(starts) or starts[0] != 0:
            return [*reasons, "contour path must start with MOVETO"], {}
        level_runs = []
        for start, stop in zip(starts, [*starts[1:], len(codes)], strict=True):
            body = codes[start + 1 : stop]
            is_closed = bool(len(body) and body[-1] == Path.CLOSEPOLY)
            if len(body) and np.any(body[:-1] == Path.CLOSEPOLY):
                return [*reasons, "CLOSEPOLY inside a contour run"], {}
            run = vertices[start:stop]
            if is_closed:
                run = np.concatenate([run[:-1], run[:1]])  # CLOSEPOLY's vertex is ignored
            if len(run) < 2:
                return [*reasons, "contour runs need at least two vertices"], {}
            level_runs.append((is_closed, run))
        # Same colour and width within a level: put runs matching the previous
        # group's kind first so levels share PathVisuals where possible.
        first = closed[-1] if closed else False
        if paths3d is None:
            level_runs.sort(key=lambda r: r[0] != first)
        for is_closed, run in level_runs:
            runs.append(run)
            run_colors.append(colors[level])
            run_widths.append(widths[level])
            closed.append(is_closed)
            run_styles.append(level_styles[level])
    if not runs:
        return (reasons if paths3d is not None else [*reasons, "contour set has no lines"]), {}
    # A dashed closed loop restarts its pattern at its first vertex with caps and
    # no seam join, as Agg does; only solid loops need the round-join closure.
    if any(c and style[0] is None for c, style in zip(closed, run_styles)) and join != "round":
        reasons.append(f"closed contour loops with {join} joins are unsupported")
    positions = np.concatenate(runs)
    if not np.all(np.isfinite(positions)):
        return [*reasons, "masked or nonfinite contour vertices"], {}
    if np.abs(positions).max() > np.finfo(np.float32).max:
        reasons.append("contour positions overflow float32")
    return reasons, {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(np.asarray(run_colors), np.float64),
        "path_lengths": tuple(len(r) for r in runs),
        "widths": _frozen(np.asarray(run_widths), np.float64),
        "width": float(run_widths[0]),
        "cap": cap,
        "join": join,
        "closed": tuple(closed),
    } | _run_dash_fields(run_styles)


def _patch_dash(artist: Any) -> tuple[list[str], Any]:
    """GSP-VIS-022 dash of a patch edge: ``None`` (solid), ``INVISIBLE`` or points.

    Patches stroke dashes with their own cap and join styles and have no gap colour.
    """
    return _dashes.resolve(*artist._dash_pattern)  # noqa: SLF001 - resolved, width-scaled


def _patch_stroke(
    artist: Any, *, dashes: bool = False
) -> tuple[list[str], npt.NDArray[np.float64] | None, float]:
    """Return a resolved patch edge colour and width in points, or reasons.

    ``None`` means no visible stroke. Dashed edges are refused unless the caller
    maps them (``dashes=True``, see ``_patch_dash``).
    """
    edge = np.asarray(artist.get_edgecolor(), dtype=np.float64)
    width = float(artist.get_linewidth())
    if not np.isfinite(width) or width < 0:
        return ["invalid edge width"], None, 0.0
    if width == 0 or edge[3] == 0:
        return [], None, 0.0
    reasons = []
    if not np.all(np.isfinite(edge)) or np.any((edge < 0) | (edge > 1)):
        reasons.append("invalid patch edge colour")
    elif edge[3] != 1 and artist.get_linestyle() not in ("-", "solid"):
        reasons.append("transparent dashed edge strokes are unsupported")
    if not dashes and artist.get_linestyle() not in ("-", "solid"):
        reasons.append("dashed edge strokes are unsupported")
    return reasons, edge, width


def _path_rectangle(artist: Any) -> Any:
    """Corners of a ``PathPatch`` that is one closed axis-aligned rectangle.

    Boxplot boxes (``patch_artist=True``) are such paths: four corners, the
    first repeated, then CLOSEPOLY. Corners are returned with a horizontal first
    edge, like ``Rectangle``; anything else (notches, curves) is a reason string.
    """
    from matplotlib.path import Path

    path = artist.get_path()
    if not artist.get_patch_transform().is_affine or not np.array_equal(
        artist.get_patch_transform().get_matrix(), np.eye(3)
    ):
        return "transformed path patches are unsupported"
    vertices = np.asarray(path.vertices, dtype=np.float64)
    codes = list(np.asarray(path.codes)) if path.codes is not None else None
    expected = [Path.MOVETO] + [Path.LINETO] * 4 + [Path.CLOSEPOLY]
    # An explicit return to the first corner before CLOSEPOLY adds no visible join.
    if codes not in (expected, expected[:4] + [Path.CLOSEPOLY]):
        return "path patches other than closed axis-aligned rectangles are unsupported"
    drawn = vertices[: len(codes) - 1]
    if len(drawn) == 5:
        if not np.array_equal(drawn[4], drawn[0]):
            return "path patches other than closed axis-aligned rectangles are unsupported"
        drawn = drawn[:4]
    if not np.all(np.isfinite(drawn)) or not _axis_aligned(drawn):
        return "path patches other than closed axis-aligned rectangles are unsupported"
    return drawn if drawn[1, 1] == drawn[0, 1] else drawn[[0, 3, 2, 1]]


def _rectangle(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract one axis-aligned bar/histogram rectangle and its edge stroke.

    Corners keep the authored baseline, signed width/height and orientation;
    the fill is emitted as two DATA-space triangles in a stable corner order. A
    mitred solid edge becomes a closed corner loop; the fill is painted first.
    """
    from matplotlib.patches import Rectangle

    reasons = []
    transform = artist.get_data_transform()
    mapping = _mixed_mapping(ax, transform) if type(artist) is Rectangle else None
    if transform is not ax.transData and mapping is None:
        reasons.append("rectangle is not in data coordinates")
    if type(artist) is Rectangle:
        if artist.get_angle() != 0 or artist.rotation_point != "xy":
            reasons.append("rotated rectangles are unsupported")
        x0, y0 = (float(v) for v in artist.get_xy())
        w, h = float(artist.get_width()), float(artist.get_height())
        corners = np.array([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)])
        if mapping is not None:
            unit = np.asarray(artist.get_path().vertices)
            local = artist.get_patch_transform()
            if (
                w == 0
                or h == 0
                or len(unit) != 5
                or not local.is_affine
                or not np.array_equal(local.transform(unit[:4]), corners)
            ):
                reasons.append("mixed spans require a nondegenerate stock rectangle")
    else:
        found = _path_rectangle(artist)
        if isinstance(found, str):
            return [*reasons, found], {}
        corners = found
        w, h = corners[1, 0] - corners[0, 0], corners[3, 1] - corners[0, 1]
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    face = np.asarray(artist.get_facecolor(), dtype=np.float64)
    filled = bool(artist.get_fill()) and face.shape == (4,) and face[3] != 0
    if filled and not np.all(np.isfinite(face)):
        reasons.append("nonfinite rectangle face colour")
    found, edge, width = _patch_stroke(artist, dashes=True)
    reasons += found
    found, dash = _patch_dash(artist) if edge is not None else ([], None)
    reasons += found
    if dash == _dashes.INVISIBLE:
        edge, dash = None, None  # Only zero-length dashes: Agg paints no edge.
    if edge is not None and str(artist.get_joinstyle()) != "miter":
        reasons.append("only mitred rectangle edges are supported")
    if dash is not None and (w == 0 or h == 0):
        reasons.append("dashed zero-size rectangles are unsupported")
    if not filled and edge is None:
        reasons.append("rectangle has neither an opaque face nor an edge")
    if edge is not None and w == 0 and h == 0:
        reasons.append("stroked zero-size rectangles are unsupported")
    if not np.all(np.isfinite(corners)):
        return [*reasons, "nonfinite rectangle geometry"], {}
    for i in (0, 1):
        if _position_error_px(ax, i, corners[:, i], mapping) > MAX_PROJECTION_ERROR_PX:
            reasons.append("rectangle corners exceed float32 precision")
    if reasons:
        return reasons, {}
    data: dict[str, Any] = {}
    if mapping is not None:
        data["coordinate_mapping"] = mapping
    if filled:
        data["positions"] = _frozen(corners[[0, 1, 2, 0, 2, 3]], np.float64)
        data["colors"] = _frozen(np.tile(face, (6, 1)), np.float64)
    if edge is not None:
        # An open loop with square caps paints the closing 90-degree corner exactly
        # as a mitred join would. A zero-height (or zero-width) rectangle, e.g. an
        # empty histogram bin, is painted by Agg as one butt-capped band between its
        # two distinct corners (the 180-degree turns add no miter extension).
        loop = corners[[0, 1, 2, 3, 0]] if w != 0 and h != 0 else corners[[0, 1 if w else 3]]
        if edge[3] != 1 and len(loop) == 5:
            # Square caps overlap at the first corner. Split a straight side
            # instead so that the translucent edge is composited only once.
            middle = loop[0] + 0.5 * (loop[1] - loop[0])
            loop = np.vstack((middle, loop[1:], middle))
        if dash is not None:
            # Agg dashes the closed path from its first vertex in path order, with
            # the patch cap at every dash end and no join across that start.
            loop = np.asarray(artist.get_path().vertices[:4], dtype=np.float64)
            loop = artist.get_patch_transform().transform(loop)[[0, 1, 2, 3, 0]]
            data["cap"] = _CAPS[str(artist.get_capstyle())]
            data["run_dashes"] = (dash,)
        data["outline"] = _frozen(loop, np.float64)
        data["outline_color"] = _frozen(edge, np.float64)
        data["outline_width"] = width
        if mapping is None:
            data["outline_extent"] = _edge_box(ax, loop, width, math.sqrt(2.0))
    return [], data


def _edge_box(ax: Axes, points: Any, width: float, reach: float) -> tuple[float, ...]:
    """DATA box that a stroke of ``points`` may paint, widened for safe merging.

    Every stroked pixel lies within ``reach`` half widths of a vertex or segment
    (the sharpest miter ratio, or sqrt(2) for square caps), plus one pixel of
    antialiasing. Pixels are converted at two thirds of the source axes size so
    a moderately smaller native plot rectangle still lies inside the box.
    """
    pixels = max(reach, 1.0) * width * ax.figure.dpi / 72.0 / 2.0 + 1.0
    scales = _scales(ax)
    box = []
    # Widen in scaled space, where screen distances are uniform, then map back to DATA.
    for index, (scale, limits, size) in enumerate(
        zip(scales, (ax.get_xlim(), ax.get_ylim()), (ax.bbox.width, ax.bbox.height))
    ):
        span = abs(float(np.subtract(*scaled_coordinates(scale, limits))))
        span /= max(size * 2.0 / 3.0, 1.0)
        values = scaled_coordinates(scale, np.asarray(points, dtype=np.float64)[:, index])
        low, high = float(np.min(values)), float(np.max(values))
        box.append(
            tuple(
                float(v)
                for v in unscaled_coordinates(scale, (low - pixels * span, high + pixels * span))
            )
        )
    (x0, x1), (y0, y1) = box
    return (x0, y0, x1, y1)


_CAPS = {"butt": "butt", "projecting": "square", "round": "round"}
_MITER_LIMIT = 4.0


def _patch(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract a general patch in DATA coordinates (see ``patches``).

    Stock Polygon, Wedge, Circle, Ellipse, RegularPolygon, Arrow, FancyArrow,
    FancyBboxPatch, rotated Rectangle and PathPatch paths (all drawn by
    ``Patch.draw`` from ``get_path()`` and ``get_transform()``) are mapped by
    their affine patch transform, Bezier curves are flattened below
    ``TOLERANCE_PX`` source pixels, and the face is filled with Agg's nonzero
    rule as verified DATA triangles. A solid edge becomes DATA polylines
    (see ``patches.stroke_runs``) painted after the face.
    """
    import matplotlib.transforms as mt

    from .patches import fill_triangles, flatten_path, stroke_runs

    reasons = []
    transform = artist.get_data_transform()
    patch = artist.get_patch_transform()
    if transform is not ax.transData:
        # Only fold a literal DATA-space affine. An arbitrary affine may
        # depend on the viewport, even if it matches transData at capture.
        local = (
            getattr(transform, "_a") if type(transform) is mt.CompositeGenericTransform else None
        )
        if (
            type(local) is mt.Affine2D
            and getattr(transform, "_b") is ax.transData
            and np.array_equal(local.get_matrix()[2], [0, 0, 1])
        ):
            patch = patch + local
        else:
            reasons.append("patch is not in data coordinates")
    if not patch.is_affine:
        reasons.append("non-affine patch transforms are unsupported")
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    face = np.asarray(artist.get_facecolor(), dtype=np.float64)
    filled = bool(artist.get_fill()) and face.shape == (4,) and face[3] != 0
    if filled and not np.all(np.isfinite(face)):
        reasons.append("nonfinite patch face colour")
    found, edge, width = _patch_stroke(artist, dashes=True)
    reasons += found
    found, dash = _patch_dash(artist) if edge is not None else ([], None)
    reasons += found
    if dash == _dashes.INVISIBLE:
        edge, dash = None, None  # Only zero-length dashes: Agg paints no edge.
    if not filled and edge is None and not found:
        reasons.append("patch has neither an opaque face nor an edge")
    if reasons:
        return reasons, {}
    to_px = ax.transData.get_affine().get_matrix()[:2, :2]
    found, subpaths = flatten_path(artist.get_path(), patch.get_matrix(), to_px)
    if found:
        return found, {}
    if not subpaths:
        return ["patch path has no segment"], {}
    data: dict[str, Any] = {}
    if filled:
        found, triangles = fill_triangles([run for run, _ in subpaths])
        if found:
            return found, {}
        if len(triangles) == 0 and edge is None:
            return ["zero-area filled patch without an edge"], {}
        if len(triangles):
            data["positions"] = _frozen(triangles, np.float64)
            data["colors"] = _frozen(np.tile(face, (len(triangles), 1)), np.float64)
    if edge is not None:
        from .patches import simple_stroke

        if edge[3] != 1 and (len(subpaths) != 1 or not simple_stroke(*subpaths[0])):
            return ["translucent patch edges require one simple stroke"], {}
        join = str(artist.get_joinstyle())
        found, runs, cap = stroke_runs(
            subpaths, _CAPS[str(artist.get_capstyle())], join, dashed=dash is not None
        )
        if found:
            return found, {}
        if dash is not None:
            data["run_dashes"] = (dash,) * len(runs)
        sharpest = _sharpest_miter(runs) if join == "miter" else 1.0
        if sharpest > _MITER_LIMIT:
            return [
                f"mitred edge joins sharper than the miter limit {_MITER_LIMIT:g} (Agg's limit depends on the width)"
            ], {}
        outline = np.concatenate(runs)
        data["outline"] = _frozen(outline, np.float64)
        data["outline_lengths"] = tuple(len(r) for r in runs)
        data["outline_color"] = _frozen(edge, np.float64)
        data["outline_width"] = width
        data["outline_extent"] = _edge_box(
            ax, outline, width, max(sharpest, math.sqrt(2.0) if cap == "square" else 1.0)
        )
        data["cap"] = cap
        data["join"] = join
    every = np.concatenate([run for run, _ in subpaths])
    for i in (0, 1):
        if _axis_error_px(ax, i, every[:, i]) > MAX_PROJECTION_ERROR_PX:
            return ["patch vertices exceed float32 precision"], {}
    return [], data


def _inside_view(ax: Axes, data: dict[str, Any]) -> bool:
    """Whether a patch's faces and widened edge box lie strictly inside the view limits."""
    boxes = []
    if data.get("positions") is not None:
        p = data["positions"]
        boxes.append((*p.min(axis=0), *p.max(axis=0)))
    if data.get("outline_extent") is not None:
        boxes.append(data["outline_extent"])
    if not boxes:
        return False
    (x0, x1), (y0, y1) = sorted(ax.get_xlim()), sorted(ax.get_ylim())
    return all(x0 < b[0] and b[2] < x1 and y0 < b[1] and b[3] < y1 for b in boxes)


def _sharpest_miter(runs: list[Any]) -> float:
    """Largest miter length ratio ``1 / sin(theta / 2)`` over the interior joins."""
    worst = 1.0
    for run in runs:
        if len(run) < 3:
            continue
        a = run[1:-1] - run[:-2]
        b = run[2:] - run[1:-1]
        cos = np.sum(-a * b, axis=1) / (np.hypot(*a.T) * np.hypot(*b.T))
        half = np.arccos(np.clip(cos, -1.0, 1.0)) / 2.0
        with np.errstate(divide="ignore"):
            worst = max(worst, float(np.max(1.0 / np.sin(half))))
    return worst


def _with_fallback(first: Any, first_kind: str) -> Any:
    """Try a specialised extractor, then the general patch one; keep the latter's reasons."""

    def extract(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
        found, data = first(artist, ax)
        if not found:
            return [], {**data, "_kind": first_kind}
        found, data = _patch(artist, ax)
        return found, {**data, "_kind": "patch"}

    return extract


def _outline(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract an unfilled open step outline (``hist(histtype="step")``, ``stairs``).

    Each MOVETO run becomes one open subpath with exact DATA vertices; repeated
    consecutive vertices (zero-length segments) are removed. Closed or filled
    polygons are refused: they need a separate fill and closed-stroke contract.
    """
    from matplotlib.path import Path

    reasons = []
    if artist.get_data_transform() is not ax.transData:
        reasons.append("outline is not in data coordinates")
    patch = artist.get_patch_transform()
    if not (patch.is_affine and np.array_equal(patch.get_matrix(), np.eye(3))):
        reasons.append("outline has a patch transform")
    if artist.get_fill():
        reasons.append("filled polygons (stepfilled, fill) are unsupported")
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    found, edge, width = _patch_stroke(artist, dashes=True)
    reasons += found
    found, dash = _patch_dash(artist) if edge is not None else ([], None)
    reasons += found
    if dash == _dashes.INVISIBLE:
        return reasons, {"invisible": True}  # Only zero-length dashes: nothing painted.
    if edge is None and not found:
        reasons.append("outline has no visible edge")
    path = artist.get_path()
    vertices = np.asarray(path.vertices, dtype=np.float64)
    codes = (
        np.full(len(vertices), Path.LINETO, dtype=np.uint8)
        if path.codes is None
        else np.asarray(path.codes)
    )
    if len(codes):
        codes = codes.copy()
        codes[0] = Path.MOVETO
    if np.any((codes != Path.MOVETO) & (codes != Path.LINETO)):
        return [*reasons, "closed or curved outlines are unsupported"], {}
    if getattr(artist, "get_closed", lambda: False)():
        return [*reasons, "closed outlines are unsupported"], {}
    if not np.all(np.isfinite(vertices)):
        return [*reasons, "masked or nonfinite outline vertices"], {}
    runs = []
    for run in np.split(vertices, np.flatnonzero(codes == Path.MOVETO)[1:]):
        keep = np.r_[True, np.any(run[1:] != run[:-1], axis=1)]
        run = run[keep]
        if len(run) >= 2:
            runs.append(run)
    if not runs:
        return [*reasons, "outline has no visible segment"], {}
    from .patches import simple_stroke

    if edge is not None and edge[3] != 1 and (len(runs) != 1 or not simple_stroke(runs[0], False)):
        return ["translucent outlines require one simple stroke"], {}
    positions = np.concatenate(runs)
    for i in (0, 1):
        if _axis_error_px(ax, i, positions[:, i]) > MAX_PROJECTION_ERROR_PX:
            reasons.append("outline vertices exceed float32 precision")
    if reasons:
        return reasons, {}
    assert edge is not None
    return [], {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(np.tile(edge, (len(runs), 1)), np.float64),
        "path_lengths": tuple(len(run) for run in runs),
        "width": width,
        "cap": {"projecting": "square", "butt": "butt", "round": "round"}[
            str(artist.get_capstyle())
        ],
        "join": str(artist.get_joinstyle()),
    } | ({"run_dashes": (dash,) * len(runs)} if dash is not None else {})


def _filled_steps(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract filled stairs (``stairs(fill=True)``) or a ``stepfilled`` histogram.

    A filled ``StepPatch`` becomes one exact rectangle per finite bin from
    ``get_data()`` (edges, values and scalar or per-bin baseline), which is the
    region Matplotlib fills: bins are disjoint, so nonzero filling of a value
    below its baseline paints the same rectangle. A filled ``Polygon`` must be a
    single closed ring whose edges are all axis-aligned and which is a monotone
    band along X or Y (see ``bands``): it is split exactly into strips. Every
    strip, including empty bins, keeps two triangles so the vertex count depends
    only on the bins. Edges, hatch, transparency and other polygons are refused.
    """
    from matplotlib.patches import StepPatch
    from matplotlib.path import Path

    from .bands import triangulate_band

    reasons = []
    if artist.get_data_transform() is not ax.transData:
        reasons.append("filled steps are not in data coordinates")
    patch = artist.get_patch_transform()
    if not (patch.is_affine and np.array_equal(patch.get_matrix(), np.eye(3))):
        reasons.append("filled steps have a patch transform")
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    face = np.asarray(artist.get_facecolor(), dtype=np.float64)
    if not np.all(np.isfinite(face)) or face[3] == 0:
        reasons.append("nonfinite or invisible step fills are unsupported")
    found, edge, _ = _patch_stroke(artist)
    if found or edge is not None:
        reasons.append("edge strokes on filled steps are unsupported")
    positions: npt.NDArray[np.float64] | None
    if type(artist) is StepPatch:
        values, edges, baseline = artist.get_data()
        values = np.asarray(values, dtype=np.float64)
        edges = np.asarray(edges, dtype=np.float64)
        if baseline is None:
            return [*reasons, "filled stairs need a baseline"], {}
        base = np.broadcast_to(np.asarray(baseline, dtype=np.float64), values.shape)
        if not np.all(np.isfinite(edges)):
            return [*reasons, "nonfinite stair edges"], {}
        keep = np.isfinite(values) & np.isfinite(base)
        if not np.any(keep):
            return [*reasons, "filled stairs have no finite bin"], {}
        x0, x1 = edges[:-1][keep], edges[1:][keep]
        y0, y1 = base[keep], values[keep]
        corners = np.stack([np.c_[x0, y0], np.c_[x1, y0], np.c_[x1, y1], np.c_[x0, y1]], axis=1)
        positions = corners[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 2)
        if artist.orientation == "horizontal":
            positions = positions[:, ::-1].copy()
    else:
        path = artist.get_path()
        codes = None if path.codes is None else np.asarray(path.codes)
        vertices = np.asarray(path.vertices, dtype=np.float64)
        if (
            codes is None
            or codes[0] != Path.MOVETO
            or codes[-1] != Path.CLOSEPOLY
            or np.any(codes[1:-1] != Path.LINETO)
        ):
            return [*reasons, "filled polygons must be single closed straight rings"], {}
        ring = vertices[:-1]
        if not np.all(np.isfinite(ring)):
            return [*reasons, "masked or nonfinite polygon vertices"], {}
        ring = ring[np.r_[True, np.any(ring[1:] != ring[:-1], axis=1)]]
        if len(ring) > 1 and np.array_equal(ring[0], ring[-1]):
            ring = ring[:-1]
        steps = np.diff(np.r_[ring, ring[:1]], axis=0)
        if len(ring) < 3 or np.any((steps[:, 0] != 0) & (steps[:, 1] != 0)):
            return [
                *reasons,
                "filled polygons other than axis-aligned step histograms are unsupported",
            ], {}
        positions = triangulate_band(ring, 0)
        if positions is None:
            positions = triangulate_band(ring, 1)
        if positions is None:
            return [*reasons, "filled step polygon is not a monotone staircase"], {}
    for i in (0, 1):
        if _axis_error_px(ax, i, positions[:, i]) > MAX_PROJECTION_ERROR_PX:
            reasons.append("step fill vertices exceed float32 precision")
    if reasons:
        return reasons, {}
    return [], {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(np.tile(face, (len(positions), 1)), np.float64),
    }


def _band(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract solid fill_between, fill_betweenx and stackplot paths in paint order.

    Each path is a separate paint operation, even when two rings overlap.
    Keep the crossing-aware strip decomposition for monotone bands. Only
    simple rings qualify for the general patch tessellator.
    """
    from matplotlib.path import Path
    from matplotlib.transforms import IdentityTransform

    from .bands import triangulate_band
    from .patches import MAX_VERTICES, fill_triangles, stroke_runs

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("band is not in data coordinates")
    paths = artist.get_paths()
    offsets = np.asarray(artist.get_offsets(), dtype=np.float64)
    if (
        len(offsets) > max(1, len(paths))
        or np.any(offsets != 0)
        or not isinstance(artist.get_offset_transform(), IdentityTransform)
    ):
        reasons.append("band offsets are unsupported")
    if artist.get_array() is not None:
        reasons.append("color-mapped bands are unsupported")
    if artist.get_hatch():
        reasons.append("hatch")
    edges = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=np.float64))
    faces = np.asarray(artist.get_facecolor(), dtype=np.float64).reshape(-1, 4)
    if not paths:
        return [*reasons, "empty band"], {}
    if not widths.size and edges.size and np.any(edges[:, 3] != 0):
        reasons.append("band edge strokes require resolved widths")
    edges = np.resize(edges, (len(paths), 4)) if edges.size else np.zeros((len(paths), 4))
    widths = np.resize(widths, len(paths))
    active = (edges[:, 3] != 0) & (widths != 0)
    join = str(artist.get_joinstyle() or "round")
    if np.any(active):
        # stroke_runs opens a closed ring at an edge midpoint. This split
        # preserves straight lines only under an affine data transform.
        if not ax.transData.is_affine:
            reasons.append("band edge strokes require an affine data transform")
        if not np.all(artist.get_antialiased()):
            reasons.append("non-antialiased band edge strokes are unsupported")
        if not np.all(np.isfinite(edges)) or not np.all(np.isfinite(widths)) or np.any(widths < 0):
            reasons.append("invalid band edge strokes")
        if np.any((edges < 0) | (edges > 1)):
            reasons.append("invalid band edge colour")
        if any(dash is not None for _, dash in artist.get_linestyles()):
            reasons.append("dashed band edge strokes are unsupported")
        if join not in ("round", "miter", "bevel") or artist.get_snap():
            reasons.append("unsupported band edge join or forced pixel snapping")
    if not faces.size:
        return [*reasons, "unfilled bands are unsupported"], {}
    faces = np.resize(faces, (len(paths), 4))
    if not np.all(np.isfinite(faces)):
        reasons.append("nonfinite band colours")
    if reasons:
        return reasons, {}
    triangles, colors = [], []
    strokes: list[npt.NDArray[np.float64] | None] = []
    found: npt.NDArray[np.float64] | None
    fallback_vertices = 0
    for path, face, stroked in zip(paths, faces, active, strict=True):
        codes = None if path.codes is None else np.asarray(path.codes)
        vertices = np.asarray(path.vertices, dtype=np.float64)
        if (
            codes is None
            or len(codes) < 4
            or codes[0] != Path.MOVETO
            or codes[-1] != Path.CLOSEPOLY
            or np.any(codes[1:-1] != Path.LINETO)
        ):
            return ["band polygons must be single closed straight rings"], {}
        ring = vertices[:-1]
        if not np.all(np.isfinite(ring)):
            return ["masked or nonfinite band vertices"], {}
        keep = np.r_[True, np.any(ring[1:] != ring[:-1], axis=1)]
        ring = ring[keep]
        if len(ring) > 1 and np.array_equal(ring[0], ring[-1]):
            ring = ring[:-1]
        if stroked:
            if len(ring) < 3:
                return ["isolated band edge strokes are unsupported"], {}
            from .patches import simple_stroke

            if edges[len(strokes), 3] != 1 and not simple_stroke(ring, True):
                return ["translucent band edges require simple strokes"], {}
            errors, runs, _ = stroke_runs([(ring, True)], "butt", join)
            if errors:
                return errors, {}
            strokes.append(runs[0])
        else:
            strokes.append(None)
        if len(ring) < 3:
            # An isolated True in where= can leave just the two endpoints
            # at one sample (or one coincident point). With no stroke this
            # path paints nothing. Preserve the endpoints and its colour slot.
            found = ring[[0, -1, 0]]
        else:
            found = triangulate_band(ring, 0)
            if found is None:
                found = triangulate_band(ring, 1)
            if found is None:
                fallback_vertices += len(ring)
                if fallback_vertices > MAX_VERTICES:
                    return [f"nonmonotone bands exceed {MAX_VERTICES} vertices"], {}
                # Pass a single ring. Feeding multiple paths together would
                # turn nested, separately blended regions into one winding fill.
                errors, found = fill_triangles([ring])
                if errors:
                    return errors, {}
                if not len(found):
                    return ["nonmonotone band has no verified triangles"], {}
        triangles.append(found)
        colors.append(np.tile(face, (len(found), 1)))
    positions = np.concatenate(triangles)
    for i in (0, 1):
        if _axis_error_px(ax, i, positions[:, i]) > MAX_PROJECTION_ERROR_PX:
            reasons.append("band vertices exceed float32 precision")
    if reasons:
        return reasons, {}
    data: dict[str, Any] = {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(np.concatenate(colors), np.float64),
    }
    if np.any(active):
        # Keep each face adjacent to its own stroke in source order. A later
        # ring may cover the earlier outline even when they share one artist.
        outline = np.concatenate([run for run in strokes if run is not None])
        if any(_axis_error_px(ax, i, outline[:, i]) > MAX_PROJECTION_ERROR_PX for i in (0, 1)):
            return ["band edge vertices exceed float32 precision"], {}
        data.update(
            path_lengths=tuple(len(t) for t in triangles),
            outline=_frozen(outline, np.float64),
            outline_lengths=tuple(0 if r is None else len(r) for r in strokes),
            outline_color=_frozen(edges, np.float64),
            widths=_frozen(widths, np.float64),
            cap="butt",
            join=join,
        )
    return [], data


MAX_TRIANGLES = 250_000


def _triangles(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract a flat ``PolyCollection`` of triangles or axis-aligned rectangles.

    Every path must be one closed straight triangle (``tripcolor``, shading
    "flat") or one closed axis-aligned rectangle (``broken_barh``). Both are
    simple and convex, so a triangle is emitted exactly as one DATA triangle and
    a rectangle as two, with the path's resolved face colour (colour-mapped
    values are Matplotlib's RGBA; no colour scale).
    Masked triangles are already absent from the collection; fully transparent
    (bad) faces paint nothing and are skipped, like empty mesh cells. Translucent
    faces composite in path order (GSP-SCENE-031). Disjoint triangles may share one
    opaque round stroke. Rectangle edges must repeat one opaque fill colour.
    Offsets and other polygons are refused.
    """
    from matplotlib.collections import PatchCollection
    from matplotlib.path import Path
    from matplotlib.transforms import IdentityTransform

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("polygons are not in data coordinates")
    if type(artist) is PatchCollection and (
        artist.colorbar is not None
        or len(artist.get_transforms())
        or getattr(artist, "_offsets") is not None
    ):
        return ["patch collections require unscaled paths without offsets or a colorbar"], {}
    offsets = np.asarray(artist.get_offsets(), dtype=np.float64)
    if (offsets.size and np.any(offsets != 0)) or not isinstance(
        artist.get_offset_transform(), IdentityTransform
    ):
        reasons.append("polygon offsets are unsupported")
    if artist.get_hatch():
        reasons.append("hatch")
    edges = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=np.float64))
    stroked = bool(edges.size and np.any(edges[:, 3] != 0) and np.any(widths != 0))
    paths = artist.get_paths()
    if not paths:
        return [*reasons, "empty polygon collection"], {}
    if len(paths) > MAX_TRIANGLES:
        return [*reasons, f"more than {MAX_TRIANGLES} triangles"], {}
    triangle_codes = [Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY]
    rectangle_codes = [Path.MOVETO, Path.LINETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY]
    corners = []  # DATA triangles of each path, shape (k, 3, 2).
    for path in paths:
        codes = None if path.codes is None else list(np.asarray(path.codes))
        vertices = np.asarray(path.vertices, dtype=np.float64)
        if codes == triangle_codes and len(vertices) == 4:
            corners.append(vertices[None, :3])
        elif codes == rectangle_codes and len(vertices) == 5 and _axis_aligned(vertices[:4]):
            corners.append(vertices[[[0, 1, 2], [0, 2, 3]]])
        else:
            return [
                *reasons,
                "polygon collections other than flat triangles or axis-aligned rectangles "
                "are unsupported",
            ], {}
    if not all(np.all(np.isfinite(c)) for c in corners):
        return [*reasons, "nonfinite polygon vertices"], {}
    faces = np.asarray(artist.get_facecolor(), dtype=np.float64).reshape(-1, 4)
    if not faces.size:
        return [*reasons, "unfilled polygons are unsupported"], {}
    faces = np.resize(faces, (len(paths), 4))
    if not np.all(np.isfinite(faces)):
        reasons.append("nonfinite polygon colours")
    # GSP-SCENE-031: translucent faces composite in path order (one triangle list).
    visible = faces[:, 3] > 0
    if not visible.any():
        return [*reasons, "no visible polygon"], {}
    kept = [(c, f) for c, f, v in zip(corners, faces, visible) if v]
    positions = np.concatenate([c for c, _ in kept]).reshape(-1, 2)
    colors = np.concatenate([np.tile(f, (3 * len(c), 1)) for c, f in kept])
    outline: dict[str, Any] = {}
    if stroked:
        if all(len(c) == 1 for c in corners):
            found, outline = _triangle_edges(
                artist, ax, np.concatenate(corners), faces, edges, widths
            )
        else:
            found, outline = _face_coloured_outline(artist, corners, faces, edges, widths)
        reasons += found
    for i in (0, 1):
        if positions.size and _axis_error_px(ax, i, positions[:, i]) > MAX_PROJECTION_ERROR_PX:
            reasons.append("polygon vertices exceed float32 precision")
    if reasons:
        return reasons, {}
    return [], {
        "positions": _frozen(positions, np.float64),
        "colors": _frozen(colors, np.float64),
    } | outline


def _triangle_winding(triangles: Any) -> list[int] | None:
    """Return winding signs for disjoint interiors, or None if unverified.

    Integer lifts preserve the exact binary coordinates. A separating triangle
    edge permits contact along a shared side or vertex, never a positive-area
    overlap. Bound the sweep even for adversarial long thin triangles.
    """
    # Load cells on demand: the sweep can refuse dense inputs before
    # constructing arbitrary-precision coordinates for the entire mesh.
    denominator = max(float(v).as_integer_ratio()[1] for v in triangles.flat)

    def lift(value: float) -> int:
        n, q = float(value).as_integer_ratio()
        return n * (denominator // q)

    def turn(a: tuple[int, int], b: tuple[int, int], c: tuple[int, int]) -> int:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def separates(left: list[tuple[int, int]], right: list[tuple[int, int]]) -> bool:
        return any(
            all(turn(a, b, p) <= 0 for p in right)
            for a, b in zip(left, left[1:] + left[:1], strict=True)
        )

    signs = [0] * len(triangles)
    lows = triangles.min(axis=1)
    highs = triangles.max(axis=1)
    active: dict[int, list[tuple[int, int]]] = {}
    work = 0
    for i in np.argsort(lows[:, 0]).tolist():
        work += len(active)
        if work > 1_000_000:
            return None
        cell = [(lift(x), lift(y)) for x, y in triangles[i]]
        area = turn(*cell)
        if not area:
            return None
        signs[i] = 1 if area > 0 else -1
        if area < 0:
            cell.reverse()
        active = {j: t for j, t in active.items() if highs[j, 0] > lows[i, 0]}
        for j, other in active.items():
            if highs[j, 1] <= lows[i, 1] or highs[i, 1] <= lows[j, 1]:
                continue
            if not (separates(cell, other) or separates(other, cell)):
                return None
        active[i] = cell
    return signs


def _triangle_edges(
    artist: Any, ax: Axes, triangles: Any, faces: Any, edges: Any, widths: Any
) -> tuple[list[str], dict[str, Any]]:
    """Batch disjoint fills then one constant round stroke per original cell.

    A later face can cover part of an earlier round stroke only within one
    half-width of its own edge. Its identical stroke repaints that region.
    Miters, non-affine transforms and overlapping interiors break this proof.
    """
    if not ax.transData.is_affine or artist.get_snap() or not np.all(artist.get_antialiased()):
        return ["triangle edge strokes require affine axes and unsnapped antialiased edges"], {}
    if str(artist.get_joinstyle() or "round") != "round" or any(
        d is not None for _, d in artist.get_linestyle()
    ):
        return ["triangle edge strokes require solid lines with round joins"], {}
    if (
        len(edges) != 1
        or len(widths) != 1
        or not np.all(np.isfinite(edges))
        or edges[0, 3] != 1
        or np.any(faces[:, 3] != 1)
        or not np.isfinite(widths[0])
        or widths[0] <= 0
        or getattr(artist, "_edge_is_mapped", False)
        or isinstance(getattr(artist, "_original_edgecolor", None), str)
        and artist._original_edgecolor == "face"
    ):
        return [
            "triangle edge strokes require opaque faces and a constant independent opaque edge"
        ], {}
    with np.errstate(over="ignore"):
        native = triangles.astype(np.float32)
    if not np.all(np.isfinite(native)):
        return ["triangle edge vertices exceed float32 precision"], {}
    signs = _triangle_winding(triangles)
    if signs is None or signs != _triangle_winding(native):
        return ["triangle edge strokes require verified disjoint interiors and stable winding"], {}
    # The two round caps together give the same outer arc as a round join.
    return [], {
        "outline": _frozen(triangles[:, [0, 1, 2, 0]].reshape(-1, 2), np.float64),
        "outline_lengths": (4,) * len(triangles),
        "outline_color": _frozen(edges[0], np.float64),
        "outline_width": float(widths[0]),
        "cap": "round",
        "join": "round",
    }


def _face_coloured_outline(
    artist: Any, corners: list[Any], faces: Any, edges: Any, widths: Any
) -> tuple[list[str], dict[str, Any]]:
    """Closed rectangle outlines whose stroke repeats one opaque face colour.

    Agg fills then strokes each path in turn; painting every fill before every
    outline is identical only when all paths share one colour, so anything else
    is refused. Collections stroke closed paths with the renderer's round join.
    """
    if any(len(c) != 2 for c in corners):
        return ["polygon edge strokes are only supported on rectangles"], {}
    count = len(corners)
    edges, widths = np.resize(edges, (count, 4)), np.resize(widths, count)
    if not np.allclose(edges, faces, rtol=0, atol=1e-6) or np.any(faces[:, 3] != 1):
        return ["polygon edge strokes are unsupported unless they repeat the opaque face"], {}
    if not np.allclose(faces, faces[0], rtol=0, atol=1e-6):
        return ["stroked polygon collections must use one colour"], {}
    if not np.all(np.isfinite(widths)) or np.any(widths <= 0) or np.ptp(widths) != 0:
        return ["polygon edge widths must be one finite positive width"], {}
    if any(dashes is not None for _, dashes in artist.get_linestyle()):
        return ["dashed polygon edges are unsupported"], {}
    if str(artist.get_joinstyle() or "round") != "round":
        return ["only round-joined polygon edges are supported"], {}
    loops = [c[0][[0, 1, 2]].tolist() + [c[1][2].tolist(), c[0][0].tolist()] for c in corners]
    if any(np.ptp(np.asarray(loop), axis=0).min() == 0 for loop in loops):
        return ["stroked zero-size rectangles are unsupported"], {}
    return [], {
        # Round caps at the closing vertex equal the round join Agg paints there.
        "outline": _frozen(np.asarray(loops, dtype=np.float64).reshape(-1, 2), np.float64),
        "outline_color": _frozen(faces[0], np.float64),
        "outline_width": float(widths[0]),
        "path_lengths": tuple(5 for _ in loops),
    }


def _axis_aligned(quad: Any) -> bool:
    """Four ordered corners whose consecutive edges alternate horizontal/vertical."""
    edges = np.roll(quad, -1, axis=0) - quad
    horizontal, vertical = edges[:, 1] == 0, edges[:, 0] == 0
    return bool(
        (np.all(horizontal[::2]) and np.all(vertical[1::2]))
        or (np.all(vertical[::2]) and np.all(horizontal[1::2]))
    )


MAX_MESH_CELLS = 250_000


def _quadmesh(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract a ``pcolormesh``/``pcolor`` as opaque DATA triangles.

    Flat cells use Matplotlib's own resolved RGBA after cmap and norm (including
    under/over/bad colours); fully transparent cells (masked with the default bad
    colour) are omitted, never filled. Cell corners come from the source
    coordinates, so curvilinear grids keep their exact quads; each quad must be
    convex (or degenerate), where two triangles paint exactly the quad Agg fills.
    Gouraud ``pcolormesh`` reproduces ``QuadMesh._convert_mesh_to_triangles``:
    four triangles per cell around the corner-mean centre, with per-vertex RGBA
    (the centre colour is the mean of the corners) and cells touching a masked
    vertex dropped. Uniform solid opaque ``pcolor`` cell edges on a rectilinear
    grid become a closed DATA ring per drawn cell (see ``_mesh_edges``); other
    edges, hatching and partial transparency are refused.
    """
    from matplotlib.transforms import IdentityTransform

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("mesh is not in data coordinates")
    offsets = np.asarray(artist.get_offsets(), dtype=np.float64)
    if (offsets.size and np.any(offsets != 0)) or not isinstance(
        artist.get_offset_transform(), IdentityTransform
    ):
        reasons.append("mesh offsets are unsupported")
    shading = getattr(artist, "_shading", "flat")
    gouraud = shading == "gouraud" and type(artist).__name__ == "QuadMesh"
    if shading != "flat" and not gouraud:
        reasons.append(f"{shading} mesh shading is unsupported; use flat or nearest")
    if artist.get_hatch():
        reasons.append("hatch")
    found, stroke, stroke_width = _mesh_stroke(artist, gouraud)
    reasons += found
    coordinates = np.asarray(artist.get_coordinates(), dtype=np.float64)
    if coordinates.ndim != 3 or coordinates.shape[2] != 2 or min(coordinates.shape[:2]) < 2:
        return [*reasons, "mesh coordinates are not a 2D grid"], {}
    if not np.all(np.isfinite(coordinates)):
        return [*reasons, "nonfinite mesh coordinates"], {}
    rows, columns = coordinates.shape[0] - 1, coordinates.shape[1] - 1
    if rows * columns > MAX_MESH_CELLS:
        return [*reasons, f"mesh exceeds {MAX_MESH_CELLS} cells"], {}
    # Cell (row i, column j) has corners a=(i, j), b=(i, j+1), c=(i+1, j+1), d=(i+1, j).
    a, b = coordinates[:-1, :-1], coordinates[:-1, 1:]
    c, d = coordinates[1:, 1:], coordinates[1:, :-1]
    quads = np.stack([a, b, c, d], axis=2).reshape(-1, 4, 2)
    edge = np.roll(quads, -1, axis=1) - quads
    turn = (
        edge[:, :, 0] * np.roll(edge, -1, axis=1)[:, :, 1]
        - edge[:, :, 1] * np.roll(edge, -1, axis=1)[:, :, 0]
    )
    # Gouraud reproduces Matplotlib's own triangle fan, so only flat cells need
    # the two-triangle split to equal Agg's filled quad.
    if not gouraud and np.any((turn > 0).any(axis=1) & (turn < 0).any(axis=1)):
        reasons.append("non-convex or self-intersecting mesh cells are unsupported")
    faces = np.asarray(artist.get_facecolor(), dtype=np.float64)
    if gouraud:
        vertices = (rows + 1) * (columns + 1)
        if faces.shape != (vertices, 4):
            return [*reasons, "mesh colours are not resolved per vertex"], {}
        grid = faces.reshape(rows + 1, columns + 1, 4).copy()
        values = artist.get_array()
        if np.ma.is_masked(values):
            grid[np.ma.getmaskarray(values).reshape(rows + 1, columns + 1), 3] = np.nan
        corner_colors = np.stack(
            [grid[:-1, :-1], grid[:-1, 1:], grid[1:, 1:], grid[1:, :-1]], axis=2
        ).reshape(-1, 4, 4)
        # Matplotlib drops each triangle whose centre alpha is NaN, i.e. the whole
        # cell once any corner is masked.
        drawn = ~np.isnan(corner_colors[..., 3]).any(axis=1)
        corner_colors = corner_colors[drawn]
        checked = corner_colors.reshape(-1, 4)
    else:
        drawn = np.ones(rows * columns, dtype=bool)
        if type(artist).__name__ == "PolyQuadMesh":
            # pcolor: Matplotlib draws (and colours) only the unmasked cells, in
            # row-major order; masked cells paint nothing and stay omitted here.
            drawn = np.asarray(artist._get_unmasked_polys(), dtype=bool).ravel()
            if drawn.shape != (rows * columns,) or faces.shape != (int(drawn.sum()), 4):
                return [*reasons, "mesh colours are not resolved per cell"], {}
            full = np.zeros((rows * columns, 4))
            full[drawn] = faces
            faces = full
        if faces.shape != (rows * columns, 4):
            return [*reasons, "mesh colours are not resolved per cell"], {}
        checked = faces
    if not np.all(np.isfinite(checked)):
        return [*reasons, "nonfinite mesh colours"], {}
    # GSP-SCENE-031: translucent cells composite once each (cells do not overlap).
    if gouraud:
        if not len(corner_colors):
            reasons.append("mesh has no visible cells")
    else:
        visible = faces[:, 3] > 0
        if not visible.any():
            reasons.append("mesh has no visible cells")
    for i in (0, 1):
        if _axis_error_px(ax, i, coordinates[..., i]) > MAX_PROJECTION_ERROR_PX:
            reasons.append("mesh coordinates exceed float32 precision")
    if reasons:
        return reasons, {}
    if gouraud:
        corners = quads[drawn]
        centre = corners.mean(axis=1, keepdims=True)
        centre_color = corner_colors.mean(axis=1, keepdims=True)
        order = [0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0, 4]
        triangles = np.concatenate([corners, centre], axis=1)[:, order].reshape(-1, 2)
        colors = np.concatenate([corner_colors, centre_color], axis=1)[:, order].reshape(-1, 4)
        return [], {
            "positions": _frozen(triangles, np.float64),
            "colors": _frozen(colors, np.float64),
        }
    triangles = quads[visible][:, [0, 1, 2, 0, 2, 3]].reshape(-1, 2)
    data = {
        "positions": _frozen(triangles, np.float64),
        "colors": _frozen(np.repeat(faces[visible], 6, axis=0), np.float64),
    }
    if stroke is not None:
        if np.any(faces[visible, 3] != 1):
            # Agg fills and strokes cell by cell: a later translucent cell tints
            # the inner half of the edge before it.
            return ["translucent pcolor cells with edges are unsupported"], {}
        found, edges = _mesh_edges(artist, coordinates, quads, drawn, stroke, stroke_width, ax)
        if found:
            return found, {}
        data.update(edges)
    return [], data


def _mesh_stroke(artist: Any, gouraud: bool) -> tuple[list[str], Any, float]:
    """Return a uniform opaque solid ``pcolor`` cell edge colour and width, or reasons.

    ``None`` means no visible edge. Only ``PolyQuadMesh`` (``pcolor``) edges are
    qualified: ``pcolormesh`` (``QuadMesh``) snaps its cells to pixels by default and
    draws edges for masked cells too, which stay refused.
    """
    edges = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=np.float64))
    if not edges.size or not np.any(edges[:, 3] != 0) or not np.any(widths != 0):
        return [], None, 0.0
    if gouraud or type(artist).__name__ != "PolyQuadMesh":
        return ["pcolormesh cell edges are unsupported (pixel-snapped QuadMesh)"], None, 0.0
    reasons = []
    if len(edges) != 1 or len(widths) != 1:
        reasons.append("mesh cell edges must share one colour and one width")
    elif not np.all(np.isfinite(edges[0])) or edges[0, 3] != 1:
        reasons.append("transparent mesh cell edges are unsupported")
    elif not np.isfinite(widths[0]) or widths[0] < 0:
        reasons.append("invalid mesh cell edge width")
    if any(dashes is not None for _, dashes in artist.get_linestyle()):
        reasons.append("dashed mesh cell edges are unsupported")
    if artist.get_snap():
        reasons.append("forced pixel snapping")
    if reasons:
        return reasons, None, 0.0
    return [], edges[0], float(widths[0])


def _mesh_edges(
    artist: Any,
    coordinates: Any,
    quads: Any,
    drawn: Any,
    stroke: Any,
    width: float,
    ax: Axes,
) -> tuple[list[str], dict[str, Any]]:
    """Each drawn ``pcolor`` cell's closed edge ring as DATA polylines.

    Agg paints every cell's face and then its edge, cell by cell. On a rectilinear
    grid the cells do not overlap, so a later face can only reach an earlier edge
    within half a stroke width of its own boundary, which its own edge (same colour,
    width and join) repaints: all faces, then all edges, paints the same pixels.
    Curvilinear grids could overlap and stay refused.
    """
    from .patches import stroke_runs

    x, y = coordinates[..., 0], coordinates[..., 1]
    dx, dy = np.diff(x[0]), np.diff(y[:, 0])
    if not (
        np.all(x == x[0])
        and np.all(y == y[:, :1])
        and (np.all(dx > 0) or np.all(dx < 0))
        and (np.all(dy > 0) or np.all(dy < 0))
    ):
        return ["mesh cell edges on non-rectilinear grids are unsupported"], {}
    join = artist.get_joinstyle() or "round"  # GraphicsContextBase defaults to round.
    rings = [(quad, True) for quad in quads[drawn]]
    found, runs, cap = stroke_runs(rings, "butt", join)
    if found:
        return found, {}
    outline = np.concatenate(runs)
    return [], {
        "outline": _frozen(outline, np.float64),
        "outline_lengths": tuple(len(r) for r in runs),
        "outline_color": _frozen(stroke, np.float64),
        "outline_width": width,
        "outline_extent": _edge_box(ax, outline, width, math.sqrt(2.0)),
        "cap": cap,
        "join": str(join),
    }


def _trimesh(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """Extract a Gouraud ``tripcolor`` (``TriMesh``) as opaque DATA triangles.

    Reproduces ``TriMesh.draw``: the triangulation's unmasked triangles, each
    vertex with Matplotlib's resolved RGBA (cmap and norm applied), which the GPU
    interpolates linearly like Agg's Gouraud span. Translucent or masked vertex
    colours, edges and hatching are refused.
    """
    from matplotlib.transforms import IdentityTransform

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("mesh is not in data coordinates")
    offsets = np.asarray(artist.get_offsets(), dtype=np.float64)
    if (offsets.size and np.any(offsets != 0)) or not isinstance(
        artist.get_offset_transform(), IdentityTransform
    ):
        reasons.append("mesh offsets are unsupported")
    if artist.get_hatch():
        reasons.append("hatch")
    if artist.colorbar is not None:
        edges = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
        if np.any(edges[:, 3] != 0) and np.any(np.asarray(artist.get_linewidth()) != 0):
            reasons.append("colour-scaled tripcolor edges are unsupported")
    triangulation = artist._triangulation
    triangles = np.asarray(triangulation.get_masked_triangles())
    vertices = np.stack(
        (np.asarray(triangulation.x, np.float64), np.asarray(triangulation.y, np.float64)),
        axis=-1,
    )
    artist.update_scalarmappable()
    faces = np.asarray(artist.get_facecolor(), dtype=np.float64)
    if faces.shape != (len(vertices), 4):
        return [*reasons, "mesh colours are not resolved per vertex"], {}
    if triangles.ndim != 2 or triangles.shape[1] != 3 or not len(triangles):
        return [*reasons, "triangulation has no triangles"], {}
    if artist.colorbar is not None and len(triangles) > MAX_TRIANGLES:
        return [*reasons, f"more than {MAX_TRIANGLES} triangles"], {}
    used = np.unique(triangles)
    if not np.all(np.isfinite(vertices[used])):
        return [*reasons, "nonfinite mesh coordinates"], {}
    if not np.all(np.isfinite(faces[used])) or np.ma.is_masked(artist.get_array()):
        return [*reasons, "masked or nonfinite mesh colours are unsupported"], {}
    for i in (0, 1):
        if _axis_error_px(ax, i, vertices[used, i]) > MAX_PROJECTION_ERROR_PX:
            reasons.append("mesh coordinates exceed float32 precision")
    if reasons:
        return reasons, {}
    order = triangles.ravel()
    return [], {
        "positions": _frozen(vertices[order], np.float64),
        "colors": _frozen(faces[order], np.float64),
    }


_TEXT_ANCHOR_Y = {"baseline": "baseline", "top": "top", "center": "center", "bottom": "bottom"}
_OFFSET_UNITS = {"offset points": "points", "offset pixels": "pixels"}
# Matplotlib's bundled generic families; anything else names a specific font.
_GENERIC_FONT_ROLES = {
    "DejaVuSans.ttf": "default",
    "DejaVuSerif.ttf": "serif",
    "DejaVuSansMono.ttf": "monospace",
}


def _stock_bar_label_centre(artist: Any, ax: Axes) -> tuple[float, float] | None:
    """DATA centre of a stock ``bar_label(label_type="center")`` bar, if unclipped.

    Matplotlib anchors such labels at the centre of the bar's visible window box
    through a callable ``xycoords``; for a bar inside the axes that is the
    rectangle's DATA centre. Any other callable coordinates stay refused.
    """
    from matplotlib.patches import Rectangle

    coords = artist.xycoords
    defaults: tuple[object, ...] = getattr(coords, "__defaults__", None) or ()
    if (
        not callable(coords)
        or getattr(coords, "__qualname__", "") != "Axes.bar_label.<locals>.<lambda>"
        or tuple(artist.xy) != (0.5, 0.5)
        or len(defaults) != 1
        or type(defaults[0]) is not Rectangle
        or defaults[0].axes is not ax
        or defaults[0].get_data_transform() is not ax.transData
    ):
        return None
    bar = defaults[0]
    box, axes_box = bar.get_window_extent(), ax.bbox
    if box.x0 < axes_box.x0 or box.x1 > axes_box.x1 or box.y0 < axes_box.y0 or box.y1 > axes_box.y1:
        return None
    return (bar.get_x() + bar.get_width() / 2, bar.get_y() + bar.get_height() / 2)


def _text_item(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """One plain axes Text or arrowless Annotation anchored in DATA or AXES.

    Multi-line text becomes one anchored string per line: Matplotlib's own layout
    gives each line's baseline offset and its multialignment point (left, centre or
    right of the line), which is kept as the native horizontal anchor.

    Text and annotations keep data or axes-fraction coordinates. Point and pixel
    offsets become display-plane pixel offsets. Crossing data labels keep rectangular
    plot clipping; unclipped text retains its display box for panel containment.
    """
    from pathlib import Path

    from matplotlib.colors import to_rgba
    from matplotlib.font_manager import findfont
    from matplotlib.patches import Rectangle
    from matplotlib.text import Annotation, Text

    renderer = getattr(ax.figure.canvas, "get_renderer")()
    string = str(artist.get_text())
    if not string:
        return [], {"invisible": True}
    reasons = []
    from gsp.protocol import TextMarkup

    from .mathtext import MathTextImportError, plain_display, source_text

    try:
        markup = source_text(artist, "text", string)[1]
    except MathTextImportError as error:
        reasons.append(str(error))
    else:
        # Matplotlib draws each plain line with \$ shown as $ (unless parse_math=False);
        # the emitted lines are detached copies, the artist keeps its string.
        drawn_plain = markup is TextMarkup.PLAIN and artist.get_parse_math()
    if "\r" in string:
        reasons.append("carriage return in text")
    if artist.get_bbox_patch() is not None:
        reasons.append("text background box")
    if artist.get_wrap():
        reasons.append("wrapped text")
    if artist.get_transform_rotates_text():
        reasons.append("transform-rotated text")
    rotation = float(artist.get_rotation()) % 360.0
    if artist.get_rotation_mode() not in ("default", "anchor", "xtick", "ytick"):
        reasons.append(f"rotation mode {artist.get_rotation_mode()!r}")
    if artist.get_verticalalignment() not in _TEXT_ANCHOR_Y:
        reasons.append(f"vertical alignment {artist.get_verticalalignment()!r}")
    if artist.get_horizontalalignment() not in ("left", "center", "right"):
        reasons.append(f"horizontal alignment {artist.get_horizontalalignment()!r}")
    props = artist.get_fontproperties()
    role = _GENERIC_FONT_ROLES.get(Path(findfont(props)).name)
    if role is None:
        reasons.append("font family other than Matplotlib's generic DejaVu families")
    if props.get_style() != "normal" or props.get_variant() != "normal":
        reasons.append("italic/oblique or small-caps text")
    if props.get_weight() not in ("normal", "regular", 400):
        reasons.append("non-normal font weight")
    rgba = to_rgba(artist.get_color(), artist.get_alpha())
    if rgba[3] != 1.0 and not (
        type(artist) is Text
        and artist.get_transform() is ax.transAxes
        and not reasons
        and markup is TextMarkup.PLAIN
        and 0 < rgba[3] < 1
    ):
        reasons.append("translucent text")
    offset = (0.0, 0.0)
    space = "data"
    if type(artist) is Annotation:
        if artist.arrow_patch is not None:
            reasons.append("annotation arrow")
        bar = _stock_bar_label_centre(artist, ax)
        if artist.xycoords == "axes fraction":
            space = "axes"
        elif artist.xycoords != "data" and bar is None:
            reasons.append(f"annotation point coordinates {artist.xycoords!r}")
        units = _OFFSET_UNITS.get(artist.anncoords) if isinstance(artist.anncoords, str) else None
        if units is None and artist.anncoords != ("axes fraction" if space == "axes" else "data"):
            reasons.append(f"annotation text coordinates {artist.anncoords!r}")
        if reasons:
            return reasons, {}
        if not getattr(artist, "_check_xy")(renderer):
            return [], {"invisible": True}  # annotation_clip: Matplotlib paints nothing.
        if space == "axes":
            # Axes fraction: no unit conversion; the point is relative to the plot.
            point = (float(artist.xy[0]), float(artist.xy[1]))
            if units is None:
                point = (float(artist.xyann[0]), float(artist.xyann[1]))
        else:
            convert_x: Callable[[object], float] = ax.convert_xunits
            convert_y: Callable[[object], float] = ax.convert_yunits
            point = (convert_x(artist.xy[0]), convert_y(artist.xy[1]))
            if bar is not None:
                point = bar
            if units is None:
                point = (convert_x(artist.xyann[0]), convert_y(artist.xyann[1]))
        if units is not None:
            scale = ax.figure.dpi / 72.0 if units == "points" else 1.0
            offset = (float(artist.xyann[0]) * scale, float(artist.xyann[1]) * scale)
    elif type(artist) is Text:
        if artist.get_transform() is ax.transAxes:
            space = "axes"
        elif artist.get_transform() is not ax.transData:
            reasons.append("text coordinates other than data or axes (figure or blended)")
        if reasons:
            return reasons, {}
        point = artist.get_unitless_position()
    else:
        return [f"unsupported text artist type: {type(artist).__name__}"], {}
    position = np.asarray([point], dtype=np.float64)
    if not np.all(np.isfinite(position)) or not np.all(np.isfinite(offset)):
        return ["nonfinite text position"], {}
    box, axes_box = artist.get_window_extent(renderer), ax.bbox
    inside = axes_box.contains(box.x0, box.y0) and axes_box.contains(box.x1, box.y1)
    rectangular = ax.name == "rectilinear" and type(ax.patch) is Rectangle
    no_clip = artist.get_clip_box() is None and artist.get_clip_path() is None
    clipped = artist.get_clip_on() and not (no_clip and rectangular and space == "axes")
    if clipped and rectangular:
        # Stock Annotation has clip_on=True but no configured raster clip.
        # Plot clipping is harmless only while its full extent stays inside.
        if not (inside and no_clip):
            clip = _clip_reasons(artist, ax)
            if clip:
                return [f"clipped text: {reason}" for reason in clip], {}
    unclipped_box = None
    if not inside:
        if clipped:
            # DATA placement uses the plot scissor. AXES placement anchors to the
            # plot but uses the panel scissor, so it cannot clip crossing glyphs.
            if not rectangular or space != "data":
                return ["clipped text extends outside the axes rectangle"], {}
        else:
            # Check the full display extent against the panel after grid allocation.
            unclipped_box = (float(box.x0), float(box.y0), float(box.x1), float(box.y1))
    # Normalise the vertical alignment to the baseline: Matplotlib's own layout gives
    # each line's (left, baseline) display offset from the anchor, rotated with the
    # text. The native anchor is the line's multialignment point on that baseline, so
    # backends only need exact baseline anchors, not Matplotlib's box metrics.
    _, info, _ = artist._get_layout(renderer)
    theta = np.deg2rad(rotation)
    align = artist._get_multialignment()
    share = {"left": 0.0, "center": 0.5, "right": 1.0}.get(align)
    if share is None:
        return [f"multialignment {align!r}"], {}
    strings, offsets = [], []
    for line, (width, _, _), (line_dx, line_dy) in info:
        if not line.strip():
            continue  # Matplotlib paints nothing for a blank line; its spacing is kept.
        along = share * float(width)
        dx = float(line_dx) + np.cos(theta) * along
        dy = float(line_dy) + np.sin(theta) * along
        if len(info) == 1 and (not rotation or artist.get_rotation_mode() == "anchor"):
            # Single line aligned in its own frame: only the component across the
            # baseline is nonzero (up to rounding); dropping the rest keeps exact zeros.
            rise = -np.sin(theta) * dx + np.cos(theta) * dy
            dx, dy = -np.sin(theta) * rise, np.cos(theta) * rise
        strings.append(plain_display(line) if drawn_plain else line)
        offsets.append((offset[0] + dx, offset[1] + dy))
    if not strings:
        return [], {"invisible": True}
    if not np.all(np.isfinite(offsets)):
        return ["nonfinite text layout"], {}
    return [], {
        "positions": _frozen(np.repeat(position, len(strings), axis=0), np.float64),
        "text": {
            "strings": tuple(strings),
            "offsets_px": tuple((float(x), float(y)) for x, y in offsets),
            "rgba": tuple(float(v) for v in rgba),
            "size_px": float(artist.get_fontsize()) * ax.figure.dpi / 72.0,
            "anchor_x": align,
            "anchor_y": "baseline",
            "rotation_deg": rotation,
            "font_role": role,
            "markup": markup.value,
            "coordinate_space": space,
            "unclipped_box_px": unclipped_box,
        },
    }


# Artists whose DATA vertices map one by one to screen positions under a per-axis
# scale, exactly as Matplotlib draws them: polylines, markers, scatter offsets,
# segments, axis-aligned bars (rectangles stay rectangles) and anchored text.
_VERTEXWISE_KINDS = frozenset({"scatter", "line", "segments", "bar", "text"})


def _refuse_on_log_axis(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    return [
        f"{type(artist).__name__} on a log axis is not imported yet: curves, fills, "
        "meshes and images must be built in scaled space"
    ], {}


def _snapshot_axes(
    fig: Figure,
    ax: Axes,
    index: int,
    width: int,
    height: int,
) -> AxesSnapshot:
    from matplotlib.collections import (
        EventCollection,
        FillBetweenPolyCollection,
        LineCollection,
        PathCollection,
        PatchCollection,
        PolyCollection,
        PolyQuadMesh,
        QuadMesh,
        TriMesh,
    )
    from matplotlib.contour import QuadContourSet
    from matplotlib.image import AxesImage
    from matplotlib.tri import TriContourSet
    from matplotlib.lines import AxLine, Line2D
    from matplotlib.patches import (
        Arrow,
        Circle,
        Ellipse,
        FancyArrow,
        FancyBboxPatch,
        PathPatch,
        Polygon,
        Rectangle,
        RegularPolygon,
        StepPatch,
        Wedge,
    )
    from matplotlib.text import Text

    reasons = _axes_reasons(fig, ax)
    from .static_xform import StaticTransformError, _guide_artists, _patch_clipped
    from .static_xform import project_snapshot, static_frame

    frame = None
    if not reasons:
        try:
            frame = static_frame(ax)
        except StaticTransformError as error:
            reasons = [str(error)]
    from . import polar as _polar

    polar = _polar.polar_frame(ax) if not reasons and _polar.is_polar(ax) else None
    children = ax.get_children()
    # get_children() builds a new list; identity comparisons keep source objects.
    infrastructure = {id(a) for a in (ax.patch, ax.xaxis, ax.yaxis, *ax.spines.values())}
    # The axes legend becomes a guide record (extract_figure), not a data artist.
    infrastructure.add(id(ax.get_legend()))
    infrastructure.add(id(getattr(ax, "zaxis", None)))  # 3D axes only
    from .axes2 import secondary_axis_ids

    infrastructure |= secondary_axis_ids(ax)  # Guides (ARCH-AXES-2), not data artists.
    user_texts = {id(a) for a in ax.texts}
    infrastructure |= {id(a) for a in children if isinstance(a, Text) and id(a) not in user_texts}
    if frame is not None and frame.curved_guides:
        # Curved guides (geo spines, axisartist axis lines and grid) are recorded from
        # Matplotlib's own draw at compile time, not imported as data artists.
        infrastructure |= {id(a) for a in _guide_artists(ax, visible_only=False)}
    ordered = sorted((a for a in children if a is not ax.patch), key=lambda a: a.get_zorder())
    draw_rank = {id(a): rank for rank, a in enumerate(ordered)}

    artists = []
    for child_index, artist in enumerate(children):
        if not ax.get_visible() or id(artist) in infrastructure or not artist.get_visible():
            continue
        kind = type(artist).__name__
        data: dict[str, Any] = {}
        if type(artist) is PathCollection:
            extractor, success_kind = _scatter, "scatter"
        elif type(artist) is AxesImage:
            extractor, success_kind = _image, "image"
        elif type(artist) is Line2D:
            extractor, success_kind = _line, "line"
        elif type(artist) is AxLine:
            extractor, success_kind = _axline, "line"
        elif type(artist) in (LineCollection, EventCollection):
            extractor, success_kind = _segments, "segments"
        elif type(artist) in (Rectangle, PathPatch):
            extractor, success_kind = _with_fallback(_rectangle, "bar"), "bar"
        elif type(artist) is StepPatch and artist.get_fill():
            extractor, success_kind = _filled_steps, "steps-fill"
        elif type(artist) is FancyBboxPatch:
            extractor, success_kind = _patch, "patch"
        elif type(artist) is Polygon and artist.get_fill():
            extractor, success_kind = _with_fallback(_filled_steps, "steps-fill"), "steps-fill"
        elif type(artist) is StepPatch:
            extractor, success_kind = _outline, "outline"
        elif type(artist) is Polygon:
            extractor, success_kind = _with_fallback(_outline, "outline"), "outline"
        elif type(artist) in (Wedge, Circle, Ellipse, RegularPolygon, Arrow, FancyArrow):
            extractor, success_kind = _patch, "patch"
        elif type(artist) in (QuadMesh, PolyQuadMesh):
            extractor, success_kind = _quadmesh, "mesh"
        elif type(artist) is TriMesh:
            extractor, success_kind = _trimesh, "mesh"
        elif type(artist) is FillBetweenPolyCollection:
            extractor, success_kind = _band, "band"
        elif type(artist) in (QuadContourSet, TriContourSet):
            extractor, success_kind = (
                (_contour_filled, "contour-fill")
                if getattr(artist, "filled")
                else (_contour_lines, "contour")
            )
        elif type(artist) in (PolyCollection, PatchCollection):
            extractor, success_kind = _triangles, "triangles"
        elif id(artist) in user_texts:
            extractor, success_kind = _text_item, "text"
        else:
            extractor = None
        if polar is not None and extractor is not None:
            # ARCH-POLAR-1 P7: lines, scatters, bars and plain text keep their DATA rows.
            if type(artist) is Rectangle:
                extractor = _rectangle
            elif success_kind not in ("scatter", "line", "text"):
                extractor = None
        if not reasons and extractor is not None and not all(s.linear for s in _scales(ax)):
            if success_kind == "bar":
                extractor = _rectangle  # No general-patch fallback on a log axis.
            elif success_kind not in _VERTEXWISE_KINDS:
                extractor = _refuse_on_log_axis
        if reasons:
            own = ["axes is ineligible"]
        elif extractor is None and polar is not None:
            own = [f"{_polar.POLAR_FAMILY}: {kind} on a polar axes is unsupported"]
        elif extractor is None:
            own = [f"unsupported artist type: {kind}"]
        else:
            own = _effect_reasons(artist)
            if polar is not None and extractor is not _text_item:
                own += _polar.clip_reasons(artist, ax)
            elif extractor is not _text_item:  # Text checks its plot/panel clipping itself.
                clip = _clip_reasons(artist, ax)
                if (
                    frame is not None
                    and clip == ["custom clip path"]
                    and _patch_clipped(artist, ax)
                ):
                    clip = []  # Non-rectangular axes boundary: containment checked below.
                own += clip
            try:
                found, data = extractor(artist, ax)
            except Exception as error:  # Fail closed: the compiler rejects this artist.
                found, data = [f"extraction failed: {type(error).__name__}: {error}"], {}
            own += found
            success_kind = data.pop("_kind", success_kind)
            if data.get("stock_paint") is not None and (
                frame is not None or polar is not None or data.get("coordinate_mapping") is not None
            ):
                own.append("stock markers require primary Cartesian data")
            if data.get("infinite_line") is not None and (frame is not None or polar is not None):
                own.append("axline: requires a primary Cartesian axes")
            if frame is not None and not own:
                found, data = project_snapshot(ax, frame, artist, success_kind, data)
                own += found
            if polar is not None and not own:
                found, data = _polar_artist(ax, polar, artist, success_kind, data)
                own += found
            if success_kind == "patch" and own == ["clipping disabled"] and _inside_view(ax, data):
                own = []  # Unclipped but wholly inside the view: clipping changes nothing.
            if own:
                data = {}
            else:
                kind = success_kind
        if not own and getattr(artist, "colorbar", None) is not None:
            own, data = _colour_scaled(artist, kind, data)
            if own:
                data = {}
                kind = type(artist).__name__
        artists.append(
            ArtistSnapshot(
                id=f"artist:{index}:{child_index}",
                source_index=child_index,
                kind=kind,
                zorder=float(artist.get_zorder()),
                draw_index=draw_rank[id(artist)],
                eligible=not own,
                reasons=tuple(own),
                **data,
            )
        )

    box = ax.bbox
    if ax.get_aspect() != "auto" or ax.get_box_aspect() is not None:
        # A fixed data or box aspect shrinks the drawn box. Allocate the original slot.
        box = ax.get_position(original=True).transformed(_root_figure(ax).transFigure)
    x0, x1 = (float(v) for v in ax.get_xlim())
    y0, y1 = (float(v) for v in ax.get_ylim())
    if frame is not None:
        (x0, x1), (y0, y1) = frame.x_range, frame.y_range
    from .date_ticks import automatic_calendar_origin

    return AxesSnapshot(
        calendar_origins=(automatic_calendar_origin(ax.xaxis), automatic_calendar_origin(ax.yaxis)),
        id=f"axes:{index}",
        source_index=index,
        # Agg flips y about the integer canvas height.
        bounds=(
            float(box.x0 / width),
            float((height - box.y1) / height),
            float(box.width / width),
            float(box.height / height),
        ),
        xlim=(x0, x1),
        ylim=(y0, y1),
        x_scale=LINEAR_SCALE if frame is not None else axis_scale(ax.xaxis) or LINEAR_SCALE,
        y_scale=LINEAR_SCALE if frame is not None else axis_scale(ax.yaxis) or LINEAR_SCALE,
        static=frame,
        polar=polar,
        artists=tuple(artists),
        eligible=not reasons,
        reasons=tuple(reasons),
        grid=_grid_cell(ax),
        grid_levels=_grid_levels(ax),
        guide_draw_index={
            name: draw_rank[id(artist)]
            for name, artist in (("x", ax.xaxis), ("y", ax.yaxis), ("legend", ax.get_legend()))
            if artist is not None and id(artist) in draw_rank
        },
    )


def _polar_artist(
    ax: Axes, frame: Any, artist: Any, kind: str, data: dict[str, Any]
) -> tuple[list[str], dict[str, Any]]:
    """ARCH-POLAR-1 P7: polar checks and the curved-fill subdivision of one artist.

    Positions stay in DATA ``(theta, r)``. A bar whose path Matplotlib curves
    (``_interpolation_steps > 1``) gets its fill subdivided along the angle (``CHORD``
    triangles) and keeps its corner loop as the edge (attached ``DATA``).
    """
    from . import polar as _polar

    if data.get("invisible"):
        return [], data
    steps = _polar.interpolation_steps(artist) if kind in ("line", "bar") else 1
    data = {**data, "interpolation_steps": steps}
    origin = frame.r_range[0] if frame.r_origin is None else frame.r_origin
    if kind == "bar":
        corners = None
        if data.get("positions") is not None:
            corners = np.asarray(data["positions"], dtype=np.float64)[[0, 1, 2, 5]]
        elif data.get("outline") is not None:
            corners = np.asarray(data["outline"], dtype=np.float64)
        if corners is not None and np.any(corners[:, 1] < origin):
            # Matplotlib turns such vertices into NaN and drops part of the patch.
            return [f"{_polar.POLAR_FAMILY}: a bar reaching below the radius origin"], {}
        if steps > 1 and data.get("positions") is not None:
            triangles = _polar.subdivided_strip(np.asarray(corners, dtype=np.float64))
            colour = np.asarray(data["colors"], dtype=np.float64)[0]
            data["positions"] = _frozen(triangles, np.float64)
            data["colors"] = _frozen(np.tile(colour, (len(triangles), 1)), np.float64)
        if data.get("outline") is not None:
            data["outline_extent"] = _polar.UNBOUNDED_EXTENT
    if kind == "text":
        if data["text"].get("unclipped_box_px") is not None:
            return [f"{_polar.POLAR_CLIP}: text extends outside the polar axes box"], {}
        box = artist.get_window_extent(getattr(ax.figure.canvas, "get_renderer")())
        corners = ax.transData.inverted().transform(
            [(box.x0, box.y0), (box.x1, box.y0), (box.x1, box.y1), (box.x0, box.y1)]
        )
        if not np.all(_polar.region_contains(frame, corners[:, 0], corners[:, 1])):
            # GSP clips polar text to the drawn region; Matplotlib does not clip it.
            return [f"{_polar.POLAR_CLIP}: text extends outside the polar region"], {}
    return [], data


def _root_figure(ax: Axes) -> Figure:
    figure = ax.get_figure(root=True)
    if figure is None:
        raise ValueError("detached axes")
    return figure


def _grid_cell(ax: Axes) -> tuple[Any, ...] | None:
    """The axes' cell span in a top-level ``GridSpec`` with its cell edges, if any."""
    from matplotlib.gridspec import GridSpec

    spec = ax.get_subplotspec()
    if spec is None or type(spec.get_gridspec()) is not GridSpec:
        return None  # add_axes, nested grids (e.g. gridspec colorbars): geometric check.
    return _cell_record(spec, _root_figure(ax))


def _grid_levels(ax: Axes) -> tuple[tuple[Any, ...], ...] | None:
    """The axes' cell record in every GridSpec from the top-level one down to its own.

    A ``GridSpecFromSubplotSpec`` divides one cell (``SubplotSpec``) of its parent
    GridSpec; the walk follows those parents up to a stock top-level ``GridSpec`` of
    the root figure. None for ``add_axes``, other GridSpec types and subfigures.
    """
    from matplotlib.gridspec import GridSpec, GridSpecFromSubplotSpec

    spec = ax.get_subplotspec()
    figure = _root_figure(ax)
    levels = []
    while spec is not None:
        grid = spec.get_gridspec()
        levels.append(_cell_record(spec, figure))
        if type(grid) is GridSpec:
            if grid.figure not in (None, figure):
                return None  # A subfigure's GridSpec: positions are not figure fractions.
            return tuple(reversed(levels))
        if type(grid) is not GridSpecFromSubplotSpec:
            return None
        # Matplotlib has no public accessor for the parent cell of a nested GridSpec.
        spec = getattr(grid, "_subplot_spec", None)
    return None


def _cell_record(spec: Any, figure: Figure) -> tuple[Any, ...]:
    """(grid key, (r0, r1), (c0, c1), column (left, right) edges, row (top, bottom)
    edges) of ``spec`` in its GridSpec, edges as top-origin figure fractions."""
    grid = spec.get_gridspec()
    bottoms, tops, lefts, rights = grid.get_grid_positions(figure)
    rows, columns = spec.rowspan, spec.colspan
    return (
        id(grid),
        (rows.start, rows.stop - 1),
        (columns.start, columns.stop - 1),
        tuple((float(a), float(b)) for a, b in zip(lefts, rights)),
        tuple((1 - float(t), 1 - float(b)) for t, b in zip(tops, bottoms)),
    )


def _colour_scaled(
    artist: Any, kind: str, data: dict[str, Any]
) -> tuple[list[str], dict[str, Any]]:
    """Bind a supported scalar mappable to its colorbar's GSP colour scale."""
    from .colorbars import (
        check_scalar_mapping,
        colorbar_reasons,
        mesh_scalar_values,
        scalar_values,
        scale_reasons,
    )

    reasons = colorbar_reasons(artist.colorbar)
    if kind not in ("scatter", "image", "segments", "mesh", "triangles", "contour-fill"):
        return [*reasons, f"colorbars for {kind} artists are unsupported"], data
    if kind == "scatter" and data.get("marker") is not None:
        reasons.append("colour-scaled scatters must use disc markers")
    found, scale = scale_reasons(artist)
    reasons += found
    count = None  # Images: 2D values.
    if kind == "scatter":
        count = len(data["positions"])
    elif kind == "segments":
        count = len(data["path_lengths"])
    if not reasons and scale is not None and artist.colorbar.boundaries is not None:
        guide_values = np.asarray(artist.colorbar._values)
        reasons += check_scalar_mapping(artist, guide_values, scale, source=guide_values)
    extra = {"baked_scalar": False} if kind == "segments" else {}
    if kind == "image" and scale is not None and np.ma.is_masked(artist.get_array()):
        from gsp.protocol import ScalarInvalidReason
        from gsp.protocol.color_mapping import map_scalar_values

        source = artist.get_array()
        raw = np.asarray(np.ma.getdata(source))
        if raw.ndim != 2 or raw.dtype.kind not in "fiub":
            return [*reasons, "masked color image requires real scalar texels"], data
        finite = np.isfinite(raw)
        valid = finite & ~np.ma.getmaskarray(source)
        codes = np.where(
            valid,
            ScalarInvalidReason.VALID,
            np.where(finite, ScalarInvalidReason.MASKED, ScalarInvalidReason.NONFINITE),
        ).astype(np.uint8)
        values = np.where(finite, raw, 0).astype(np.float64)
        found = check_scalar_mapping(artist, values, scale, valid)
        mapped = map_scalar_values(values, scale, valid=valid, invalid_reasons=codes)
        if not np.allclose(mapped, data["image"] / 255, rtol=0, atol=1 / 255 + 1e-12):
            found.append("masked image colors differ from source")
        extra.update(
            scalar_valid=_frozen(valid, np.bool_), invalid_reasons=_frozen(codes, np.uint8)
        )
    elif kind == "contour-fill":
        from gsp.protocol.color_mapping import map_scalar_values

        if reasons:
            return reasons, data
        assert scale is not None
        representatives = data["contour_values"]
        if not np.allclose(
            map_scalar_values(representatives, scale), artist.get_facecolor(), rtol=0, atol=1 / 255
        ):
            return ["contour representatives differ from source face colors"], data
        values = np.repeat(representatives, data["contour_interval_lengths"])
    elif kind in ("mesh", "triangles"):
        if reasons:
            return reasons, data
        assert scale is not None
        found, values = mesh_scalar_values(artist, data, scale)
        if not found and type(artist).__name__ in ("QuadMesh", "PolyQuadMesh"):
            # Scalar QuadMesh emits the two halves of each visible cell in row-major order.
            # TriMesh and PolyCollection do not retain the same source address space.
            extra["source_cell_ids"] = _frozen(np.repeat(np.arange(len(values) // 6), 2), np.int64)
    else:
        found, values = scalar_values(artist, count)
        if not found and scale is not None:
            found = check_scalar_mapping(artist, values, scale)
    reasons += found
    outlined = kind == "scatter" and data.get("marker_stroke_color") is not None
    if not found and (kind == "segments" or outlined):
        # A scale must reproduce the painted slot, independent of any explicit edge colour.
        mapped = np.asarray(artist.to_rgba(values), dtype=np.float64).reshape(-1, 4)
        if not np.allclose(mapped, data["colors"], atol=0.5 / 255):
            slot = "scatter faces" if outlined else "segment colours"
            reasons.append(f"{slot} are not the colour mapping of their scalar values")
    if reasons:
        return reasons, data
    return [], {
        **data,
        **extra,
        "scalar_values": _frozen(values, np.float64),
        "color_scale": scale,
    }


def _with_legend(fig: Figure, ax: Axes, snapshot: AxesSnapshot) -> AxesSnapshot:
    from .legends import legend_record

    legend = ax.get_legend()
    if legend is None or not snapshot.eligible:
        return snapshot
    children = ax.get_children()
    ids = {id(child): f"artist:{snapshot.source_index}:{i}" for i, child in enumerate(children)}
    try:
        reasons, record = legend_record(legend, ax, fig, ids)
        # guide.legend.v1 paints in the overlay phase. Equal zorders keep the
        # axes child order, with the legend after the plotted artists.
        if record is not None and any(a.zorder > legend.get_zorder() for a in snapshot.artists):
            reasons.append("legend below a plotted artist is unsupported by the overlay guide")
    except Exception as error:  # Fail closed: the compiler rejects this axes.
        reasons, record = [f"legend extraction failed: {type(error).__name__}: {error}"], None
    if reasons:
        return replace(
            snapshot,
            eligible=False,
            reasons=(*snapshot.reasons, *(f"legend: {reason}" for reason in reasons)),
        )
    # The analysis maps the legend artist itself to its guide.
    assert record is not None
    return replace(snapshot, legend={**record, "artist_id": ids[id(legend)]})


def extract_figure(fig: Figure) -> FigureSnapshot:
    """Copy a figure's 2D state into detached records.

    The caller must already have resolved layout and scalar mappings with an Agg
    draw or the qualified public ``Figure.draw_without_rendering()`` path, on the
    figure's owning thread. This function neither draws nor mutates ``fig``.
    """
    from matplotlib.figure import Figure

    if not isinstance(fig, Figure):
        raise TypeError("extract_figure requires a top-level matplotlib Figure")
    from .colorbars import colorbar_axes, colorbar_record

    width, height = int(fig.bbox.width), int(fig.bbox.height)
    colorbars = colorbar_axes(fig)
    axes = []
    for index, ax in enumerate(fig.axes):
        if id(ax) in colorbars:
            continue  # Becomes a guide of its mappable's panel, not a panel.
        snapshot = _snapshot_axes(fig, ax, index, width, height)
        linked = [
            (child_index, getattr(child, "colorbar"))
            for child_index, child in enumerate(ax.get_children())
            if getattr(child, "colorbar", None) is not None
        ]
        if len(linked) > 1:
            snapshot = replace(
                snapshot,
                eligible=False,
                reasons=(*snapshot.reasons, "more than one colorbar per axes"),
            )
        elif linked:
            child_index, colorbar = linked[0]
            snapshot = replace(
                snapshot,
                colorbar={
                    **colorbar_record(colorbar),
                    "artist_id": f"artist:{index}:{child_index}",
                },
            )
        snapshot = _with_legend(fig, ax, snapshot)
        axes.append(snapshot)
    return FigureSnapshot(
        width_px=width,
        height_px=height,
        dpi=float(fig.dpi),
        axes=tuple(axes),
    )
