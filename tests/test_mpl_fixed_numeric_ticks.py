"""Fixed numeric guides keep Matplotlib's selected positions and plain labels."""

import numpy as np
import pytest

ticker = pytest.importorskip("matplotlib.ticker")


def _axes():
    from matplotlib.figure import Figure

    ax = Figure().subplots()
    ax.plot([0, 1], [0, 1])
    return ax


def _spec(ax, name="x"):
    from gsp.protocol import TickSpecKind
    from vispy2.mpl_bridge import compile_figure

    scene = compile_figure(ax.figure).scene
    spec = next(g.tick_spec for g in scene.axis_guides if g.dimension.value == name)
    assert spec.kind is TickSpecKind.EXPLICIT
    return spec


@pytest.mark.parametrize(
    "formatter, positions, limits, labels",
    [
        (ticker.PercentFormatter(1), [-0.5, 0, 1], (1, -0.5), ("−50%", "0%", "100%")),
        (ticker.PercentFormatter(1), [0, 0.001, 0.002], (0, 0.002), ("0.000%", "0.100%", "0.200%")),
        (
            ticker.PercentFormatter(200, 1, " pct"),
            [0, 25, 200],
            (0, 50),
            ("0.0 pct", "12.5 pct", "100.0 pct"),
        ),
        (
            ticker.EngFormatter("Hz", places=1, sep=""),
            [-2000, 0, 1e6],
            (-2000, 1e6),
            ("−2.0kHz", "0.0Hz", "1.0MHz"),
        ),
        (ticker.EngFormatter("V"), [1e-6, 1e-3, 1], (0, 1), ("1 µV", "1 mV", "1 V")),
        (ticker.StrMethodFormatter("{pos}: {x:02d}"), [1, 2], (0, 3), ("0: 01", "1: 02")),
        (ticker.FormatStrFormatter("%.2f"), [-1, 0], (-1, 1), ("-1.00", "0.00")),
    ],
)
def test_fixed_numeric_labels(formatter, positions, limits, labels):
    ax = _axes()
    ax.set_yticks(positions)
    ax.set_ylim(limits)
    ax.yaxis.set_major_formatter(formatter)
    assert tuple(t.get_text() for t in ax.get_yticklabels()) == labels
    spec = _spec(ax, "y")
    assert spec.explicit_values == tuple(positions)
    assert spec.explicit_labels == labels


def test_subsampled_positions_use_selected_indices():
    ax = _axes()
    ax.xaxis.set_major_locator(ticker.FixedLocator([-1, 0, 1, 2, 3, 4], nbins=3))
    ax.xaxis.set_major_formatter("{pos}={x:d}")
    spec = _spec(ax)
    assert spec.explicit_values == (0, 2, 4)
    assert spec.explicit_labels == ("0=0", "1=2", "2=4")


@pytest.mark.parametrize("kind", ["fixed", "auto", "minor", "subclass", "locator", "override"])
def test_callbacks_never_run(kind):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    ax = _axes()

    def forbidden(*args):
        pytest.fail("tick callback executed")

    class Custom(ticker.PercentFormatter):
        __call__ = forbidden

    class Locator(ticker.FixedLocator):
        __call__ = forbidden

    if kind != "auto":
        ax.set_xticks([0, 1])
    if kind == "minor":
        ax.xaxis.set_minor_formatter(forbidden)
    elif kind == "subclass":
        ax.xaxis.set_major_formatter(Custom())
    elif kind == "locator":
        ax.xaxis.set_major_locator(Locator([0, 1]))
    elif kind == "override":
        formatter = ticker.EngFormatter()
        formatter.format_ticks = forbidden
        ax.xaxis.set_major_formatter(formatter)
    else:
        ax.xaxis.set_major_formatter(forbidden)
    with pytest.raises(SemanticImportError, match="locator|formatter"):
        compile_figure(ax.figure)


@pytest.mark.parametrize("formatter", [ticker.EngFormatter()])
@pytest.mark.parametrize("locator", [ticker.AutoLocator(), ticker.MultipleLocator(0.25)])
def test_dynamic_positions_refused(locator, formatter):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    ax = _axes()
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(formatter)
    with pytest.raises(SemanticImportError, match="locator or formatter"):
        compile_figure(ax.figure)


@pytest.mark.parametrize("locator", [ticker.AutoLocator(), ticker.MultipleLocator(0.25)])
def test_dynamic_percent_positions_are_ticks_slice_3a(locator):
    """Ticks slice 3a: PercentFormatter labels on dynamic positions compile natively."""
    from gsp.protocol import TickLabelFormatKind
    from vispy2.mpl_bridge import compile_figure

    ax = _axes()
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(ticker.PercentFormatter())
    ax.figure.canvas.draw()
    scene = compile_figure(ax.figure)
    scene = getattr(scene, "scene", scene)
    guide = next(g for g in scene.axis_guides if g.id.endswith(":x"))
    assert guide.tick_spec.label_format.kind is TickLabelFormatKind.PERCENT_V1


@pytest.mark.parametrize(
    "formatter", [ticker.ScalarFormatter(), ticker.EngFormatter("Hz", useOffset=True)]
)
def test_nonempty_offset_refused(formatter):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    ax = _axes()
    ax.set_xticks([1e9, 1e9 + 1])
    ax.set_xlim(1e9, 1e9 + 1)
    ax.xaxis.set_major_formatter(formatter)
    with pytest.raises(SemanticImportError, match="offset"):
        compile_figure(ax.figure)


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_nonfinite_positions_refused(bad):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    ax = _axes()
    ax.xaxis.set_major_locator(ticker.FixedLocator([0, bad]))
    ax.xaxis.set_major_formatter(ticker.EngFormatter())
    with pytest.raises(SemanticImportError, match="nonfinite"):
        compile_figure(ax.figure)


@pytest.mark.parametrize("xmax", [0, np.nan, np.inf])
def test_invalid_percentage_scale_refused(xmax):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    ax = _axes()
    ax.set_xticks([0, 1])
    ax.xaxis.set_major_formatter(ticker.PercentFormatter(xmax))
    with pytest.raises(SemanticImportError, match="xmax"):
        compile_figure(ax.figure)


@pytest.mark.parametrize("unit, reason", [("$m$", "math"), ("m\ns", "multi-line")])
def test_nonplain_units_refused(unit, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    ax = _axes()
    ax.set_xticks([0, 1])
    ax.xaxis.set_major_formatter(ticker.EngFormatter(unit))
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(ax.figure)
