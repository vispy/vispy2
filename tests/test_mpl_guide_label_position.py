"""Physical source label locations are independent of side, scale and orientation."""

import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import GuideLabelPosition
from matplotlib.figure import Figure
from vispy2.mpl_bridge import SemanticImportError, compile_figure


@pytest.mark.parametrize("side", ["bottom", "top", "left", "right"])
@pytest.mark.parametrize("index", [0, 1, 2])
def test_stock_axis_label_location(side, index):
    fig = Figure()
    ax = fig.subplots()
    ax.plot([1, 2], [4, 3])
    horizontal = side in ("bottom", "top")
    axis = ax.xaxis if horizontal else ax.yaxis
    axis.set_label_position(side)
    axis.set_ticks_position(side)
    locations = ("left", "center", "right") if horizontal else ("bottom", "center", "top")
    setter = ax.set_xlabel if horizontal else ax.set_ylabel
    setter("Value", loc=locations[index])
    axis.set_inverted(True)
    pos = axis.label.get_position()
    scene = compile_figure(fig).scene
    guide = next(g for g in scene.axis_guides if g.label_text == "Value")
    assert guide.side.value == side
    assert guide.label_position is tuple(GuideLabelPosition)[index]
    assert axis.label.get_position() == pos


@pytest.mark.parametrize("change", ["coords", "mismatch", "transform", "nonstandard"])
def test_custom_label_refusal_does_not_move_source(change):
    fig = Figure()
    ax = fig.subplots()
    ax.plot([1, 2], [4, 3])
    label = ax.set_ylabel("Quantity", loc="top")
    if change == "coords":
        ax.yaxis.set_label_coords(-0.2, 1)
    elif change == "mismatch":
        label.set_ha("left")
    elif change == "transform":
        label.set_transform(ax.transData)
    else:
        label.set_y(0.7)
    before = label.get_position(), label.get_transform(), label.get_ha()
    with pytest.raises(SemanticImportError, match="custom label"):
        compile_figure(fig)
    assert (label.get_position(), label.get_transform(), label.get_ha()) == before


@pytest.mark.parametrize("side", ["bottom", "top", "left", "right"])
@pytest.mark.parametrize("index", [0, 1, 2])
def test_colorbar_label_uses_long_axis(side, index):
    fig = Figure(figsize=(7, 5))
    ax = fig.subplots()
    image = ax.imshow([[1.0, 2.0], [3.0, 4.0]], interpolation="nearest", aspect="auto")
    bar = fig.colorbar(image, ax=ax, location=side)
    horizontal = side in ("bottom", "top")
    locations = ("left", "center", "right") if horizontal else ("bottom", "center", "top")
    bar.set_label("Value", loc=locations[index])
    before = bar.long_axis.label.get_position()
    (guide,) = compile_figure(fig).scene.colorbar_guides
    assert guide.label == "Value"
    assert guide.placement.value == side
    assert guide.label_position is tuple(GuideLabelPosition)[index]
    assert bar.long_axis.label.get_position() == before


def test_colorbar_and_axis_use_independent_positions_and_preserve_data():
    import numpy as np

    fig = Figure()
    ax = fig.subplots()
    data = np.arange(25).reshape(5, 5)
    image = ax.imshow(data, interpolation="nearest")
    ax.set_ylabel("YLabel", loc="top")
    bar = fig.colorbar(image, ax=ax)
    bar.set_label("ZLabel", loc="bottom")
    scene = compile_figure(fig).scene
    x, y = scene.axis_guides
    assert x.label_position is GuideLabelPosition.CENTER
    assert y.label_position is GuideLabelPosition.END
    assert scene.colorbar_guides[0].label_position is GuideLabelPosition.START
    np.testing.assert_array_equal(image.get_array(), data)
    bar.long_axis.set_label_coords(1.1, 0)
    with pytest.raises(SemanticImportError, match="custom label coordinates"):
        compile_figure(fig)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize(
    ("loc", "ha", "position"),
    [("bottom", "right", "start"), ("center", "center", "center"), ("top", "left", "end")],
)
def test_downward_title_is_limited_to_vertical_colorbar(side, loc, ha, position):
    fig = Figure(figsize=(7, 5))
    ax = fig.subplots()
    bar = fig.colorbar(
        ax.imshow([[1.0, 2.0], [3.0, 4.0]], interpolation="nearest"), ax=ax, location=side
    )
    bar.set_label("Value", loc=loc, rotation=-90, va="bottom" if side == "right" else "top")
    bar.long_axis.label.set_ha(ha)
    (guide,) = compile_figure(fig).scene.colorbar_guides
    assert guide.title_direction.value == "reverse"
    assert guide.label_position.value == position
    ax.set_ylabel("Quantity", rotation=-90, va="top")
    with pytest.raises(SemanticImportError, match="rotated text is unsupported"):
        compile_figure(fig)
