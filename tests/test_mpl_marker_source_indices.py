"""Compiled markers keep the original item index of their Matplotlib artist."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import (  # noqa: E402
    MarkerVisual,
    PathVisual,
    PointVisual,
    StockMarkerBatchV1,
)
from matplotlib.figure import Figure  # noqa: E402

from vispy2.mpl_bridge import compile_figure  # noqa: E402

X = np.arange(6.0)
Y = np.ma.array([0, 1, np.nan, 3, 4, 5], mask=[0, 1, 0, 0, 0, 0])
PAINTED = [0, 3, 4, 5]


def _markers(draw, **subplot):
    figure = Figure(dpi=72)
    draw(figure.add_subplot(**subplot))
    (visual,) = [v for v in compile_figure(figure).scene.visuals if not isinstance(v, PathVisual)]
    return visual


def _check(visual, rows, x=X, y=Y):
    """Indices must name the source rows that the positions came from."""
    assert visual.source_indices.dtype == np.int64
    assert visual.source_indices.tolist() == rows
    np.testing.assert_array_equal(visual.positions[:, 0], np.asarray(x)[rows])
    np.testing.assert_array_equal(visual.positions[:, 1], np.ma.getdata(y)[rows])


SCATTERS = [
    ({"marker": "o"}, PointVisual),
    ({"marker": "o", "facecolor": "w", "edgecolor": "k"}, MarkerVisual),
    ({"marker": "s", "linewidths": 0}, MarkerVisual),
    ({"marker": "*"}, MarkerVisual),
    ({"marker": r"$\clubsuit$"}, MarkerVisual),
]


@pytest.mark.parametrize(("options", "cls"), SCATTERS)
def test_scatter_rows_survive_masks_and_nans(options, cls):
    sizes = np.arange(20.0, 80.0, 10.0)
    visual = _markers(lambda ax: ax.scatter(X, Y, s=sizes, **options))
    assert type(visual) is cls
    _check(visual, PAINTED)
    assert np.all(np.diff(visual.sizes) > 0)  # Sizes follow the same rows.


@pytest.mark.parametrize(("options", "cls"), SCATTERS)
def test_complete_scatter_is_the_identity(options, cls):
    visual = _markers(lambda ax: ax.scatter(X, X, **options))
    assert type(visual) is cls and visual.source_indices is None


def test_dropped_tail_is_still_the_identity():
    y = np.array([0, 1, 2, np.nan])
    visual = _markers(lambda ax: ax.scatter(np.arange(4), y))
    assert len(visual.positions) == 3 and visual.source_indices is None


LINES = [
    ({"marker": "o"}, PointVisual),
    ({"marker": "s", "markerfacecolor": "w"}, MarkerVisual),
    ({"marker": "*"}, MarkerVisual),
    ({"marker": "o", "fillstyle": "left", "markerfacecoloralt": "w"}, MarkerVisual),
]


@pytest.mark.parametrize("style", ["none", "-"])
@pytest.mark.parametrize(("options", "cls"), LINES)
@pytest.mark.parametrize(
    ("every", "rows"),
    [
        (None, PAINTED),
        (2, [0, 4]),
        ((1, 2), [3, 5]),
        (slice(None, None, -1), PAINTED[::-1]),
        ([5, -6, 3, -1, 2], [5, 0, 3, 5]),  # Unsorted, negative, repeated and missing.
        (np.arange(6) % 3 == 0, [0, 3]),
    ],
)
def test_line_marker_rows_survive_gaps_and_markevery(style, options, cls, every, rows):
    visual = _markers(lambda ax: ax.plot(X, Y, linestyle=style, markevery=every, **options))
    assert type(visual) is cls
    _check(visual, rows)


def test_markevery_prefix_and_complete_lines_are_the_identity():
    for every in (None, 1, slice(0, 3)):
        visual = _markers(lambda ax: ax.plot(X, X, "*", markevery=every))
        assert visual.source_indices is None


def test_open_round_markers_keep_rows():
    from matplotlib.markers import MarkerStyle

    style = MarkerStyle("x", capstyle="round")
    visual = _markers(lambda ax: ax.plot(X, Y, marker=style, linestyle="none", markevery=2))
    assert isinstance(visual, MarkerVisual) and visual.symbol.kind == "spokes"
    _check(visual, [0, 4])


def test_stock_batches_keep_their_own_complete_index():
    visual = _markers(lambda ax: ax.scatter(X, Y, marker="^"))
    assert isinstance(visual, StockMarkerBatchV1)
    assert visual.source_indices.tolist() == PAINTED and visual.source_count == 6
    visual = _markers(lambda ax: ax.plot(X, Y, "^"))
    assert isinstance(visual, StockMarkerBatchV1)
    assert visual.source_indices.tolist() == PAINTED and visual.source_count == 6


def test_polar_markers_keep_rows():
    _check(_markers(lambda ax: ax.scatter(X, Y), projection="polar"), PAINTED)
    _check(_markers(lambda ax: ax.plot(X, Y, "o", markevery=2), projection="polar"), [0, 4])


@pytest.mark.parametrize("marker", ["o", "s"])
def test_3d_line_markers_keep_rows(marker):
    z = np.array([0, np.nan, 2, 3, np.nan, 5])
    visual = _markers(
        lambda ax: ax.plot(X, X, z, marker=marker, linestyle="none", markeredgewidth=0),
        projection="3d",
    )
    assert visual.source_indices.tolist() == [0, 2, 3, 5]
    np.testing.assert_array_equal(visual.positions[:, 2], z[[0, 2, 3, 5]])


def test_3d_scatter_rows_are_those_of_the_artist():
    def draw(ax):
        artist = ax.scatter(X, X, X, linewidths=0, depthshade=False)
        artist._offsets3d = (X, X, np.array([0, np.nan, 2, 3, np.nan, 5]))

    assert _markers(draw, projection="3d").source_indices.tolist() == [0, 2, 3, 5]


@pytest.mark.parametrize(("marker", "scale"), [("x", "linear"), ("*", "log")])
@pytest.mark.parametrize("kind", ["plot", "scatter"])
def test_stroke_and_mesh_snapshots_keep_rows(kind, marker, scale):
    """Their visuals have no index field, so only the snapshot names the rows."""
    from vispy2.mpl_bridge.extraction import extract_figure

    figure = Figure(dpi=72)
    ax = figure.subplots()
    ax.set_xscale(scale)
    options = {"linestyle": "none"} if kind == "plot" else {}
    getattr(ax, kind)(X + 1, Y, marker=marker, **options)
    ax.set_xlim(0.1, 1000)  # Short log ranges label minor ticks, which are refused.
    (artist,) = extract_figure(figure).axes[0].artists
    assert (artist.marker_strokes if marker == "x" else artist.marker_mesh) is not None
    assert artist.marker_indices.tolist() == PAINTED
    (visual,) = compile_figure(figure).scene.visuals
    assert not hasattr(visual, "source_indices")


def test_analysis_lists_filtered_rows_only():
    from tools.upstream_gallery import analysis

    filtered = analysis.visual_record(_markers(lambda ax: ax.scatter(X, Y)))
    assert filtered["source_indices"] == PAINTED
    complete = analysis.visual_record(_markers(lambda ax: ax.scatter(X, X)))
    assert "source_indices" not in complete
