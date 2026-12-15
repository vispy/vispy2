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


def _rect(rect):
    return (rect.left, rect.top, rect.width, rect.height)


def _grid_of(layout, panel_id):
    (grid,) = [g for g in layout.aligned_grids if panel_id in g.panel_ids]
    return grid


def test_nested_gridspecs_moved_by_a_layout_engine_become_one_grid_per_group():
    """demo_constrained_layout#2: three rows on the left, two on the right."""
    import matplotlib.pyplot as plt
    from vispy2.mpl_bridge import compile_figure

    figure = plt.figure(layout="constrained")
    halves = figure.add_gridspec(1, 2)
    try:
        for rows, half in ((3, halves[0]), (2, halves[1])):
            for spec in half.subgridspec(rows, 1):
                ax = figure.add_subplot(spec)
                ax.plot([1, 2])
                ax.set_xlabel("x-label")
                ax.set_ylabel("y-label")
                ax.set_title("Title")
        figure.canvas.draw()
        boxes = [ax.get_position() for ax in figure.axes]
        compiled = compile_figure(figure)
    finally:
        plt.close(figure)
    layout = compiled.scene.panel_layout
    left, right = _grid_of(layout, "mpl:axes:0"), _grid_of(layout, "mpl:axes:3")
    assert (left.rows, left.cols, right.rows, right.cols) == (3, 1, 2, 1)
    assert {c.panel_id for c in left.cells} == {f"mpl:axes:{i}" for i in range(3)}
    assert [(c.row, c.col) for c in sorted(right.cells, key=lambda c: c.row)] == [(0, 0), (1, 0)]
    # Equal GridSpec rows stay equal plot heights inside each group.
    assert left.row_weights == pytest.approx([left.row_weights[0]] * 3, rel=1e-3)
    assert right.row_weights == pytest.approx([right.row_weights[0]] * 2, rel=1e-3)
    # The groups divide the figure side by side at the middle of the moved source gap.
    split = (boxes[0].x1 + boxes[3].x0) / 2
    assert _rect(left.region) == pytest.approx((0.0, 0.0, split, 1.0))
    assert _rect(right.region) == pytest.approx((split, 0.0, 1.0 - split, 1.0))
    assert not any(item.code == "native-layout-unaligned" for item in compiled.report)


def test_gridspec_nested_keeps_independent_sibling_groups_and_spans():
    """gridspec_nested#0: two 3x3 sub-GridSpecs with different spans under a suptitle."""
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    outer = figure.add_gridspec(1, 2)
    first, second = outer[0].subgridspec(3, 3), outer[1].subgridspec(3, 3)
    for spec in (first[:-1, :], first[-1, :-1], first[-1, -1]):
        figure.add_subplot(spec)
    for spec in (second[:, :-1], second[:-1, -1], second[-1, -1]):
        figure.add_subplot(spec)
    figure.suptitle("GridSpec Inside GridSpec")
    compiled = compile_figure(figure)
    layout = compiled.scene.panel_layout
    assert len(layout.aligned_grids) == 2
    left, right = _grid_of(layout, "mpl:axes:0"), _grid_of(layout, "mpl:axes:3")
    spans = lambda grid: sorted(  # noqa: E731
        (c.panel_id, c.row, c.col, c.row_span, c.col_span) for c in grid.cells
    )
    assert spans(left) == [
        ("mpl:axes:0", 0, 0, 2, 3),
        ("mpl:axes:1", 2, 0, 1, 2),
        ("mpl:axes:2", 2, 2, 1, 1),
    ]
    assert spans(right) == [
        ("mpl:axes:3", 0, 0, 3, 2),
        ("mpl:axes:4", 0, 2, 2, 1),
        ("mpl:axes:5", 2, 2, 1, 1),
    ]
    for grid in (left, right):
        assert grid.row_weights == pytest.approx([grid.row_weights[0]] * 3)
        assert grid.col_weights == pytest.approx([grid.col_weights[0]] * 3)
    # Default subplot parameters: two cells of width 0.775 / 2.2 with a 0.2 gap ratio.
    cell = (0.9 - 0.125) / (2 + 0.2)
    split = 0.125 + cell + 0.1 * cell
    band = left.region.top
    assert band > 0.0  # Below the figure title band.
    assert _rect(left.region) == pytest.approx((0.0, band, split, 1.0 - band))
    assert _rect(right.region) == pytest.approx((split, band, 1.0 - split, 1.0 - band))
    # Sibling groups keep their own gutters: the source gap between groups is wider
    # than the nested gaps and is not a gutter of either grid.
    assert left.col_gap_px < 0.2 * cell * 640
    # Placements tile each group's region for adapters without the extension.
    placements = {p.panel_id: _rect(p.allocation_rect) for p in layout.placements}
    assert placements["mpl:axes:0"][0] == 0.0
    assert placements["mpl:axes:3"][0] == pytest.approx(split)


