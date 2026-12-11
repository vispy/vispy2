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
