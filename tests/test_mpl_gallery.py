"""Gallery expansion: step geometry, subplot allocation and explicit refusals."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        ("pre", [[0, 1], [0, 3], [2, 3], [2, 2], [4, 2]]),
        ("post", [[0, 1], [2, 1], [2, 3], [4, 3], [4, 2]]),
        ("mid", [[0, 1], [1, 1], [1, 3], [3, 3], [3, 2], [4, 2]]),
    ],
)
def test_steps_preserve_data_space_corners(style, expected):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    figure.subplots().step([0, 2, 4], [1, 3, 2], where=style)
    visual = compile_figure(figure).scene.visuals[0]
    np.testing.assert_array_equal(visual.positions, expected)
    assert visual.path_lengths == (len(expected),)


@pytest.mark.parametrize("style", ["pre", "post", "mid"])
def test_step_gaps_never_join_disconnected_samples(style):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    figure.subplots().step(np.arange(7), [1, 2, 3, np.nan, 2, 1, 2], where=style)
    visual = compile_figure(figure).scene.visuals[0]
    assert len(visual.path_lengths) == 2
    first, second = np.split(visual.positions, [visual.path_lengths[0]])
    assert first[:, 0].max() < second[:, 0].min()
    assert np.isfinite(visual.positions).all()


@pytest.mark.parametrize("shape", [(2, 1), (2, 2), (3, 3)])
def test_regular_grid_allocates_each_source_axis_in_reading_order(shape):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(9, 9))
    for i, ax in enumerate(figure.subplots(*shape, squeeze=False).flat):
        ax.plot([0, 1], [i, i + 1])
    scene = compile_figure(figure).scene
    placements = scene.panel_layout.placements
    assert len(placements) == shape[0] * shape[1]
    for index, placement in enumerate(placements):
        row, column = divmod(index, shape[1])
        rect = placement.allocation_rect
        assert rect.left <= (column + 0.5) / shape[1] <= rect.left + rect.width
        assert rect.top <= (row + 0.5) / shape[0] <= rect.top + rect.height
    assert sum(
        p.allocation_rect.width * p.allocation_rect.height for p in placements
    ) == pytest.approx(1)


@pytest.mark.parametrize("kind", ["overlap", "missing", "span", "shared"])
def test_ambiguous_grid_layouts_remain_explicitly_unsupported(kind):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    if kind == "overlap":
        figure.add_axes((0.1, 0.1, 0.7, 0.7))
        figure.add_axes((0.2, 0.2, 0.7, 0.7))
    elif kind == "span":
        figure.add_subplot(2, 1, 1)
        figure.add_subplot(2, 2, 3)
        figure.add_subplot(2, 2, 4)
    else:
        axes = figure.subplots(2, 2, sharex=kind == "shared")
        if kind == "missing":
            figure.delaxes(axes[1, 1])
    for ax in figure.axes:
        ax.plot([0, 1], [0, 1])
    with pytest.raises(SemanticImportError):
        compile_figure(figure)


@pytest.mark.parametrize(
    "case",
    [
        "steps",
        "gaps",
        "stacked",
        "grid",
        "images",
        "scatter",
        "bars",
        "histograms",
        "errorbars",
        "segments",
    ],
)
def test_gallery_cases_compile_without_raster_fallback(case):
    from vispy2.mpl_bridge import compile_figure

    path = Path(__file__).resolve().parents[1] / "examples" / "matplotlib_gallery.py"
    spec = importlib.util.spec_from_file_location("gallery_expansion", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import matplotlib.pyplot as plt

    figure = module.make_figure(plt, case=case)
    try:
        compiled = compile_figure(figure)
        assert len(compiled.scene.panels) == len(figure.axes)
        assert all(
            type(v).__name__ in ("PathVisual", "PointVisual", "ImageVisual", "PrimitiveVisual")
            for v in compiled.scene.visuals
        )
    finally:
        plt.close(figure)


def _triangles_to_rects(visual):
    quads = np.asarray(visual.positions).reshape(-1, 6, 2)
    return [(q[0, 0], q[0, 1], q[1, 0] - q[0, 0], q[2, 1] - q[0, 1]) for q in quads]


def test_bars_preserve_baselines_signed_widths_and_orientation():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.bar([0, 1, 2], [2, -1, 3], width=0.5, bottom=[0, 1, -1], edgecolor="none")
    ax.barh([5], [4], height=0.2, left=-2, edgecolor="none")
    ax.bar([7], [1], width=-0.4, align="edge", edgecolor="none")
    visuals = compile_figure(figure).scene.visuals
    assert len(visuals) == 1 and visuals[0].topology.value == "triangle_list"
    rects = _triangles_to_rects(visuals[0])
    expected = [(p.get_x(), p.get_y(), p.get_width(), p.get_height()) for p in ax.patches]
    np.testing.assert_allclose(rects, expected)
    assert expected[1][3] == -1 and expected[3][2] == 4
    assert expected[4][2] == pytest.approx(-0.4)


def test_histogram_bars_keep_numpy_edges_and_counts():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    data = np.random.default_rng(0).normal(size=500)
    figure = Figure()
    counts, edges, _ = figure.subplots().hist(data, bins=12)
    rects = np.array(_triangles_to_rects(compile_figure(figure).scene.visuals[0]))
    np.testing.assert_allclose(rects[:, 1], 0)
    np.testing.assert_allclose(rects[:, 3], counts)
    np.testing.assert_allclose(rects[:, 0], edges[:-1])


def test_bar_painter_order_interleaves_with_lines():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.bar([0], [1], color="red", edgecolor="none", zorder=1)
    ax.plot([0, 1], [0, 1], zorder=2)
    ax.bar([1], [1], color="blue", edgecolor="none", zorder=3)
    scene = compile_figure(figure).scene
    kinds = [type(v).__name__ for v in scene.visuals]
    assert kinds == ["PrimitiveVisual", "PathVisual", "PrimitiveVisual"]
    assert [a.z_order for a in scene.attachments] == [0, 1, 2]
    assert tuple(scene.visuals[0].colors[0]) == (255, 0, 0, 255)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"alpha": 0.5, "edgecolor": "none"},
        {"edgecolor": "black", "linestyle": "--"},
        {"edgecolor": (0, 0, 0, 0.5)},
        {"edgecolor": "black", "joinstyle": "round"},
        {"fill": False, "edgecolor": "none"},
        {"hatch": "//", "edgecolor": "none"},
    ],
)
def test_unsupported_bar_styles_are_refused(kwargs):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    figure.subplots().bar([0, 1], [1, 2], **kwargs)
    with pytest.raises(SemanticImportError):
        compile_figure(figure)


def test_filled_polygon_histograms_remain_unsupported():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    figure.subplots().hist(np.arange(10.0), histtype="stepfilled")
    with pytest.raises(SemanticImportError, match="filled polygons"):
        compile_figure(figure)


def _segments_of(visual):
    return np.split(np.asarray(visual.positions), np.cumsum(visual.path_lengths)[:-1])


def test_uncapped_asymmetric_errorbars_keep_each_extent_as_a_segment():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    x, y = np.array([0.0, 1.0, 2.0]), np.array([1.0, -2.0, 3.0])
    low, high = np.array([0.1, 0.2, 0.3]), np.array([0.5, 0.6, 0.7])
    figure = Figure()
    figure.subplots().errorbar(x, y, yerr=[low, high], xerr=0.25, fmt="none", ecolor="red")
    visuals = compile_figure(figure).scene.visuals
    assert [type(v).__name__ for v in visuals] == ["PathVisual", "PathVisual"]
    xs, ys = (_segments_of(v) for v in visuals)
    assert visuals[0].path_lengths == (2, 2, 2) and visuals[1].path_lengths == (2, 2, 2)
    np.testing.assert_allclose([s[:, 0] for s in xs], np.c_[x - 0.25, x + 0.25])
    np.testing.assert_allclose([s[:, 1] for s in ys], np.c_[y - low, y + high])
    np.testing.assert_array_equal(visuals[1].colors, [[255, 0, 0, 255]] * 3)
    assert visuals[1].cap.value == "butt"


def test_hlines_cycle_per_segment_colors_and_widths():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(dpi=72)
    figure.subplots().hlines(
        [0, 1, 2], [0, 1, 2], [3, 4, 5], colors=["red", "blue"], linewidths=[1, 4]
    )
    visual = compile_figure(figure).scene.visuals[0]
    np.testing.assert_array_equal(
        _segments_of(visual), [[[0, 0], [3, 0]], [[1, 1], [4, 1]], [[2, 2], [5, 2]]]
    )
    np.testing.assert_array_equal(visual.widths, [1, 4, 1])
    np.testing.assert_array_equal(visual.colors[:, :3], [[255, 0, 0], [0, 0, 255], [255, 0, 0]])


def test_segments_keep_painter_order_with_points():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.scatter([0], [0], edgecolors="none", zorder=3)
    ax.vlines([0], -1, 1, zorder=1)
    scene = compile_figure(figure).scene
    assert [type(v).__name__ for v in scene.visuals] == ["PathVisual", "PointVisual"]


@pytest.mark.parametrize(
    ("kind", "match"),
    [
        ("caps", "caps"),
        ("dashed", "dashed"),
        ("alpha", "transparent"),
        ("mapped", "color-mapped"),
        ("offsets", "offsets"),
        ("nan", "nonfinite"),
        ("filled", "filled"),
        ("transform", "data coordinates"),
    ],
)
def test_unsupported_segment_styles_are_refused(kind, match):
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    ax = figure.subplots()
    segments = [[[0, 0], [1, 1]], [[1, 0], [2, 1]]]
    if kind == "caps":
        ax.errorbar([0, 1], [1, 2], yerr=0.2, capsize=3, fmt="none")
    elif kind == "dashed":
        ax.vlines([0, 1], 0, 1, linestyles="dashed")
    elif kind == "alpha":
        ax.vlines([0, 1], 0, 1, alpha=0.5)
    elif kind == "mapped":
        collection = LineCollection(segments, array=np.array([0.0, 1.0]))
        ax.add_collection(collection)
    elif kind == "offsets":
        ax.add_collection(LineCollection(segments, offsets=[(1, 1)], offset_transform=ax.transData))
    elif kind == "nan":
        ax.add_collection(LineCollection([[[0, 0], [np.nan, 1]], [[1, 0], [2, 1]]]))
    elif kind == "filled":
        ax.add_collection(LineCollection(segments, facecolors="red"))
    else:
        ax.add_collection(LineCollection(segments, transform=ax.transAxes))
    ax.set(xlim=(-1, 3), ylim=(-1, 3))
    with pytest.raises(SemanticImportError, match=match):
        compile_figure(figure)
