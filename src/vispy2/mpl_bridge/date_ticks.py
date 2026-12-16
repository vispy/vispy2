"""Fixed and regenerating calendar ticks in Matplotlib's own floating-point epoch days."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, timezone
from functools import partial
from typing import Any, Iterator
from zoneinfo import ZoneInfo

import numpy as np

from .diagnostics import SemanticImportError


def is_date_axis(axis: Any) -> bool:
    from matplotlib import dates

    converter = type(axis.get_converter())
    return any(
        converter is cls
        for cls in (
            dates.DateConverter,
            dates.ConciseDateConverter,
            dates._SwitchableDateConverter,  # noqa: SLF001
        )
    )


def _timezone(value: Any, source_id: str) -> None:
    if value is not None and type(value) not in (timezone, ZoneInfo):
        raise SemanticImportError(f"{source_id}: unsupported date timezone")


def fixed_unit_labels(fmt: Any) -> bool:
    """Qualify labels supplied by set_ticks without running user callbacks."""
    from matplotlib import ticker
    from matplotlib.axis import Axis

    if type(fmt) is ticker.NullFormatter:
        return True
    if type(fmt) is ticker.FixedFormatter:
        return (
            type(fmt.offset_string) is str
            and type(fmt.seq) in (list, tuple, np.ndarray)
            and (type(getattr(fmt, "seq")) is not np.ndarray or getattr(fmt, "seq").ndim == 1)
            and all(type(label) in (str, np.str_) for label in fmt.seq)
        )
    if type(fmt) is ticker.FuncFormatter:
        func = fmt.func
        return (
            type(func) is partial
            and type(fmt.offset_string) is str
            and func.func is getattr(Axis, "_format_with_dict")  # noqa: SLF001
            and len(func.args) == 1
            and type(func.args[0]) is dict
            and not func.keywords
            and all(
                type(key) in (int, float, np.int32, np.int64, np.float32, np.float64)
                and type(label) in (str, np.str_)
                for key, label in func.args[0].items()
            )
        )
    return False


def check_fixed_unit_ticks(locator: Any, source_id: str, kind: str) -> None:
    locs = locator.locs
    if (
        type(locs) is not np.ndarray
        or locs.ndim != 1
        or locs.dtype.kind not in "iuf"
        or not np.isfinite(locs).all()
        or (locator.nbins is not None and (type(locator.nbins) is not int or locator.nbins < 2))
    ):
        raise SemanticImportError(f"{source_id}: expected finite fixed {kind} ticks")


def calendar_owner(axis: Any, owner: Any) -> bool:
    """Only stock shared axes in this figure may own the same ticker."""
    from matplotlib.axes import Axes

    if axis is owner:
        return True
    if type(owner) is not type(axis) or type(owner.axes) is not Axes:
        return False
    ax = axis.axes
    group = ax.get_shared_x_axes() if axis.axis_name == "x" else ax.get_shared_y_axes()
    return (
        owner.axes.figure is ax.figure
        and owner.axes in ax.figure.axes
        and owner is getattr(owner.axes, axis.axis_name + "axis")
        and group.joined(ax, owner.axes)
        and axis.major is owner.major
        and axis.minor is owner.minor
        and is_date_axis(owner)
    )


def check_date_axis(axis: Any, source_id: str) -> None:
    """Before findobj or autoscale, qualify every date-specific dispatch."""
    from matplotlib import dates, ticker
    from matplotlib.axes import Axes

    from datetime import datetime
    from matplotlib.lines import Line2D

    converter = axis.get_converter()
    locator = axis.get_major_locator()
    fmt = axis.get_major_formatter()
    if type(axis.axes) is not Axes or axis.get_scale() != "linear":
        raise SemanticImportError(f"{source_id}: dates require a linear Cartesian axis")
    automatic = type(locator) is dates.AutoDateLocator
    if not automatic and type(locator) is not ticker.FixedLocator:
        raise SemanticImportError(
            f"{source_id}: date unit converters require fixed ticks; explicit GSP ticks "
            "cannot regenerate calendar positions and labels during navigation"
        )
    if (
        type(axis.get_minor_locator()) is not ticker.NullLocator
        or type(axis.get_minor_formatter()) is not ticker.NullFormatter
    ):
        raise SemanticImportError(f"{source_id}: unsupported date minor ticks")
    fixed_labels = fixed_unit_labels(fmt)
    if not fixed_labels and not any(
        type(fmt) is cls
        for cls in (
            dates.DateFormatter,
            dates.AutoDateFormatter,
            dates.ConciseDateFormatter,
        )
    ):
        raise SemanticImportError(f"{source_id}: unsupported date formatter")
    # Include added methods, e.g. AutoDateFormatter probes _get_unit even
    # though FixedLocator does not define it.
    for obj in (converter, locator, fmt, axis.get_minor_locator(), axis.get_minor_formatter()):
        if any(
            callable(value) and (name == "_get_unit" or callable(getattr(type(obj), name, None)))
            for name, value in vars(obj).items()
        ):
            raise SemanticImportError(
                f"{source_id}: overridden date converter, locator or formatter"
            )
    if (locator.axis is not axis or fmt.axis is not axis) and not (
        automatic and locator.axis is fmt.axis and calendar_owner(axis, locator.axis)
    ):
        raise SemanticImportError(f"{source_id}: unsupported shared date ticker")
    _timezone(axis.get_units(), source_id)
    # set_xdata/set_ydata can leave conversion pending until layout or get_xydata.
    # A stock DateConverter still delegates to per-value datetime/tzinfo methods.
    for line in axis.axes.lines:
        if type(line) is not Line2D:
            raise SemanticImportError(f"{source_id}: custom date line is unsupported")
        original: object = (
            line.get_xdata(orig=True) if axis.axis_name == "x" else line.get_ydata(orig=True)
        )
        if type(original) is np.ndarray or type(original) is np.ma.MaskedArray:
            if original.dtype.kind in "Miuf":
                continue
            if original.dtype.kind != "O" or original.ndim != 1:
                raise SemanticImportError(f"{source_id}: unsupported date line values")
        elif type(original) is not list and type(original) is not tuple:
            raise SemanticImportError(f"{source_id}: unsupported date line container")
        for value in original:
            if type(value) is datetime:
                _timezone(value.tzinfo, source_id)
            elif type(value) not in (date, np.datetime64, int, float):
                raise SemanticImportError(f"{source_id}: unsupported date line value")
    if automatic:
        from .calendar_ticks import calendar_descriptor

        calendar_descriptor(axis, source_id)
        return
    check_fixed_unit_ticks(locator, source_id, "date")
    locs = locator.locs
    if not locs.size and type(fmt) is dates.ConciseDateFormatter:
        raise SemanticImportError(f"{source_id}: concise date formatting requires ticks")
    if getattr(fmt, "_usetex", False) is not False:
        raise SemanticImportError(f"{source_id}: unsupported TeX date formatting")
    if fixed_labels:
        tz = axis.get_units()
        valid = True
    elif type(fmt) is dates.DateFormatter:
        tz = fmt.tz
        valid = type(fmt.fmt) is str
    else:
        # AutoDateFormatter calls _get_unit on its nested locator. Concise
        # consults that locator's axis for the direction of its offset.
        if getattr(fmt, "_locator") is not locator:
            raise SemanticImportError(f"{source_id}: date formatter requires its fixed locator")
        tz = getattr(fmt, "_tz")
        if type(fmt) is dates.ConciseDateFormatter:
            valid = type(fmt.show_offset) is bool and all(
                type(seq) in (tuple, list) and len(seq) == 6 and all(type(s) is str for s in seq)
                for seq in (fmt.formats, fmt.zero_formats, fmt.offset_formats)
            )
        else:
            valid = (
                type(fmt.defaultfmt) is str
                and type(fmt.scaled) is dict
                and all(type(k) in (int, float) and type(v) is str for k, v in fmt.scaled.items())
            )
    if not valid:
        raise SemanticImportError(f"{source_id}: unsupported date format or callback")
    _timezone(tz, source_id)
    # Check the resolved subset (FixedLocator may subsample) before layout.
    values = locator()
    check_date_range(values, source_id, tz)
    if len(np.unique(values.astype(np.float32))) != len(values):
        raise SemanticImportError(f"{source_id}: date ticks collide at float32 precision")


def check_date_range(values: Any, source_id: str, tz: Any = timezone.utc) -> None:
    """Reject invalid dates before Matplotlib formats them or int64 micros wrap."""
    from matplotlib import dates

    try:
        days = np.asarray(values, dtype=float)
        if not np.isfinite(days).all() or np.any(np.abs(days) > date.max.toordinal()):
            raise ValueError("outside the span of years 1 through 9999")
        from collections.abc import Callable

        convert: Callable[[object, object], object] = dates.num2date
        convert(values, tz)
    except (ValueError, OverflowError) as exc:
        raise SemanticImportError(f"{source_id}: dates outside calendar range") from exc


@contextmanager
def preserve_date_formatters(formatters: list[Any]) -> Iterator[None]:
    """findobj itself can set locs, Auto's formatter and Concise's offset."""
    saved = [(fmt, vars(fmt).copy()) for fmt in formatters]
    try:
        yield
    finally:
        for fmt, state in saved:
            vars(fmt).clear()
            vars(fmt).update(state)


def automatic_calendar_origin(axis: Any) -> float | None:
    """Source epoch day corresponding to zero in float32 geometry."""
    from matplotlib import dates

    if not is_date_axis(axis) or type(axis.get_major_locator()) is not dates.AutoDateLocator:
        return None
    lo, hi = axis.get_view_interval()
    return float(lo) + (float(hi) - float(lo)) * 0.5
