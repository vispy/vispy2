"""ARCH-XFORM-1 X5: static producer fallback for transforms outside the named registry.

Provenance: independent implementation for the VisPy2 Matplotlib bridge, following
ARCH-XFORM-1 section F, its X5 stage and the F-21 amendment.

Applies to Matplotlib's ``FuncScale`` (``function``) and ``FuncScaleLog`` (``functionlog``)
scales on stock rectilinear axes, registered non-polar 2D projections (Matplotlib's geo
projections, user-registered projections, Cartopy axes when installed), ``axisartist`` axes
with a ``GridHelperCurveLinear`` grid, and secondary axes whose functions are not a
registry converter chain.

Rules (each is tested):

- **Geometry.** Data artists keep their source rows. Their DATA vertices go through
  Matplotlib's own ``ax.transData.transform_path_non_affine`` (points through
  ``transform_non_affine``) in float64, which includes the transform's own curve
  interpolation. The panel becomes a plain linear ``View2D`` over that projected plane; its
  ranges are where the remaining affine part (``transData.get_affine()``, required to be
  axis-aligned) puts the axes box. Only declared artist families are mapped; others are
  refused by name. This is the one place where the producer sends pre-transformed
  positions, and the outcome record declares it.
- **Ticks and grid.** Taken from Matplotlib's drawn axis at import and sent as explicit
  ticks (rectilinear axes) or as ordinary DATA paths and text recorded from Matplotlib's
  own draw (curved guides). They never regenerate.
- **Navigation.** Only what ``ax.can_pan()`` / ``ax.can_zoom()`` allow, acting on the
  projected plane, where Matplotlib's own pan acts for such axes.
- **Read-out.** Source coordinates under the cursor need Python: ``InverseStatus.UNSUPPORTED``.
  Item ids stay exact (source rows).
- **Label.** Outcome adaptation ``transform.producer_static.v1`` with the transform name;
  never counted as live native support. Polar is its own named registry entry (P7,
  ``polar``), never a static panel.

Importing this module does not import Matplotlib.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any
from collections.abc import Callable

import numpy as np
import numpy.typing as npt

STATIC_ADAPTATION = "transform.producer_static.v1"

# Stable refusal codes (``SemanticImportError`` message prefix ``code: detail``).
STATIC_AFFINE = "mpl.transform.static.affine.unsupported"
STATIC_FAMILY = "mpl.transform.static.family.unsupported"
STATIC_CLIP = "mpl.transform.static.clip.unsupported"
STATIC_UNDEFINED = "mpl.transform.static.undefined.unsupported"
STATIC_GUIDE = "mpl.transform.static.guide.unsupported"
STATIC_NAVIGATION = "mpl.transform.static.navigation.unsupported"
STATIC_SYNC = "mpl.transform.static.sync.unsupported"

# The GSP contract the native host would need to honour a static panel's navigation rule
# (no controller, or pan without zoom); reported as a dependency, never emulated.
NAVIGATION_POLICY_DEPENDENCY = (
    "a GSP per-View2D navigation policy (pan allowed, zoom allowed) honoured by the "
    "adapter's interactive controllers"
)

_ROTATION_TOLERANCE = 1e-9
_CLIP_TOLERANCE_PX = 1.0


class StaticTransformError(ValueError):
    """A static-fallback refusal with a stable code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code


@dataclass(frozen=True, slots=True)
class StaticFrame:
    """Detached description of one static panel (no Matplotlib references).

    ``affine`` maps the projected plane to source display pixels (row-major 3x3);
    ``x_range``/``y_range`` are the projected limits of the axes box; ``separable`` is
    True when each axis transforms independently (function scales), so axis-aligned
    rectangles stay rectangles; ``curved_guides`` is True when the guides are recorded as
    paths and text instead of native axis guides.
    """

    transform: str
    x_range: tuple[float, float]
    y_range: tuple[float, float]
    affine: tuple[tuple[float, float, float], ...]
    pan: bool
    zoom: bool
    separable: bool
    curved_guides: bool
    fixed_aspect: float | None = None


