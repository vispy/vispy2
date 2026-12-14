"""Authored controls for fixed calendar ticks on navigable Cartesian views."""

import datetime as dt

import numpy as np
import pytest

from gsp.protocol import TickSpecKind
from vispy2.mpl_bridge import SemanticImportError, compile_figure

dates = pytest.importorskip("matplotlib.dates")
ticker = pytest.importorskip("matplotlib.ticker")
Figure = pytest.importorskip("matplotlib.figure").Figure


def _line():
    figure = Figure()
    ax = figure.subplots()
    days = np.arange("2024-02-01", "2024-03-01", 7, dtype="datetime64[D]")
    ax.plot(days, np.arange(len(days)))
    return figure, ax, days


@pytest.mark.parametrize("dimension", ["x", "y"])
def test_temporal_limits_and_converted_coordinates(dimension):
    figure = Figure()
    ax = figure.subplots()
    zone = dt.timezone(dt.timedelta(hours=5, minutes=30))
    days = [dt.datetime(2024, 1, d, 2, tzinfo=zone) for d in (1, 11, 21)]
    coords = (days, [1, 3, 2])
    (line,) = ax.plot(*(coords if dimension == "x" else coords[::-1]))
    axis = getattr(ax, dimension + "axis")
    axis.set_ticks(days)
    axis.set_major_formatter(dates.DateFormatter("%Y-%m-%d %H:%M %z", tz=zone))
    getattr(ax, f"set_{dimension}lim")(days[-1], days[0])
    original = line.get_xydata().copy()
    canvas = figure.canvas
    result = compile_figure(figure)
    guide = next(g for g in result.scene.axis_guides if g.id.endswith(":" + dimension))
    assert guide.tick_spec.kind is TickSpecKind.EXPLICIT
    assert guide.tick_spec.explicit_values == tuple(dates.date2num(days))
    assert guide.tick_spec.explicit_labels == tuple(d.strftime("%Y-%m-%d %H:%M %z") for d in days)
    limits = tuple(dates.date2num(days[::-2]))
    assert getattr(result.scene.views2d[0], dimension + "_range") == limits
    assert tuple(axis.get_view_interval()) == limits
    assert figure.canvas is canvas
    np.testing.assert_array_equal(line.get_xydata(), original)
    np.testing.assert_array_equal(result.scene.visuals[0].positions, original)
    assert any(d.code == "native-fixed-date-ticks" for d in result.report)


@pytest.mark.parametrize("year", [1970, 2024])
def test_microseconds_require_representable_epoch_days(year):
    figure = Figure()
    ax = figure.subplots()
    times = [dt.datetime(year, 1, 1, microsecond=i) for i in (0, 10, 20)]
    ax.plot(times, [1, 2, 1])
    ax.set_xticks(times)
    ax.xaxis.set_major_formatter(dates.DateFormatter("%S.%f"))
    if year == 2024:
        with pytest.raises(SemanticImportError, match="float32 precision"):
            compile_figure(figure)
        return
    result = compile_figure(figure)
    spec = result.scene.axis_guides[0].tick_spec
    assert spec.explicit_labels == ("00.000000", "00.000010", "00.000020")
    np.testing.assert_array_equal(result.scene.visuals[0].positions[:, 0], dates.date2num(times))


@pytest.mark.parametrize("offset", [True, False])
def test_concise_fixed_subset_and_source_restoration(offset):
    figure, ax, days = _line()
    locator = ticker.FixedLocator(dates.date2num(days), nbins=3)
    ax.xaxis.set_major_locator(locator)
    fmt = dates.ConciseDateFormatter(locator, show_offset=offset)
    ax.xaxis.set_major_formatter(fmt)
    before = vars(fmt).copy()
    limits = ax.get_xlim()
    if offset:
        with pytest.raises(SemanticImportError, match="offset"):
            compile_figure(figure)
    else:
        result = compile_figure(figure)
        spec = result.scene.axis_guides[0].tick_spec
        assert spec.explicit_values == tuple(locator())
        assert spec.explicit_labels == ("Feb", "15", "29")
    assert vars(fmt) == before
    assert ax.xaxis.get_major_formatter() is fmt
    assert ax.xaxis.get_major_locator() is locator
    assert ax.get_xlim() == limits


