"""Larger semantic grids preserve source geometry within native layout budgets."""

import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure
from vispy2.mpl_bridge import SemanticImportError, compile_figure


def _grid(rows, cols, **kwargs):
    figure = Figure(figsize=(2 * cols, 1.8 * rows), dpi=80)
    axes = figure.subplots(rows, cols, squeeze=False, **kwargs)
    for ax in axes.flat:
        ax.plot([0, 1], [1, 0])
    return figure, axes


@pytest.mark.parametrize("rows,cols", [(2, 5), (4, 4), (5, 5), (4, 7)])
def test_large_shared_grid_keeps_all_panels_guides_and_links(rows, cols):
    figure, axes = _grid(rows, cols, sharex=True, sharey=True)
    axes[0, 0].set_title("First")
    scene = compile_figure(figure).scene
    (grid,) = scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols) == (rows, cols)
    assert {(c.row, c.col) for c in grid.cells} == {
        (r, c) for r in range(rows) for c in range(cols)
    }
    assert len(scene.panels) == len(scene.panel_layout.placements) == rows * cols
    assert len(scene.visuals) == rows * cols
    assert len(scene.axis_guides) == 2 * rows * cols
    assert len(scene.panel_text_guides) == 1
    assert len(scene.view2d_links) == 2


def test_large_grid_retains_span_and_hole():
    figure = Figure(figsize=(12, 6))
    spec = figure.add_gridspec(3, 4)
    figure.add_subplot(spec[0, :2])
    for i in range(2, 11):
        figure.add_subplot(spec[i])
    (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    assert len(grid.cells) == 10
    assert any(c.row == c.col == 0 and c.col_span == 2 for c in grid.cells)
    assert all((c.row, c.col) != (2, 3) for c in grid.cells)


def test_large_grid_rejects_duplicate_cells():
    figure, axes = _grid(2, 5)
    figure.add_subplot(axes[0, 0].get_subplotspec())
    with pytest.raises(SemanticImportError, match="overlap"):
        compile_figure(figure)


def test_large_grid_rejects_negative_gutter_overlap():
    figure, _ = _grid(2, 5, gridspec_kw={"wspace": -0.1})
    with pytest.raises(SemanticImportError, match="overlap"):
        compile_figure(figure)


def test_sparse_grid_cannot_exceed_track_budget():
    figure = Figure(figsize=(12, 4))
    spec = figure.add_gridspec(1, 33)
    figure.add_subplot(spec[0, :16])
    figure.add_subplot(spec[0, 16:])
    with pytest.raises(SemanticImportError, match="32 tracks"):
        compile_figure(figure)


def test_grid_accounts_for_visuals_beyond_panel_count():
    figure, _ = _grid(5, 6)
    with pytest.raises(SemanticImportError, match="visual slots"):
        compile_figure(figure)


def test_grid_count_preflight():
    figure, _ = _grid(4, 8)
    with pytest.raises(SemanticImportError, match="32 data panels"):
        compile_figure(figure)


def test_empty_figure_and_subfigures_have_distinct_diagnostics():
    figure = Figure()
    with pytest.raises(SemanticImportError, match="at least one data panel"):
        compile_figure(figure)
    figure.subfigures().subplots()
    with pytest.raises(SemanticImportError, match="subfigures"):
        compile_figure(figure)


def test_panel_titles_count_toward_visual_budget():
    figure, axes = _grid(4, 7)
    for ax in axes.flat:
        ax.set_title("Title")
    with pytest.raises(SemanticImportError, match="visual slots"):
        compile_figure(figure)


def test_nested_grid_count_is_independent_of_panel_count():
    figure = Figure(figsize=(10, 10))
    # Each parent holds one panel beside the nested remainder of the column.
    spec = figure.add_gridspec(2, 1, height_ratios=(1, 17), hspace=0)
    for remaining in range(16, 0, -1):
        figure.add_subplot(spec[0]).set_axis_off()
        spec = spec[1].subgridspec(2, 1, height_ratios=(1, remaining), hspace=0)
    figure.add_subplot(spec[0]).set_axis_off()
    figure.add_subplot(spec[1]).set_axis_off()
    with pytest.raises(SemanticImportError, match="16 aligned grids"):
        compile_figure(figure)


def test_shadow_layers_count_toward_visual_budget():
    figure, axes = _grid(4, 4)
    for ax in axes.flat:
        ax.lines[0].set_label("line")
        ax.legend(shadow=True, loc="upper left", title="T")
    with pytest.raises(SemanticImportError, match="visual slots"):
        compile_figure(figure)
