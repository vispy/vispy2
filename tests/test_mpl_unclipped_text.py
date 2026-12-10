"""Unclipped DATA text past the plot imports with GSP-SCENE-026 PANEL clipping."""

import pytest

pytest.importorskip("matplotlib")


def test_text_past_the_plot_edge_gets_panel_clip_scope():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot([0, 10], [0, 10])
    ax.text(9.5, 5, "past the edge")
    ax.text(5, 5, "inside")
    compiled = compile_figure(figure)
    scopes = {
        a.visual_id: a.clip_scope
        for a in compiled.scene.attachments
        if a.visual_id.startswith("mpl:artist")
    }
    assert sorted(s.value for s in scopes.values()) == ["panel", "plot", "plot"]
    assert any(d.code == "native-unclipped-text" for d in compiled.report)
