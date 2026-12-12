"""GSP-VIEW-011 aligned grids: Matplotlib subplot grids keep aligned plot edges natively."""

from types import SimpleNamespace

import pytest

pytest.importorskip("matplotlib")


def _figure(rows, cols, **kw):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axes = figure.subplots(rows, cols, squeeze=False, **kw)
    for ax in axes.flat:
        ax.plot([0, 1], [0, 1])
    return figure, axes


def _host(advertised):
    from gsp.protocol import LAYOUT_ALIGNED_RESERVES_CAPABILITY

    extensions = {LAYOUT_ALIGNED_RESERVES_CAPABILITY} if advertised else set()
    return SimpleNamespace(capabilities=SimpleNamespace(supports_extension=extensions.__contains__))


def test_subplots_become_one_aligned_grid_with_source_track_ratios():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(2, 2, gridspec_kw={"height_ratios": (2, 1)})
    compiled = compile_figure(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols) == (2, 2)
    assert grid.row_weights[0] == pytest.approx(2 * grid.row_weights[1])
    assert grid.col_weights[0] == pytest.approx(grid.col_weights[1])
    assert {(c.row, c.col) for c in grid.cells} == {(0, 0), (0, 1), (1, 0), (1, 1)}
    # The placements stay the per-panel allocation for targets that do not align.
    assert len(compiled.scene.panel_layout.placements) == 4
    assert any(item.code == "native-layout-aligned" for item in compiled.report)


def test_single_axes_keep_per_panel_reserves():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(1, 1)
    assert compile_figure(figure).scene.panel_layout.aligned_grids == ()