def test_translucent_fill_between_with_fixed_dates():
    figure = Figure()
    ax = figure.subplots()
    days = [dt.date(2023, 1, d) for d in (1, 11, 21)]
    band = ax.fill_between(days, [1, 2, 1], alpha=0.5)
    ax.set_xticks(days)
    ax.xaxis.set_major_formatter(dates.AutoDateFormatter(ax.xaxis.get_major_locator()))
    result = compile_figure(figure)
    (visual,) = result.scene.visuals
    np.testing.assert_array_equal(np.unique(visual.positions[:, 0]), dates.date2num(days))
    assert result.scene.axis_guides[0].tick_spec.explicit_labels == tuple(map(str, days))
    assert band.get_alpha() == 0.5
    assert np.all(visual.colors[..., 3] == 128)


@pytest.mark.parametrize("dimension", ["x", "y"])
@pytest.mark.parametrize("concise", [False, True])
def test_automatic_calendar_regenerates_in_source_units(dimension, concise):
    from gsp.protocol import CalendarResolverInputV1, resolve_calendar_ticks

    figure = Figure()
    ax = figure.subplots()
    days = [dt.datetime(2024, 2, 1, 12) + dt.timedelta(minutes=17 * i) for i in range(50)]
    coords = (days, np.arange(len(days)))
    ax.plot(*(coords if dimension == "x" else coords[::-1]))
    axis = getattr(ax, dimension + "axis")
    loc = dates.AutoDateLocator(minticks=3, maxticks=7)
    fmt = dates.ConciseDateFormatter(loc) if concise else dates.DateFormatter("%H:%M")
    axis.set_major_locator(loc)
    axis.set_major_formatter(fmt)
    initial = (loc._freq, fmt.get_offset())
    scene = compile_figure(figure).scene
    assert (loc._freq, fmt.get_offset()) == initial
    guide = next(g for g in scene.axis_guides if g.dimension.value == dimension)
    assert guide.tick_spec.kind is TickSpecKind.CALENDAR_V1
    assert not guide.tick_spec.explicit_values
    np.testing.assert_array_equal(
        scene.visuals[0].positions[:, int(dimension == "y")], dates.date2num(days)
    )
    values = []
    for i, (lo, hi) in enumerate([(days[0], days[-1]), (days[6], days[2])]):
        getattr(ax, "set_" + dimension + "lim")(lo, hi)
        limits = tuple(map(float, axis.get_view_interval()))
        req = CalendarResolverInputV1(
            limits, tuple(map(float, axis.get_data_interval())), 400.0, 96.0, i
        )
        reading = resolve_calendar_ticks(guide.tick_spec.calendar, req)
        original = axis.get_majorticklocs()
        np.testing.assert_array_equal(reading.values, original)
        assert tuple(fmt.format_ticks(original)) == reading.labels
        assert fmt.get_offset() == reading.offset_text
        values.append(reading.values)
    assert values[0] != values[1]


def test_automatic_calendar_unqualified_formatter_is_not_frozen():
    figure, _, _ = _line()
    with pytest.raises(SemanticImportError, match="navigation"):
        compile_figure(figure)


@pytest.mark.parametrize("case", ["locator", "formatter", "unsnapped", "zone", "micros", "nested"])
def test_automatic_calendar_rejects_unsupported_authority_before_callbacks(case):
    figure, ax, days = _line()
    locator = dates.AutoDateLocator(interval_multiples=case != "unsnapped")
    fmt = dates.ConciseDateFormatter(dates.AutoDateLocator() if case == "nested" else locator)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(fmt)
    if case == "zone":
        locator.tz = dt.timezone(dt.timedelta(hours=1))
    if case == "micros":
        ax.set_xlim(days[0], days[0] + np.timedelta64(501, "us"))
    if case in ("locator", "formatter"):

        def poison(*_args):
            pytest.fail("unapproved callback executed")

        if case == "locator":
            locator.tick_values = poison
        else:
            fmt.format_ticks = poison
    with pytest.raises(SemanticImportError, match="calendar|overridden"):
        compile_figure(figure)


def test_fixed_dates_keep_offscreen_ticks_during_navigation():
    figure, ax, days = _line()
    ax.set_xticks(days)
    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y-%m-%d"))
    full = compile_figure(figure).scene.axis_guides[0].tick_spec
    ax.set_xlim(days[0], days[1])
    zoomed = compile_figure(figure).scene.axis_guides[0].tick_spec
    assert zoomed == full
    assert zoomed.explicit_labels == tuple(map(str, days))


