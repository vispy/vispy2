"""Matrix guides (DESIGN-r2): matshow/spy integer ticks and mirrored tick marks.

Matplotlib's ``matshow`` and ``spy`` install ``MaxNLocator(nbins=9, steps=[1, 2, 5, 10],
integer=True)`` on both axes and show x marks on both sides with labels on top. This
module recognises exactly that locator profile (V2) and the two-sided marks it comes
with (V1, CONTRACT item 1 checks). Anything else keeps the existing refusals.

The import never substitutes native nice ticks: the GSP tick spec carries Matplotlib's
own reading of the source view as a witness, and the provider compares the committed
native ticks with it, byte for byte, before every readback.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from matplotlib.axis import Axis, Tick

import numpy as np
from gsp.protocol import AxisDimension, AxisSide, TickSpec

MAXN_DIAGNOSTIC = "native-maxn-integer-ticks"
MIRROR_DIAGNOSTIC = "native-mirror-tick-marks"
MIRROR_SPINE_UNREPRESENTED = "mirror-side-spine-unrepresented"

# The native MAXN_INTEGER_V1 domain (datoviz axis_ticks.c): refused views draw nothing,
# so they are refused at import.
_MAXN_LIMIT = 32768.0
_MAXN_SPAN = 1.0e-4
_MAXN_CENTER = 100.0
_MAXN_MAX_TICKS = 32
_MAXN_LABEL_BYTES = 32

_LOCATOR_STATE = {
    "_nbins",
    "_symmetric",
    "_prune",
    "_min_n_ticks",
    "_steps",
    "_extended_steps",
    "_integer",
    "axis",
}
_FORMATTER_STATE = {
    "_format",
    "_locs",
    "_offset_threshold",
    "_orderOfMagnitude",
    "_powerlimits",
    "_scientific",
    "_useLocale",
    "_useMathText",
    "_useOffset",
    "_usetex",
    "axis",
    "offset",
}


class MatrixTicksRefused(ValueError):
    """The axis looks like a matrix axis but is outside the qualified profile."""


def _shadowed(obj: Any) -> bool:
    """An instance attribute that replaces a callable of its class."""
    cls = type(obj)
    return any(
        callable(value) and callable(getattr(cls, key, None)) for key, value in vars(obj).items()
    )


def is_maxn_profile(locator: Any) -> bool:
    """Exactly the matshow/spy MaxNLocator, with no extra or shadowed state."""
    from matplotlib.ticker import MaxNLocator

    if type(locator) is not MaxNLocator or set(vars(locator)) - {"axis"} != _LOCATOR_STATE - {
        "axis"
    }:
        return False
    if _shadowed(locator):
        return False
    steps = np.asarray(getattr(locator, "_steps"))  # normalised by MaxNLocator
    return (
        getattr(locator, "_nbins") == 9
        and steps.shape == (4,)
        and steps.tolist() == [1, 2, 5, 10]
        and getattr(locator, "_integer") is True
        and getattr(locator, "_symmetric") is False
        and getattr(locator, "_prune") is None
        and getattr(locator, "_min_n_ticks") == 2
    )


def maxn_tick_spec(axis: Any, source_id: str) -> TickSpec:
    """The auto-maxn-integer-v1 spec of a recognised axis, with Matplotlib's own reading."""
    from matplotlib.axes import Axes
    from matplotlib.ticker import ScalarFormatter

    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    if not is_maxn_profile(locator):
        raise MatrixTicksRefused(f"{source_id}: not the matshow/spy MaxNLocator profile")
    if type(axis.axes) is not Axes or axis.get_scale() != "linear":
        raise MatrixTicksRefused(f"{source_id}: integer matrix ticks need a linear Axes")
    if type(formatter) is not ScalarFormatter or set(vars(formatter)) != _FORMATTER_STATE:
        raise MatrixTicksRefused(f"{source_id}: integer matrix ticks need a stock ScalarFormatter")
    if _shadowed(formatter) or formatter.get_useMathText() or formatter.get_useLocale():
        raise MatrixTicksRefused(f"{source_id}: math text or locale tick labels are unsupported")
    if getattr(formatter, "_usetex"):
        raise MatrixTicksRefused(f"{source_id}: usetex tick labels are unsupported")
    start, end = (float(v) for v in axis.get_view_interval())
    lo, hi = min(start, end), max(start, end)
    if not (math.isfinite(lo) and math.isfinite(hi)) or max(abs(lo), abs(hi)) > _MAXN_LIMIT:
        raise MatrixTicksRefused(f"{source_id}: view outside the native integer tick domain")
    if hi - lo < _MAXN_SPAN or abs((lo + hi) * 0.5) >= _MAXN_CENTER * (hi - lo):
        raise MatrixTicksRefused(f"{source_id}: view too narrow for native integer ticks")
    values = tuple(float(v) for v in locator())
    labels = tuple(str(label) for label in formatter.format_ticks(list(values)))
    if formatter.get_offset():
        raise MatrixTicksRefused(f"{source_id}: tick label offset or scientific notation")
    if not 1 <= len(values) <= _MAXN_MAX_TICKS or len(labels) != len(values):
        raise MatrixTicksRefused(f"{source_id}: integer tick count outside the native range")
    if list(values) != sorted(set(values)) or not all(math.isfinite(v) for v in values):
        raise MatrixTicksRefused(f"{source_id}: unordered or nonfinite integer ticks")
    if any(not label or len(label.encode("utf-8")) >= _MAXN_LABEL_BYTES for label in labels):
        raise MatrixTicksRefused(f"{source_id}: empty or oversized integer tick labels")
    return TickSpec.auto_maxn_integer(values, labels)


