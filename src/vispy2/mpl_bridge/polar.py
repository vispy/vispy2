"""ARCH-POLAR-1 P7: Matplotlib ``PolarAxes`` as a GSP polar projected view.

Provenance: independent implementation for the VisPy2 Matplotlib bridge, following
ARCH-POLAR-1 sections A, H and K, its integration amendments, and the GSP P6 records
(``CoordinateTransform.polar``, ``View2D`` of kind ``VIEW2D_PROJECTED``,
``PolarAxisGuide``, ``VisualAttachment.interpolation``).

Rules (each is tested):

- **View.** The angle range (radians, ``set_thetamin``/``set_thetamax``/``set_xlim``) is
  the view's X range and the radius range (``set_rmin``/``set_rmax``/``set_rlim``) its Y
  range. ``set_theta_offset``/``set_theta_zero_location`` and ``set_theta_direction`` map
  to the transform's ``theta_offset`` and ``theta_direction``; ``set_rorigin`` to
  ``r_origin`` (omitted when it is the radius minimum, the GSP default);
  ``set_rscale('log' | 'symlog')`` to the view's ``y_scale``. The view has equal aspect
  over the tight projected box. Nothing is projected here: positions stay in DATA units.
- **Interpolation.** An artist whose Matplotlib path has ``_interpolation_steps > 1``
  (polar ``bar`` sets 100) is curved by Matplotlib between vertices: its strokes are
  attached with ``interpolation=DATA``, everything else with ``CHORD``. GSP v1 follows the
  projection on both adapters only for paths and segments (the reference refuses DATA
  triangles), so a curved fill is subdivided along the angle in DATA space at
  ``FILL_STEP_RAD`` and attached ``CHORD``; its vertices stay in ``(theta, r)``.
- **Guide.** One ``PolarAxisGuide`` per axes: Matplotlib's automatic theta/radial locators
  become the native automatic generators (linear, log or symlog radius); fixed locators
  (``set_thetagrids``, ``set_rgrids``, ``set_rticks``) become explicit ticks with
  Matplotlib's labels; ``set_rlabel_position`` becomes ``rlabel_position_rad``. Grid
  width, colour and dash, spine width and colour, label size and padding are carried
  when they differ from Matplotlib's defaults; anything else is refused by name.
- **Refusals.** Reversed radius, nonlinear or reversed angle, twin, shared and secondary
  axes on a polar axes, polar subclasses, and artist families outside lines, scatters,
  bars and plain text are refused with the codes below. ``axisartist`` polar helpers are
  host/parasite axes, refused by ``axes2`` (``mpl.axes.parasite.unsupported``).

Importing this module does not import Matplotlib.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

# Stable refusal codes (``SemanticImportError`` message ``context: code: detail``).
POLAR_R_REVERSED = "mpl.polar.r.reversed.unsupported"
POLAR_THETA_SCALE = "mpl.polar.theta.scale.unsupported"
POLAR_R_SCALE = "mpl.polar.r.scale.unsupported"
POLAR_LIMITS = "mpl.polar.limits.unsupported"
POLAR_TWIN = "mpl.polar.twin.unsupported"
POLAR_SHARED = "mpl.polar.shared.unsupported"
POLAR_FAMILY = "mpl.polar.family.unsupported"
POLAR_GUIDE = "mpl.polar.guide.unsupported"
POLAR_CLIP = "mpl.polar.clip.unsupported"
POLAR_FACE = "mpl.polar.face.unsupported"

FILL_STEP_RAD = math.radians(0.25)
"""Largest angle step of a subdivided curved fill: the GSP reference's own DATA step."""

_TWO_PI = 2.0 * math.pi
_COLOR_TOLERANCE = 1.0 / 255.0


