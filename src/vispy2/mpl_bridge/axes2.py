"""ARCH-AXES-2 stage 6: Matplotlib twin axes, axis sides and secondary axes.

One plot area can hold two data ranges per dimension (GSP-VIEW-021). This leaf maps:

- ``ax.twinx()`` / ``ax.twiny()`` to one ``AxisDomain`` on the host's ``View2D``. Twin
  artists keep their source coordinates and bind through ``VisualAttachment.x_domain_id`` /
  ``y_domain_id``; the twin's own axis becomes an ``AxisGuide`` with ``domain_id`` on its side.
- ``tick_top()`` / ``tick_right()`` and the label position to the ``AxisSide`` of a guide.
- ``secondary_xaxis`` / ``secondary_yaxis(location, functions=(f, g))`` to an ``AxisGuide``
  with an ``AxisConverter``, only when ``(f, g)`` is recognised as a registry chain
  (``recognise_converter``). Other functions become frozen static ticks (ARCH-XFORM-1
  X5, F-21; ``static_xform.static_secondary_ticks``), labelled
  ``transform.producer_static.v1``.

Draw order inside a twin group is Matplotlib's: axes zorder (including ``delta_zorder``),
then axes insertion order, then artist order. Only the bottom-most axes of a group shows its
background patch, as Matplotlib 3.11 does.

Refusals raise ``Axes2ImportError`` with a stable ``mpl.axes.*`` code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Callable
import warnings

import numpy as np

from gsp.protocol import AxisDimension, AxisSide

from .extraction import AxisScaleSnapshot, axis_scale, scaled_coordinates, unscaled_coordinates
from .diagnostics import SemanticImportError

TWIN_COUNT = "mpl.axes.twin.count.unsupported"
TWIN_LINK = "mpl.axes.twin.link.unsupported"
TWIN_ASPECT = "mpl.axes.twin.aspect.unsupported"
TWIN_POSITION = "mpl.axes.twin.position.unsupported"
TWIN_PATCH = "mpl.axes.twin.patch.unsupported"
TWIN_DECORATION = "mpl.axes.twin.decoration.unsupported"
SIDE_DUPLICATE = "mpl.axes.side.duplicate.unsupported"
SIDE_MIXED = "mpl.axes.side.mixed.unsupported"
SPINE_OFFSET = "mpl.axes.spine.offset.unsupported"
PARASITE = "mpl.axes.parasite.unsupported"
SECONDARY_LOCATION = "mpl.axes.secondary.location.unsupported"
SECONDARY_PARENT = "mpl.axes.secondary.parent.unsupported"
SECONDARY_PARENT_SCALE = "mpl.axes.secondary.parent_scale.unsupported"
SECONDARY_TICKS = "mpl.axes.secondary.ticks.unsupported"
EXTRA_GRID = "mpl.axes.extra_guide.grid.unsupported"
EXTRA_MINOR = "mpl.axes.extra_guide.minor.unsupported"
CONVERTER_UNRECOGNISED = "mpl.axes.secondary.converter.unrecognised"
CONVERTER_RECOGNISED = "mpl.axes.secondary.converter.recognised"
CAPABILITY_MISSING = "mpl.axes.capability.missing"
UPDATE_UNSUPPORTED = "mpl.axes.update.unsupported"

REFUSAL_CODES = (
    TWIN_COUNT,
    TWIN_LINK,
    TWIN_ASPECT,
    TWIN_POSITION,
    TWIN_PATCH,
    TWIN_DECORATION,
    SIDE_DUPLICATE,
    SIDE_MIXED,
    SPINE_OFFSET,
    PARASITE,
    SECONDARY_LOCATION,
    SECONDARY_PARENT,
    SECONDARY_PARENT_SCALE,
    SECONDARY_TICKS,
    EXTRA_GRID,
    EXTRA_MINOR,
    CONVERTER_UNRECOGNISED,
    CAPABILITY_MISSING,
    UPDATE_UNSUPPORTED,
)

# Recognition constants (ARCH-AXES-2 section D).
SAMPLE_COUNT = 257
WIDEN = 4.0
TOLERANCE = 1e-9

_SIDES = {
    AxisDimension.X: (AxisSide.BOTTOM, AxisSide.TOP),
    AxisDimension.Y: (AxisSide.LEFT, AxisSide.RIGHT),
}
_SPINE = {
    AxisSide.BOTTOM: "bottom",
    AxisSide.TOP: "top",
    AxisSide.LEFT: "left",
    AxisSide.RIGHT: "right",
}


class Axes2ImportError(SemanticImportError):
    """A twin/secondary-axes refusal; ``code`` is the stable ``mpl.axes.*`` code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def _refuse(code: str, message: str) -> Any:
    raise Axes2ImportError(code, message)


# ---------------------------------------------------------------------------------------------
# Converter recognition
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConverterRecognition:
    """Outcome record of one secondary-axis converter recognition (section D, steps 1-5)."""

    recognised: bool
    chain: str | None  # e.g. "affine(0.0174533, 0)"; None when unrecognised
    candidate: str | None  # name of the accepted candidate
    samples_kept: int
    max_forward_error: float  # max |f(x) - c(x)| / max(1, |f(x)|) of the accepted chain
    max_inverse_error: float  # max |g(c(x)) - x| / max(1, |x|)
    tried: tuple[str, ...]  # "candidate: reason" for each rejected candidate
    converter: Any = None  # gsp.protocol.AxisConverter when recognised
    # Defined, continuous intervals of the visible range: 1, or more when the range crosses a
    # reciprocal pole or the log10 zero boundary (ticks belong on the valid parts only).
    branches: int = 1

    def message(self) -> str:
        if self.recognised:
            split = (
                ""
                if self.branches == 1
                else f"; the visible range crosses a pole or the log zero boundary, so the "
                f"converter is defined on {self.branches} separate intervals and needs ticks on "
                "its valid parts only (AX2-04)"
            )
            return (
                f"secondary converter recognised as {self.chain} ({self.candidate}) on "
                f"{self.samples_kept} of {SAMPLE_COUNT} samples over the visible range widened "
                f"{WIDEN:g}x; forward error {self.max_forward_error:.2e}, inverse error "
                f"{self.max_inverse_error:.2e} (tolerance {TOLERANCE:g}); native ticks follow "
                f"the parent live{split}"
            )
        return (
            f"secondary converter not recognised as a registry chain on "
            f"{self.samples_kept} samples ({'; '.join(self.tried)}); imported as ARCH-XFORM-1 "
            "X5 static ticks (transform.producer_static.v1, frozen at Matplotlib's import)"
        )