@dataclass(frozen=True, slots=True)
class StaticTransformAdaptation:
    """Outcome record of a static panel or guide (``transform.producer_static.v1``).

    ``projected`` is True when the panel's positions are Matplotlib-projected (a static
    panel); it is False for a static secondary guide over an ordinary linear parent,
    whose own data stays live and exactly readable.
    """

    source_id: str
    view_id: str
    transform: str
    pan: bool
    zoom: bool
    projected: bool = True
    adaptation: str = STATIC_ADAPTATION
    live_native: bool = False

    @property
    def readout(self) -> str:
        """GSP inverse status of the panel's source coordinates under the cursor."""
        from gsp.protocol import InverseStatus

        return str((InverseStatus.UNSUPPORTED if self.projected else InverseStatus.EXACT).value)

    def message(self) -> str:
        if not self.projected:
            return (
                f"{self.adaptation} {self.transform}: Matplotlib's drawn secondary ticks are "
                "frozen at their parent positions with its labels (the function is never "
                "evaluated again); the parent panel stays live; never counted as live native "
                "support."
            )
        allowed = [n for n, ok in (("pan", self.pan), ("zoom", self.zoom)) if ok]
        nav = " and ".join(allowed) if allowed else "no navigation"
        return (
            f"{self.adaptation} {self.transform}: Matplotlib evaluated the transform at import "
            "(float64, its own curve interpolation); the panel shows that projected plane "
            f"linearly with frozen ticks, {nav} as Matplotlib allows, exact item ids and no "
            "source read-out (inverse unsupported); never counted as live native support."
        )


@dataclass(frozen=True, slots=True)
class SourceReadout:
    """Cursor read-out of one panel: source coordinates only when an exact inverse exists."""

    status: str  # gsp.protocol.InverseStatus value
    source: tuple[float, float] | None
    view: tuple[float, float]
    transform: str | None = None


def static_readout(adaptation: StaticTransformAdaptation | None, view_xy: Any) -> SourceReadout:
    """The source read-out at a View2D position; never fabricated for a static panel.

    A projected panel reports ``UNSUPPORTED`` with no source coordinates: Matplotlib's
    inverse is not evaluated without Python. A linear panel (no adaptation, or only a
    static secondary guide) reads its source coordinates exactly.
    """
    from gsp.protocol import InverseStatus

    view = (float(view_xy[0]), float(view_xy[1]))
    if not all(math.isfinite(v) for v in view):
        raise ValueError("read-out position must be finite")
    if adaptation is None or not adaptation.projected:
        return SourceReadout(InverseStatus.EXACT.value, view, view)
    return SourceReadout(InverseStatus.UNSUPPORTED.value, None, view, adaptation.transform)


# ---------------------------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------------------------


def _function_scale_name(axis: Any) -> str | None:
    from matplotlib.scale import FuncScale, FuncScaleLog

    scale = getattr(axis, "_scale", None)
    if type(scale) is FuncScaleLog:
        return "scale:functionlog"
    if type(scale) is FuncScale:
        return "scale:function"
    return None


def _curvilinear_axisartist(ax: Any) -> bool:
    try:
        from importlib import import_module

        ArtistAxes = import_module("mpl_toolkits.axisartist.axislines").Axes
        GridHelperCurveLinear = import_module(
            "mpl_toolkits.axisartist.grid_helper_curvelinear"
        ).GridHelperCurveLinear
    except ImportError:  # pragma: no cover - ships with Matplotlib
        return False
    return (
        isinstance(ax, ArtistAxes)
        and type(ax).__name__ == "Axes"
        and type(ax.get_grid_helper()) is GridHelperCurveLinear
    )


def _cartopy_name(ax: Any) -> str | None:
    import sys

    if "cartopy" not in sys.modules:  # Never import Cartopy; only recognise its axes.
        return None
    geoaxes = sys.modules.get("cartopy.mpl.geoaxes")
    if geoaxes is not None and isinstance(ax, geoaxes.GeoAxes):
        return f"projection:cartopy:{type(ax.projection).__name__}"
    return None


def static_transform_name(ax: Any) -> str | None:
    """The static transform name of a source axes, or None when it is not a static case.

    Polar is not static: it is the named registry entry of the polar plan (P7).
    """
    from matplotlib.axes import Axes
    from matplotlib.projections import get_projection_names

    if ax.name in ("polar", "3d"):
        return None
    if type(ax) is Axes and ax.name == "rectilinear":
        names = [n for n in (_function_scale_name(ax.xaxis), _function_scale_name(ax.yaxis)) if n]
        if not names:
            return None
        axes = [a for a, axis in (("x", ax.xaxis), ("y", ax.yaxis)) if _function_scale_name(axis)]
        return "+".join(f"{a}:{n}" for a, n in zip(axes, names))
    if _curvilinear_axisartist(ax):
        return "axisartist:curvilinear"
    cartopy = _cartopy_name(ax)
    if cartopy is not None:
        return cartopy
    if type(ax) is not Axes and ax.name in get_projection_names() and ax.name != "rectilinear":
        return f"projection:{ax.name}"
    return None


