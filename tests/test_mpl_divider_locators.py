"""axes_grid1 divider locators import as static allocations; label-driven ones are refused."""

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
