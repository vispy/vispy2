"""Matplotlib grid draw rank imported as GSP-SCENE-037 ``grid_z_order``."""

from __future__ import annotations

import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100.0)
    ax = figure.subplots()
    build(ax)
    return compile_figure(figure)


def _orders(compiled):
    return {g.dimension.value: g.grid_z_order for g in compiled.scene.axis_guides}


def _attachment_order(compiled, kind):
    visuals = {v.id: type(v).__name__ for v in compiled.scene.visuals}
    return [a.z_order for a in compiled.scene.attachments if visuals[a.visual_id] == kind]


def test_grid_over_bars_and_under_lines_follows_matplotlib():
    def build(ax):
        ax.bar([0, 1, 2], [3, 1, 2])  # zorder 1, below the 'line' axis (1.5)
        ax.plot([0, 1, 2], [1, 2, 3])  # zorder 2, above it
        ax.grid(True)

    compiled = _compile(build)
    orders = _orders(compiled)
    (bars,) = _attachment_order(compiled, "PrimitiveVisual")
    assert orders == {"x": bars, "y": bars}
    assert all(z > bars for z in _attachment_order(compiled, "PathVisual"))
    assert "native-grid-order" in {d.code for d in compiled.report}


def test_grid_below_every_artist_keeps_the_default():
    def build(ax):
        ax.set_axisbelow(True)
        ax.bar([0, 1, 2], [3, 1, 2])
        ax.grid(True)

    assert _orders(_compile(build)) == {"x": None, "y": None}


def test_hidden_grid_has_no_placement():
    def build(ax):
        ax.set_axisbelow(False)
        ax.plot([0, 1], [0, 1])

    assert _orders(_compile(build)) == {"x": None, "y": None}


def test_grid_above_all_data_is_placed_after_the_last_visual():
    def build(ax):
        ax.set_axisbelow(False)  # axis zorder 2.5, after lines
        ax.plot([0, 1], [0, 1])
        ax.grid(True)

    compiled = _compile(build)
    last = max(a.z_order for a in compiled.scene.attachments)
    assert _orders(compiled) == {"x": last, "y": last}


def test_grid_above_the_legend_is_refused():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    def build(ax):
        ax.plot([0, 1], [0, 1], label="a")
        ax.legend()
        ax.xaxis.set_zorder(10)
        ax.yaxis.set_zorder(10)
        ax.grid(True)

    with pytest.raises(SemanticImportError, match="grid lines drawn above the legend"):
        _compile(build)