@pytest.mark.parametrize("value", [np.nan, np.inf, 4e6])
def test_invalid_date_ticks(value):
    figure, ax, _ = _line()
    ax.xaxis.set_major_locator(ticker.FixedLocator([0, value]))
    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y"))
    with pytest.raises(SemanticImportError, match="finite|calendar range"):
        compile_figure(figure)


@pytest.mark.parametrize(
    "case", ["converter", "formatter", "scaled", "nested", "added", "minor", "override", "locator"]
)
def test_refuse_before_callbacks(case, monkeypatch):
    figure, ax, days = _line()
    axis = ax.xaxis
    axis.set_ticks(days)
    locator = axis.get_major_locator()
    fmt = dates.DateFormatter("%Y")
    calls = []

    def poison(*args, **kwargs):
        calls.append(True)
        raise AssertionError("unexpected dispatch")

    class CustomDateFormatter(dates.DateFormatter):
        __call__ = poison

    class CustomLocator(ticker.FixedLocator):
        __call__ = poison
        _get_unit = poison

    if case == "converter":
        monkeypatch.setattr(axis.get_converter(), "convert", poison)
    elif case == "formatter":
        fmt = CustomDateFormatter("%Y")
    elif case == "scaled":
        fmt = dates.AutoDateFormatter(locator)
        fmt.scaled[1] = poison
    elif case == "nested":
        fmt = dates.AutoDateFormatter(CustomLocator([1]))
    elif case == "added":
        locator._get_unit = poison
        fmt = dates.AutoDateFormatter(locator)
    elif case == "minor":
        axis.set_minor_formatter(ticker.FuncFormatter(poison))
    elif case == "override":
        fmt.format_ticks = poison
    else:
        axis.set_major_locator(CustomLocator([1]))
    axis.set_major_formatter(fmt)
    with pytest.raises(SemanticImportError):
        compile_figure(figure)
    assert not calls


def test_out_of_calendar_limits():
    figure, ax, days = _line()
    ax.set_xticks(days)
    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y"))
    ax.set_xlim(0, 4e6)
    with pytest.raises(SemanticImportError, match="calendar range"):
        compile_figure(figure)


@pytest.mark.parametrize("case", ["datetime", "tzinfo"])
def test_pending_conversion_never_calls_custom_datetime_behavior(case):
    calls = []

    class CustomDate(dt.datetime):
        def astimezone(self, *args, **kwargs):
            calls.append("astimezone")
            return super().astimezone(*args, **kwargs)

    class CustomZone(dt.tzinfo):
        def utcoffset(self, value):
            calls.append("utcoffset")
            return dt.timedelta(0)

    figure, ax, days = _line()
    ax.set_xticks(days)
    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y-%m-%d"))
    cls = CustomDate if case == "datetime" else dt.datetime
    zone = CustomZone() if case == "tzinfo" else dt.timezone.utc
    ax.lines[0].set_xdata([cls(2024, 2, i + 1, tzinfo=zone) for i in range(len(days))])
    with pytest.raises(SemanticImportError, match="unsupported date"):
        compile_figure(figure)
    assert not calls


@pytest.mark.parametrize("dimension", ["x", "y"])
@pytest.mark.parametrize("formatter", ["set_ticks", "fixed", "null"])
def test_fixed_date_labels_preserve_source_and_navigation(dimension, formatter):
    figure = Figure()
    ax = figure.subplots()
    zone = dt.timezone(dt.timedelta(hours=-7))
    days = [dt.datetime(2024, 1, d, tzinfo=zone) for d in (1, 11, 21)]
    coords = (days, [1, 3, 2])
    (line,) = ax.plot(*(coords if dimension == "x" else coords[::-1]))
    axis = getattr(ax, dimension + "axis")
    labels = ["first", "middle", "last"]
    axis.set_ticks(days, labels=labels)
    if formatter == "fixed":
        axis.set_major_formatter(ticker.FixedFormatter(labels))
    elif formatter == "null":
        axis.set_major_formatter(ticker.NullFormatter())
        labels = ["", "", ""]
    if dimension == "x" and formatter != "null":
        ax.tick_params("x", rotation=45, rotation_mode="xtick")
    locator, fmt = axis.get_major_locator(), axis.get_major_formatter()
    original = line.get_xydata().copy()
    before = vars(fmt).copy()
    canvas = figure.canvas
    specs = []
    for limits in (days[::-2], days[:2]):
        getattr(ax, f"set_{dimension}lim")(*limits)
        result = compile_figure(figure)
        guide = next(g for g in result.scene.axis_guides if g.id.endswith(":" + dimension))
        specs.append(guide.tick_spec)
        assert guide.tick_spec.explicit_values == tuple(dates.date2num(days))
        assert guide.tick_spec.explicit_labels == tuple(labels)
        # NullFormatter leaves Text visibility enabled; the explicit strings are empty.
        assert guide.tick_labels_visible
        if dimension == "x" and formatter != "null":
            assert guide.tick_label_rotation_rad == pytest.approx(np.pi / 4)
        np.testing.assert_array_equal(result.scene.visuals[0].positions, original)
        assert axis.get_major_locator() is locator
        assert axis.get_major_formatter() is fmt
        assert vars(fmt) == before
        assert figure.canvas is canvas
    assert specs[0] == specs[1]


