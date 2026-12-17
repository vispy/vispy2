"""The neural trace background belongs to the plot area."""

import runpy
from pathlib import Path

import vispy2 as vp


def test_neural_background_stays_with_plot_area(monkeypatch):
    example = Path(__file__).parents[1] / "examples" / "native" / "plane" / "show_neural_traces.py"
    monkeypatch.setattr(vp.Figure, "show", lambda figure: None)
    axes = runpy.run_path(str(example))["axes"]

    scene = axes.figure.to_scene()
    view = scene.views2d[0]
    assert view.x_range == (0, 100)
    assert view.plot_background_rgba == (8 / 255, 12 / 255, 32 / 255, 1)
    assert len(axes.visuals) == 1
    assert isinstance(axes.visuals[0], vp.protocol.PathVisual)

    axes.set_xlim(150, 250)
    panned_view = axes.figure.to_scene().views2d[0]
    assert panned_view.x_range == (150, 250)
    assert panned_view.plot_background_rgba == view.plot_background_rgba


def test_facecolor_preserves_limits_and_can_be_cleared():
    _, axes = vp.subplots()
    axes.set_xlim(4, 8)
    original = axes.view
    axes.set_facecolor([0.25, 0.5, 0.75, 1.0])
    assert axes.view.plot_background_rgba == (0.25, 0.5, 0.75, 1.0)
    axes.set_facecolor(None)
    assert axes.view == original