class PolarImportError(ValueError):
    """A polar refusal with a stable code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code


@dataclass(frozen=True, slots=True)
class PolarFrame:
    """Detached polar state of one source axes (no Matplotlib references).

    ``r_origin`` is None when it equals the radius minimum (the GSP default); ``r_scale``
    is the extraction ``AxisScaleSnapshot`` of the radius.
    """

    theta_range: tuple[float, float]
    r_range: tuple[float, float]
    r_origin: float | None
    theta_offset: float
    theta_direction: float
    r_scale: Any
    radius_px: float

    @property
    def full(self) -> bool:
        return self.theta_range[1] - self.theta_range[0] >= _TWO_PI * (1.0 - 1e-12)

    @property
    def hole(self) -> bool:
        return self.r_origin is not None and self.r_origin < self.r_range[0]

    def transform(self) -> Any:
        from gsp.protocol import CoordinateTransform

        return CoordinateTransform.polar(
            theta_offset=self.theta_offset,
            theta_direction=self.theta_direction,
            r_origin=self.r_origin,
        )


def is_polar(ax: Any) -> bool:
    """Whether ``ax`` is a Matplotlib polar axes (stock or a subclass named ``polar``)."""
    return getattr(ax, "name", None) == "polar"


def _in_family(ax: Any, group: Any) -> list[Any]:
    try:
        return [a for a in group.get_siblings(ax) if a is not ax]
    except Exception:  # pragma: no cover - defensive: unknown grouper
        return []


def polar_link_reasons(figure: Any) -> list[str]:
    """Twin, shared and secondary axes that involve a polar axes (refused in v1)."""
    reasons = []
    for index, ax in enumerate(figure.axes):
        twins = _in_family(ax, ax._twinned_axes)  # noqa: SLF001 - no public getter
        if is_polar(ax) and twins or any(is_polar(t) for t in twins):
            reasons.append(
                f"axes:{index}: {POLAR_TWIN}: twin axes on a polar axes (GSP projected views "
                "take no twin domain)"
            )
            continue
        if not is_polar(ax):
            continue
        for name, group in (("x", ax.get_shared_x_axes()), ("y", ax.get_shared_y_axes())):
            if _in_family(ax, group):
                reasons.append(
                    f"axes:{index}: {POLAR_SHARED}: shared {name} axes on a polar axes (GSP "
                    "projected views take no view link)"
                )
                break
        if getattr(ax, "child_axes", None):
            reasons.append(f"axes:{index}: {POLAR_TWIN}: secondary or inset axes on a polar axes")
    return reasons


def polar_axes_reasons(ax: Any) -> list[str]:
    """Named refusals of one polar axes' frame (empty when the view is representable)."""
    try:
        polar_frame(ax)
    except PolarImportError as error:
        return [str(error)]
    return []


