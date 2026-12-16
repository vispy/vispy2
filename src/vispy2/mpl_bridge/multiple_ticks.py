"""Ticks slice 3a: MultipleLocator ticks and fixed/percent tick label formats.

Recognised exactly:

- a stock ``MultipleLocator(base, offset)`` major locator on a linear primary axis,
  labelled by ``StrMethodFormatter('{x:.Nf}')``, a stock ``PercentFormatter`` or a
  ``ScalarFormatter`` whose source view needs no offset or exponent, with a
  ``NullLocator`` or ``MultipleLocator(minor_base)`` minor locator and unlabelled minors;
- a stock ``AutoLocator`` labelled by a stock ``PercentFormatter`` (positions are the
  native automatic ticks, a declared adaptation; labels follow Matplotlib's formatter).

MultipleLocator specs carry Matplotlib's drawn reading of the source view (the ticks
``Axis._update_ticks`` draws, their label text and the drawn minors) as a witness; the
provider compares the committed native ticks with it before every capture (C1, C2).
Everything else keeps the existing refusals.
"""

from __future__ import annotations

import math
import re
from typing import Any

from gsp.protocol import TickLabelFormat, TickSpec

MULTIPLE_DIAGNOSTIC = "native-multiple-ticks"
PERCENT_DIAGNOSTIC = "native-percent-labels"

# Native committed state (datoviz DVZ_AXIS_MAX_MAJOR_STATE, label size incl. NUL,
# DVZ_AXIS_MAX_MINOR_TICKS) and label format limits.
_MAX_MAJORS = 32
_LABEL_BYTES = 32
_MAX_MINORS = 128
_MAX_DECIMALS = 15
_SYMBOL_BYTES = 7
_FIXED_FORMAT = re.compile(r"\{x:\.(\d{1,2})f\}")
_SCALAR_FORMAT = re.compile(r"%1\.(\d{1,2})f")


class MultipleTicksRefused(ValueError):
    """The axis is outside the qualified slice 3a profile."""


def _shadowed(obj: Any) -> bool:
    cls = type(obj)
    return any(
        callable(value) and callable(getattr(cls, key, None)) for key, value in vars(obj).items()
    )


def _stock_multiple(locator: Any) -> bool:
    from matplotlib.ticker import MultipleLocator, _Edge_integer

    if type(locator) is not MultipleLocator or not set(vars(locator)) <= {
        "_edge",
        "_offset",
        "axis",
    }:
        return False
    edge = getattr(locator, "_edge")
    return (
        type(edge) is _Edge_integer
        and getattr(edge, "_offset") == 0  # MultipleLocator uses edge offset 0
        and not _shadowed(locator)
    )


def is_multiple_profile(locator: Any) -> bool:
    """A stock MultipleLocator (its formatter and minors are checked by the spec)."""
    return _stock_multiple(locator)


def label_format(formatter: Any, source_id: str) -> TickLabelFormat | None:
    """The TickLabelFormat of a stock fixed or percent formatter, or None."""
    import matplotlib
    from matplotlib.ticker import PercentFormatter, StrMethodFormatter

    ascii_minus = not bool(matplotlib.rcParams["axes.unicode_minus"])  # C5
    if _shadowed(formatter):
        return None
    if type(formatter) is StrMethodFormatter:
        if set(vars(formatter)) - {"axis", "locs", "_locs"} != {"fmt"}:
            return None
        match = _FIXED_FORMAT.fullmatch(formatter.fmt)
        if match is None or int(match.group(1)) > _MAX_DECIMALS:
            return None
        return TickLabelFormat.fixed(int(match.group(1)), ascii_minus=ascii_minus)
    if type(formatter) is PercentFormatter:
        if set(vars(formatter)) - {"axis", "locs", "_locs"} != {
            "xmax",
            "decimals",
            "_symbol",
            "_is_latex",
        }:
            return None
        if getattr(formatter, "_is_latex") or matplotlib.rcParams["text.usetex"]:
            raise MultipleTicksRefused(f"{source_id}: LaTeX percent labels are unsupported")
        decimals = formatter.decimals
        if decimals is not None and (
            isinstance(decimals, bool)
            or not isinstance(decimals, int)
            or not 0 <= decimals <= _MAX_DECIMALS
        ):
            raise MultipleTicksRefused(f"{source_id}: percent decimals {decimals!r} unsupported")
        symbol = formatter.symbol
        if type(symbol) is not str or "\0" in symbol or len(symbol.encode()) > _SYMBOL_BYTES:
            raise MultipleTicksRefused(f"{source_id}: percent symbol {symbol!r} unsupported")
        xmax = float(formatter.xmax)
        if not math.isfinite(xmax) or xmax == 0:
            raise MultipleTicksRefused(f"{source_id}: percent xmax must be finite and nonzero")
        return TickLabelFormat.percent(xmax, decimals, symbol, ascii_minus=ascii_minus)
    return None