@dataclass(frozen=True, slots=True)
class MirrorPlan:
    """A qualified two-sided major mark set: labels on ``side`` only, marks on both."""

    side: AxisSide
    opposite: AxisSide
    labels: bool
    spine: bool


_SIDES = {
    AxisDimension.X: (AxisSide.BOTTOM, AxisSide.TOP),
    AxisDimension.Y: (AxisSide.LEFT, AxisSide.RIGHT),
}


def _tick_markers(dimension: AxisDimension, direction: str) -> tuple[Any, Any]:
    from matplotlib.markers import TICKDOWN, TICKLEFT, TICKRIGHT, TICKUP

    if dimension is AxisDimension.X:
        inner, outer = TICKUP, TICKDOWN
    else:
        inner, outer = TICKRIGHT, TICKLEFT
    if direction == "out":
        return outer, inner
    if direction == "in":
        return inner, outer
    return ("|", "|") if dimension is AxisDimension.X else ("_", "_")


def _line_key(line: Any) -> tuple[Any, ...]:
    from matplotlib.colors import to_rgba

    return (
        float(line.get_markersize()),
        float(line.get_markeredgewidth()),
        to_rgba(line.get_markeredgecolor(), line.get_alpha()),
        to_rgba(line.get_markerfacecolor(), line.get_alpha()),
        line.get_linestyle(),
        float(line.get_zorder()),
        bool(line.get_clip_on()),
        line.get_snap(),
        line.get_antialiased(),
        line.get_rasterized(),
        line.get_sketch_params(),
    )


def _spine_key(spine: Any) -> tuple[Any, ...]:
    return (
        tuple(float(c) for c in spine.get_edgecolor()),
        float(spine.get_linewidth()),
        str(spine.get_linestyle()),
        str(spine.get_capstyle()),
        str(spine.get_joinstyle()),
        float(spine.get_zorder()),
        spine.get_alpha(),
        spine.get_position(),
        spine.get_sketch_params(),
    )


def _check_spine(ax: Any, name: str, context: str) -> bool:
    """Whether the stock spine ``name`` is painted; refuse custom spines."""
    from matplotlib.spines import Spine

    spine = ax.spines[name]
    if (
        type(spine) is not Spine
        or spine.spine_type != name
        or spine.get_path_effects()
        or _shadowed(spine)
        or spine.get_data_transform() != spine.get_spine_transform()
        or spine.get_position() not in (("outward", 0.0), ("outward", 0))
        or getattr(spine, "_bounds") is not None  # private state, absent from the stubs
        or spine.get_clip_path() is not None
    ):
        raise MatrixTicksRefused(f"{context}: custom, moved or bounded {name} spine")
    return bool(
        ax.get_frame_on()
        and spine.get_visible()
        and spine.get_linewidth() > 0
        and getattr(spine, "get_edgecolor")()[3] > 0
        and spine.get_linestyle() not in (None, "None", "none", " ", "")
    )


def _drawn_ticks(axis: Axis) -> list[Tick]:
    """The ticks Matplotlib actually draws (private ``Axis._update_ticks``, unstubbed)."""
    ticks: list[Tick] = getattr(axis, "_update_ticks")()
    return ticks