def _affine(ax: Any) -> npt.NDArray[np.float64]:
    matrix = np.asarray(ax.transData.get_affine().get_matrix(), dtype=np.float64)
    if (
        abs(matrix[0, 1]) > _ROTATION_TOLERANCE * abs(matrix[0, 0])
        or abs(matrix[1, 0]) > _ROTATION_TOLERANCE * abs(matrix[1, 1])
        or matrix[0, 0] == 0.0
        or matrix[1, 1] == 0.0
    ):
        raise StaticTransformError(
            STATIC_AFFINE,
            "the affine part of the data transform rotates or shears the projected plane; "
            "a linear View2D cannot show it",
        )
    return matrix


def static_frame(ax: Any) -> StaticFrame | None:
    """Detached static description of ``ax`` after a draw, or None when not static."""
    name = static_transform_name(ax)
    if name is None:
        return None
    matrix = _affine(ax)
    box = ax.bbox
    sx, tx, sy, ty = matrix[0, 0], matrix[0, 2], matrix[1, 1], matrix[1, 2]
    x_range = ((box.x0 - tx) / sx, (box.x1 - tx) / sx)
    y_range = ((box.y0 - ty) / sy, (box.y1 - ty) / sy)
    if not all(math.isfinite(v) for v in (*x_range, *y_range)):
        raise StaticTransformError(
            STATIC_UNDEFINED, f"{name}: the projected axes box is not finite"
        )
    fixed = None if ax.get_aspect() == "auto" else abs(sy / sx)
    rectilinear = name.startswith(("x:", "y:"))
    return StaticFrame(
        transform=name,
        x_range=(float(x_range[0]), float(x_range[1])),
        y_range=(float(y_range[0]), float(y_range[1])),
        affine=tuple((float(row[0]), float(row[1]), float(row[2])) for row in matrix),
        pan=bool(ax.can_pan()),
        zoom=bool(ax.can_zoom()),
        separable=rectilinear,
        curved_guides=not rectilinear,
        fixed_aspect=fixed,
    )


# ---------------------------------------------------------------------------------------------
# Geometry: Matplotlib's own non-affine transform, float64
# ---------------------------------------------------------------------------------------------


def project_points(ax: Any, points: Any) -> npt.NDArray[np.float64]:
    """DATA points through ``transData.transform_non_affine`` (float64)."""
    xy = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if ax.transData.is_affine:
        return xy.copy()
    with np.errstate(all="ignore"):
        return np.asarray(ax.transData.transform_non_affine(xy), dtype=np.float64).reshape(-1, 2)


def project_runs(
    ax: Any, positions: Any, lengths: tuple[int, ...], steps: int = 1
) -> tuple[npt.NDArray[np.float64], tuple[int, ...]]:
    """Polyline runs through ``transData.transform_path_non_affine`` (with its interpolation)."""
    from matplotlib.path import Path

    xy = np.asarray(positions, dtype=np.float64).reshape(-1, 2)
    starts = np.concatenate([[0], np.cumsum(lengths)]).astype(int)
    out, out_lengths = [], []
    for a, b in zip(starts[:-1], starts[1:]):
        run = xy[a:b]
        if ax.transData.is_affine:
            projected = run.copy()
        else:
            with np.errstate(all="ignore"):
                path = ax.transData.transform_path_non_affine(
                    Path(run, _interpolation_steps=max(int(steps), 1))
                )
            projected = np.asarray(path.vertices, dtype=np.float64).reshape(-1, 2)
        out.append(projected)
        out_lengths.append(len(projected))
    if not out:
        return np.empty((0, 2)), ()
    return np.concatenate(out), tuple(out_lengths)


def _require_finite(values: Any, what: str) -> None:
    if values is not None and not np.isfinite(np.asarray(values, dtype=np.float64)).all():
        raise StaticTransformError(
            STATIC_UNDEFINED,
            f"{what}: Matplotlib's transform is undefined for some vertices (non-finite "
            "projected positions)",
        )


def _inside_patch(ax: Any, points: Any) -> bool:
    """Display-space containment in the axes patch, with a one-pixel boundary tolerance."""
    path = ax.patch.get_path()
    transform = ax.patch.get_transform()
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if not len(pts):
        return True
    display = transform.transform_path(path)
    inside = display.contains_points(pts, radius=_CLIP_TOLERANCE_PX) | display.contains_points(
        pts, radius=-_CLIP_TOLERANCE_PX
    )
    return bool(inside.all())