def _scalar_label_format(formatter: Any, source_id: str) -> TickLabelFormat:
    """The fixed format a stock ScalarFormatter chose for the ticks it just formatted.

    Its decimals depend on the view. That is exact here because the provider verifies
    the labels of auto-multiple-v1 ticks and refuses a navigated view. Offsets,
    exponents, math text and locale grouping have no TickLabelFormat and are refused.
    """
    import matplotlib

    if _shadowed(formatter):
        raise MultipleTicksRefused(f"{source_id}: custom ScalarFormatter state")
    if formatter.get_offset():
        raise MultipleTicksRefused(
            f"{source_id}: offset/scientific MultipleLocator labels are unsupported"
        )
    state = vars(formatter)
    # Matplotlib 3.11 made the resolved format string private.
    match = _SCALAR_FORMAT.fullmatch(state.get("_format", state.get("format", "")))
    if match is None or int(match.group(1)) > _MAX_DECIMALS or formatter.get_useLocale():
        raise MultipleTicksRefused(
            f"{source_id}: math text, locale or over-precise ScalarFormatter labels are unsupported"
        )
    return TickLabelFormat.fixed(
        int(match.group(1)), ascii_minus=not bool(matplotlib.rcParams["axes.unicode_minus"])
    )


def _check_axis(axis: Any, source_id: str) -> tuple[float, float]:
    from matplotlib.axes import Axes

    if type(axis.axes) is not Axes or axis.get_scale() != "linear":
        raise MultipleTicksRefused(f"{source_id}: slice 3a ticks need a linear Axes")
    twins = getattr(axis.axes, "_twinned_axes").get_siblings(axis.axes)  # noqa: SLF001 - no public getter
    if len(twins) > 1 and min(twins, key=axis.axes.figure.axes.index) is not axis.axes:
        raise MultipleTicksRefused(f"{source_id}: slice 3a ticks on a twin axis are unsupported")
    if axis.get_converter() is not None:
        raise MultipleTicksRefused(f"{source_id}: unit converters are unsupported")
    start, end = (float(v) for v in axis.get_view_interval())
    if not (math.isfinite(start) and math.isfinite(end)) or start == end:
        raise MultipleTicksRefused(f"{source_id}: empty or nonfinite view")
    return start, end


def _check_reference(fmt: TickLabelFormat, values: Any, labels: Any, view: Any, sid: str) -> None:
    """The GSP reference rule must reproduce Matplotlib's labels (C3/C4/C5)."""
    for value, label in zip(values, labels):
        if fmt.format(value, *view) != label:
            raise MultipleTicksRefused(
                f"{sid}: the label format rule gives {fmt.format(value, *view)!r} for "
                f"{value!r}, Matplotlib draws {label!r}"
            )


