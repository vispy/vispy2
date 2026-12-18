"""Producer authored diameter rule and explicit baseline reset."""

from dataclasses import replace
import pytest
from gsp.zoom_scale import diameter_scale
from vispy2.protocol import Figure


def test_opt_in_and_home_reset_survive_snapshot():
    fig = Figure()
    ax = fig.add_axes()
    ax.set_xlim(-4, 4)
    ax.set_ylim(-3, 3)
    p = ax.scatter([0, 1], [0, 1], size=[3, 7], zoom_scale=0.5)
    m = ax.markers([0, 1], [0, 1], zoom_scale=0.5)
    fixed = ax.scatter([0, 1], [0, 1])
    ax.view = replace(ax.view, x_range=(-1, 1), y_range=(-0.75, 0.75))
    before = fig.to_scene()
    assert diameter_scale(before.visuals[0], ax.view) == pytest.approx(2)
    assert p.zoom_scale == m.zoom_scale
    assert fixed.zoom_scale.zoom_scale == 0
    ax.reset_zoom_scale_home()
    after = fig.to_scene()
    assert diameter_scale(after.visuals[0], ax.view) == 1
    assert diameter_scale(before.visuals[0], ax.view) == pytest.approx(2)
    assert after.visuals[2] is fixed
