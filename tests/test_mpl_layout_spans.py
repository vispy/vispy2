"""Spanning GridSpec/subplot_mosaic layouts as explicit unions of grid cells."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _placements(figure):
    from vispy2.mpl_bridge import compile_figure

    for ax in figure.axes:
        ax.plot([0, 1], [0, 1])
    scene = compile_figure(figure).scene
    rects = {
        p.panel_id: np.array(
            [
                p.allocation_rect.left,
                p.allocation_rect.top,
                p.allocation_rect.width,
                p.allocation_rect.height,
            ]
        )
        for p in scene.panel_layout.placements
    }
    return [rects[f"mpl:axes:{i}"] for i in range(len(figure.axes))]


def _assert_tiling(rects, cells):
    """Each rect is the union of its cells, with no overlap between rects."""
    for rect, expected in zip(rects, cells, strict=True):
        np.testing.assert_allclose(rect, expected, atol=1e-9)
    for i, a in enumerate(rects):
        for b in rects[i + 1 :]:
            overlap_w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
            overlap_h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
            assert overlap_w <= 1e-9 or overlap_h <= 1e-9


def _expected(figure):
    """Cell unions from the source GridSpec, split at gap midpoints (top-origin)."""
    grid = figure.axes[0].get_subplotspec().get_gridspec()
    bottoms, tops, lefts, rights = grid.get_grid_positions(figure)
    xs = [0.0, *((right + left) / 2 for right, left in zip(rights[:-1], lefts[1:])), 1.0]
    ys = [0.0, *((2 - b - t) / 2 for b, t in zip(bottoms[:-1], tops[1:])), 1.0]
    cells = []
    for ax in figure.axes:
        spec = ax.get_subplotspec()
        c0, c1 = spec.colspan.start, spec.colspan.stop
        r0, r1 = spec.rowspan.start, spec.rowspan.stop
        cells.append([xs[c0], ys[r0], xs[c1] - xs[c0], ys[r1] - ys[r0]])
    return cells


def test_gridspec_span_row_over_two_cells():
    from matplotlib.figure import Figure

    figure = Figure()
    figure.add_subplot(2, 1, 1)
    figure.add_subplot(2, 2, 3)
    figure.add_subplot(2, 2, 4)
    figure.canvas.draw()
    rects = _placements(figure)
    # Two different GridSpecs (2x1 and 2x2) whose edges coincide: geometric partition.
    top, left, right = (ax.get_position() for ax in figure.axes)
    row_split = 1 - (top.y0 + left.y1) / 2
    col_split = (left.x1 + right.x0) / 2
    _assert_tiling(
        rects,
        [
            [0, 0, 1, row_split],
            [0, row_split, col_split, 1 - row_split],
            [col_split, row_split, 1 - col_split, 1 - row_split],
        ],
    )


def test_subplot_mosaic_with_spans_and_empty_cell():
    from matplotlib.figure import Figure

    figure = Figure()
    figure.subplot_mosaic([["a", "a", "b"], ["c", ".", "b"], ["d", "d", "d"]])
    figure.canvas.draw()
    rects = _placements(figure)
    _assert_tiling(rects, _expected(figure))
    covered = sum(r[2] * r[3] for r in rects)
    assert covered < 1.0  # The "." cell stays empty.


def test_gridspec_width_ratios_and_tight_layout():
    from matplotlib.figure import Figure

    figure = Figure()
    grid = figure.add_gridspec(2, 3, width_ratios=[1, 2, 1])
    figure.add_subplot(grid[:, 0])
    figure.add_subplot(grid[0, 1:])
    figure.add_subplot(grid[1, 1])
    figure.add_subplot(grid[1, 2])
    figure.tight_layout()
    rects = _placements(figure)
    _assert_tiling(rects, _expected(figure))
    assert rects[0][3] == pytest.approx(1.0)


def test_overlapping_spans_are_refused():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError

    figure = Figure()
    grid = figure.add_gridspec(2, 2)
    figure.add_subplot(grid[0, :])
    figure.add_subplot(grid[:, 0])
    with pytest.raises(SemanticImportError, match="overlap"):
        _placements(figure)