def multiple_tick_spec(axis: Any, source_id: str) -> TickSpec:
    """The auto-multiple-v1 spec of a recognised axis, with Matplotlib's drawn reading."""
    from matplotlib.ticker import MultipleLocator, NullLocator, ScalarFormatter

    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    if not _stock_multiple(locator):
        raise MultipleTicksRefused(f"{source_id}: not a stock MultipleLocator")
    start, end = _check_axis(axis, source_id)
    fmt = label_format(formatter, source_id)
    if fmt is None and type(formatter) is not ScalarFormatter:
        raise MultipleTicksRefused(
            f"{source_id}: unsupported locator or formatter (MultipleLocator ticks need "
            "ScalarFormatter, StrMethodFormatter('{x:.Nf}') or PercentFormatter labels)"
        )
    minor_locator = axis.get_minor_locator()
    minor_base = None
    if type(minor_locator) is MultipleLocator:
        if not _stock_multiple(minor_locator) or getattr(minor_locator, "_offset") != 0:
            raise MultipleTicksRefused(f"{source_id}: offset or custom minor MultipleLocator")
        minor_base = float(getattr(minor_locator, "_edge").step)
    elif type(minor_locator) is not NullLocator:
        raise MultipleTicksRefused(
            f"{source_id}: MultipleLocator majors take no minors or MultipleLocator minors"
        )
    if axis.remove_overlapping_locs is not True:
        raise MultipleTicksRefused(f"{source_id}: overlapping minor ticks are unsupported")
    drawn = axis._update_ticks()  # noqa: SLF001 - the ticks Matplotlib actually draws (C1)
    major_ids = {id(t) for t in axis.majorTicks}
    majors = [t for t in drawn if id(t) in major_ids]
    minors = [t for t in drawn if id(t) not in major_ids]
    values = tuple(float(t.get_loc()) for t in majors)
    labels = tuple(str(t.label1.get_text()) for t in majors)
    minor_values = tuple(float(t.get_loc()) for t in minors)
    if any(
        (t.label1.get_visible() and t.label1.get_text())
        or (t.label2.get_visible() and t.label2.get_text())
        for t in minors
    ):
        raise MultipleTicksRefused(f"{source_id}: labelled minor ticks are unsupported")
    if not 1 <= len(values) <= _MAX_MAJORS:
        raise MultipleTicksRefused(f"{source_id}: {len(values)} major ticks in view")
    if len(minor_values) > _MAX_MINORS:
        raise MultipleTicksRefused(f"{source_id}: {len(minor_values)} minor ticks in view")
    for seq in (values, minor_values):
        if list(seq) != sorted(set(seq)) or not all(math.isfinite(v) for v in seq):
            raise MultipleTicksRefused(f"{source_id}: unordered or nonfinite ticks")
    if any(not label or len(label.encode("utf-8")) >= _LABEL_BYTES for label in labels):
        raise MultipleTicksRefused(f"{source_id}: empty or oversized tick labels")
    if fmt is None:  # ScalarFormatter resolves its precision while formatting the ticks.
        fmt = _scalar_label_format(formatter, source_id)
    _check_reference(fmt, values, labels, (start, end), source_id)
    if minor_values:
        # C2: a kept minor within twice the removal tolerance of a major is ambiguous.
        raw = tuple(float(v) for v in locator.tick_values(start, end))
        tol = abs(end - start) * 1e-5
        if any(abs(m - r) <= 2 * tol for m in minor_values for r in raw):
            raise MultipleTicksRefused(
                f"{source_id}: a minor tick lies within twice the removal tolerance of a major"
            )
    return TickSpec.auto_multiple(
        float(locator._edge.step),  # noqa: SLF001
        float(locator._offset),  # noqa: SLF001
        fmt,
        values,
        labels,
        minor_base=minor_base,
        source_minor_values=minor_values if minor_base is not None else (),
    )


def percent_auto_spec(axis: Any, source_id: str) -> TickSpec:
    """Automatic linear ticks labelled by a stock PercentFormatter (hist#fig01 profile)."""
    from matplotlib.ticker import NullLocator, PercentFormatter

    formatter = axis.get_major_formatter()
    if type(formatter) is not PercentFormatter:
        raise MultipleTicksRefused(f"{source_id}: not a PercentFormatter")
    start, end = _check_axis(axis, source_id)
    if type(axis.get_minor_locator()) is not NullLocator:
        raise MultipleTicksRefused(f"{source_id}: minor ticks with percent labels are unsupported")
    fmt = label_format(formatter, source_id)
    if fmt is None:
        raise MultipleTicksRefused(f"{source_id}: custom PercentFormatter state")
    # Matplotlib's own labels on its own ticks must follow the reference rule.
    drawn = axis._update_ticks()  # noqa: SLF001
    major_ids = {id(t) for t in axis.majorTicks}
    majors = [t for t in drawn if id(t) in major_ids]
    _check_reference(
        fmt,
        tuple(float(t.get_loc()) for t in majors),
        tuple(str(t.label1.get_text()) for t in majors),
        (start, end),
        source_id,
    )
    return TickSpec(label_format=fmt)