def polar_frame(ax: Any) -> PolarFrame:
    """Detached polar frame of ``ax`` after a draw, or a ``PolarImportError``."""
    from matplotlib.projections.polar import PolarAxes
    from matplotlib.scale import LinearScale

    from .extraction import axis_scale, scaled_coordinates

    if type(ax) is not PolarAxes:
        raise PolarImportError(
            POLAR_FAMILY, f"polar axes subclass {type(ax).__name__} is unsupported"
        )
    if type(getattr(ax.xaxis, "_scale", None)) is not LinearScale:
        raise PolarImportError(
            POLAR_THETA_SCALE,
            f"the angle uses a {ax.xaxis.get_scale()} scale; polar angles are linear in v1",
        )
    scale = axis_scale(ax.yaxis)
    if scale is None:
        raise PolarImportError(
            POLAR_R_SCALE,
            f"radius scale {ax.yaxis.get_scale()} is unsupported (linear, log and symlog are)",
        )
    t0, t1 = (float(v) for v in ax.get_xlim())
    r0, r1 = (float(v) for v in ax.get_ylim())
    if not all(math.isfinite(v) for v in (t0, t1, r0, r1)):
        raise PolarImportError(POLAR_LIMITS, "nonfinite angle or radius limits")
    if r1 < r0 or ax.get_rsign() < 0:
        raise PolarImportError(
            POLAR_R_REVERSED, f"reversed radius limits ({r0:g}, {r1:g}) are unsupported"
        )
    if r1 == r0:
        raise PolarImportError(POLAR_LIMITS, "empty radius range")
    if not t1 > t0:
        raise PolarImportError(POLAR_LIMITS, f"the angle range ({t0:g}, {t1:g}) must increase")
    if t1 - t0 > _TWO_PI * (1.0 + 1e-12) or max(abs(t0), abs(t1)) > 1e6:
        raise PolarImportError(POLAR_LIMITS, "the angle range must lie within one turn")
    direction = float(ax.get_theta_direction())
    if direction not in (1.0, -1.0):
        raise PolarImportError(POLAR_LIMITS, f"theta direction {direction:g} is neither 1 nor -1")
    offset = float(ax.get_theta_offset())
    if not math.isfinite(offset) or abs(offset) > 1e6:
        raise PolarImportError(POLAR_LIMITS, "theta offset must be finite, within 1e6 rad")
    origin = float(ax.get_rorigin())
    if not math.isfinite(origin):
        raise PolarImportError(POLAR_LIMITS, "nonfinite radius origin")
    if scale.kind == "log" and not (r0 > 0.0 and origin > 0.0):
        raise PolarImportError(POLAR_LIMITS, "log radius limits and origin must be positive")
    if origin > r0 and origin != r0:
        # Matplotlib hides r < r_origin; GSP requires the origin at or below the minimum
        # radius of the drawn region (GSP_POLAR_R_ORIGIN).
        raise PolarImportError(
            POLAR_LIMITS,
            f"a radius origin ({origin:g}) above the radius minimum ({r0:g}) is unsupported",
        )
    rho = scaled_coordinates(scale, np.array([r1, origin], dtype=np.float64))
    if not np.all(np.isfinite(rho)) or rho[0] <= rho[1]:
        raise PolarImportError(POLAR_LIMITS, "the radius origin must lie below the radius maximum")
    return PolarFrame(
        theta_range=(t0, t1),
        r_range=(r0, r1),
        r_origin=None if origin == r0 else origin,
        theta_offset=offset,
        theta_direction=direction,
        r_scale=scale,
        radius_px=float(min(ax.bbox.width, ax.bbox.height)) / 2.0,
    )


def view_fields(frame: PolarFrame, anchor: tuple[float, float]) -> dict[str, Any]:
    """``View2D`` keyword fields of a polar projected view (ranges and scales excluded)."""
    from gsp.protocol import AspectAdjustable, AspectPolicy, ViewKind

    return {
        "kind": ViewKind.VIEW2D_PROJECTED,
        "projection": frame.transform(),
        "aspect_policy": AspectPolicy.EQUAL,
        "aspect_adjustable": AspectAdjustable.BOX,
        "data_aspect": 1.0,
        "aspect_anchor": anchor,
    }


# ---------------------------------------------------------------------------------------------
# Artists
# ---------------------------------------------------------------------------------------------


def interpolation_steps(artist: Any) -> int:
    """Matplotlib's ``_interpolation_steps`` of the path it draws ``artist`` with."""
    try:
        path = artist.get_path()
    except Exception:  # Collections and text have no single path: never curved.
        return 1
    return int(getattr(path, "_interpolation_steps", 1) or 1)


def clip_reasons(artist: Any, ax: Any) -> list[str]:
    """Polar artists must be clipped exactly to the axes patch (the drawn region)."""
    from matplotlib.transforms import TransformedPatchPath

    if not artist.get_clip_on():
        return [f"{POLAR_CLIP}: clipping disabled on a polar axes"]
    path = artist.get_clip_path()
    if not isinstance(path, TransformedPatchPath) or getattr(path, "_patch") is not ax.patch:  # noqa: SLF001
        return [f"{POLAR_CLIP}: clip path other than the polar axes patch"]
    box = artist.get_clip_box()
    if box is not None and not np.allclose(box.extents, ax.bbox.extents, rtol=0, atol=0.01):
        return [f"{POLAR_CLIP}: clip box other than the axes box"]
    return []


