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


@pytest.mark.parametrize("case", ["steps", "gaps", "stacked", "grid", "images", "scatter"])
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
            type(v).__name__ in ("PathVisual", "PointVisual", "ImageVisual")
            for v in compiled.scene.visuals
        )
    finally:
        plt.close(figure)