@pytest.mark.parametrize("nbins", [None, 3])
def test_dates_with_empty_fixed_ticks_keep_data_and_no_ticks(nbins):
    figure, ax, _ = _line()
    original = ax.lines[0].get_xydata().copy()
    ax.xaxis.set_major_locator(ticker.FixedLocator([], nbins=nbins))
    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y"))
    result = compile_figure(figure)
    guide = next(g for g in result.scene.axis_guides if g.id.endswith(":x"))
    assert guide.tick_spec.kind is TickSpecKind.NONE
    np.testing.assert_array_equal(result.scene.visuals[0].positions, original)


@pytest.mark.parametrize(
    "case", ["callback", "lookup", "sequence", "scalar-array", "offset", "override"]
)
def test_fixed_date_labels_reject_custom_behavior_before_dispatch(case):
    from functools import partial

    from matplotlib.axis import Axis

    figure, ax, days = _line()
    ax.set_xticks(days, labels=["a"] * len(days))
    calls = []

    def poison(*args, **kwargs):
        calls.append(True)
        raise AssertionError("unexpected date label callback")

    class CustomLabel(str):
        __str__ = poison

    if case == "callback":
        fmt = ticker.FuncFormatter(poison)
    elif case == "lookup":
        fmt = ticker.FuncFormatter(partial(Axis._format_with_dict, {0: CustomLabel("bad")}))
    elif case == "sequence":
        fmt = ticker.FixedFormatter([CustomLabel("bad")])
    elif case == "scalar-array":
        fmt = ticker.FixedFormatter(["safe"])
    elif case == "offset":
        fmt = ticker.FixedFormatter(["safe"])
        fmt.offset_string = CustomLabel("bad")
    else:
        fmt = ticker.NullFormatter()
        fmt.format_ticks = poison
    ax.xaxis.set_major_formatter(fmt)
    if case == "scalar-array":
        fmt.seq = np.array("bad")
    with pytest.raises(SemanticImportError, match="date formatter|overridden date"):
        compile_figure(figure)
    assert not calls


@pytest.mark.parametrize("formatter", ["lookup", "fixed"])
def test_fixed_date_label_offsets_remain_unsupported(formatter):
    figure, ax, days = _line()
    ax.set_xticks(days, labels=["a"] * len(days))
    if formatter == "fixed":
        ax.xaxis.set_major_formatter(ticker.FixedFormatter(["a"] * len(days)))
    ax.xaxis.get_major_formatter().set_offset_string("+2024")
    with pytest.raises(SemanticImportError, match="offset/scientific"):
        compile_figure(figure)


@pytest.mark.parametrize("nbins", [None, 3])
def test_empty_concise_fixed_dates_are_rejected_before_layout(nbins):
    figure, ax, _ = _line()
    locator = ticker.FixedLocator([], nbins=nbins)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(dates.ConciseDateFormatter(locator, show_offset=False))
    with pytest.raises(SemanticImportError, match="concise date formatting requires ticks"):
        compile_figure(figure)


def test_invalid_fixed_date_nbins_are_rejected_before_layout():
    figure, ax, days = _line()
    ax.set_xticks(days)
    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y"))
    ax.xaxis.get_major_locator().nbins = 0
    with pytest.raises(SemanticImportError, match="finite fixed date ticks"):
        compile_figure(figure)