def _call(function: Callable[[Any], Any], values: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = function(np.array(values, dtype=np.float64))
    out = np.asarray(result, dtype=np.float64)
    if out.shape != values.shape:
        out = np.broadcast_to(out, values.shape).astype(np.float64)
    return out


def _format(value: float) -> str:
    return f"{value:.12g}"


def _chain_text(converter: Any) -> str:
    parts = []
    for step in converter.steps:
        parts.append(f"{step.kind.value}({', '.join(_format(p) for p in step.params)})")
    return " -> ".join(parts)


def _candidates(xs: np.ndarray, ys: np.ndarray) -> list[tuple[str, Callable[[], Any]]]:
    """Ordered candidate chains, each fitted from two or three samples (section D, step 2)."""
    from gsp.protocol import AxisConverter, ConverterStep

    i, m, j = 0, len(xs) // 2, len(xs) - 1

    def affine() -> Any:
        a = (ys[j] - ys[i]) / (xs[j] - xs[i])
        return AxisConverter((ConverterStep.affine(a, ys[i] - a * xs[i]),))

    def reciprocal() -> Any:
        # The sample of largest |x| keeps k = y x away from cancellation.
        k = ys[int(np.argmax(np.abs(xs)))] * xs[int(np.argmax(np.abs(xs)))]
        return AxisConverter((ConverterStep.reciprocal(k),))

    def log_affine() -> Any:
        if xs[i] <= 0.0 or xs[j] <= 0.0:
            raise ValueError("log10 needs positive samples")
        la, lb = math.log10(xs[i]), math.log10(xs[j])
        a = (ys[j] - ys[i]) / (lb - la)
        steps = [ConverterStep.log10()]
        b = ys[i] - a * la
        if (a, b) != (1.0, 0.0):
            steps.append(ConverterStep.affine(a, b))
        return AxisConverter(tuple(steps))

    def affine_exp() -> Any:
        if ys[i] <= 0.0 or ys[j] <= 0.0:
            raise ValueError("exp10 needs positive values")
        la, lb = math.log10(ys[i]), math.log10(ys[j])
        a = (lb - la) / (xs[j] - xs[i])
        b = la - a * xs[i]
        steps = [] if (a, b) == (1.0, 0.0) else [ConverterStep.affine(a, b)]
        return AxisConverter((*steps, ConverterStep.exp10()))

    def affine_reciprocal_affine() -> Any:
        # y = p + q / (x - r): linear in (r, p, s = p r - q) through y x = y r + p x - s.
        rows = [i, m, j]
        matrix = np.array([[ys[k], xs[k], -1.0] for k in rows], dtype=np.float64)
        rhs = np.array([ys[k] * xs[k] for k in rows], dtype=np.float64)
        r, p, s = np.linalg.solve(matrix, rhs)
        q = p * r - s
        steps = [ConverterStep.affine(1.0, -r), ConverterStep.reciprocal(q)]
        if p != 0.0:
            steps.append(ConverterStep.affine(1.0, p))
        return AxisConverter(tuple(steps))

    return [
        ("affine", affine),
        ("reciprocal", reciprocal),
        ("log10 then affine", log_affine),
        ("affine then exp10", affine_exp),
        ("affine, reciprocal, affine", affine_reciprocal_affine),
    ]


def _strictly_monotone(values: np.ndarray) -> bool:
    if values.size < 2 or not np.all(np.isfinite(values)):
        return False
    steps = np.diff(values)
    return bool(np.all(steps > 0.0) or np.all(steps < 0.0))


def _defined_branches(converter: Any, xs: np.ndarray) -> list[np.ndarray]:
    """Converter values on each interval of ``xs`` where the chain is defined and continuous.

    A visible range may cross a reciprocal pole or the log10 zero boundary (ARCH-AXES-2
    section I "reciprocal across zero", native AX2-04). The chain is then defined on
    subintervals only: points where a step is undefined (reciprocal of 0, log10 of a value
    <= 0, a non-finite result) are dropped and a sign change of a reciprocal input splits
    the range, so monotonicity is checked on each defined branch, never across the pole.
    """
    values = np.asarray(xs, dtype=np.float64).copy()
    valid = np.isfinite(values)
    cut = np.zeros(values.size, dtype=bool)  # cut[k]: a pole lies between points k-1 and k
    with np.errstate(all="ignore"):
        for step in converter.steps:
            kind, params = step.kind.value, step.params
            if kind == "affine":
                values = params[0] * values + params[1]
            elif kind == "reciprocal":
                valid &= values != 0.0
                sign = np.sign(values)
                cut[1:] |= sign[1:] != sign[:-1]
                values = params[0] / values
            elif kind == "log10":
                valid &= values > 0.0
                values = np.log10(values)
            elif kind == "exp10":
                values = np.power(10.0, values)
            else:  # pragma: no cover - the GSP registry has no other step
                raise ValueError(f"unknown converter step {kind!r}")
            valid &= np.isfinite(values)
    branches: list[np.ndarray] = []
    run: list[float] = []
    for k in range(values.size):
        if not valid[k] or cut[k]:
            if len(run) >= 2:
                branches.append(np.asarray(run))
            run = []
        if valid[k]:
            run.append(float(values[k]))
    if len(run) >= 2:
        branches.append(np.asarray(run))
    return branches


def recognise_converter(
    forward: Callable[[Any], Any],
    inverse: Callable[[Any], Any],
    limits: tuple[float, float],
    scale: AxisScaleSnapshot,
) -> ConverterRecognition:
    """Recognise ``(forward, inverse)`` as a registry chain on the parent's visible range.

    1. 257 points evenly spread in the parent's scaled space over the visible range widened
       four times about its centre; keep points where ``forward`` and ``inverse`` are finite.
    2. Try affine; reciprocal; log10 then affine; affine then exp10; affine, reciprocal,
       affine, each fitted from two or three kept samples.
    3. Accept a candidate ``c`` when at every kept sample
       ``|f(x) - c(x)| <= 1e-9 max(1, |f(x)|)`` and ``|g(c(x)) - x| <= 1e-9 max(1, |x|)``, and
       ``c`` is strictly monotone on the visible range: on each interval of it where the
       chain is defined, when the range crosses a reciprocal pole or the log10 zero boundary
       (section I "reciprocal across zero"; the guide keeps its valid parts, AX2-04).
    """
    lo, hi = (float(v) for v in scaled_coordinates(scale, np.asarray(limits, dtype=np.float64)))
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo == hi:
        return ConverterRecognition(False, None, None, 0, math.inf, math.inf, ("degenerate range",))
    centre, half = 0.5 * (lo + hi), 0.5 * (hi - lo)
    scaled = np.linspace(centre - WIDEN * half, centre + WIDEN * half, SAMPLE_COUNT)
    xs = np.asarray(unscaled_coordinates(scale, scaled), dtype=np.float64)
    tried: list[str] = []
    try:
        ys = _call(forward, xs)
        back = _call(inverse, np.where(np.isfinite(ys), ys, 0.0))
    except Exception as error:  # noqa: BLE001 - a user function that fails is not a chain
        return ConverterRecognition(
            False, None, None, 0, math.inf, math.inf, (f"function raised {type(error).__name__}",)
        )
    keep = np.isfinite(xs) & np.isfinite(ys) & np.isfinite(back)
    xs, ys = xs[keep], ys[keep]
    if xs.size < 3:
        return ConverterRecognition(
            False, None, None, int(xs.size), math.inf, math.inf, ("fewer than 3 finite samples",)
        )
    visible = np.asarray(
        unscaled_coordinates(scale, np.linspace(lo, hi, (SAMPLE_COUNT - 1) // 4 + 1)),
        dtype=np.float64,
    )
    for name, fit in _candidates(xs, ys):
        try:
            converter = fit()
        except (ValueError, ArithmeticError, np.linalg.LinAlgError) as error:
            tried.append(f"{name}: {error}")
            continue
        values = np.asarray(converter.forward(xs), dtype=np.float64)
        if not np.all(np.isfinite(values)):
            tried.append(f"{name}: undefined at a kept sample")
            continue
        forward_error = float(np.max(np.abs(ys - values) / np.maximum(1.0, np.abs(ys))))
        if forward_error > TOLERANCE:
            tried.append(f"{name}: forward error {forward_error:.1e}")
            continue
        try:
            returned = _call(inverse, values)
        except Exception as error:  # noqa: BLE001
            tried.append(f"{name}: inverse raised {type(error).__name__}")
            continue
        inverse_error = float(np.max(np.abs(returned - xs) / np.maximum(1.0, np.abs(xs))))
        if not math.isfinite(inverse_error) or inverse_error > TOLERANCE:
            tried.append(f"{name}: inverse error {inverse_error:.1e}")
            continue
        branches = _defined_branches(converter, visible)
        if not branches or not all(_strictly_monotone(b) for b in branches):
            tried.append(f"{name}: not strictly monotone on the visible range")
            continue
        return ConverterRecognition(
            True,
            _chain_text(converter),
            name,
            int(xs.size),
            forward_error,
            inverse_error,
            tuple(tried),
            converter,
            len(branches),
        )
    return ConverterRecognition(False, None, None, int(xs.size), math.inf, math.inf, tuple(tried))


# ---------------------------------------------------------------------------------------------
# Sides
# ---------------------------------------------------------------------------------------------


def opposite_label_side(axis: Any, side: AxisSide) -> AxisSide | None:
    """Return a separate side only for a visible, nonempty axis label."""
    if not (axis.get_visible() and axis.label.get_visible() and axis.label.get_text()):
        return None
    label_side = AxisSide(axis.get_label_position())
    return label_side if label_side is not side else None


def axis_side(axis: Any, dimension: AxisDimension, context: str) -> tuple[AxisSide, bool, bool]:
    """(side, tick marks visible, tick labels visible) of one Matplotlib axis.

    Matplotlib draws major ticks with ``tick1``/``label1`` at the bottom/left and
    ``tick2``/``label2`` at the top/right. One GSP guide sits on one side, so ticks or
    labels on both sides are refused. A label alone on the opposite side
    can use a separate same-range, tickless guide on a Cartesian host.
    """
    first, second = _SIDES[dimension]
    ticks = axis.get_major_ticks()
    marks1 = {bool(t.tick1line.get_visible()) for t in ticks}
    labels1 = {bool(t.label1.get_visible()) for t in ticks}
    marks2 = {bool(t.tick2line.get_visible()) for t in ticks}
    labels2 = {bool(t.label2.get_visible()) for t in ticks}
    for shown in (marks1, labels1, marks2, labels2):
        if len(shown) > 1:
            _refuse(SIDE_MIXED, f"{context}: tick marks or labels hidden on only some ticks")
    on1 = True in marks1 or True in labels1
    on2 = True in marks2 or True in labels2
    from .matrix_ticks import MatrixTicksRefused, is_maxn_profile, mirror_plan

    if (
        on1
        and on2
        and True in marks1
        and True in marks2
        and is_maxn_profile(axis.get_major_locator())
    ):
        # Matrix guides (DESIGN-r2 V1): one guide on the labelled side, mirrored marks.
        try:
            plan = mirror_plan(axis, dimension, context)
        except MatrixTicksRefused as error:
            _refuse(SIDE_MIXED, str(error))
        return plan.side, True, plan.labels
    if on1 and on2:
        _refuse(
            SIDE_MIXED,
            f"{context}: ticks on both the {first.value} and {second.value} sides (one GSP axis "
            "guide per side; the second set would be a second guide)",
        )
    label_position = str(axis.get_label_position())
    label_side = second if label_position == _SPINE[second] else first
    if on2:
        side = second
    elif on1:
        side = first
    else:
        side = label_side
    if opposite_label_side(axis, side) is not None:
        from matplotlib.axes import Axes

        if type(axis.axes) is not Axes or axis.get_scale() != "linear":
            _refuse(SIDE_MIXED, f"{context}: a separate label side needs an ordinary linear axis")
    marks = (True in marks2) if side is second else (True in marks1)
    labels = (True in labels2) if side is second else (True in labels1)
    if not ticks:
        marks = labels = True
    return side, marks, labels


def spine_name(side: AxisSide) -> str:
    return _SPINE[side]


def check_guide_spine(ax: Any, side: AxisSide, context: str) -> None:
    """A guide on ``side`` draws that spine in place; offset spines are refused by name."""
    spine = ax.spines[_SPINE[side]]
    if spine.get_visible() and spine.get_position() not in (("outward", 0.0), ("outward", 0)):
        _refuse(
            SPINE_OFFSET,
            f"{context}: the {_SPINE[side]} spine is offset ({spine.get_position()!r}); "
            "native guides sit on the plot edge",
        )


# ---------------------------------------------------------------------------------------------
# Twin groups and secondary axes
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TwinMember:
    """A twin axes bound to its host's view through one ``AxisDomain``."""

    ax: Any
    host: Any
    dimension: AxisDimension  # the twin's own (independent) dimension: Y for twinx
    domain_suffix: str  # "x2" or "y2"


@dataclass(frozen=True, slots=True)
class SecondaryRecord:
    """A recognised secondary axis of a parent axes."""

    sec: Any
    parent: Any
    dimension: AxisDimension
    side: AxisSide
    recognition: ConverterRecognition


@dataclass(slots=True)
class Axes2Plan:
    """Twin groups and secondary axes of one figure, resolved before compilation."""

    twins: dict[int, TwinMember] = field(default_factory=dict)  # id(twin) -> member
    groups: dict[int, tuple[Any, ...]] = field(default_factory=dict)  # id(host) -> draw order
    secondaries: dict[int, tuple[SecondaryRecord, ...]] = field(default_factory=dict)
    order: dict[int, int] = field(default_factory=dict)  # id(ax) -> insertion index

    def is_twin(self, ax: Any) -> bool:
        return id(ax) in self.twins

    def host_of(self, ax: Any) -> Any:
        member = self.twins.get(id(ax))
        return ax if member is None else member.host

    def group(self, ax: Any) -> tuple[Any, ...]:
        """Members of ``ax``'s twin group in Matplotlib draw order (``ax`` alone if none)."""
        return self.groups.get(id(self.host_of(ax)), (ax,))

    def rank(self, ax: Any) -> int:
        return self.group(ax).index(ax)

    def bottom(self, ax: Any) -> Any:
        return self.group(ax)[0]

    def hidden_axis_allowed(self, ax: Any, axis: Any) -> bool:
        """A twin's shared-dimension axis is hidden by ``twinx``/``twiny`` itself."""
        member = self.twins.get(id(ax))
        if member is None:
            return False
        shared = ax.xaxis if member.dimension is AxisDimension.Y else ax.yaxis
        return axis is shared

    def panel_siblings(self, ax: Any, siblings: Any) -> list[Any]:
        """Shared-axis siblings of ``ax`` that are separate panels (twins excluded)."""
        group = {id(a) for a in self.group(ax)}
        return [s for s in siblings if id(s) not in group or s is ax]

    def snapshot_without_twins(self, snapshot: Any) -> Any:
        from dataclasses import replace

        return replace(
            snapshot,
            axes=tuple(a for a in snapshot.axes if a.source_index not in self._twin_indices()),
        )

    def _twin_indices(self) -> set[int]:
        return {self.order[id(member.ax)] for member in self.twins.values()}

    @property
    def active(self) -> bool:
        return bool(self.twins or self.secondaries)


def _is_parasite(ax: Any) -> bool:
    module = type(ax).__module__
    return module.startswith(("mpl_toolkits.axes_grid1", "mpl_toolkits.axisartist")) and any(
        "Parasite" in cls.__name__ or "Host" in cls.__name__ for cls in type(ax).__mro__
    )


def _secondary_axes(ax: Any) -> list[Any]:
    from matplotlib.axes._secondary_axes import SecondaryAxis

    return [child for child in ax.child_axes if isinstance(child, SecondaryAxis)]


def secondary_axis_ids(ax: Any) -> set[int]:
    """Ids of ``ax``'s secondary axes (guides, not data artists)."""
    return {id(child) for child in _secondary_axes(ax)}


def plan_axes2(fig: Any, colorbars: dict[int, Any]) -> Axes2Plan:
    """Resolve twin groups and secondary axes of ``fig``; refuse unsupported forms by name."""
    from matplotlib.axes import Axes

    plan = Axes2Plan(order={id(ax): index for index, ax in enumerate(fig.axes)})
    seen: set[frozenset[int]] = set()
    for index, ax in enumerate(fig.axes):
        if id(ax) in colorbars:
            continue
        context = f"axes:{index}"
        if _is_parasite(ax):
            _refuse(PARASITE, f"{context}: axes_grid1/axisartist host and parasite axes")
        siblings = list(ax._twinned_axes.get_siblings(ax))  # noqa: SLF001
        if len(siblings) < 2:
            continue
        key = frozenset(id(a) for a in siblings)
        if key in seen:
            continue
        seen.add(key)
        members = sorted(siblings, key=lambda a: plan.order.get(id(a), math.inf))
        if any(id(a) not in plan.order or id(a) in colorbars for a in members):
            _refuse(TWIN_LINK, f"{context}: a twin group with colorbar or foreign axes")
        host = members[0]
        host_context = f"axes:{plan.order[id(host)]}"
        twin_dims: dict[AxisDimension, Any] = {}
        for twin in members[1:]:
            where = f"axes:{plan.order[id(twin)]}"
            if type(twin) is not Axes or twin.name != "rectilinear":
                _refuse(PARASITE, f"{where}: twin axes of class {type(twin).__name__}")
            shares_x = twin in host.get_shared_x_axes().get_siblings(host)
            shares_y = twin in host.get_shared_y_axes().get_siblings(host)
            if shares_x == shares_y:
                _refuse(
                    TWIN_LINK,
                    f"{where}: a twin must share exactly one axis with its host {host_context}",
                )
            dimension = AxisDimension.Y if shares_x else AxisDimension.X
            if dimension in twin_dims:
                _refuse(
                    TWIN_COUNT,
                    f"{host_context}: three or more {dimension.value} axes on one plot (v1 has "
                    "one twin per dimension)",
                )
            twin_dims[dimension] = twin
            own = (
                twin.get_shared_y_axes()
                if dimension is AxisDimension.Y
                else twin.get_shared_x_axes()
            )
            if len(own.get_siblings(twin)) > 1:
                _refuse(
                    TWIN_LINK,
                    f"{where}: the twin {dimension.value} range is shared with another axes "
                    "(twin domains are not linked across views in v1)",
                )
            for one in (host, twin):
                if one.get_aspect() != "auto":
                    _refuse(
                        TWIN_ASPECT,
                        f"{where}: a twin on an axes with a fixed data aspect (GSP refuses twins "
                        "on equal-aspect views)",
                    )
            if host.get_box_aspect() is not None or twin.get_box_aspect() is not None:
                # Matplotlib re-anchors the whole twin group at each member's draw, so members
                # with different box aspects or anchors are drawn in different boxes.
                if (host.get_box_aspect(), host.get_anchor()) != (
                    twin.get_box_aspect(),
                    twin.get_anchor(),
                ):
                    _refuse(
                        TWIN_POSITION,
                        f"{where}: the twin and its host have different box aspects or "
                        "anchors, so Matplotlib draws them in different plot boxes",
                    )
            plan.twins[id(twin)] = TwinMember(
                twin, host, dimension, "y2" if dimension is AxisDimension.Y else "x2"
            )
        ordered = sorted(members, key=lambda a: (a.get_zorder(), plan.order[id(a)]))
        plan.groups[id(host)] = tuple(ordered)
        for upper in ordered[1:]:
            if upper.patch.get_visible() and upper.axison and upper.get_frame_on():
                _refuse(
                    TWIN_PATCH,
                    f"axes:{plan.order[id(upper)]}: only the bottom-most axes of a twin group "
                    "shows its background patch (Matplotlib 3.11); an upper visible patch would "
                    "cover the axes below",
                )
    for index, ax in enumerate(fig.axes):
        if id(ax) in colorbars:
            continue
        records = []
        for sec in _secondary_axes(ax):
            records.append(_secondary_record(ax, sec, f"axes:{index}", plan))
        if records:
            plan.secondaries[id(ax)] = tuple(records)
    return plan


def _secondary_record(ax: Any, sec: Any, context: str, plan: Axes2Plan) -> SecondaryRecord:
    where = f"{context}:secondary_{sec._orientation}axis"  # noqa: SLF001
    location = sec._loc  # noqa: SLF001 - the public setter has no getter
    locator = sec.get_axes_locator()
    if not isinstance(location, str) or getattr(locator, "_transform", None) is not ax.transAxes:
        _refuse(
            SECONDARY_LOCATION,
            f"{where}: location {location!r} with a numeric position or a transform (native "
            "secondary axes sit on a plot edge)",
        )
    if plan.is_twin(ax):
        _refuse(
            SECONDARY_PARENT,
            f"{where}: a secondary axis on a twin axes (a twin-parented secondary is not in v1)",
        )
    dimension = AxisDimension.X if sec._orientation == "x" else AxisDimension.Y  # noqa: SLF001
    side = {"top": AxisSide.TOP, "bottom": AxisSide.BOTTOM, "left": AxisSide.LEFT}.get(
        location, AxisSide.RIGHT
    )
    parent_axis = ax.xaxis if dimension is AxisDimension.X else ax.yaxis
    scale = axis_scale(parent_axis)
    forward, inverse = sec._functions  # noqa: SLF001
    limits = tuple(float(v) for v in parent_axis.get_view_interval())
    if scale is None:
        _refuse(SECONDARY_PARENT_SCALE, f"{where}: parent scale {parent_axis.get_scale()!r}")
    recognition = recognise_converter(forward, inverse, limits, scale)  # type: ignore[arg-type]
    if not recognition.recognised:
        # ARCH-XFORM-1 X5, F-21: frozen Matplotlib ticks at their parent positions
        # (static_xform.static_secondary_ticks), labelled transform.producer_static.v1.
        return SecondaryRecord(sec, ax, dimension, side, recognition)
    if not scale.linear:  # type: ignore[union-attr]
        if scale.kind != "log":  # type: ignore[union-attr]
            _refuse(
                SECONDARY_PARENT_SCALE,
                f"{where}: a secondary axis over a {scale.kind} parent (recognised as "  # type: ignore[union-attr]
                f"{recognition.chain}); the GSP contract qualifies log parents only",
            )
        # GSP-SCENE-054 (GSP e92c4c0, native AX2-02): automatic secondary ticks over a LOG
        # parent are base-10 log ticks when the converted range is positive, as Matplotlib's
        # 'functionlog' secondary draws them.
        # Matplotlib's own secondary limits are meaningless when this fails, so sample the
        # source forward function over the parent's visible range (257 points in log space).
        lo, hi = sorted(limits)
        with np.errstate(all="ignore"):
            values = np.asarray(forward(np.geomspace(lo, hi, 257)), dtype=float)
        if not (lo > 0 and np.isfinite(values).all() and (values > 0).all()):
            _refuse(
                SECONDARY_PARENT_SCALE,
                f"{where}: a secondary axis over a log parent whose converted range is not "
                "positive has no base-10 log ticks",
            )
    return SecondaryRecord(sec, ax, dimension, side, recognition)


def secondary_log_ticks(record: SecondaryRecord, mpl_axis: Any, source_id: str) -> Any | None:
    """Automatic ticks of a secondary over a LOG parent, or None for the ordinary path.

    Matplotlib draws base-10 decades (stock ``LogLocator``/``LogFormatterSciNotation`` of the
    'functionlog' scale); GSP draws base-10 log ticks for an automatic converter guide over a
    LOG parent. Converter guides carry no minor ticks: ``minorticks_off()`` keeps the decades.
    """
    from gsp.protocol import TickSpec
    from matplotlib.ticker import LogFormatterSciNotation, LogLocator, NullLocator

    parent_axis = (
        record.parent.xaxis if record.dimension is AxisDimension.X else record.parent.yaxis
    )
    scale = axis_scale(parent_axis)
    if scale is None or scale.kind != "log":
        return None
    locator, formatter = mpl_axis.get_major_locator(), mpl_axis.get_major_formatter()
    stock = (
        type(locator) is LogLocator
        and float(getattr(locator, "_base")) == 10.0  # noqa: SLF001
        and np.array_equal(np.asarray(getattr(locator, "_subs"), dtype=float), [1.0])  # noqa: SLF001
        and getattr(locator, "numticks") == "auto"
        and type(formatter) is LogFormatterSciNotation
        and float(getattr(formatter, "_base")) == 10.0  # noqa: SLF001
    )
    if not stock:
        _refuse(
            SECONDARY_TICKS,
            f"{source_id}: secondary ticks over a log parent other than Matplotlib's automatic "
            "base-10 decades",
        )
    if type(mpl_axis.get_minor_locator()) is not NullLocator:
        _refuse(
            EXTRA_MINOR,
            f"{source_id}: minor ticks on a secondary axis over a log parent (not in GSP v1; "
            "minorticks_off() keeps the decades)",
        )
    return TickSpec()


def check_sides(plan: Axes2Plan, ax: Any, sides: dict[str, AxisSide], context: str) -> None:
    """At most one guide per side and at most two axes per dimension (v1)."""
    per_dimension: dict[AxisDimension, int] = {}
    used: dict[AxisSide, str] = {}
    for name, side in sides.items():
        dimension = AxisDimension.X if side in _SIDES[AxisDimension.X] else AxisDimension.Y
        per_dimension[dimension] = per_dimension.get(dimension, 0) + 1
        if per_dimension[dimension] > 2:
            _refuse(
                TWIN_COUNT,
                f"{context}: three or more {dimension.value} axes on one plot (v1 allows the "
                "primary and one twin or secondary)",
            )
        if side in used:
            _refuse(
                SIDE_DUPLICATE,
                f"{context}: {used[side]} and {name} both sit on the {side.value} side (one axis "
                "per side in v1)",
            )
        used[side] = name


def unoccupied_spines(
    ax: Any, plan: Axes2Plan, occupied: set[AxisSide]
) -> list[tuple[AxisSide, Any]]:
    """Complete the frame of a Cartesian panel that relocated ticks or split its label."""
    from matplotlib.axes import Axes
    from matplotlib.spines import Spine
    from .style_fidelity import _spine_reasons

    if (
        type(ax) is not Axes
        or not ax.axison
        or not ax.get_visible()
        or not ax.get_frame_on()
        or len(plan.group(ax)) != 1
        or plan.secondaries.get(id(ax))
        or not occupied.intersection({AxisSide.TOP, AxisSide.RIGHT})
        or ax.get_xscale() != "linear"
        or ax.get_yscale() != "linear"
    ):
        return []
    result = []
    for axis, dimension in ((ax.xaxis, AxisDimension.X), (ax.yaxis, AxisDimension.Y)):
        for side in _SIDES[dimension]:
            name = spine_name(side)
            spine = ax.spines[name]
            if (
                not spine.get_visible()
                or spine.get_linewidth() <= 0
                or getattr(spine, "get_edgecolor")()[3] <= 0
                or spine.get_linestyle() in (None, "None", "none", " ", "")
            ):
                continue
            check_guide_spine(ax, side, f"axes:{plan.order[id(ax)]}:{name}")
            reasons = _spine_reasons(ax, name)
            if (
                type(spine) is not Spine
                or spine.spine_type != name
                or spine.get_path_effects()
                or spine.get_data_transform() != spine.get_spine_transform()
            ):
                reasons.append(f"custom {name} spine")
            if reasons:
                _refuse(SIDE_MIXED, f"axes:{plan.order[id(ax)]}: unsupported {', '.join(reasons)}")
            if side not in occupied:
                result.append((side, axis))
    return result


def guide_sides(ax: Any, plan: Axes2Plan) -> dict[str, tuple[AxisSide, Any, Any]]:
    """Every guide of a panel host: name -> (side, owning axes, Matplotlib axis).

    The host's own x/y guides, its twins' own-dimension guides and its secondary axes.
    ``axis("off")`` keeps hidden guides on the default sides.
    """
    out: dict[str, tuple[AxisSide, Any, Any]] = {}
    index = plan.order[id(ax)]
    for name, axis, dimension in (
        ("x", ax.xaxis, AxisDimension.X),
        ("y", ax.yaxis, AxisDimension.Y),
    ):
        side = (
            axis_side(axis, dimension, f"axes:{index}:{name}")[0]
            if ax.axison
            else _SIDES[dimension][0]
        )
        out[f"axes:{index}:{name}"] = (side, ax, axis)
        label_side = opposite_label_side(axis, side) if ax.axison else None
        if label_side is not None:
            out[f"axes:{index}:{name}:label"] = (label_side, ax, axis)
    for member in plan.group(ax):
        twin = plan.twins.get(id(member))
        if twin is None:
            continue
        where = f"axes:{plan.order[id(member)]}"
        own, shared = (
            (member.yaxis, member.xaxis)
            if twin.dimension is AxisDimension.Y
            else (member.xaxis, member.yaxis)
        )
        if member.axison and shared.get_visible():
            _refuse(
                TWIN_DECORATION,
                f"{where}: the twin's shared {shared.axis_name} axis is visible (a second guide of "
                "the host's range)",
            )
        side = (
            axis_side(own, twin.dimension, f"{where}:{own.axis_name}")[0]
            if member.axison
            else _SIDES[twin.dimension][1]
        )
        if member.axison and opposite_label_side(own, side) is not None:
            _refuse(SIDE_MIXED, f"{where}: a twin axis cannot split label and tick sides")
        out[f"{where}:{own.axis_name}"] = (side, member, own)
    for number, record in enumerate(plan.secondaries.get(id(ax), ())):
        out[f"axes:{index}:secondary:{number}"] = (record.side, record.sec, record.sec._axis)  # noqa: SLF001
    for side, axis in unoccupied_spines(ax, plan, {record[0] for record in out.values()}):
        out[f"axes:{index}:{axis.axis_name}:spine"] = (side, ax, axis)
    return out


def check_axes2_sides(fig: Any, colorbars: dict[int, Any], plan: Axes2Plan) -> None:
    """One guide per side, two axes per dimension and no offset spine on AXES-2 sides."""
    for index, ax in enumerate(fig.axes):
        if id(ax) in colorbars or plan.is_twin(ax):
            continue
        sides = guide_sides(ax, plan)
        check_sides(plan, ax, {name: side for name, (side, _, _) in sides.items()}, f"axes:{index}")
        for name, (side, owner, _) in sides.items():
            if owner.axison and (side in (AxisSide.TOP, AxisSide.RIGHT) or owner is not ax):
                check_guide_spine(owner, side, name)


def guide_axes(ax: Any, plan: Axes2Plan | None) -> list[Any]:
    """Visible Matplotlib axes drawn around ``ax``'s plot: its own, its twins' and secondaries'."""
    out = [axis for axis in (ax.xaxis, ax.yaxis) if axis.get_visible()]
    if plan is None:
        return out
    for member in plan.group(ax):
        if member is not ax:
            out += [axis for axis in (member.xaxis, member.yaxis) if axis.get_visible()]
    for record in plan.secondaries.get(id(ax), ()):
        out.append(record.sec._axis)  # noqa: SLF001
    return out


def _gsp_scale(scale: AxisScaleSnapshot) -> Any:
    from gsp.protocol import LINEAR_SCALE as GSP_LINEAR

    return GSP_LINEAR if scale.linear else scale.gsp()


class TwinBinder:
    """Binds twin axes to their host's panel during ``compile_figure`` (ARCH-AXES-2)."""

    def __init__(self, plan: Axes2Plan, dpi: float) -> None:
        self.plan = plan
        self.dpi = dpi
        self._hosts: dict[int, tuple[str, str, Any]] = {}
        self._domains: list[Any] = []
        self._domain_ids: dict[int, str] = {}
        self._keys: dict[int, tuple[str, int, int]] = {}  # attachment index -> key
        self._guide_keys: dict[str, tuple[str, int]] = {}
        self._drawn: dict[int, list[tuple[int, int, str, str]]] = {}

    # Hosts and twins ------------------------------------------------------------------------

    def member(self, ax: Any) -> TwinMember | None:
        return self.plan.twins.get(id(ax))

    def register_host(self, ax: Any, panel_id: str, view_id: str, allocation: Any) -> None:
        self._hosts[id(ax)] = (panel_id, view_id, allocation)

    def host_ids(self, ax: Any) -> tuple[str, str, Any]:
        return self._hosts[id(self.plan.twins[id(ax)].host)]

    def add_domain(self, axis: Any, ax: Any, view_id: str) -> None:
        from gsp.protocol import AxisDomain

        member = self.plan.twins[id(ax)]
        limits, scale = (
            (axis.ylim, axis.y_scale)
            if member.dimension is AxisDimension.Y
            else (axis.xlim, axis.x_scale)
        )
        domain_id = f"{view_id}:{member.domain_suffix}"
        self._domain_ids[id(ax)] = domain_id
        self._domains.append(
            AxisDomain(domain_id, view_id, member.dimension, tuple(limits), scale=_gsp_scale(scale))
        )

    def domains(self) -> tuple[Any, ...]:
        return tuple(self._domains)

    def owns(self, ax: Any, dimension: AxisDimension) -> bool:
        return self.plan.twins[id(ax)].dimension is dimension

    def default_side(self, ax: Any) -> AxisSide:
        return _SIDES[self.plan.twins[id(ax)].dimension][1]

    def guide_domain(self, ax: Any) -> dict[str, Any]:
        domain_id = self._domain_ids.get(id(ax))
        return {} if domain_id is None else {"domain_id": domain_id}

    def binding(self, ax: Any, visual: Any) -> dict[str, Any]:
        """Domain binding of one visual: DATA visuals of a twin bind its domain."""
        member = self.plan.twins.get(id(ax))
        space = getattr(getattr(visual, "coordinate_space", None), "value", None)
        if member is None or space != "data":
            return {}
        key = "y_domain_id" if member.dimension is AxisDimension.Y else "x_domain_id"
        return {key: self._domain_ids[id(ax)]}

    # Draw order ------------------------------------------------------------------------------

    def order(self, ax: Any, attachment_index: int, local_order: int) -> None:
        host = self.plan.host_of(ax)
        if id(host) in self.plan.groups:
            panel_id = self._hosts[id(host)][0]
            self._keys[attachment_index] = (panel_id, self.plan.rank(ax), local_order)

    def order_guide(self, ax: Any, guide: Any) -> None:
        """Remember the owning Axes so its grid cut follows the whole twin group."""
        host_id = id(self.plan.host_of(ax))
        if host_id in self.plan.groups:
            self._guide_keys[guide.id] = (self._hosts[host_id][0], self.plan.rank(ax))

    def finish_guides(self, guides: list[Any]) -> list[Any]:
        """Translate local cuts into the panel order assigned by ``finish``.

        Even a grid below its own Axes' children follows every earlier Axes' data
        (GRID-ORDER-1 section 5.3). No earlier data means the old null placement.
        """
        from dataclasses import replace

        result = []
        for guide in guides:
            key = self._guide_keys.get(guide.id)
            if (
                key is None
                or not guide.visible
                or not (guide.grid_visible or guide.minor_grid_visible)
            ):
                result.append(guide)
                continue
            panel_id, axes_rank = key
            below = sum(
                rank < axes_rank
                or (
                    rank == axes_rank
                    and guide.grid_z_order is not None
                    and local <= guide.grid_z_order
                )
                for panel, rank, local in self._keys.values()
                if panel == panel_id
            )
            result.append(replace(guide, grid_z_order=below - 1 if below else None))
        return result

    def check_drawn(self, ax: Any, drawn: list[Any]) -> None:
        host = self.plan.host_of(ax)
        if id(host) in self.plan.groups:
            rank = self.plan.rank(ax)
            self._drawn.setdefault(id(host), []).extend(
                (rank, a.draw_index, a.kind, a.id) for a in drawn
            )

    def check_face(self, ax: Any) -> None:
        if id(self.plan.host_of(ax)) in self.plan.groups and self.plan.bottom(ax) is not ax:
            _refuse(TWIN_PATCH, "only the bottom-most axes of a twin group shows its patch")

    def finish(self, attachments: list[Any]) -> list[Any]:
        """Group checks and Matplotlib's group draw order as dense ``z_order`` values."""
        from dataclasses import replace

        from .diagnostics import SemanticImportError

        for host_id, drawn in self._drawn.items():
            ordered = sorted(drawn)
            texts = [i for i, item in enumerate(ordered) if item[2] == "text"]
            if texts and any(item[2] != "text" for item in ordered[texts[0] + 1 :]):
                where = f"axes:{self.plan.order[host_id]}"
                raise SemanticImportError(
                    f"{where}: data artists painted above axes text are unsupported (a twin "
                    "axes draws its artists after the text of the axes below it)"
                )
        out = list(attachments)
        panels: dict[str, list[int]] = {}
        for index, (panel_id, _, _) in self._keys.items():
            panels.setdefault(panel_id, []).append(index)
        for indices in panels.values():
            for z, index in enumerate(sorted(indices, key=lambda i: self._keys[i][1:])):
                out[index] = replace(out[index], z_order=z)
        return out

    # Guides ----------------------------------------------------------------------------------

    def check_extra_guide(self, ax: Any, grid: bool, tick_spec: Any, style: Any) -> None:
        """Twin grids use GRID-ORDER-1; secondary grids and minor/dashed ticks stay bounded."""
        from matplotlib.axes._secondary_axes import SecondaryAxis

        where = f"axes:{self.plan.order.get(id(ax), '?')}"
        if grid and isinstance(ax, SecondaryAxis):
            _refuse(
                EXTRA_GRID,
                f"{where}: grid lines of a Matplotlib secondary axis are not imported",
            )
        if tick_spec.minor is not None or tick_spec.minor_visible:
            _refuse(
                EXTRA_MINOR,
                f"{where}: minor ticks on a twin or secondary axis (not in GSP v1; for a log "
                "twin, minorticks_off() keeps the decades)",
            )
        if style.tick_dash is not None:
            _refuse(EXTRA_MINOR, f"{where}: dashed ticks on a twin or secondary axis")

    def refuse_decoration(self, ax: Any, what: str) -> None:
        _refuse(TWIN_DECORATION, f"axes:{self.plan.order[id(ax)]}: {what}")

    def secondary_guides(
        self, ax: Any, view_id: str, axis: Any, report: list[Any], build: Callable[..., Any]
    ) -> list[Any]:
        from .diagnostics import SemanticDiagnostic

        guides = []
        for number, record in enumerate(self.plan.secondaries.get(id(ax), ())):
            guide = build(record, number, view_id, axis, report)
            self.check_extra_guide(record.sec, guide.grid_visible, guide.tick_spec, guide.style)
            guides.append(guide)
            if record.recognition.recognised:
                report.append(
                    SemanticDiagnostic(CONVERTER_RECOGNISED, record.recognition.message(), guide.id)
                )
        return guides

    def diagnostic(self, ax: Any, axis: Any) -> Any:
        from .diagnostics import SemanticDiagnostic

        member = self.plan.twins[id(ax)]
        name = "twinx" if member.dimension is AxisDimension.Y else "twiny"
        dim = member.dimension.value
        group = self.plan.group(ax)
        return SemanticDiagnostic(
            "native-twin-axes",
            f"{name} axes became AxisDomain {self._domain_ids[id(ax)]!r} of its host's View2D "
            f"(GSP-VIEW-021): its artists keep their source {dim} coordinates and bind through "
            f"VisualAttachment.{dim}_domain_id, and its {dim} axis became an AxisGuide on its "
            f"own side. Draw order follows Matplotlib: axes zorder {ax.get_zorder():g} "
            f"(delta_zorder included), then insertion order (rank {group.index(ax) + 1} of "
            f"{len(group)}), then artist order; only the bottom-most axes shows its patch. "
            "Navigation moves both ranges by the same pixels (F6).",
            axis.id,
        )


# ---------------------------------------------------------------------------------------------
# Native session negotiation
# ---------------------------------------------------------------------------------------------


def require_axes2_capabilities(host: Any, scene: Any) -> None:
    """Refuse, with the GSP codes, an AXES-2 scene the session does not advertise (F7).

    The capability ids come only from the session (``LayoutCapability.view2d_axes``); the
    importer never grants them.
    """
    from gsp.protocol import negotiate_axes2_capabilities, scene_uses_axes2

    if not scene_uses_axes2(scene):
        return
    advertised = getattr(getattr(host.capabilities, "layout_capability", None), "view2d_axes", ())
    missing = negotiate_axes2_capabilities(scene, advertised)
    if missing:
        _refuse(CAPABILITY_MISSING, "; ".join(missing))


def refuse_axes2_update(before: Any, after: Any) -> None:
    """Authored changes to twin domains, sides or secondary guides need a new figure.

    Native navigation moves twin ranges by F6; the retained value path carries View2D
    ranges only, so a changed twin range or guide set is refused rather than dropped.
    """
    from gsp.protocol import scene_uses_axes2

    if not (scene_uses_axes2(before) or scene_uses_axes2(after)):
        return
    if before.axis_domains != after.axis_domains or before.axis_guides != after.axis_guides:
        _refuse(
            UPDATE_UNSUPPORTED,
            "authored changes to twin axes, axis sides or secondary axes after the figure is "
            "shown are unsupported; recreate the figure",
        )


def navigated_domains(authored: Any, live: Any, domains: Any) -> tuple[Any, ...]:
    """Twin domains after the live navigation of their views (``navigate_axis_domains``)."""
    from gsp.protocol import navigate_axis_domains

    out = tuple(domains)
    if not out:
        return out
    by_id = {view.id: view for view in authored}
    for view in live:
        before = by_id.get(view.id)
        if before is not None and (before.x_range, before.y_range) != (view.x_range, view.y_range):
            out = navigate_axis_domains(before, view, out)
    return out