def precision_error_px(frame: PolarFrame, theta: Any = (), r: Any = ()) -> float:
    """Screen error of float32 DATA positions on a polar view, in source pixels.

    Native position buffers hold float32 DATA values before the float64 projection: one
    float32 spacing of the angle moves a point by ``spacing * radius_px``, and one spacing
    of the scaled radius by ``spacing / (rho_max - rho_origin) * radius_px``.
    """
    from .extraction import scaled_coordinates

    thetas = np.abs(np.asarray([*frame.theta_range, *np.ravel(theta)], dtype=np.float64))
    theta_error = float(np.spacing(np.float32(np.nanmax(thetas)))) * frame.radius_px
    origin = frame.r_range[0] if frame.r_origin is None else frame.r_origin
    values = np.asarray([*frame.r_range, origin, *np.ravel(r)], dtype=np.float64)
    scaled = scaled_coordinates(frame.r_scale, values[np.isfinite(values)])
    scaled = scaled[np.isfinite(scaled)]
    rho_origin, rho_max = scaled_coordinates(
        frame.r_scale, np.array([origin, frame.r_range[1]], dtype=np.float64)
    )
    span = float(rho_max - rho_origin)
    if not (span > 0.0 and scaled.size):
        return float("inf")
    r_error = float(np.spacing(np.float32(np.max(np.abs(scaled))))) / span * frame.radius_px
    return max(theta_error, r_error)