def test_spanning_axes_become_grid_spans():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    spec = figure.add_gridspec(2, 2)
    for ax in (
        figure.add_subplot(spec[0, :]),
        figure.add_subplot(spec[1, 0]),
        figure.add_subplot(spec[1, 1]),
    ):
        ax.plot([0, 1])
    (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    spans = sorted((c.row, c.col, c.row_span, c.col_span) for c in grid.cells)
    assert spans == [(0, 0, 1, 2), (1, 0, 1, 1), (1, 1, 1, 1)]


def test_gutter_is_the_source_gap_minus_its_guide_content():
    from vispy2.mpl_bridge import compile_figure

    figure, axes = _figure(2, 1, gridspec_kw={"hspace": 0.6})
    axes[0, 0].set_xlabel("time")
    (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    gap_px = 0.6 * (0.88 - 0.11) * 480 / (2 + 0.6)  # Matplotlib's gap between the plots
    assert 0.0 < grid.row_gap_px < gap_px


def test_datalim_aspect_keeps_per_panel_reserves():
    from vispy2.mpl_bridge import compile_figure

    figure, axes = _figure(1, 2)
    axes[0, 0].set_aspect("equal", adjustable="datalim")
    compiled = compile_figure(figure)
    assert compiled.scene.panel_layout.aligned_grids == ()
    assert any(item.code == "native-layout-unaligned" for item in compiled.report)


def test_hosts_without_the_extension_drop_the_grid_and_refuse_zero_gaps():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure
    from vispy2.mpl_native import _layout_for_host

    figure, _ = _figure(2, 1)
    compiled = compile_figure(figure)
    assert _layout_for_host(_host(True), compiled) is compiled
    dropped = _layout_for_host(_host(False), compiled)
    assert dropped.scene.panel_layout.aligned_grids == ()
    assert dropped.scene.panel_layout.placements == compiled.scene.panel_layout.placements
    assert dropped.report[-1].code == "native-layout-unaligned"
    ganged, _ = _figure(2, 1, sharex=True, gridspec_kw={"hspace": 0})
    with pytest.raises(SemanticImportError, match="no gap"):
        _layout_for_host(_host(False), compile_figure(ganged))


def test_script_set_margins_become_lower_bounds_for_the_outer_plot_edges():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(2, 2)
    figure.subplots_adjust(left=0.2, top=0.75, wspace=0.4)
    compiled = compile_figure(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    margins = grid.min_plot_margins
    assert margins.left == pytest.approx(0.2)
    assert margins.top == pytest.approx(0.25)
    # Edges the script left at Matplotlib's default margins stay unbounded.
    assert (margins.right, margins.bottom) == (0.0, 0.0)
    (note,) = [item.message for item in compiled.report if item.code == "native-layout-aligned"]
    assert "left 0.200" in note and "top 0.250" in note and "GSP-VIEW-012" in note


def test_default_margins_and_layout_engines_set_no_bound():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(1, 2)
    (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    assert grid.min_plot_margins is None
    figure, _ = _figure(2, 1, gridspec_kw={"left": 0.3, "right": 0.7})
    (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    assert (grid.min_plot_margins.left, grid.min_plot_margins.right) == pytest.approx((0.3, 0.3))
    figure, _ = _figure(1, 2)
    figure.subplots_adjust(left=0.3)
    figure.set_layout_engine("tight")
    figure.canvas.draw()
    for grid in compile_figure(figure).scene.panel_layout.aligned_grids:
        assert grid.min_plot_margins is None


def test_nested_gridspecs_moved_by_a_layout_engine_keep_per_panel_reserves():
    import matplotlib.pyplot as plt
    from vispy2.mpl_bridge import compile_figure

    # Three rows on the left, two on the right: their edges interleave into a geometric
    # partition whose spanning cells would cover gaps the track weights cannot express.
    figure = plt.figure(layout="constrained")
    halves = figure.add_gridspec(1, 2)
    try:
        for rows, half in ((3, halves[0]), (2, halves[1])):
            for spec in half.subgridspec(rows, 1):
                figure.add_subplot(spec).plot([1, 2])
        figure.canvas.draw()
        compiled = compile_figure(figure)
    finally:
        plt.close(figure)
    assert compiled.scene.panel_layout.aligned_grids == ()
    (note,) = [item.message for item in compiled.report if item.code == "native-layout-unaligned"]
    assert "shared GridSpec" in note


def test_constrained_layout_regular_grid_stays_aligned():
    import matplotlib.pyplot as plt
    from vispy2.mpl_bridge import compile_figure

    figure, axes = plt.subplots(2, 2, layout="constrained")
    try:
        for ax in axes.flat:
            ax.plot([1, 2])
        figure.canvas.draw()
        (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    finally:
        plt.close(figure)
    assert (grid.rows, grid.cols) == (2, 2)


def test_moved_mosaic_with_a_span_stays_one_aligned_grid():
    """spectrum_demo: a constrained subplot_mosaic whose top row spans both columns."""
    import matplotlib.pyplot as plt
    from vispy2.mpl_bridge import compile_figure

    figure, axes = plt.subplot_mosaic([["s", "s"], ["a", "b"], ["c", "d"]], layout="constrained")
    try:
        for ax in axes.values():
            ax.plot([0, 1])
        figure.canvas.draw()
        compiled = compile_figure(figure)
    finally:
        plt.close(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert sorted((c.row, c.col, c.row_span, c.col_span) for c in grid.cells)[0] == (0, 0, 1, 2)
    assert not any(item.code == "native-layout-unaligned" for item in compiled.report)


def test_regular_partition_from_separate_gridspecs_stays_aligned():
    """demo_tight_layout#5: subplot(221), (223) and (122) with tight_layout."""
    import matplotlib.pyplot as plt
    from vispy2.mpl_bridge import compile_figure

    figure = plt.figure()
    try:
        for spec in (221, 223, 122):
            plt.subplot(spec).plot([0, 1])
        figure.tight_layout()
        compiled = compile_figure(figure)
    finally:
        plt.close(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert sorted((c.row, c.col, c.row_span, c.col_span) for c in grid.cells) == [
        (0, 0, 1, 1),
        (0, 1, 2, 1),
        (1, 0, 1, 1),
    ]


def test_single_axes_with_script_set_margins_becomes_a_bounded_grid():
    """named_colors: subplots_adjust margins around one axis-off axes."""
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6, 4), dpi=72)
    ax = figure.subplots()
    ax.plot([0, 1])
    figure.subplots_adjust(left=0.02, right=0.98, top=0.97, bottom=0.03)
    ax.set_axis_off()
    compiled = compile_figure(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    margins = grid.min_plot_margins
    assert (margins.left, margins.right, margins.top, margins.bottom) == pytest.approx(
        (0.02, 0.02, 0.03, 0.03)
    )
    assert compiled.scene.panel_layout.placements[0].allocation_rect.width == 1.0
    default = Figure()
    default.subplots().plot([0, 1])
    assert compile_figure(default).scene.panel_layout.aligned_grids == ()
