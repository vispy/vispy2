"""Miter joins keep Agg's miter limit (the stroke width in pixels)."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    build(figure.subplots())
    return compile_figure(figure)


def _paths(compiled):
    from gsp.protocol import PathVisual

    return [v for v in compiled.scene.visuals if isinstance(v, PathVisual)]


def test_line_miter_limit_is_the_pixel_width():
    compiled = _compile(lambda ax: ax.plot([0, 1, 0], [0, 1, 0.2], lw=12, solid_joinstyle="miter"))
    (path,) = _paths(compiled)
    assert path.miter_limit == pytest.approx(12 * 100 / 72)


def test_thin_lines_floor_the_limit_at_one():
    compiled = _compile(lambda ax: ax.plot([0, 1, 0], [0, 1, 0.2], lw=0.5, solid_joinstyle="miter"))
    (path,) = _paths(compiled)
    assert path.miter_limit == 1.0


def test_bar_outline_miter_limit_follows_the_edge_width():
    compiled = _compile(lambda ax: ax.bar([0, 1], [1, 2], edgecolor="k", linewidth=3))
    outline = [p for p in _paths(compiled) if p.id.endswith(":outline")]
    assert outline and all(p.miter_limit == pytest.approx(3 * 100 / 72) for p in outline)


@pytest.mark.parametrize("factor, spiked", [(0.9, True), (1.1, False)])
def test_agg_bevels_once_the_svg_ratio_exceeds_the_pixel_width(factor, spiked):
    """Calibration: Agg's join changes from miter to bevel at ratio == width in pixels."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    lw, dpi = 10.0, 100
    width_px = lw * dpi / 72
    angle = 2 * np.arcsin(1 / (factor * width_px))  # interior angle for that SVG ratio
    figure = Figure(figsize=(16, 4), dpi=dpi)
    FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_xlim(-1440, 160)
    ax.set_ylim(-200, 200)
    ax.set_axis_off()
    length = 128
    ax.plot(
        [length * np.cos(angle), 0, length],
        [length * np.sin(angle), 0, 0],
        lw=lw,
        solid_joinstyle="miter",
        color="k",
    )
    figure.canvas.draw()
    dark = np.asarray(figure.canvas.buffer_rgba())[..., 0] < 128
    leftmost = np.where(dark.any(axis=0))[0].min()
    tip = (width_px / 2) / np.tan(angle / 2)
    assert bool((1440 - leftmost) > 0.7 * tip) is spiked


def test_round_joins_keep_the_default_limit():
    compiled = _compile(lambda ax: ax.plot([0, 1, 0], [0, 1, 0.2], lw=12, solid_joinstyle="round"))
    (path,) = _paths(compiled)
    assert path.miter_limit == 4.0
