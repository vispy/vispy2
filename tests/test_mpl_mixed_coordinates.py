"""Semantic retention of stock Cartesian reference lines and spans."""

from __future__ import annotations

import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")


@pytest.mark.parametrize("scale", ["linear", "log", "symlog"])
@pytest.mark.parametrize("fraction_axis", [0, 1])
@pytest.mark.parametrize("span", [False, True])
def test_stock_mixed_artist(scale, fraction_axis, span):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.subplots()
    for axis in (ax.xaxis, ax.yaxis):
        axis.axes.set(**{f"{axis.axis_name}scale": scale, f"{axis.axis_name}lim": (10, 1)})
    if span:
        artist = (ax.axhspan if fraction_axis == 0 else ax.axvspan)(
            2, 5, 0, 0.75, facecolor="red", edgecolor="none"
        )
    else:
        artist = (ax.axhline if fraction_axis == 0 else ax.axvline)(2, 0, 0.75, color="red")
    scene = compile_figure(fig).scene
    (visual,) = scene.visuals
    assert visual.coordinate_mapping.fraction_axis == fraction_axis
    assert set(visual.positions[:, fraction_axis]) == {0, 0.75}
    assert set(visual.positions[:, 1 - fraction_axis]) == ({2, 5} if span else {2})
    assert artist.axes is ax
    assert not visual.positions.flags.writeable


def test_stock_mixed_span_does_not_batch_with_data_bars():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.bar([1, 2], [4, 2])
    ax.axhspan(1, 2, facecolor="red", edgecolor="none")
    ax.axvspan(2, 3, facecolor="blue", edgecolor="none")
    scene = compile_figure(fig).scene
    assert sorted(
        v.coordinate_mapping.fraction_axis for v in scene.visuals if v.coordinate_mapping
    ) == [0, 1]
    assert any(v.coordinate_mapping is None for v in scene.visuals)


@pytest.mark.parametrize("marker", [True, False])
def test_arbitrary_blend_and_marker_are_refused(marker):
    from matplotlib.figure import Figure
    from matplotlib.transforms import Affine2D
    from vispy2.mpl_bridge import compile_figure, SemanticImportError

    fig = Figure()
    ax = fig.subplots()
    if marker:
        ax.axhline(2, marker="o")
    else:
        ax.plot(
            [0.1, 0.9], [1, 1], transform=Affine2D().translate(0.1, 0) + ax.get_yaxis_transform()
        )
    with pytest.raises(
        SemanticImportError, match="mixed-coordinate markers|line is not in data coordinates"
    ):
        compile_figure(fig)


def test_fraction_channel_ignores_narrow_ordinary_domain_at_target_size():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    f = Figure()
    ax = f.subplots()
    ax.axhline(0.5, 0.2, 0.9)
    ax.axhspan(0.1, 0.2, 0, 0.7, edgecolor="none")
    ax.set(xlim=(0.0, 1e-5), ylim=(0.0, 1.0))
    scene = compile_figure(f).scene
    assert len(scene.visuals) == 2
    assert all(v.coordinate_mapping.fraction_axis == 0 for v in scene.visuals)
