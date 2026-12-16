"""Ticks slice 3a: MultipleLocator ticks and fixed/percent label formats."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import TickLabelFormat, TickLabelFormatKind, TickSpecKind  # noqa: E402

from vispy2.mpl_bridge.multiple_ticks import (  # noqa: E402
    MULTIPLE_DIAGNOSTIC,
    PERCENT_DIAGNOSTIC,
)
from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure  # noqa: E402

MINUS = "\N{MINUS SIGN}"


def _figure(build):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6, 4), dpi=100)
    ax = figure.subplots()
    build(ax)
    figure.canvas.draw()
    return figure, ax


def _guide(result, name):
    scene = getattr(result, "scene", result)
    return next(g for g in scene.axis_guides if g.id.endswith(f":{name}"))


def _major_minor_demo(ax):
    from matplotlib.ticker import MultipleLocator, StrMethodFormatter

    t = np.arange(0.0, 100.0, 0.1)
    ax.plot(t, np.sin(0.1 * np.pi * t) * np.exp(-t * 0.01))
    ax.xaxis.set_major_locator(MultipleLocator(20))
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:.0f}"))
    ax.xaxis.set_minor_locator(MultipleLocator(5))


def _drawn(axis):
    drawn = axis._update_ticks()
    ids = {id(t) for t in axis.majorTicks}
    majors = [t for t in drawn if id(t) in ids]
    return (
        tuple(float(t.get_loc()) for t in majors),
        tuple(t.label1.get_text() for t in majors),
        tuple(float(t.get_loc()) for t in drawn if id(t) not in ids),
    )


def test_major_minor_demo_compiles_to_native_multiple_ticks():
    figure, ax = _figure(_major_minor_demo)
    values, labels, minors = _drawn(ax.xaxis)
    result = compile_figure(figure)
    spec = _guide(result, "x").tick_spec
    assert spec.kind is TickSpecKind.AUTO_MULTIPLE_V1
    assert (spec.multiple_base, spec.multiple_offset, spec.multiple_minor_base) == (20.0, 0.0, 5.0)
    assert spec.label_format == TickLabelFormat.fixed(0)
    assert spec.source_values == values and spec.source_labels == labels
    assert spec.source_minor_values == minors and minors
    assert _guide(result, "y").tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
    assert MULTIPLE_DIAGNOSTIC in {d.code for d in result.report}


def test_hist_percent_axis_compiles_to_formatted_automatic_ticks():
    from matplotlib.ticker import PercentFormatter

    def build(ax):
        ax.hist(np.random.default_rng(0).normal(size=200), bins=20, density=True)
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1))

    figure, _ = _figure(build)
    result = compile_figure(figure)
    spec = _guide(result, "y").tick_spec
    assert spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0 and spec.minor is None
    assert spec.label_format == TickLabelFormat.percent(1.0, None, "%")
    assert PERCENT_DIAGNOSTIC in {d.code for d in result.report}


@pytest.mark.parametrize(
    ("limits", "base", "decimals"),
    [((-5, 5), 2, 0), ((0, 10), 2, 0), ((10, 0), 2, 0), ((0, 2), 0.25, 2), ((2.5, 4.5), 2, 0)],
)
@pytest.mark.parametrize("unicode_minus", [True, False])
def test_default_scalar_labels_become_the_fixed_format(limits, base, decimals, unicode_minus):
    import matplotlib
    from matplotlib.ticker import MultipleLocator

    def build(ax):
        ax.plot([0, 1], [0, 1])
        ax.set_xlim(limits)
        ax.xaxis.set_major_locator(MultipleLocator(base))

    with matplotlib.rc_context({"axes.unicode_minus": unicode_minus}):
        figure, ax = _figure(build)
        values, labels, _ = _drawn(ax.xaxis)
        spec = _guide(compile_figure(figure), "x").tick_spec
    assert spec.kind is TickSpecKind.AUTO_MULTIPLE_V1 and spec.multiple_base == base
    assert spec.label_format == TickLabelFormat.fixed(decimals, ascii_minus=not unicode_minus)
    assert (spec.source_values, spec.source_labels) == (values, labels)


@pytest.mark.parametrize(
    ("limits", "base", "options", "message"),
    [
        ((1e6, 1e6 + 10), 2, {}, "offset/scientific"),
        ((0, 1e8), 2e7, {}, "offset/scientific"),
        ((0, 10), 2, {"useOffset": 1.0}, "offset/scientific"),
        ((0, 10), 2, {"useMathText": True}, "math text"),
        ((0, 10), 2, {"useLocale": True}, "locale"),
    ],
)
def test_scalar_labels_without_a_fixed_format_are_refused(limits, base, options, message):
    from matplotlib.ticker import MultipleLocator, ScalarFormatter

    def build(ax):
        ax.plot([0, 1], [0, 1])
        ax.set_xlim(limits)
        ax.xaxis.set_major_locator(MultipleLocator(base))
        ax.xaxis.set_major_formatter(ScalarFormatter(**options))

    figure, _ = _figure(build)
    with pytest.raises(SemanticImportError, match=message):
        compile_figure(figure)


def test_scalar_multiple_ticks_on_a_twin_host_are_imported():
    from matplotlib.ticker import MultipleLocator

    def build(ax):
        ax.plot([0, 10], [0, 10])
        ax.yaxis.set_major_locator(MultipleLocator(2))
        ax.twinx().plot([0, 10], [0, 20])

    figure, _ = _figure(build)
    guide = _guide(compile_figure(figure), "y")
    assert guide.domain_id is None and guide.tick_spec.kind is TickSpecKind.AUTO_MULTIPLE_V1


@pytest.mark.parametrize("secondary", [False, True])
def test_scalar_multiple_ticks_on_extra_axes_stay_refused(secondary):
    from matplotlib.ticker import MultipleLocator

    def build(ax):
        ax.plot([0, 10], [0, 10])
        if secondary:
            extra = ax.secondary_yaxis("right", functions=(lambda v: 2 * v, lambda v: v / 2))
        else:
            extra = ax.twinx()
            extra.plot([0, 10], [0, 20])
        extra.yaxis.set_major_locator(MultipleLocator(2))

    figure, _ = _figure(build)
    with pytest.raises(SemanticImportError):
        compile_figure(figure)


def test_unicode_minus_choice_is_carried():
    import matplotlib
    from matplotlib.ticker import MultipleLocator, StrMethodFormatter

    def build(ax):
        ax.plot([-10, 10], [0, 1])
        ax.xaxis.set_major_locator(MultipleLocator(5))
        ax.xaxis.set_major_formatter(StrMethodFormatter("{x:.1f}"))

    for unicode_minus in (True, False):
        with matplotlib.rc_context({"axes.unicode_minus": unicode_minus}):
            figure, _ = _figure(build)
            spec = _guide(compile_figure(figure), "x").tick_spec
        assert spec.label_format.ascii_minus is (not unicode_minus)
        negative = [label for label in spec.source_labels if not label[0].isdigit()]
        assert negative and all(
            label.startswith(MINUS if unicode_minus else "-") for label in negative
        )


@pytest.mark.parametrize(
    "build, message",
    [
        (lambda ax, t: ax.xaxis.set_major_formatter(t.LogFormatter()), "ScalarFormatter"),
        (lambda ax, t: ax.xaxis.set_major_formatter(t.StrMethodFormatter("{x:,.0f}")), "Str"),
        (lambda ax, t: ax.xaxis.set_major_formatter(t.StrMethodFormatter("{x:.0f} s")), "Str"),
        (lambda ax, t: ax.xaxis.set_minor_locator(t.AutoMinorLocator()), "minors"),
        (lambda ax, t: ax.xaxis.set_minor_locator(t.MultipleLocator(5, 1)), "offset"),
        (lambda ax, t: ax.xaxis.set_minor_locator(t.MultipleLocator(19.9984)), "tolerance"),
        (lambda ax, t: ax.xaxis.set_major_locator(t.MultipleLocator(1)), "major ticks in view"),
    ],
)
def test_outside_the_profile_is_refused(build, message):
    from matplotlib import ticker

    def full(ax):
        _major_minor_demo(ax)
        build(ax, ticker)

    figure, _ = _figure(full)
    with pytest.raises(SemanticImportError, match=message):
        compile_figure(figure)


def test_reference_label_rule_equals_matplotlib():
    """C3/C4/C5: TickLabelFormat.format equals Matplotlib's formatter over a sweep."""
    import matplotlib
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter, StrMethodFormatter

    figure = Figure()
    ax = figure.subplots()
    spans = [0.004, 0.005, 0.00499, 0.05, 0.0499, 0.5, 0.499, 0.35, 1.0, 7.3, 1e-9, 1e6]
    xmaxes = [1.0, 100.0, -1.0, 0.3]
    values = [0.0, -0.0, 0.123456, -0.5, 1e-5, -1e-5, 0.25, 2.5, -1234.5678, 1e7]
    count = 0
    for unicode_minus in (True, False):
        with matplotlib.rc_context({"axes.unicode_minus": unicode_minus}):
            for span, xmax, inverted in itertools.product(spans, xmaxes, (False, True)):
                lo, hi = (span, 0.0) if inverted else (0.0, span)
                ax.set_ylim(lo, hi)
                for decimals in (None, 0, 2):
                    mpl = PercentFormatter(xmax, decimals)
                    mpl.set_axis(ax.yaxis)
                    ref = TickLabelFormat.percent(xmax, decimals, ascii_minus=not unicode_minus)
                    for x in values:
                        assert ref.format(x, lo, hi) == mpl(x), (x, lo, hi, xmax, decimals)
                        count += 1
            for decimals in (0, 1, 3):
                mpl = StrMethodFormatter(f"{{x:.{decimals}f}}")
                ref = TickLabelFormat.fixed(decimals, ascii_minus=not unicode_minus)
                for x in values + [-0.4, 0.5, 1.5, 2.5, -2.5, 1e20]:
                    assert ref.format(x, 0, 1) == mpl(x)
                    count += 1
    assert count > 1000 and not math.isnan(count)
    assert TickLabelFormat.fixed(1).kind is TickLabelFormatKind.FIXED_V1
