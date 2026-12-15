"""axes_grid1 divider locators import as static allocations; custom size arithmetic is refused."""

import pytest

pytest.importorskip("matplotlib")


def _divided(sizes_factory, aspect="auto"):
    from matplotlib.figure import Figure
    from mpl_toolkits.axes_grid1 import Divider

    figure = Figure(figsize=(6, 6), dpi=100)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.plot([0, 1], [0, 1])
    ax.set_aspect(aspect)
    horizontal, vertical = sizes_factory(ax)
    divider = Divider(figure, (0, 0, 1, 1), horizontal, vertical, aspect=False)
    ax.set_axes_locator(divider.new_locator(nx=1, ny=1))
    return figure


def test_fixed_and_scaled_divider_sizes_import_statically():
    from mpl_toolkits.axes_grid1 import Size
    from vispy2.mpl_bridge import compile_figure

    figure = _divided(
        lambda ax: ([Size.Fixed(1.0), Size.Scaled(1)], [Size.Fixed(0.7), Size.Scaled(1)])
    )
    compiled = compile_figure(figure)
    assert any(d.code == "native-divider-locator" for d in compiled.report)


def test_fixed_aspect_or_label_driven_dividers_are_refused():
    from mpl_toolkits.axes_grid1 import Size
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = _divided(
        lambda ax: ([Size.Fixed(1.0), Size.Scaled(1)], [Size.Fixed(0.7), Size.Scaled(1)]),
        aspect="equal",
    )
    with pytest.raises(SemanticImportError, match="locator|aspect"):
        compile_figure(figure)
    figure = _divided(
        lambda ax: (
            [Size.Fixed(1.0), Size.Scaled(1)],
            [Size.Fraction(0.2, Size.AxesY(ax)), Size.Scaled(1)],
        )
    )
    with pytest.raises(SemanticImportError, match="locator"):
        compile_figure(figure)


def test_stock_automatic_margins_keep_stacked_panels_and_live_guides():
    from matplotlib.figure import Figure
    from mpl_toolkits.axes_grid1.axes_divider import make_axes_area_auto_adjustable
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    axes = [fig.add_axes((0, bottom, 1, 0.5)) for bottom in (0, 0.5)]
    axes[0].set_yticks([0.5], labels=["very long label"])
    axes[0].set_ylabel("Y label")
    axes[1].set_title("Title")
    for ax in axes:
        make_axes_area_auto_adjustable(ax, use_axes=axes)
    compiled = compile_figure(fig)
    assert len(compiled.scene.panels) == 2
    assert len(compiled.scene.axis_guides) == 4
    assert sum(d.code == "native-divider-locator" for d in compiled.report) == 2


def test_stock_automatic_margins_reject_foreign_or_modified_measures():
    from matplotlib.figure import Figure
    from mpl_toolkits.axes_grid1 import make_axes_locatable
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    for foreign in (True, False):
        fig = Figure()
        ax = fig.subplots()
        divider = make_axes_locatable(ax)
        divider.add_auto_adjustable_area(use_axes=[Figure().subplots() if foreign else ax])
        if not foreign:
            divider.get_horizontal()[0]._a.get_size = lambda renderer: pytest.fail("dispatched")
        with pytest.raises(SemanticImportError, match="locator"):
            compile_figure(fig)
