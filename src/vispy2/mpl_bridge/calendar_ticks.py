"""Checked UTC locator and formatter authority used by the Matplotlib importer."""

from __future__ import annotations
from datetime import timezone
import locale
from typing import Any
from zoneinfo import ZoneInfo
import numpy as np
from gsp.protocol import (
    CalendarTickSpecV1,
    CalendarCoordinatesV1,
    CalendarLocatorV1,
    CalendarFormatterV1,
    CalendarResolverInputV1,
    resolve_calendar_ticks,
)
from .diagnostics import SemanticImportError


def _utc(tz: Any) -> bool:
    return (
        tz is None or tz is timezone.utc or (type(tz) is ZoneInfo and tz.key in ("UTC", "Etc/UTC"))
    )


def calendar_descriptor(axis: Any, source_id: str) -> CalendarTickSpecV1:
    """Copy plain stock configuration before calling into locator or formatter code."""
    from matplotlib import dates, rcParams

    from .date_ticks import calendar_owner, is_date_axis
    from matplotlib import ticker
    from matplotlib.axes import Axes

    loc = axis.get_major_locator()
    fmt = axis.get_major_formatter()
    if (
        not is_date_axis(axis)
        or type(axis.axes) is not Axes
        or axis.get_scale() != "linear"
        or type(axis.get_minor_locator()) is not ticker.NullLocator
        or type(axis.get_minor_formatter()) is not ticker.NullFormatter
    ):
        raise SemanticImportError(
            f"{source_id}: automatic calendar requires a stock linear date axis"
        )
    if type(loc) is not dates.AutoDateLocator or not any(
        type(fmt) is cls
        for cls in (
            dates.DateFormatter,
            dates.ConciseDateFormatter,
            dates.AutoDateFormatter,
        )
    ):
        raise SemanticImportError(
            f"{source_id}: date unit converters with automatic calendar navigation require a stock literal DateFormatter, AutoDateFormatter or ConciseDateFormatter"
        )
    for obj in (
        axis.get_converter(),
        loc,
        fmt,
        axis.get_minor_locator(),
        axis.get_minor_formatter(),
    ):
        if any(
            name == "_get_unit" or callable(getattr(type(obj), name, None)) for name in vars(obj)
        ):
            raise SemanticImportError(
                f"{source_id}: overridden date converter, locator or formatter"
            )
    if (
        not _utc(loc.tz)
        or not _utc(axis.get_units())
        or not _utc(fmt.tz if type(fmt) is dates.DateFormatter else fmt._tz)
        or rcParams["timezone"] not in ("UTC", "Etc/UTC")
        or locale.setlocale(locale.LC_TIME) not in ("C", "POSIX", "C.UTF-8", "C.utf8")
    ):
        raise SemanticImportError(f"{source_id}: automatic calendar ticks require UTC and C locale")
    from collections.abc import Callable

    make_locator: Callable[..., dates.AutoDateLocator] = dates.AutoDateLocator
    epoch: Callable[[], str] = dates.get_epoch
    expected = make_locator(tz=timezone.utc)
    if (
        loc.axis is not fmt.axis
        or not calendar_owner(axis, loc.axis)
        or fmt._usetex is not False
        or type(loc._freqs) is not list
        or any(type(x) is not int for x in loc._freqs)
        or loc._freqs != expected._freqs
        or type(loc._byranges) is not list
        or any(x is not None and type(x) is not range for x in loc._byranges)
        or loc._byranges != expected._byranges
        or type(loc.maxticks) is not dict
        or type(loc.intervald) is not dict
        or any(type(k) is not int for k in (*loc.maxticks, *loc.intervald))
    ):
        raise SemanticImportError(f"{source_id}: unsupported automatic calendar overrides")
    try:
        if any(
            type(values) not in (tuple, list) or len(values) > 64
            for values in loc.intervald.values()
        ):
            raise ValueError("intervals must be a bounded plain sequence")
        locator = CalendarLocatorV1(
            minticks=loc.minticks,
            maxticks=tuple(loc.maxticks.items()),
            intervals=tuple((key, tuple(values)) for key, values in loc.intervald.items()),
            interval_multiples=loc.interval_multiples,
        )
        if not locator.interval_multiples:
            raise ValueError("unsnapped calendar recurrence is unsupported")
        if type(fmt) is dates.DateFormatter:
            formatter = CalendarFormatterV1(format=fmt.fmt)
        elif type(fmt) is dates.AutoDateFormatter:
            if fmt._locator is not loc or type(fmt.scaled) is not dict or len(fmt.scaled) > 64:
                raise ValueError(
                    "automatic formatter requires the active locator and a bounded literal table"
                )
            formatter = CalendarFormatterV1(
                kind="auto-date", scaled=tuple(fmt.scaled.items()), default_format=fmt.defaultfmt
            )
            if any(
                len(x.encode("utf-8")) >= 128
                for x in (formatter.default_format, *(s for _, s in formatter.scaled))
            ):
                raise ValueError("calendar format exceeds 127 UTF-8 bytes")
        else:
            if fmt._locator is not loc:
                raise ValueError("concise date formatter must use the active locator")
            formatter = CalendarFormatterV1(
                kind="concise-date",
                formats=fmt.formats,
                zero_formats=fmt.zero_formats,
                offset_formats=fmt.offset_formats,
                show_offset=fmt.show_offset,
            )
        return CalendarTickSpecV1(
            coordinates=CalendarCoordinatesV1(epoch=epoch()),
            locator=locator,
            formatter=formatter,
        )
    except (ValueError, TypeError) as exc:
        raise SemanticImportError(
            f"{source_id}: unsupported automatic calendar authority: {exc}"
        ) from exc


def checked_calendar(axis: Any, source_id: str) -> CalendarTickSpecV1:
    """Check the current source reading without making those ticks the retained authority."""
    descriptor = calendar_descriptor(axis, source_id)
    pixels = axis.axes.bbox.width if axis.axis_name == "x" else axis.axes.bbox.height
    left, right = map(float, axis.get_view_interval())
    limits = left, right
    low, high = map(float, axis.get_data_interval())
    data = low, high
    if not np.isfinite(data).all() or data[0] == data[1]:
        data = limits
    try:
        reading = resolve_calendar_ticks(
            descriptor,
            CalendarResolverInputV1(limits, data, float(pixels), float(axis.axes.figure.dpi), 0),
        )
        values = axis.get_majorticklocs()
        fmt = axis.get_major_formatter()
        labels = tuple(fmt.format_ticks(values))
        if (
            not np.array_equal(values, reading.values)
            or labels != reading.labels
            or fmt.get_offset() != reading.offset_text
        ):
            raise ValueError(
                "the current stock calendar reading differs from the portable resolver"
            )
        if any(len(x.encode("utf-8")) >= 128 for x in (*labels, reading.offset_text)):
            raise ValueError("calendar text exceeds 127 UTF-8 bytes")
    except (ValueError, TypeError, OverflowError) as exc:
        raise SemanticImportError(f"{source_id}: calendar reading unsupported: {exc}") from exc
    return descriptor