def test_top_level_siblings_beside_a_nested_group_keep_margins_ratios_and_links():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(8, 4.8), dpi=100)
    figure.subplots_adjust(left=0.08, right=0.97, wspace=0.35)
    outer = figure.add_gridspec(1, 3, width_ratios=[1, 2, 1])
    figure.add_subplot(outer[0]).plot([0, 1])
    inner = outer[1].subgridspec(2, 2, width_ratios=[2, 1])
    first = figure.add_subplot(inner[0, 0])
    for spec in (inner[0, 1], inner[1, 0], inner[1, 1]):
        figure.add_subplot(spec, sharex=first).plot([0, 1])
    figure.add_subplot(outer[2]).plot([1, 0])
    compiled = compile_figure(figure)
    layout = compiled.scene.panel_layout
    top, group = _grid_of(layout, "mpl:axes:0"), _grid_of(layout, "mpl:axes:1")
    assert top is _grid_of(layout, "mpl:axes:5")  # Siblings in one top-level grid.
    assert (top.rows, top.cols) == (1, 3)
    assert sorted((c.panel_id, c.col) for c in top.cells) == [("mpl:axes:0", 0), ("mpl:axes:5", 2)]
    assert top.col_weights[1] == pytest.approx(2 * top.col_weights[0])
    assert (group.rows, group.cols) == (2, 2)
    assert group.col_weights[0] == pytest.approx(2 * group.col_weights[1])
    # The group region lies inside the middle top-level column.
    assert top.region.left < group.region.left
    assert group.region.left + group.region.width < 1.0
    for grid in (top, group):
        margins = grid.min_plot_margins
        assert (margins.left, margins.right) == pytest.approx((0.08, 0.03))
    (link,) = compiled.scene.view2d_links
    assert len(link.view_ids) == 4


def test_nested_group_with_shared_y_and_a_colorbar_under_constrained_layout():
    import matplotlib.pyplot as plt
    import numpy as np
    from vispy2.mpl_bridge import compile_figure

    figure = plt.figure(layout="constrained", figsize=(7, 5))
    try:
        outer = figure.add_gridspec(2, 1, height_ratios=[1, 2])
        figure.add_subplot(outer[0]).plot([0, 1])
        inner = outer[1].subgridspec(1, 3)
        first = figure.add_subplot(inner[0])
        axes = [first] + [figure.add_subplot(inner[i], sharey=first) for i in (1, 2)]
        for ax in axes:
            ax.plot([0, 1])
            ax.label_outer()
        image = axes[2].imshow(np.arange(4.0).reshape(2, 2), aspect="auto")
        figure.colorbar(image, ax=axes[2])
        figure.canvas.draw()
        compiled = compile_figure(figure)
    finally:
        plt.close(figure)
    layout = compiled.scene.panel_layout
    top, group = _grid_of(layout, "mpl:axes:0"), _grid_of(layout, "mpl:axes:1")
    assert (top.rows, top.cols, group.rows, group.cols) == (1, 1, 1, 3)
    assert top.region.top + top.region.height == pytest.approx(group.region.top)
    assert top.region.height < group.region.height
    assert len(compiled.scene.colorbar_guides) == 1
    assert len(compiled.scene.view2d_links) == 1


def test_two_nesting_levels_recurse_and_single_cells_stay_whole():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    outer = figure.add_gridspec(1, 2)
    left = outer[0].subgridspec(2, 1)
    figure.add_subplot(left[0])
    lower = left[1].subgridspec(1, 2, width_ratios=[3, 1])
    figure.add_subplot(lower[0])
    figure.add_subplot(lower[1])
    figure.add_subplot(outer[1])
    layout = compile_figure(figure).scene.panel_layout
    assert len(layout.aligned_grids) == 3
    pair = _grid_of(layout, "mpl:axes:1")
    assert pair is _grid_of(layout, "mpl:axes:2")
    assert pair.col_weights[0] == pytest.approx(3 * pair.col_weights[1])
    upper = _grid_of(layout, "mpl:axes:0")
    assert upper.region.top + upper.region.height == pytest.approx(pair.region.top)
    assert upper.region.left == pair.region.left == 0.0