def _patch_clipped(artist: Any, ax: Any) -> bool:
    """True when ``artist`` is clipped by the (non-rectangular) axes patch."""
    clip = artist.get_clip_path()
    return clip is not None and getattr(clip, "_patch", None) is ax.patch


_PATH_KINDS = ("line", "segments", "contour", "outline")


def project_snapshot(
    ax: Any, frame: StaticFrame, artist: Any, kind: str, data: dict[str, Any]
) -> tuple[list[str], dict[str, Any]]:
    """Map one extracted artist's DATA payload into the projected plane, or refuse it."""
    if data.get("text") is not None and data["text"].get("coordinate_space") == "axes":
        return [], data  # Axes-fraction text never goes through transData.
    out = dict(data)
    affine = np.asarray(frame.affine)
    try:
        if kind in _PATH_KINDS:
            if out.get("positions") is not None:
                steps = (
                    int(getattr(artist.get_path(), "_interpolation_steps", 1))
                    if hasattr(artist, "get_path")
                    else 1
                )
                positions, lengths = project_runs(
                    ax, out["positions"], tuple(out["path_lengths"]), steps
                )
                _require_finite(positions, artist.__class__.__name__)
                out["positions"], out["path_lengths"] = positions, lengths
            if out.get("marker_positions") is not None:
                markers = project_points(ax, out["marker_positions"])
                _require_finite(markers, "markers")
                out["marker_positions"] = markers
            if kind == "outline" and out.get("outline") is not None:
                return [f"{kind} edges on a static transform panel are not imported"], {}
        elif kind in ("scatter", "text"):
            positions = project_points(ax, out["positions"])
            _require_finite(positions, kind)
            out["positions"] = positions
        elif kind == "bar" and frame.separable:
            # Separable monotone axis functions map axis-aligned rectangles to rectangles.
            out["positions"] = project_points(ax, out["positions"])
            if out.get("outline") is not None:
                out["outline"] = project_points(ax, out["outline"])
            if out.get("outline_extent") is not None:
                x0, y0, x1, y1 = out["outline_extent"]
                corners = project_points(ax, [(x0, y0), (x1, y1)])
                out["outline_extent"] = (
                    float(corners[:, 0].min()),
                    float(corners[:, 1].min()),
                    float(corners[:, 0].max()),
                    float(corners[:, 1].max()),
                )
            for key in ("positions", "outline"):
                _require_finite(out.get(key), "bar")
        else:
            return [
                f"{STATIC_FAMILY}: {kind} artists on a static ({frame.transform}) panel are not "
                "imported: only lines, segments, contour lines, scatter markers, text and "
                "(on function scales) rectangles have exact projected geometry in X5 v1"
            ], {}
    except StaticTransformError as error:
        return [str(error)], {}
    if frame.curved_guides and _patch_clipped(artist, ax):
        for key in ("positions", "marker_positions"):
            values = out.get(key)
            if values is not None and len(values):
                display = np.asarray(values) @ affine[:2, :2].T + affine[:2, 2]
                if not _inside_patch(ax, display):
                    return [
                        f"{STATIC_CLIP}: the artist reaches outside the non-rectangular axes "
                        "boundary that clips it in Matplotlib"
                    ], {}
    return _finish_projected(ax, frame, data, out)


def _finish_projected(
    ax: Any, frame: StaticFrame, source: dict[str, Any], out: dict[str, Any]
) -> tuple[list[str], dict[str, Any]]:
    """Freeze projected arrays and check their float32 precision in the projected view."""
    from ._arrays import _frozen
    from ._arrays import MAX_PROJECTION_ERROR_PX, float32_projection_error_px

    pixels = (float(ax.bbox.width), float(ax.bbox.height))
    ranges = (frame.x_range, frame.y_range)
    for key in ("positions", "marker_positions", "outline"):
        values = out.get(key)
        if values is None or values is source.get(key):
            continue
        array = np.asarray(values, dtype=np.float64)
        if array.ndim != 2 or array.shape[1] != 2:
            continue
        if len(array):
            for i in (0, 1):
                error = float32_projection_error_px(
                    ranges[i], pixels[i], float(array[:, i].min()), float(array[:, i].max())
                )
                if error > MAX_PROJECTION_ERROR_PX:
                    return [
                        f"{STATIC_UNDEFINED}: projected {key} exceed float32 precision in the "
                        "projected view"
                    ], {}
        out[key] = _frozen(array, np.float64)
    return [], out


# ---------------------------------------------------------------------------------------------
# Ticks: frozen at import
# ---------------------------------------------------------------------------------------------

_SUPERSCRIPT = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


