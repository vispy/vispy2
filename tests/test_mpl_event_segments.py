"""eventplot and colour-mapped line collections through the segment extractor."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    result = build(figure.subplots())
    return compile_figure(figure), result


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
def test_eventplot_ticks_keep_positions_offsets_and_lengths(orientation):
    events = [[1.0, 2.5, 4.0], [0.5, 3.0]]
    compiled, collections = _compile(
        lambda ax: ax.eventplot(
            events,
            orientation=orientation,
            lineoffsets=[1, 3],
            linelengths=[0.8, 1.5],
            colors=["#2878c8", "#d45436"],
        )
    )
    visuals = compiled.scene.visuals
    assert len(visuals) == 2
    for visual, collection in zip(visuals, collections, strict=True):
        expected = np.concatenate(collection.get_segments())
        np.testing.assert_array_equal(visual.positions, expected)
        assert set(visual.path_lengths) == {2}
    first = np.asarray(visuals[0].positions).reshape(-1, 2, 2)
    along, across = (0, 1) if orientation == "horizontal" else (1, 0)
    np.testing.assert_array_equal(first[:, 0, along], events[0])
    np.testing.assert_allclose(np.sort(first[:, :, across], axis=1), [[0.6, 1.4]] * 3)


def test_colour_mapped_segments_use_resolved_rgba():
    from matplotlib.collections import LineCollection

    x = np.linspace(0, 4, 9)
    segments = np.stack([np.c_[x[:-1], np.sin(x[:-1])], np.c_[x[1:], np.sin(x[1:])]], axis=1)
    values = np.linspace(-1, 1, len(segments))

    def build(ax):
        collection = LineCollection(segments, array=values, cmap="plasma", linewidths=3)
        ax.add_collection(collection)
        ax.set(xlim=(0, 4), ylim=(-1.2, 1.2))
        return collection

    compiled, collection = _compile(build)
    (visual,) = compiled.scene.visuals
    expected = np.rint(collection.to_rgba(values) * 255)
    np.testing.assert_array_equal(visual.colors, expected)
    assert any(d.code == "native-baked-colours" for d in compiled.report)


def test_colorbar_linked_segments_keep_one_scalar_per_segment():
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    # Two- and three-vertex segments: each subpath carries one scalar.
    segments = [[(0, 0), (1, 1)], [(1, 1), (1.5, 0.5), (2, 0)]]
    values = np.array([0.25, 0.75])
    figure = Figure()
    ax = figure.subplots()
    collection = LineCollection(segments, array=values, cmap="plasma", linewidths=4)
    ax.add_collection(collection)
    ax.set(xlim=(0, 2), ylim=(0, 1))
    figure.colorbar(collection, ax=ax, label="value")
    compiled = compile_figure(figure)

    (visual,) = compiled.scene.visuals
    assert visual.colors is None
    assert visual.path_lengths == (2, 3)
    np.testing.assert_array_equal(visual.color_encoding.values, values)
    (scale,) = compiled.scene.color_scales
    assert visual.color_encoding.color_scale_id == scale.id
    assert scale.colormap.id.value == "plasma"
    assert (scale.normalize.vmin, scale.normalize.vmax) == (0.25, 0.75)
    (guide,) = compiled.scene.colorbar_guides
    assert guide.linked_visual_ids == (visual.id,)
    assert guide.label == "value"
    codes = {d.code for d in compiled.report}
    assert "native-colorbar" in codes and "native-baked-colours" not in codes


def test_colorbar_segments_with_explicit_colours_or_alpha_are_refused():
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    segments = [[(0, 0), (1, 1)], [(1, 1), (2, 0)]]
    figure = Figure()
    ax = figure.subplots()
    # Explicit colours win over the mapping, so the colorbar does not describe them.
    collection = LineCollection(segments, array=np.array([0.0, 1.0]), colors="k")
    ax.add_collection(collection)
    figure.colorbar(collection, ax=ax)
    with pytest.raises(Exception, match="not the colour mapping"):
        compile_figure(figure)
    figure = Figure()
    ax = figure.subplots()
    ax.add_collection(LineCollection(segments, array=np.array([0.0, 1.0]), alpha=0.5))
    with pytest.raises(Exception, match="transparent segments"):
        compile_figure(figure)