def test_gridspec_colorbars_alone_keep_the_flat_grid():
    """A non-constrained colorbar nests its axes in a wrapper GridSpec of one axes."""
    import numpy as np
    from vispy2.mpl_bridge import compile_figure

    figure, axes = _figure(1, 2)
    image = axes[0, 1].imshow(np.arange(4.0).reshape(2, 2), aspect="auto")
    figure.colorbar(image, ax=axes[0, 1])
    assert axes[0, 1].get_subplotspec().get_gridspec() is not axes[0, 0].get_gridspec()
    compiled = compile_figure(figure)
    messages = [item.message for item in compiled.report if item.code == "native-layout-aligned"]
    assert len(compiled.scene.panel_layout.aligned_grids) == 1
    assert not any("nested GridSpecs" in message for message in messages)


def test_two_gridspecs_dividing_one_cell_use_the_flat_partition():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    outer = figure.add_gridspec(1, 2)
    figure.add_subplot(outer[0].subgridspec(2, 1)[0])
    figure.add_subplot(outer[0].subgridspec(2, 1)[1])
    figure.add_subplot(outer[1])
    compiled = compile_figure(figure)
    messages = [item.message for item in compiled.report if item.code == "native-layout-aligned"]
    assert not any("nested GridSpecs" in message for message in messages)


def test_hosts_without_the_extension_get_tiling_placements_for_nested_groups():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_native import _layout_for_host

    figure = Figure()
    outer = figure.add_gridspec(1, 2)
    for half, rows in ((outer[0], 3), (outer[1], 2)):
        for spec in half.subgridspec(rows, 1):
            figure.add_subplot(spec).plot([0, 1])
    compiled = compile_figure(figure)
    dropped = _layout_for_host(_host(False), compiled)
    assert dropped.scene.panel_layout.aligned_grids == ()
    area = sum(
        p.allocation_rect.width * p.allocation_rect.height
        for p in dropped.scene.panel_layout.placements
    )
    assert area == pytest.approx(1.0)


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


def test_single_axis_off_keeps_outer_padding_without_changing_data_limits():
    """An axis-off bar's sticky lower edge must not reach the canvas edge."""
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(3.2, 2.4), dpi=100)
    ax = figure.subplots()
    ax.bar([0.0], [1.0], color="tab:cyan")
    ax.set_axis_off()
    ax.set_title("Colors")
    before = (ax.get_xlim(), ax.get_ylim())
    compiled = compile_figure(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols) == (1, 1)
    assert grid.min_plot_margins is None  # native theme outer padding, no invented source margin
    (view,) = compiled.scene.views2d
    assert (view.x_range, view.y_range) == before
    assert (ax.get_xlim(), ax.get_ylim()) == before
    assert all(not guide.visible for guide in compiled.scene.axis_guides)
    assert compiled.scene.panel_text_guides[0].text == "Colors"


@pytest.mark.parametrize("placement", ["add_axes", "subplots_adjust"])
def test_full_figure_axis_off_preserves_explicit_zero_margins(placement):
    """A barcode explicitly filling the figure must not acquire native padding."""
    import numpy as np
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(3.2, 2), dpi=100)
    if placement == "add_axes":
        ax = figure.add_axes((0, 0, 1, 1))
    else:
        ax = figure.subplots()
        figure.subplots_adjust(left=0, right=1, bottom=0, top=1)
    data = np.array([[1, 0, 1, 0]], dtype=np.uint8)
    image = ax.imshow(data, cmap="binary", aspect="auto", interpolation="nearest")
    ax.set_axis_off()
    limits = ax.get_xlim(), ax.get_ylim()
    compiled = compile_figure(figure)
    assert compiled.scene.panel_layout.aligned_grids == ()
    rect = compiled.scene.panel_layout.placements[0].allocation_rect
    assert (rect.left, rect.top, rect.width, rect.height) == (0, 0, 1, 1)
    assert (ax.get_xlim(), ax.get_ylim()) == limits
    assert np.array_equal(image.get_array(), data)


@pytest.mark.parametrize("top,right", [(True, False), (False, True), (True, True)])
def test_moved_tick_labels_keep_vacated_subplot_margins(top, right):
    from vispy2.mpl_bridge import compile_figure

    figure, axes = _figure(1, 1)
    ax = axes[0, 0]
    if top:
        ax.xaxis.tick_top()
        ax.xaxis.set_label_position("top")
    if right:
        ax.yaxis.tick_right()
        ax.yaxis.set_label_position("right")
    (grid,) = compile_figure(figure).scene.panel_layout.aligned_grids
    margins = grid.min_plot_margins
    assert margins.left == pytest.approx(ax.get_position().x0 if right else 0)
    assert margins.bottom == pytest.approx(ax.get_position().y0 if top else 0)
    assert margins.top == margins.right == 0