def _decade_label(text: str) -> str | None:
    """``$\\mathdefault{B^{N}}$`` as ``B`` + superscript ``N`` (approved U-05 decades)."""
    import re

    found = re.fullmatch(r"\$\\mathdefault\{(\d+(?:\.\d+)?)\^\{(-?\d+)\}\}\$", text)
    if found is None:
        return None
    return found.group(1) + found.group(2).translate(_SUPERSCRIPT)


def plain_number_label(text: str) -> str | None:
    """``$\\mathdefault{-1.5}$`` (optionally ``^{\\circ}``) as the plain text Matplotlib draws.

    ``\\mathdefault`` digits use the regular text font; mathtext draws ``-`` as U+2212.
    Anything else stays math (None).
    """
    import re

    found = re.fullmatch(r"\$\\mathdefault\{([-+\u2212]?[0-9.,]+)(\^\{\\circ\})?\}\$", text)
    if found is None:
        return None
    return found.group(1).replace("-", "\u2212") + ("\u00b0" if found.group(2) else "")


def drawn_ticks(axis: Any) -> list[Any]:
    """The major ticks Matplotlib draws for ``axis`` at its current view (no state change)."""
    return list(axis._update_ticks())  # noqa: SLF001 - Matplotlib 3.11 draw-time tick list


def static_tick_values(ax: Any, axis: Any, locations: Any) -> npt.NDArray[np.float64]:
    """Projected positions of DATA tick ``locations`` along a separable rectilinear axis."""
    locations = np.asarray(locations, dtype=np.float64)
    if axis is ax.xaxis:
        y = np.full(len(locations), float(np.mean(ax.get_ylim())))
        return project_points(ax, np.column_stack([locations, y]))[:, 0]
    x = np.full(len(locations), float(np.mean(ax.get_xlim())))
    return project_points(ax, np.column_stack([x, locations]))[:, 1]


def static_tick_spec(ax: Any, axis: Any, context: str) -> tuple[Any, int]:
    """Explicit frozen ticks of a static rectilinear axis, and the number of labels converted.

    Positions are Matplotlib's drawn major ticks through its own transform; labels are the
    strings its tick labels draw (plain readings; base-power decades as Unicode superscripts,
    the approved U-05 form; other math labels refused). Visible minor ticks become explicit
    minor positions.
    """
    from gsp.protocol import MinorTickSpec, TickSpec, TickSpecKind
    from matplotlib.ticker import NullLocator

    from .mathtext import plain_tick_labels

    ticks = drawn_ticks(axis)
    if not ticks:
        return TickSpec(kind=TickSpecKind.NONE, target_count=None), 0
    locations = [float(t.get_loc()) for t in ticks]
    texts, artists, converted = [], [], 0
    for tick in ticks:
        label = tick.label1 if tick.label1.get_visible() else tick.label2
        value = str(label.get_text()) if label.get_visible() else ""
        decade = _decade_label(value) if label.get_parse_math() else None
        if decade is not None:
            converted += 1
            value = decade
        texts.append(value)
        artists.append(label)
    plain = [t for t, a in zip(texts, artists) if not _decade_label(str(a.get_text()))]
    plain_artists = [a for a in artists if not _decade_label(str(a.get_text()))]
    if plain:
        normalized = iter(plain_tick_labels(tuple(plain), plain_artists, context))
        texts = [
            t if _decade_label(str(a.get_text())) else next(normalized)
            for t, a in zip(texts, artists)
        ]
    values = static_tick_values(ax, axis, locations)
    _require_finite(values, f"{context}: ticks")
    minor = None
    if type(axis.get_minor_locator()) is not NullLocator:
        view = sorted(float(v) for v in axis.get_view_interval())
        locs = [float(v) for v in axis.get_minorticklocs() if view[0] <= float(v) <= view[1]]
        if locs:
            minor_values = static_tick_values(ax, axis, locs)
            _require_finite(minor_values, f"{context}: minor ticks")
            minor = MinorTickSpec.explicit(tuple(float(v) for v in minor_values))
    spec = TickSpec(
        kind=TickSpecKind.EXPLICIT,
        explicit_values=tuple(float(v) for v in values),
        explicit_labels=tuple(texts),
        target_count=None,
        minor=minor,
    )
    return spec, converted


def _identity_converter() -> Any:
    from gsp.protocol.axis_converters import AxisConverter, ConverterStep, ConverterStepKind

    return AxisConverter((ConverterStep(ConverterStepKind.AFFINE, (1.0, 0.0)),))


# F-21 carrier: explicit secondary ticks at parent positions (tick t sits at parent value t).
STATIC_SECONDARY_CARRIER = _identity_converter()


