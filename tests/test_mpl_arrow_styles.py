"""Straight annotation leaders retain a single navigable anchor."""

import numpy as np
import pytest

from gsp.protocol import CoordinateSpace, TextVisual
from vispy2.mpl_bridge import SemanticImportError, compile_figure

Figure = pytest.importorskip("matplotlib.figure").Figure


@pytest.mark.parametrize("style", ["-", "->"])
@pytest.mark.parametrize("connection", ["arc3", "arc,rad=4"])
@pytest.mark.parametrize("axes", [True, False])
def test_fontsize_offset_arrow(style, connection, axes):
    figure = Figure(dpi=144)
    ax = figure.subplots()
    artist = ax.annotate(
        "peak",
        (0.25, 0.5),
        xycoords=ax.transAxes if axes else ("data", "data"),
        xytext=(3, -2),
        textcoords="offset fontsize",
        fontsize=12,
        arrowprops={"arrowstyle": style, "connectionstyle": connection},
        bbox={"facecolor": "white"},
    )
    scene = compile_figure(figure).scene
    (text,) = [v for v in scene.visuals if isinstance(v, TextVisual)]
    assert text.coordinate_space is (CoordinateSpace.AXES if axes else CoordinateSpace.DATA)
    np.testing.assert_array_equal(text.positions, [[0.25, 0.5]])
    np.testing.assert_allclose(text.offset_values(), [[72, -48]])
    assert text.box is not None
    assert text.arrow.head_length_px == pytest.approx(9.6 if style == "->" else 0)
    assert text.arrow.tip_gap_px == 4
    assert artist.anncoords == "offset fontsize"


@pytest.mark.parametrize(
    ("props", "reason"),
    [
        ({"facecolor": "black", "shrink": 0.05}, "tapered arrow"),
        ({"arrowstyle": "-|>"}, "arrow style"),
        ({"arrowstyle": "->", "connectionstyle": "arc,armA=10"}, "curved connection"),
        ({"arrowstyle": "->", "connectionstyle": "arc3,rad=.1"}, "curved connection"),
    ],
)
def test_unrepresentable_arrows_still_refused(props, reason):
    figure = Figure()
    ax = figure.subplots()
    ax.annotate("peak", (0.5, 0.5), xytext=(4, 3), textcoords="offset fontsize", arrowprops=props)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)