def mirror_plan(axis: Any, dimension: AxisDimension, context: str) -> MirrorPlan:
    """Qualify Matplotlib major marks on both sides of a matrix axis (V1).

    CONTRACT item 1: exact stock classes and transforms, no method shadows, custom clip or
    path effects; actual post-layout drawable ticks; tick1/label1 and tick2/label2 read
    separately; uniform per-tick masks; identical mark style on both sides; labels on one
    side at most; no visible minor tick. The opposite spine is represented only when it
    has the primary side's own stock style.
    """
    from matplotlib.axes import Axes
    from matplotlib.axis import XAxis, XTick, YAxis, YTick
    from matplotlib.lines import Line2D
    from matplotlib.text import Text

    ax = axis.axes
    axis_type, tick_type = (XAxis, XTick) if dimension is AxisDimension.X else (YAxis, YTick)
    if type(ax) is not Axes or type(axis) is not axis_type or axis.get_scale() != "linear":
        raise MatrixTicksRefused(f"{context}: mirrored marks need a plain linear Axes")
    if not is_maxn_profile(axis.get_major_locator()):
        raise MatrixTicksRefused(f"{context}: mirrored marks are qualified for matrix axes only")
    if _shadowed(axis):
        raise MatrixTicksRefused(f"{context}: instance-overridden axis behavior")
    drawn = _drawn_ticks(axis)
    major_ids = {id(t) for t in axis.majorTicks}
    majors = [t for t in drawn if id(t) in major_ids]
    minors = [t for t in drawn if id(t) not in major_ids]
    if any(t.tick1line.get_visible() or t.tick2line.get_visible() for t in minors):
        raise MatrixTicksRefused(f"{context}: minor ticks with mirrored marks are unsupported")
    if not majors:
        raise MatrixTicksRefused(f"{context}: no drawable major tick to mirror")
    which = "x" if dimension is AxisDimension.X else "y"
    tick1_transform = getattr(ax, f"get_{which}axis_transform")(which="tick1")
    tick2_transform = getattr(ax, f"get_{which}axis_transform")(which="tick2")
    masks: dict[str, set[bool]] = {"m1": set(), "m2": set(), "l1": set(), "l2": set()}
    keys1, keys2 = set(), set()
    for tick in majors:
        if type(tick) is not tick_type or _shadowed(tick):
            raise MatrixTicksRefused(f"{context}: custom tick class or behavior")
        for part in (tick.tick1line, tick.tick2line, tick.label1, tick.label2):
            expected = Line2D if part in (tick.tick1line, tick.tick2line) else Text
            if type(part) is not expected or _shadowed(part) or part.get_path_effects():
                raise MatrixTicksRefused(f"{context}: custom tick mark or label artist")
            if part.get_clip_path() is not None:
                raise MatrixTicksRefused(f"{context}: custom tick clip path")
        if (
            tick.tick1line.get_transform() != tick1_transform
            or tick.tick2line.get_transform() != tick2_transform
        ):
            raise MatrixTicksRefused(f"{context}: nonstandard tick mark transform")
        marker1, marker2 = _tick_markers(dimension, tick.get_tickdir())
        if tick.tick1line.get_marker() != marker1 or tick.tick2line.get_marker() != marker2:
            raise MatrixTicksRefused(f"{context}: tick markers do not follow the tick direction")
        masks["m1"].add(bool(tick.tick1line.get_visible()))
        masks["m2"].add(bool(tick.tick2line.get_visible()))
        masks["l1"].add(bool(tick.label1.get_visible() and tick.label1.get_text()))
        masks["l2"].add(bool(tick.label2.get_visible() and tick.label2.get_text()))
        keys1.add((tick.get_tickdir(), _line_key(tick.tick1line)))
        keys2.add((tick.get_tickdir(), _line_key(tick.tick2line)))
    if any(len(mask) != 1 for mask in masks.values()):
        raise MatrixTicksRefused(f"{context}: tick marks or labels hidden on only some ticks")
    if masks["m1"] != {True} or masks["m2"] != {True}:
        raise MatrixTicksRefused(f"{context}: marks are not drawn on both sides")
    if len(keys1) != 1 or keys1 != keys2:
        raise MatrixTicksRefused(f"{context}: the two sides' tick marks differ in style")
    labels1, labels2 = True in masks["l1"], True in masks["l2"]
    if labels1 and labels2:
        raise MatrixTicksRefused(f"{context}: tick labels on both sides are unsupported")
    first, second = _SIDES[dimension]
    side, opposite = (second, first) if labels2 else (first, second)
    if not (labels1 or labels2):
        label_position = str(axis.get_label_position())
        side, opposite = (second, first) if label_position in ("top", "right") else (first, second)
    primary_spine = _check_spine(ax, side.value, context)
    opposite_spine = _check_spine(ax, opposite.value, context)
    if opposite_spine and (
        not primary_spine
        or _spine_key(ax.spines[side.value]) != _spine_key(ax.spines[opposite.value])
    ):
        raise MatrixTicksRefused(
            f"{MIRROR_SPINE_UNREPRESENTED}: {context}: the {opposite.value} spine differs from "
            f"the {side.value} spine the mirror would draw"
        )
    return MirrorPlan(side, opposite, labels1 or labels2, opposite_spine)


def has_mirrored_marks(axis: Any) -> bool:
    """Whether Matplotlib shows major marks on both sides of ``axis`` (any tick)."""
    ticks = axis.get_major_ticks()
    return any(t.tick1line.get_visible() for t in ticks) and any(
        t.tick2line.get_visible() for t in ticks
    )