def static_secondary_ticks(ax: Any, sec: Any, dimension_x: bool, context: str) -> Any:
    """F-21: explicit parent positions and labels of a secondary axis Matplotlib drew.

    Each secondary tick goes through the secondary's own data transform to display pixels
    and back through the parent's inverse data transform, both Matplotlib's, in float64.
    """
    from gsp.protocol import MinorTickSpec, TickSpec, TickSpecKind
    from matplotlib.ticker import NullLocator

    from .mathtext import plain_tick_labels

    axis = sec.xaxis if dimension_x else sec.yaxis
    ticks = drawn_ticks(axis)
    if not ticks:
        return TickSpec(kind=TickSpecKind.NONE, target_count=None)

    def to_parent(values: list[float]) -> npt.NDArray[np.float64]:
        index = 0 if dimension_x else 1
        points = np.zeros((len(values), 2), dtype=np.float64)
        points[:, index] = values
        other = sec.get_ylim() if dimension_x else sec.get_xlim()
        points[:, 1 - index] = float(np.mean(other))
        display = sec.transData.transform(points)
        return np.asarray(ax.transData.inverted().transform(display), dtype=np.float64)[:, index]

    labels = [t.label2 if t.label2.get_visible() else t.label1 for t in ticks]
    texts = plain_tick_labels(
        tuple(str(a.get_text()) if a.get_visible() else "" for a in labels), labels, context
    )
    values = to_parent([float(t.get_loc()) for t in ticks])
    _require_finite(values, f"{context}: secondary ticks")
    minor = None
    if type(axis.get_minor_locator()) is not NullLocator:
        lo, hi = sorted(float(v) for v in axis.get_view_interval())
        locs = [float(v) for v in axis.get_minorticklocs() if lo <= float(v) <= hi]
        if locs:
            minor_values = to_parent(locs)
            _require_finite(minor_values, f"{context}: secondary minor ticks")
            minor = MinorTickSpec.explicit(tuple(float(v) for v in minor_values))
    return TickSpec(
        kind=TickSpecKind.EXPLICIT,
        explicit_values=tuple(float(v) for v in values),
        explicit_labels=tuple(texts),
        target_count=None,
        minor=minor,
    )


# ---------------------------------------------------------------------------------------------
# Curved guides: recorded from Matplotlib's own draw
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GuidePath:
    """A guide stroke or fill in the projected plane (from Matplotlib's draw)."""

    rings: tuple[npt.NDArray[np.float64], ...]  # projected polylines
    closed: tuple[bool, ...]
    stroke_rgba: tuple[float, float, float, float] | None
    width_pt: float
    cap: str
    join: str
    dash: Any
    fill_rgba: tuple[float, float, float, float] | None
    clip_plot: bool
    # A stroke touching the plot-box edge: the plot clip removes any width past the box.
    edge_clipped: bool = False


@dataclass(frozen=True, slots=True)
class GuideText:
    """A guide text line anchored at its baseline-left point in the projected plane."""

    text: str
    position: tuple[float, float]
    size_pt: float
    rgba: tuple[float, float, float, float]
    rotation_deg: float
    math: bool
    inside_plot: bool = False


def _guide_artists(ax: Any, *, visible_only: bool = True) -> list[Any]:
    """Axes infrastructure Matplotlib draws as guides (not data, titles or legend).

    ``visible_only=False`` also lists hidden ones (a hidden axis line, a grid turned off):
    they are infrastructure too, though nothing of them is recorded.
    """
    data = {
        id(a)
        for group in (
            ax.lines,
            ax.collections,
            ax.patches,
            ax.images,
            ax.texts,
            ax.artists,
            ax.tables,
        )
        for a in group
    }
    skip = {
        id(a)
        for a in (
            ax.title,
            getattr(ax, "_left_title"),
            getattr(ax, "_right_title"),
            ax.get_legend(),
        )
        if a is not None
    }
    out = []
    for child in ax.get_children():
        if id(child) in data or id(child) in skip or (visible_only and not child.get_visible()):
            continue
        out.append(child)
    return sorted(out, key=lambda a: -math.inf if a is ax.patch else a.get_zorder())


