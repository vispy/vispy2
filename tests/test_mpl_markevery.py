"""Line2D index selection compared with Matplotlib's marker path, using authored data."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure(every, fmt="s-", **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(dpi=72)
    ax = figure.subplots()
    y = np.ma.array([1, 2, 3, 4, 5, np.nan, 7], mask=[0, 0, 1, 0, 0, 0, 0])
    (line,) = ax.plot(np.arange(7), y, fmt, markevery=every, **kwargs)
    ax.set_xlim(1, 4)
    return figure, line


@pytest.mark.parametrize(
    "every",
    [
        1,
        2,
        -2,
        np.int64(8),
        (1, 2),
        (-2, -2),
        (6, 1),
        (-7, 3),
        slice(None, None, -1),
        slice(-20, 20, 3),
        slice(1, -1, 2),
        [6, -7, 3, -1, 2],
        np.array([4, 1], dtype=np.uint64),
        range(6, 0, -2),
        [True, False, True, True, False, False, True],
        np.arange(7) % 2 == 1,
    ],
)
def test_markevery_matches_original_matplotlib_path(every):
    from matplotlib.lines import _mark_every_path
    from vispy2.mpl_bridge import compile_figure

    figure, line = _figure(every)
    expected = _mark_every_path(every, line.get_path(), None, line.axes).vertices
    expected = expected[np.isfinite(expected).all(axis=1)]
    path, markers = compile_figure(figure).scene.visuals
    assert path.path_lengths == (2, 2)
    np.testing.assert_array_equal(path.positions, [[0, 1], [1, 2], [3, 4], [4, 5]])
    np.testing.assert_array_equal(markers.positions, expected)
    assert len(markers.sizes) == len(markers.fill_colors) == len(expected)


@pytest.mark.parametrize("every", [[], (7, 1), slice(3, 3), [False] * 7, [2, 5]])
@pytest.mark.parametrize("fmt", ["o", "o-"])
def test_empty_selection_preserves_line_and_other_artists(every, fmt):
    from matplotlib.lines import _mark_every_path
    from vispy2.mpl_bridge import compile_figure

    figure, line = _figure(every, fmt)
    expected = _mark_every_path(every, line.get_path(), None, line.axes).vertices
    assert not np.isfinite(expected).all(axis=1).any()
    line.axes.plot([1, 2], [2, 1])
    visuals = compile_figure(figure).scene.visuals
    assert [v.path_lengths for v in visuals] == ([(2, 2), (2,)] if fmt == "o-" else [(2,)])


@pytest.mark.parametrize(
    "every",
    [
        0,
        (1, 0),
        (0.5, 2),
        (1,),
        (1, 2, 3),
        slice(None, None, 0),
        slice(0.5),
        [7],
        [-8],
        [False, True],
        [1.0],
        [[1, 2]],
        np.array([], dtype=float),
    ],
)
def test_invalid_markevery_refused_by_matplotlib_and_bridge(every):
    from matplotlib.lines import _mark_every_path
    from vispy2.mpl_bridge.extraction import _line

    _, line = _figure(every)
    with pytest.raises((TypeError, ValueError, IndexError)):
        _mark_every_path(every, line.get_path(), None, line.axes)
    # Invalid selectors also fail during Matplotlib's pre-extraction layout draw.
    reasons, data = _line(line, line.axes)
    assert any("markevery" in reason for reason in reasons)
    assert not data


def test_unsigned_index_cannot_wrap_to_last_vertex():
    from vispy2.mpl_bridge.extraction import _line

    _, line = _figure(np.array([2**64 - 1], dtype=np.uint64))
    reasons, data = _line(line, line.axes)
    assert any("markevery" in reason for reason in reasons)
    assert not data


@pytest.mark.parametrize("every", [0.25, (0.1, 0.25), (1, 2.0)])
def test_display_distance_cannot_be_frozen_into_data_indices(every):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, _ = _figure(every)
    with pytest.raises(SemanticImportError, match="display-distance markevery"):
        compile_figure(figure)


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"marker": "p", "fillstyle": "left"}, "partially filled"),
        ({"marker": "o", "alpha": 0.5}, "translucent marker edges"),
        ({"marker": "o", "drawstyle": "steps-post"}, "step drawstyles"),
    ],
)
def test_subsampling_keeps_marker_refusals(options, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, _ = _figure(2, "-", **options)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


@pytest.mark.parametrize("marker", ["*", "^", "p", "P", 4, 5, 6, 7, 8, 9, 10, 11])
def test_screen_space_markers_subsample_whole_glyphs(marker):
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol import PrimitiveVisual

    figure, line = _figure(2, "-", marker=marker)
    scene = compile_figure(figure).scene
    (mesh,) = [
        v for v in scene.visuals if isinstance(v, PrimitiveVisual) and v.offsets_px is not None
    ]
    xy = line.get_xydata()[::2]
    xy = xy[np.isfinite(xy).all(axis=1)]
    anchors = mesh.positions.reshape(len(xy), -1, 2)
    np.testing.assert_array_equal(anchors, np.broadcast_to(xy[:, None, :], anchors.shape))
    assert np.isfinite(mesh.offsets_px).all()
