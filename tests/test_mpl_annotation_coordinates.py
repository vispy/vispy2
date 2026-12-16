"""Navigation-safe annotation anchors and display offsets."""

import numpy as np
import pytest

from gsp.protocol import CoordinateSpace, TextVisual
from vispy2.mpl_bridge import SemanticImportError, compile_figure

Figure = pytest.importorskip("matplotlib.figure").Figure
transforms = pytest.importorskip("matplotlib.transforms")


def _text(figure):
    (visual,) = [v for v in compile_figure(figure).scene.visuals if isinstance(v, TextVisual)]
    return visual


@pytest.mark.parametrize("dpi", [72, 144])
@pytest.mark.parametrize("space", ["axes", "data"])
def test_fontsize_offset_with_background(dpi, space):
    figure = Figure(dpi=dpi)
    ax = figure.subplots()
    ax.annotate(
        "label",
        (0.25, 0.75),
        xycoords="axes fraction" if space == "axes" else "data",
        xytext=(0.5, -1.5),
        textcoords="offset fontsize",
        fontsize=12,
        bbox={"facecolor": "white"},
    )
    text = _text(figure)
    assert text.coordinate_space is CoordinateSpace(space)
    np.testing.assert_array_equal(text.positions, [[0.25, 0.75]])
    np.testing.assert_allclose(text.offset_values(), np.array([[6, -18]]) * dpi / 72)
    assert text.box is not None


@pytest.mark.parametrize("units", ["points", "dots", "inches"])
@pytest.mark.parametrize("space", ["axes", "data"])
def test_offset_copy_retains_anchor_when_view_changes(units, space):
    figure = Figure(dpi=144)
    ax = figure.subplots()
    anchor = ax.transAxes if space == "axes" else ax.transData
    size = {"points": 6, "dots": 12, "inches": 1 / 12}[units]
    transform = transforms.offset_copy(anchor, fig=figure, x=size, y=-size, units=units)
    ax.text(0.25, 0.75, "label", transform=transform)
    for limits in [(0, 1), (2, -1)]:
        ax.set_xlim(*limits)
        text = _text(figure)
        assert text.coordinate_space is CoordinateSpace(space)
        np.testing.assert_array_equal(text.positions, [[0.25, 0.75]])
        np.testing.assert_allclose(text.offset_values(), [[12, -12]])


@pytest.mark.parametrize("coords", ["axes", "tuple"])
def test_uniform_axes_annotation_coordinates(coords):
    figure = Figure()
    ax = figure.subplots()
    spec = ax.transAxes if coords == "axes" else ("axes fraction", "axes fraction")
    ax.annotate("label", (0.25, 0.75), xycoords=spec, xytext=(2, -3), textcoords="offset pixels")
    text = _text(figure)
    assert text.coordinate_space is CoordinateSpace.AXES
    np.testing.assert_array_equal(text.positions, [[0.25, 0.75]])
    np.testing.assert_allclose(text.offset_values(), [[2, -3]])


@pytest.mark.parametrize("mode", ["scale", "dynamic", "blend", "before"])
def test_view_dependent_transforms_are_refused(mode):
    figure = Figure()
    ax = figure.subplots()
    transform = {
        "scale": ax.transData + transforms.Affine2D().scale(1.2),
        "dynamic": ax.transData + transforms.ScaledTranslation(0, 0, ax.transData),
        "blend": ax.get_yaxis_transform(),
        "before": transforms.Affine2D().translate(0.1, 0.2) + ax.transData,
    }[mode]
    ax.text(0.25, 0.25, "label", transform=transform)
    with pytest.raises(SemanticImportError, match="text coordinates"):
        compile_figure(figure)