def record_guides(
    ax: Any, frame: StaticFrame, dpi: float
) -> tuple[list[tuple[float, GuidePath | GuideText]], list[str]]:
    """Guide geometry and text exactly as Matplotlib draws them, in the projected plane.

    Each item carries its artist's painter z-order (the axes patch is always first).
    """
    from matplotlib.backend_bases import RendererBase
    from matplotlib.backends.backend_agg import RendererAgg

    from .patches import flatten_path

    affine = np.asarray(frame.affine)
    inverse = np.linalg.inv(affine)
    figure = ax.get_figure(root=True)
    width, height = int(figure.bbox.width), int(figure.bbox.height)
    items: list[tuple[float, GuidePath | GuideText]] = []
    reasons: list[str] = []
    outside: list[float] = []  # px past the plot box of strokes the plot clip would cut
    current = [0.0]
    identity = np.eye(2)
    plot = ax.bbox

    def to_plane(points: Any) -> npt.NDArray[np.float64]:
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        return np.asarray(pts @ inverse[:2, :2].T + inverse[:2, 2], dtype=np.float64)

    def colour(gc: Any, rgb: Any) -> tuple[float, float, float, float]:
        rgba = list(rgb) + [1.0] * (4 - len(rgb))
        if gc.get_forced_alpha():
            rgba[3] = float(gc.get_alpha())
        return (float(rgba[0]), float(rgba[1]), float(rgba[2]), float(rgba[3]))

    def within_plot(x0: float, y0: float, x1: float, y1: float, reach: float = 0.0) -> bool:
        tol = reach + _CLIP_TOLERANCE_PX
        return bool(
            x0 >= plot.x0 - tol
            and x1 <= plot.x1 + tol
            and y0 >= plot.y0 - tol
            and y1 <= plot.y1 + tol
        )

    def clipping(gc: Any, display: npt.NDArray[np.float64], reach: float) -> bool | None:
        """False: unclipped (or the clip cuts nothing); True: the plot rectangle; None: refuse."""
        rect = gc.get_clip_rectangle()
        cut_rect = (
            rect is not None
            and len(display)
            and (
                display[:, 0].min() < rect.x0 - reach - _CLIP_TOLERANCE_PX
                or display[:, 0].max() > rect.x1 + reach + _CLIP_TOLERANCE_PX
                or display[:, 1].min() < rect.y0 - reach - _CLIP_TOLERANCE_PX
                or display[:, 1].max() > rect.y1 + reach + _CLIP_TOLERANCE_PX
            )
        )
        path, transform = gc.get_clip_path()
        if path is not None and len(display):
            clip = transform.transform_path(path)
            inside = clip.contains_points(display, radius=_CLIP_TOLERANCE_PX + reach)
            inside |= clip.contains_points(display, radius=-(_CLIP_TOLERANCE_PX + reach))
            if not inside.all():
                return None
        if not cut_rect:
            # Unclipped geometry inside the plot rectangle keeps the plot clip (every
            # adapter has it); only geometry past it needs the panel clip scope.
            return bool(
                len(display)
                and within_plot(
                    display[:, 0].min(),
                    display[:, 1].min(),
                    display[:, 0].max(),
                    display[:, 1].max(),
                    reach,
                )
            )
        if np.allclose(rect.extents, plot.extents, rtol=0, atol=0.01):
            return True
        return None

    class Recorder(RendererAgg):
        def _update_methods(self) -> None:
            # RendererAgg binds its C++ drawing calls as instance attributes; keep the
            # recording methods below instead (text measurement stays Agg's).
            pass

        def draw_path(self, gc: Any, path: Any, transform: Any, rgbFace: Any = None) -> None:
            reasons_here, rings = flatten_path(path, transform.get_matrix(), identity)
            if reasons_here:
                reasons.extend(reasons_here)
                return
            display = np.concatenate([r for r, _ in rings]) if rings else np.empty((0, 2))
            if not len(display):
                return  # Nothing is painted (an empty tick or grid path).
            lw = float(gc.get_linewidth())
            stroke = colour(gc, gc.get_rgb()) if lw > 0 else None
            if stroke is not None and stroke[3] <= 0:
                stroke = None
            fill = colour(gc, rgbFace) if rgbFace is not None else None
            if fill is not None and fill[3] <= 0:
                fill = None
            if stroke is None and fill is None:
                return
            if gc.get_hatch() is not None:
                reasons.append("hatched guide paths")
                return
            reach = lw * dpi / 72.0 / 2.0
            clip = clipping(gc, display, reach)
            if clip is None:
                reasons.append("guide geometry cut by a non-rectangular clip")
                return
            if not clip:
                # GSP-SCENE-026 (e92): only DATA text may use the panel clip scope.
                past = max(
                    plot.x0 - display[:, 0].min(),
                    display[:, 0].max() - plot.x1,
                    plot.y0 - display[:, 1].min(),
                    display[:, 1].max() - plot.y1,
                )
                outside.append(float(past))
                return
            edge = bool(len(display)) and not within_plot(
                display[:, 0].min(),
                display[:, 1].min(),
                display[:, 0].max(),
                display[:, 1].max(),
                -reach,
            )
            offset, dashes = gc.get_dashes()
            items.append(
                (
                    current[0],
                    GuidePath(
                        rings=tuple(to_plane(r) for r, _ in rings),
                        closed=tuple(bool(c) for _, c in rings),
                        stroke_rgba=stroke,
                        width_pt=lw,
                        cap=str(gc.get_capstyle()),
                        join=str(gc.get_joinstyle()),
                        dash=None
                        if dashes is None
                        else (float(offset or 0.0), tuple(float(d) for d in dashes)),
                        fill_rgba=fill,
                        clip_plot=True,
                        edge_clipped=edge and stroke is not None,
                    ),
                )
            )

        def draw_markers(self, *args: Any, **kwargs: Any) -> None:
            RendererBase.draw_markers(self, *args, **kwargs)

        def draw_path_collection(self, *args: Any, **kwargs: Any) -> None:
            RendererBase.draw_path_collection(self, *args, **kwargs)

        def draw_text(
            self,
            gc: Any,
            x: float,
            y: float,
            s: str,
            prop: Any,
            angle: float,
            ismath: Any = False,
            mtext: Any = None,
        ) -> None:
            if ismath == "TeX":
                reasons.append("usetex guide text")
                return
            if not s:
                return
            if self.flipy():  # Text.draw hands Agg a top-origin baseline point.
                y = self.height - y
            (px, py) = to_plane([(x, y)])[0]
            # Measure the drawn string here: Text.get_window_extent would re-run the layout
            # of axisartist's shared label object and move the labels drawn after it.
            measure: Callable[..., tuple[float, float, float]] = self.get_text_width_height_descent
            w, h, d = measure(str(s), prop, ismath)
            plain = plain_number_label(str(s)) if ismath else None
            if plain is not None:
                s, ismath = plain, False
            theta = math.radians(float(angle))
            corners = np.array([(0.0, -d), (w, -d), (w, h - d), (0.0, h - d)])
            rot = np.array(
                [[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]]
            )
            box = corners @ rot.T + (x, y)
            within = within_plot(*box.min(axis=0), *box.max(axis=0))
            items.append(
                (
                    current[0],
                    GuideText(
                        text=str(s),
                        position=(float(px), float(py)),
                        size_pt=float(prop.get_size_in_points()),
                        rgba=colour(gc, gc.get_rgb()),
                        rotation_deg=float(angle),
                        math=bool(ismath),
                        inside_plot=within,
                    ),
                )
            )

        def draw_image(self, *args: Any, **kwargs: Any) -> None:
            reasons.append("images in guides")

        def draw_quad_mesh(self, *args: Any, **kwargs: Any) -> None:
            reasons.append("meshes in guides")

        def draw_gouraud_triangles(self, *args: Any, **kwargs: Any) -> None:
            reasons.append("gouraud triangles in guides")

    create: Callable[[int, int, float], Recorder] = Recorder
    renderer = create(width, height, dpi)
    for artist in _guide_artists(ax):
        if artist.get_path_effects() or artist.get_agg_filter() is not None:
            reasons.append(f"effects on guide artist {type(artist).__name__}")
            continue
        current[0] = -math.inf if artist is ax.patch else float(artist.get_zorder())
        artist.draw(renderer)
    if outside:
        reasons.append(
            f"{len(outside)} guide strokes reach up to {max(outside):.1f} px past the plot box "
            "(e.g. outward or corner ticks); paths there need the panel clip scope, which "
            "GSP-SCENE-026 v1 grants to DATA text only"
        )
    return items, sorted(set(reasons))


__all__ = [
    "GuidePath",
    "GuideText",
    "NAVIGATION_POLICY_DEPENDENCY",
    "STATIC_ADAPTATION",
    "STATIC_AFFINE",
    "STATIC_CLIP",
    "STATIC_FAMILY",
    "STATIC_GUIDE",
    "STATIC_NAVIGATION",
    "STATIC_SYNC",
    "STATIC_UNDEFINED",
    "SourceReadout",
    "StaticFrame",
    "StaticTransformAdaptation",
    "StaticTransformError",
    "drawn_ticks",
    "project_points",
    "project_runs",
    "project_snapshot",
    "record_guides",
    "static_frame",
    "static_readout",
    "static_secondary_ticks",
    "static_tick_spec",
    "static_tick_values",
    "static_transform_name",
]