def subdivided_strip(corners: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """DATA triangles of a ``(theta, r)`` rectangle, subdivided along the angle.

    ``corners`` are the rectangle's four corners from ``extraction._rectangle``. Each
    constant-radius edge is split into steps of at most ``FILL_STEP_RAD``; every step is
    two triangles, so straight chords between projected vertices follow the arc within
    ``radius_px * step**2 / 8`` (under 0.002 px for a 1000 px radius).
    """
    theta0, theta1 = float(corners[0, 0]), float(corners[1, 0])
    r0, r1 = float(corners[0, 1]), float(corners[3, 1])
    steps = max(1, math.ceil(abs(theta1 - theta0) / FILL_STEP_RAD))
    thetas = np.linspace(theta0, theta1, steps + 1)
    inner = np.column_stack([thetas, np.full(steps + 1, r0)])
    outer = np.column_stack([thetas, np.full(steps + 1, r1)])
    a, b = inner[:-1], inner[1:]
    c, d = outer[1:], outer[:-1]
    triangles = np.stack([a, b, c, a, c, d], axis=1)  # same winding as two-triangle bars
    return np.ascontiguousarray(triangles.reshape(-1, 2), dtype=np.float64)


UNBOUNDED_EXTENT = (-math.inf, -math.inf, math.inf, math.inf)
"""Merge box of a polar edge: DATA boxes do not bound screen overlap (angle wrap, pole)."""


def region_contains(frame: PolarFrame, theta: Any, r: Any) -> npt.NDArray[np.bool_]:
    """Whether DATA points lie in the drawn region (angle range, hole, spine)."""
    t0, t1 = frame.theta_range
    theta = np.asarray(theta, dtype=np.float64)
    r = np.asarray(r, dtype=np.float64)
    inside_r: npt.NDArray[np.bool_] = (r >= frame.r_range[0]) & (r <= frame.r_range[1])
    if frame.full:
        return inside_r
    wrapped: npt.NDArray[np.float64] = t0 + np.mod(theta - t0, _TWO_PI)
    return inside_r & (wrapped <= t1)


# ---------------------------------------------------------------------------------------------
# Guide
# ---------------------------------------------------------------------------------------------


def _default(key: str) -> Any:
    import matplotlib

    # Matplotlib's stubs enumerate literal rc keys. Guide keys are built per axis.
    return getattr(matplotlib.rcParamsDefault, "__getitem__")(key)


def _same_color(a: Any, b: Any) -> bool:
    from matplotlib.colors import to_rgba

    return bool(np.allclose(to_rgba(a), to_rgba(b), atol=_COLOR_TOLERANCE))


def _same_number(a: Any, b: Any) -> bool:
    return bool(np.isclose(float(a), float(b), rtol=1e-6, atol=1e-6))


def _rgba(color: Any, alpha: float | None = None) -> tuple[float, float, float, float]:
    from matplotlib.colors import to_rgba

    return tuple(float(c) for c in to_rgba(color, alpha))  # type: ignore[return-value]


def _refuse(source_id: str, detail: str) -> PolarImportError:
    return PolarImportError(POLAR_GUIDE, f"{source_id}: {detail}")


def _plain_labels(labels: tuple[str, ...], source_id: str) -> tuple[str, ...]:
    if any(label.count("$") >= 2 for label in labels):
        raise _refuse(source_id, "math tick labels on a polar axes are unsupported")
    if any("\n" in label for label in labels):
        raise _refuse(source_id, "multi-line tick labels on a polar axes are unsupported")
    return labels


def _labels_shown(axis: Any, source_id: str) -> bool:
    ticks = axis.get_major_ticks()
    shown = {bool(t.label1.get_visible()) for t in ticks}
    if {bool(t.label2.get_visible()) for t in ticks} != {False}:
        raise _refuse(source_id, "second-side tick labels on a polar axes are unsupported")
    if len(shown) > 1:
        raise _refuse(source_id, "nonuniform tick label visibility is unsupported")
    return shown != {False}


def _theta_ticks(ax: Any, source_id: str, notes: list[tuple[str, str]]) -> Any:
    from gsp.protocol import TickSpec, TickSpecKind
    from matplotlib.projections.polar import ThetaFormatter, ThetaLocator
    from matplotlib.ticker import AutoLocator, FixedLocator, NullLocator

    axis = ax.xaxis
    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    if type(locator) is NullLocator or (
        type(locator) is FixedLocator and not len(getattr(locator, "locs"))
    ):
        return TickSpec(kind=TickSpecKind.NONE, target_count=None)
    if type(locator) is ThetaLocator and type(locator.base) is AutoLocator:
        if type(formatter) is not ThetaFormatter:
            raise _refuse(source_id, "automatic angle ticks need Matplotlib's ThetaFormatter")
        notes.append(
            (
                "native-polar-auto-theta-ticks",
                "Matplotlib's ThetaLocator became the native automatic angle ticks (every 45 "
                "degrees on a full circle, nice degree steps on a sector) with ThetaFormatter "
                "degree labels; crowded labels are thinned natively.",
            )
        )
        return TickSpec()
    if type(locator) is not FixedLocator:
        raise _refuse(source_id, f"angle locator {type(locator).__name__} is unsupported")
    values = tuple(float(v) for v in getattr(locator, "locs"))
    if not np.all(np.isfinite(values)):
        raise _refuse(source_id, "nonfinite angle ticks")
    labels = tuple(str(v) for v in formatter.format_ticks(list(values)))
    return TickSpec(
        kind=TickSpecKind.EXPLICIT,
        explicit_values=values,
        explicit_labels=_plain_labels(labels, source_id),
        target_count=None,
    )


def _r_ticks(ax: Any, frame: PolarFrame, source_id: str, notes: list[tuple[str, str]]) -> Any:
    from gsp.protocol import TickSpec, TickSpecKind
    from matplotlib.projections.polar import RadialLocator
    from matplotlib.ticker import (
        AutoLocator,
        FixedFormatter,
        FixedLocator,
        FormatStrFormatter,
        FuncFormatter,
        LogFormatterSciNotation,
        LogLocator,
        NullLocator,
        ScalarFormatter,
        StrMethodFormatter,
        SymmetricalLogLocator,
    )

    axis = ax.yaxis
    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    base = locator.base if type(locator) is RadialLocator else locator
    if type(base) is NullLocator or (type(base) is FixedLocator and not len(getattr(base, "locs"))):
        return TickSpec(kind=TickSpecKind.NONE, target_count=None)
    if type(locator) is not RadialLocator:
        raise _refuse(source_id, f"radius locator {type(locator).__name__} is unsupported")
    kind = frame.r_scale.kind
    if type(base) is AutoLocator and kind == "linear":
        if type(formatter) is not ScalarFormatter:
            raise _refuse(source_id, "automatic radius ticks need ScalarFormatter")
        notes.append(
            (
                "native-polar-auto-r-ticks",
                "Matplotlib's RadialLocator became the native automatic linear radius ticks "
                "over the drawn radius (no label at the pole of a full circle without a "
                "hole); native nice-number placement and formatting replace Matplotlib's.",
            )
        )
        return TickSpec()
    if type(base) is LogLocator and kind == "log":
        if type(formatter) is not LogFormatterSciNotation:
            raise _refuse(source_id, "automatic log radius ticks need LogFormatterSciNotation")
        notes.append(
            (
                "native-polar-auto-log-r-ticks",
                "Matplotlib's log RadialLocator became native decade radius ticks "
                "(auto-log-v1); decade labels are Unicode superscripts instead of mathtext "
                "and polar guides draw no minor ticks.",
            )
        )
        return TickSpec.auto_log(minor_visible=False)
    if type(base) is SymmetricalLogLocator and kind == "symlog":
        notes.append(
            (
                "native-polar-auto-symlog-r-ticks",
                "Matplotlib's symlog RadialLocator became native symlog radius ticks "
                "(auto-symlog-v1) with native labels.",
            )
        )
        return TickSpec.auto_symlog()
    if type(base) is not FixedLocator:
        raise _refuse(
            source_id, f"radius locator {type(base).__name__} on a {kind} radius is unsupported"
        )
    if type(formatter) not in (
        ScalarFormatter,
        FixedFormatter,
        FuncFormatter,
        StrMethodFormatter,
        FormatStrFormatter,
    ):
        raise _refuse(source_id, f"radius formatter {type(formatter).__name__} is unsupported")
    values = tuple(float(v) for v in getattr(base, "locs"))
    if not np.all(np.isfinite(values)):
        raise _refuse(source_id, "nonfinite radius ticks")
    labels = tuple(str(v) for v in formatter.format_ticks(list(values)))
    if type(formatter) is ScalarFormatter and formatter.get_offset():
        raise _refuse(source_id, "offset or scientific radius tick formatting is unsupported")
    return TickSpec(
        kind=TickSpecKind.EXPLICIT,
        explicit_values=values,
        explicit_labels=_plain_labels(labels, source_id),
        target_count=None,
    )


def _grid(axis: Any, source_id: str) -> tuple[bool, Any]:
    ticks = axis.get_major_ticks()
    shown = {bool(t.gridline.get_visible()) for t in ticks}
    if len(shown) > 1:
        raise _refuse(source_id, "nonuniform grid visibility is unsupported")
    return shown == {True}, ticks[0].gridline if ticks else None


def _grid_key(line: Any) -> tuple[Any, ...]:
    return (
        _rgba(line.get_color(), line.get_alpha()),
        round(float(line.get_linewidth()), 9),
        tuple(line._dash_pattern[1] or ()),  # noqa: SLF001 - resolved pattern
        float(line._dash_pattern[0] or 0.0),  # noqa: SLF001
        line.get_dash_capstyle(),
        line.get_gapcolor() is None,
    )


def _grid_style(line: Any, source_id: str, dpi: float) -> dict[str, Any]:
    from gsp.protocol import StrokeDash

    from . import dashes

    px = dpi / 72.0
    style: dict[str, Any] = {}
    if not _same_number(line.get_linewidth(), _default("grid.linewidth")):
        style["grid_width_px"] = float(line.get_linewidth()) * px
    alpha = line.get_alpha()
    default_alpha = float(_default("grid.alpha"))
    if not (
        _same_color(line.get_color(), _default("grid.color"))
        and _same_number(default_alpha if alpha is None else alpha, default_alpha)
    ):
        style["grid_rgba"] = _rgba(line.get_color(), alpha)
    if line.get_gapcolor() is not None and line.get_linestyle() not in ("-", "solid"):
        raise _refuse(source_id, "grid gap colours are unsupported")
    found, dash = dashes.resolve(*line._dash_pattern)  # noqa: SLF001 - resolved pattern
    if found:
        raise _refuse(source_id, f"grid dash: {found[0]}")
    if dash == dashes.INVISIBLE:
        raise _refuse(source_id, "grid lines with only zero-length dashes are unsupported")
    if dash is not None:
        if line.get_dash_capstyle() == "round":
            raise _refuse(source_id, "round-capped grid dashes are unsupported")
        if line.get_dash_capstyle() == "projecting":
            found, dash = dashes.project(dash, float(line.get_linewidth()))
            if found:
                raise _refuse(source_id, f"grid dash: {found[0]}")
        if dash is None:
            return style
        offset, pattern = dash
        style["grid_dash"] = StrokeDash(tuple(v * px for v in pattern), offset * px)
    return style


def _spine_style(ax: Any, frame: PolarFrame, source_id: str, dpi: float) -> dict[str, Any]:
    """Spine width and colour: the outer ring, plus edges (sector) and inner ring (hole)."""
    # PolarAxes.draw shows the start/end edges on a sector and the inner ring with a
    # hole, which are exactly the native spine parts; only the outer ring can be hidden.
    names = ["polar"]
    if not frame.full:
        names += ["start", "end"]
    if frame.hole:
        names.append("inner")
    spines = [ax.spines[name] for name in names]
    if not ax.get_frame_on() or not ax.spines["polar"].get_visible():
        if any(s.get_visible() for s in spines[1:]) and ax.get_frame_on():
            raise _refuse(source_id, "a hidden outer ring with shown edges is unsupported")
        return {"spine_width_px": 0.0}
    keys = {
        (
            _rgba(s.get_edgecolor()),
            round(float(s.get_linewidth()), 9),
            s.get_linestyle(),
        )
        for s in spines
    }
    if len(keys) > 1:
        raise _refuse(source_id, "polar spines with different styles are unsupported")
    spine = spines[0]
    if spine.get_linestyle() not in ("-", "solid"):
        raise _refuse(source_id, "dashed polar spines are unsupported")
    style: dict[str, Any] = {}
    if not _same_color(spine.get_edgecolor(), _default("axes.edgecolor")):
        style["spine_rgba"] = _rgba(spine.get_edgecolor())
    if not _same_number(spine.get_linewidth(), _default("axes.linewidth")):
        style["spine_width_px"] = float(spine.get_linewidth()) * dpi / 72.0
    return style


def _label_style(ax: Any, source_id: str, dpi: float) -> dict[str, Any]:
    from .style_fidelity import default_font_points

    style: dict[str, Any] = {}
    sizes, colors, pads = set(), set(), set()
    for name, axis in (("x", ax.xaxis), ("y", ax.yaxis)):
        for tick in axis.get_major_ticks()[:1]:
            label = tick.label1
            if label.get_fontweight() not in ("normal", "regular", 400):
                raise _refuse(source_id, f"{name} tick label weight is unsupported")
            if float(label.get_rotation()) % 360.0 and name == "x":
                pass  # ThetaTick rotation follows label rotation mode; checked below.
            sizes.add(round(float(label.get_fontsize()), 9))
            colors.add(_rgba(label.get_color()))
            if name == "x":
                pads.add(round(float(tick.get_pad()), 9))
            if tick.tick1line.get_visible() or tick.tick2line.get_visible():
                raise _refuse(source_id, "polar tick marks are unsupported (GSP draws none)")
    if len(sizes) > 1:
        raise _refuse(source_id, "different angle and radius tick label sizes are unsupported")
    if len(colors) > 1 or (colors and not _same_color(next(iter(colors)), _default_label_color())):
        raise _refuse(source_id, "tick label colours other than Matplotlib's default")
    if sizes:
        size = next(iter(sizes))
        if not _same_number(size, default_font_points("xtick.labelsize")):
            style["tick_label_font_size_px"] = size * dpi / 72.0
    if pads:
        pad = next(iter(pads))
        if not _same_number(pad, _default("xtick.major.pad")):
            style["tick_label_padding_px"] = pad * dpi / 72.0
    return style


def _default_label_color() -> Any:
    color = _default("xtick.labelcolor")
    return _default("xtick.color") if color == "inherit" else color


def _check_label_layout(ax: Any, source_id: str) -> None:
    from matplotlib.projections.polar import ThetaTick

    for tick in ax.xaxis.get_major_ticks():
        if type(tick) is not ThetaTick:
            raise _refuse(source_id, "custom angle tick class")
        if (
            getattr(tick, "_labelrotation")[0] != "auto"
            and float(getattr(tick, "_labelrotation")[1]) % 360.0
        ):  # noqa: SLF001
            raise _refuse(source_id, "rotated angle tick labels are unsupported")
    for tick in ax.yaxis.get_major_ticks():
        if (
            getattr(tick, "_labelrotation")[0] != "auto"
            and float(getattr(tick, "_labelrotation")[1]) % 360.0
        ):  # noqa: SLF001
            raise _refuse(source_id, "rotated radius tick labels are unsupported")


def polar_guide(
    ax: Any, frame: PolarFrame, guide_id: str, view_id: str, dpi: float, source_id: str
) -> tuple[Any, list[tuple[str, str]]]:
    """The ``PolarAxisGuide`` of a source polar axes and its report notes."""
    from gsp.protocol import AxisGuideStyle, PolarAxisGuide, TickSpec, TickSpecKind

    notes: list[tuple[str, str]] = []
    if not ax.axison:
        none = TickSpec(kind=TickSpecKind.NONE, target_count=None)
        guide = PolarAxisGuide(
            guide_id,
            view_id,
            theta_ticks=none,
            r_ticks=none,
            theta_grid_visible=False,
            r_grid_visible=False,
            style=AxisGuideStyle(spine_width_px=0.0),
        )
        notes.append(("native-polar-axis-off", "axis('off'): the polar guide draws nothing."))
        return guide, notes
    _check_label_layout(ax, source_id)
    theta_ticks = _theta_ticks(ax, f"{source_id}:theta", notes)
    r_ticks = _r_ticks(ax, frame, f"{source_id}:r", notes)
    for name, axis, spec in (("theta", ax.xaxis, theta_ticks), ("r", ax.yaxis, r_ticks)):
        if not axis.get_visible():
            raise _refuse(f"{source_id}:{name}", "a hidden polar axis is unsupported")
        if spec.kind is not TickSpecKind.NONE and not _labels_shown(axis, f"{source_id}:{name}"):
            raise _refuse(
                f"{source_id}:{name}",
                "hidden tick labels with shown ticks or grid are unsupported",
            )
    theta_grid, theta_line = _grid(ax.xaxis, f"{source_id}:theta")
    r_grid, r_line = _grid(ax.yaxis, f"{source_id}:r")
    style: dict[str, Any] = {}
    shown = [line for grid, line in ((theta_grid, theta_line), (r_grid, r_line)) if grid]
    if len(shown) == 2 and _grid_key(shown[0]) != _grid_key(shown[1]):
        raise _refuse(source_id, "different angle and radius grid styles are unsupported")
    if shown:
        style |= _grid_style(shown[0], source_id, dpi)
    style |= _spine_style(ax, frame, source_id, dpi)
    style |= _label_style(ax, source_id, dpi)
    rlabel = math.radians(float(ax.get_rlabel_position()))
    guide = PolarAxisGuide(
        guide_id,
        view_id,
        theta_ticks=theta_ticks,
        r_ticks=r_ticks,
        rlabel_position_rad=rlabel,
        theta_grid_visible=theta_grid,
        r_grid_visible=r_grid,
        style=AxisGuideStyle(**style),
    )
    return guide, notes


__all__ = [
    "FILL_STEP_RAD",
    "POLAR_CLIP",
    "POLAR_FAMILY",
    "POLAR_GUIDE",
    "POLAR_FACE",
    "POLAR_LIMITS",
    "POLAR_R_REVERSED",
    "POLAR_R_SCALE",
    "POLAR_SHARED",
    "POLAR_THETA_SCALE",
    "POLAR_TWIN",
    "UNBOUNDED_EXTENT",
    "PolarFrame",
    "PolarImportError",
    "clip_reasons",
    "interpolation_steps",
    "is_polar",
    "polar_axes_reasons",
    "polar_frame",
    "polar_guide",
    "polar_link_reasons",
    "precision_error_px",
    "region_contains",
    "subdivided_strip",
    "view_fields",
]
