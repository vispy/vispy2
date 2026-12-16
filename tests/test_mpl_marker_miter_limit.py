"""Marker edges follow Agg's miter limit, the stroke width in pixels."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from matplotlib.markers import JoinStyle, MarkerStyle  # noqa: E402
from matplotlib.path import Path  # noqa: E402


def _wedge(ratio: float) -> Path:
    """A triangle with its tip at the anchor, whose miter is ``ratio`` half widths long."""
    half = np.arcsin(1 / ratio)
    x, y = np.cos(half) / 2, np.sin(half) / 2
    return Path([[-x, y], [0, 0], [-x, -y], [0, 0]], [1, 2, 2, 79])


@pytest.mark.parametrize("kind", ["line", "scatter"])
@pytest.mark.parametrize(
    ("width", "ratio", "spiked"),
    [(2.0, 3.0, False), (6.0, 3.0, True), (6.0, 5.0, True), (6.0, 8.0, False), (12.0, 8.0, True)],
)
def test_agg_bevels_marker_miters_longer_than_the_pixel_width(kind, width, ratio, spiked):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(12, 12), dpi=72)
    FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    if kind == "line":
        style = MarkerStyle(_wedge(ratio))
        style._joinstyle = JoinStyle.miter  # Custom paths ignore a requested join.
        ax.plot([0.5], [0.5], marker=style, markersize=600, markeredgewidth=width, color="k")
    else:
        points = ax.scatter(
            [0.5], [0.5], marker=_wedge(ratio), s=600**2, linewidths=width, color="k"
        )
        points.set_joinstyle("miter")
    ax.set(xlim=(0, 1), ylim=(0, 1))
    figure.canvas.draw()
    dark = np.asarray(figure.canvas.buffer_rgba())[..., 0] < 128
    tip = np.flatnonzero(dark.any(axis=0)).max() + 1 - 432
    assert bool(tip > 0.7 * ratio * width / 2) is spiked


@pytest.mark.parametrize(
    ("marker", "width", "join"),
    [
        ((4, 0), 1.0, "bevel"),  # Right angles need 1.41 half widths.
        ((4, 0), 2.0, "miter"),
        ((5, 1), 1.0, "bevel"),
        ((5, 1), 2.0, None),  # Only the inner corners keep their miter.
        ((5, 1), 4.0, "miter"),
    ],
)
def test_symbols_take_the_join_that_agg_paints(marker, width, join):
    from vispy2.mpl_bridge.marker_symbols import symbol_paint

    style = MarkerStyle(marker)
    path = style.get_path().transformed(style.get_transform())
    if marker == (5, 1):
        path = Path.unit_regular_star(5, 0.381966)
        path = Path(path.vertices / 2, path.codes)
    red, black = np.array([[1.0, 0, 0, 1]]), np.array([[0.0, 0, 0, 1]])
    found = symbol_paint(path, np.array([20.0]), red, black, width, "miter", "butt", 72)
    assert (None if found is None else found[0].symbol.join) == join
