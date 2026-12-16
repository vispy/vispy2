"""Quiver directions and local arrow geometry in retained Cartesian views."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")
from matplotlib.figure import Figure
from vispy2.mpl_bridge import compile_figure, SemanticImportError


@pytest.mark.parametrize("pivot", ["tail", "middle", "tip"])
@pytest.mark.parametrize("units", ["width", "inches", "dots"])
def test_uv_arrows_keep_drawn_offsets_after_zoom(pivot, units):
    fig = Figure()
    ax = fig.subplots()
    artist = ax.quiver([1], [2], [1], [-2], units=units, pivot=pivot)
    fig.draw_without_rendering()
    expected = artist.get_transform().transform(artist.get_paths()[0].vertices)
    (first,) = compile_figure(fig).scene.visuals
    assert np.all(first.positions == [1, 2])
    for vertex in expected:
        assert np.any(np.all(np.isclose(first.offsets_px, vertex), axis=1))
    ax.set_xlim(-4, 4)
    ax.set_ylim(-2, 8)
    (zoomed,) = compile_figure(fig).scene.visuals
    np.testing.assert_allclose(zoomed.offsets_px, first.offsets_px)
    assert not first.positions.flags.writeable
    assert not first.offsets_px.flags.writeable


def test_masked_uv_and_zero_dot_keep_original_colours_and_order():
    fig = Figure()
    ax = fig.subplots()
    ax.quiver([1, 2, 3], [4, 5, 6], [0, np.nan, 2], [0, 1, 1], color=["red", "green", "blue"])
    (visual,) = compile_figure(fig).scene.visuals
    assert np.all(visual.positions[:12] == [1, 4])
    assert np.all(visual.positions[12:] == [3, 6])
    assert np.all(visual.colors[:12] == [255, 0, 0, 255])
    assert np.all(visual.colors[12:] == [0, 0, 255, 255])
    assert len(np.unique(visual.offsets_px[:12], axis=0)) == 6


def test_equal_aspect_xy_units_use_live_data_coordinates():
    fig = Figure()
    ax = fig.subplots()
    ax.set_aspect("equal")
    ax.quiver([1], [2], [1], [1], units="xy", width=0.01, scale=4)
    (visual,) = compile_figure(fig).scene.visuals
    assert visual.offsets_px is None
    assert np.any(np.all(np.isclose(visual.positions, [1.25, 2.25]), axis=1))
    ax.set_xlim(-2, 2)
    ax.set_ylim(-3, 3)
    (zoomed,) = compile_figure(fig).scene.visuals
    np.testing.assert_allclose(zoomed.positions, visual.positions)


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        (dict(angles="xy"), "directions"),
        (dict(units="xy"), "equal aspect"),
        (dict(units="x"), "depend on the data view"),
        (dict(scale_units="xy"), "depend on the data view"),
        (dict(edgecolor="black", linewidth=1), "stroked quiver"),
        (dict(hatch="/"), "hatch"),
        (dict(clip_on=False), "clipping disabled"),
    ],
)
def test_unrepresented_quiver_geometry_is_refused(kwargs, reason):
    fig = Figure()
    fig.subplots().quiver([1], [1], [1], [1], **kwargs)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(fig)


def test_temporary_draw_restores_quiver_autoscaling_even_on_refusal():
    fig = Figure()
    artist = fig.subplots().quiver([1], [2], [3], [4])
    initial_paths = artist.get_paths()
    compile_figure(fig)
    assert artist.scale is None and artist.width is None and artist.get_paths() is initial_paths
    artist.angles = "xy"
    with pytest.raises(SemanticImportError, match="directions"):
        compile_figure(fig)
    assert artist.scale is None and artist.width is None and artist.get_paths() is initial_paths
