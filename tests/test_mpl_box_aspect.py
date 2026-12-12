"""Matplotlib set_box_aspect imported as GSP-SCENE-024 View2D.box_aspect."""

from dataclasses import replace
import os

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def _figure(ncols=1, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axes = np.atleast_1d(figure.subplots(ncols=ncols, **kwargs))
    for index, ax in enumerate(axes):
        ax.plot([0.0, 5.0 + index], [0.0, 10.0])
    return figure, axes


def test_box_aspect_becomes_view_box_aspect_with_its_anchor():
    figure, (ax,) = _figure()
    ax.set_box_aspect(0.5)
    ax.set_anchor("W")
    compiled = _compile(figure)
    (view,) = compiled.scene.views2d
    assert view.box_aspect == 0.5 and not view.fixed_aspect
    assert view.aspect_anchor == (0.0, 0.5)
    assert any(d.code == "native-box-aspect" for d in compiled.report)


def _shared_pair(share_y, *, unequal=False):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(8, 6), dpi=100)
    shape = (1, 2) if share_y else (2, 1)
    weights = "width_ratios" if share_y else "height_ratios"
    axes = figure.subplots(
        *shape,
        sharey=share_y,
        sharex=not share_y,
        gridspec_kw={weights: (1, 2) if unequal else (1, 1)},
    )
    for index, ax in enumerate(axes):
        ax.plot([1, 5 + index], [0, 10 + index])
        ax.set_box_aspect(1)
    axes[0].set_ylabel("Amplitude")
    axes[1].set_xlabel("Measurement time")
    axes[0].set_title("First panel")
    if share_y:
        axes[0].invert_yaxis()
    else:
        axes[1].invert_xaxis()
    return figure, axes


@pytest.mark.parametrize("share_y", [True, False])
def test_shared_box_pair_uses_original_slots_and_requires_aligned_host(share_y):
    from types import SimpleNamespace

    from gsp.protocol import LAYOUT_ALIGNED_RESERVES_CAPABILITY, linked_view2d_updates
    from vispy2.mpl_bridge import SemanticImportError
    from vispy2.mpl_native import _layout_for_host

    figure, _ = _shared_pair(share_y)
    compiled = _compile(figure)
    (link,) = compiled.scene.view2d_links
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols) == ((1, 2) if share_y else (2, 1))
    assert grid.min_plot_margins is None
    weights = grid.col_weights if share_y else grid.row_weights
    assert weights[0] == pytest.approx(weights[1])
    assert link.range_field == ("y_range" if share_y else "x_range")
    views = {v.id: v for v in compiled.scene.views2d}
    for v in views.values():
        assert v.box_aspect == 1 and not v.fixed_aspect
        lo, hi = getattr(v, link.range_field)
        assert lo > hi

    for source in views.values():
        changed = replace(source, **{link.range_field: (3.0, 2.0)})
        (peer,) = linked_view2d_updates((link,), views, changed)
        assert getattr(peer, link.range_field) == (3.0, 2.0)
        assert peer.box_aspect == 1
    extensions = set()
    host = SimpleNamespace(capabilities=SimpleNamespace(supports_extension=extensions.__contains__))
    with pytest.raises(SemanticImportError, match="layout.aligned_reserves"):
        _layout_for_host(host, compiled)
    extensions.add(LAYOUT_ALIGNED_RESERVES_CAPABILITY)
    assert _layout_for_host(host, compiled) is compiled


def test_shared_box_pair_keeps_explicit_margins():
    figure, _ = _shared_pair(True)
    figure.subplots_adjust(top=0.8, left=0.18)
    (grid,) = _compile(figure).scene.panel_layout.aligned_grids
    assert grid.min_plot_margins.top == pytest.approx(0.2)
    assert grid.min_plot_margins.left == pytest.approx(0.18)
    assert grid.min_plot_margins.bottom == 0


@pytest.mark.parametrize("case", ["weights", "anchor", "aspect", "missing", "both", "wrong"])
def test_shared_box_pair_rejects_unproven_alignment(case):
    from vispy2.mpl_bridge import SemanticImportError

    figure, axes = _shared_pair(True, unequal=case == "weights")
    if case == "anchor":
        axes[0].set_anchor("S")
    elif case == "aspect":
        axes[1].set_box_aspect(0.5)
    elif case == "missing":
        axes[1].set_box_aspect(None)
    elif case in ("both", "wrong"):
        figure, axes = _figure(2, sharex=True, sharey=case == "both")
        for ax in axes:
            ax.set_box_aspect(1)
    with pytest.raises(SemanticImportError, match="box aspect on shared axes"):
        _compile(figure)


def test_shared_box_pair_rejects_fixed_data_aspect():
    from vispy2.mpl_bridge import SemanticImportError

    figure, axes = _shared_pair(True)
    axes[0].set_aspect("equal", adjustable="datalim")
    with pytest.raises(SemanticImportError, match="shared axes with a fixed aspect"):
        _compile(figure)


def _shared_grid(sharex=True, sharey=True, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(12, 8), dpi=100)
    axes = figure.subplots(2, 3, sharex=sharex, sharey=sharey, **kwargs)
    for index, ax in enumerate(axes.flat):
        ax.plot([1, 5 + index], [0, 10 + index])
        ax.set_box_aspect(0.75)
    axes[0, 0].set_ylabel("Amplitude")
    axes[1, 2].set_xlabel("Measurement time")
    axes[0, 1].set_title("Middle panel")
    for ax in axes.flat:
        ax.set_xlim(12, 0)
        ax.set_ylim(20, -1)
    return figure, axes


@pytest.mark.parametrize(
    "sharex,sharey,sizes",
    [
        (True, True, [6, 6]),
        ("col", "row", [2, 2, 2, 3, 3]),
        (True, "row", [6, 3, 3]),
        ("col", False, [2, 2, 2]),
        (False, "row", [3, 3]),
    ],
)
def test_shared_box_regular_grid(sharex, sharey, sizes):
    from types import SimpleNamespace

    from gsp.protocol import linked_view2d_updates
    from vispy2.mpl_bridge import SemanticImportError
    from vispy2.mpl_native import _layout_for_host

    figure, _ = _shared_grid(sharex, sharey)
    figure.subplots_adjust(top=0.8, left=0.18)
    compiled = _compile(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols, len(grid.cells)) == (2, 3, 6)
    assert grid.min_plot_margins.top == pytest.approx(0.2)
    assert grid.min_plot_margins.left == pytest.approx(0.18)
    for weights in (grid.row_weights, grid.col_weights):
        assert min(weights) == pytest.approx(max(weights))
    views = {v.id: v for v in compiled.scene.views2d}
    links = compiled.scene.view2d_links
    assert [len(link.view_ids) for link in links] == sizes
    assert all(v.box_aspect == 0.75 and not v.fixed_aspect for v in views.values())
    for source in views.values():
        changed = replace(source, x_range=(8.0, 2.0), y_range=(7.0, 1.0))
        updates = {v.id: v for v in linked_view2d_updates(links, views, changed)}
        for peer in views.values():
            if peer == source:
                continue
            updated = updates.get(peer.id, peer)
            for field in ("x_range", "y_range"):
                shared = any(
                    link.range_field == field and {source.id, peer.id} <= set(link.view_ids)
                    for link in links
                )
                assert getattr(updated, field) == getattr(changed if shared else peer, field)
            assert updated.box_aspect == 0.75

    host = SimpleNamespace(capabilities=SimpleNamespace(supports_extension=lambda _: False))
    with pytest.raises(SemanticImportError, match="layout.aligned_reserves"):
        _layout_for_host(host, compiled)


@pytest.mark.parametrize(
    "case", ["width", "height", "partial", "wrong", "hole", "span", "anchor", "aspect"]
)
def test_shared_box_irregular_grid_refused(case):
    from matplotlib.figure import Figure

    from vispy2.mpl_bridge import SemanticImportError

    if case == "span":
        figure = Figure()
        grid = figure.add_gridspec(2, 3)
        host = figure.add_subplot(grid[0, :])
        host.set_box_aspect(0.75)
        for col in range(3):
            figure.add_subplot(grid[1, col], sharex=host).set_box_aspect(0.75)
    elif case == "partial":
        figure, axes = _shared_grid(False, False)
        axes[1, 0].sharex(axes[0, 0])
    elif case == "wrong":
        figure, axes = _shared_grid("row", "col")
    else:
        ratios = {"width": {"width_ratios": [1, 2, 1]}, "height": {"height_ratios": [1, 2]}}
        figure, axes = _shared_grid(gridspec_kw=ratios.get(case))
        if case == "hole":
            axes[0, 1].remove()
        elif case == "anchor":
            axes[1, 1].set_anchor("S")
        elif case == "aspect":
            axes[1, 2].set_box_aspect(1)
    with pytest.raises(SemanticImportError, match="box aspect on shared axes"):
        _compile(figure)


def test_box_aspect_with_a_datalim_data_aspect():
    figure, (ax,) = _figure()
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_box_aspect(0.5)
    (view,) = _compile(figure).scene.views2d
    assert view.fixed_aspect and view.box_aspect == 0.5
    assert view.aspect_adjustable.value == "datalim"


@pytest.mark.skipif(
    os.environ.get("GSP_NATIVE_AXIS_QUALIFICATION") != "1",
    reason="requires paired native runtime and shared GPU lease",
)
@pytest.mark.parametrize("share_y", [True, False])
def test_native_shared_box_edges_after_zoom_and_resize(share_y):
    figure, axes = _shared_pair(share_y)
    # Offscreen targets can clamp a small resize. Use a deliberately wide
    # tick column that still forces compression after that clamp.
    if share_y:
        axes[0].set_yticks([5], labels=["Long measurement label"])
    _check_native_shared_boxes(figure)


@pytest.mark.skipif(
    os.environ.get("GSP_NATIVE_AXIS_QUALIFICATION") != "1",
    reason="requires paired native runtime and shared GPU lease",
)
@pytest.mark.parametrize("sharex,sharey", [(True, True), ("col", "row")])
def test_native_shared_box_grid_after_zoom_and_resize(sharex, sharey):
    figure, axes = _shared_grid(sharex, sharey)
    figure.subplots_adjust(wspace=0.05, hspace=0.05)
    # Keep the wide tick visible through every linked zoom about the center.
    axes[0, 0].set_yticks([9.5], labels=["Long measurement label"])
    _check_native_shared_boxes(figure)


def _check_native_shared_boxes(figure):
    """Read back plot edges, oriented ranges and layout flags on the same offscreen view."""
    import ctypes

    from gsp.protocol import LogicalPixelRect, linked_view2d_updates, zoom_view2d_about
    from vispy2.mpl_native import _layout_for_host
    from vispy2.session import require_session

    with require_session("datoviz", extra="datoviz") as session:
        scene = _layout_for_host(session, _compile(figure)).scene
        renderer = session.render(scene)
        dvz = renderer.dvz
        views = {v.id: v for v in scene.views2d}
        links = scene.view2d_links
        (grid,) = scene.panel_layout.aligned_grids
        cells = {cell.panel_id: cell for cell in grid.cells}
        fields = {link.range_field for link in links}
        overflow = int(dvz.DVZ_PANEL_LAYOUT_BAND_COMPRESSED) | int(
            dvz.DVZ_PANEL_LAYOUT_CONTENT_OVERFLOW
        )
        target = renderer._ensure_offscreen_view()

        def read_frame():
            renderer._render_offscreen_frame()
            plots = {}
            flags = 0
            for view in views.values():
                renderer.activate_panel(view.panel_id)
                panel = renderer.panel
                status = int(dvz.dvz_panel_layout_flags(panel))
                assert status & int(dvz.DVZ_PANEL_LAYOUT_ALIGNED)
                flags |= status
                frame = dvz.dvz_panel_resolve_frame(panel)
                assert frame
                try:
                    info = dvz.DvzPanelFrameInfo()
                    assert dvz.dvz_panel_frame_info(frame, ctypes.byref(info))
                    box = info.plot_rect_px
                    plots[view.id] = LogicalPixelRect(box.x, box.y, box.width, box.height)
                finally:
                    dvz.dvz_panel_frame_unref(frame)
                for field in fields:
                    dim = dvz.DVZ_DIM_Y if field == "y_range" else dvz.DVZ_DIM_X
                    low, high = ctypes.c_double(), ctypes.c_double()
                    assert dvz.dvz_panel_visible_domain(
                        panel, dim, ctypes.byref(low), ctypes.byref(high)
                    )
                    assert low.value > high.value
                    assert (low.value, high.value) == pytest.approx(getattr(view, field))
            return plots, flags

        def check_edges():
            plots, flags = read_frame()
            assert not flags & overflow
            first = next(iter(plots.values()))
            assert first.width > 1 and first.height > 1
            by_row, by_col = {}, {}
            for view in views.values():
                rect = plots[view.id]
                assert rect.width == pytest.approx(first.width, abs=0.5)
                assert rect.height == pytest.approx(first.height, abs=0.5)
                assert rect.height == pytest.approx(rect.width * view.box_aspect, abs=0.5)
                cell = cells[view.panel_id]
                y_edges = (rect.y, rect.y + rect.height)
                x_edges = (rect.x, rect.x + rect.width)
                assert y_edges == pytest.approx(by_row.setdefault(cell.row, y_edges), abs=0.5)
                assert x_edges == pytest.approx(by_col.setdefault(cell.col, x_edges), abs=0.5)
            return plots

        initial = check_edges()
        for source_id in tuple(views):
            rect = check_edges()[source_id]
            center = (rect.x + rect.width / 2, rect.y + rect.height / 2)
            changed = zoom_view2d_about(views[source_id], rect, center, 2.0, 2.0)
            peers = linked_view2d_updates(links, views, changed)
            assert peers
            for view in (changed, *peers):
                views[view.id] = view
                renderer.activate_panel(view.panel_id)
                renderer.apply_retained_view2d_navigation(view)
            check_edges()
        assert dvz.dvz_view_resize(target, 1150, 480) == 0
        resized = check_edges()
        assert resized != initial
        # A constrained canvas may compress the guide bands. Do not equate equal
        # plot edges with successful guide layout when the native flags say otherwise.
        assert dvz.dvz_view_resize(target, 145, 130) == 0
        assert read_frame()[1] & overflow
        assert dvz.dvz_view_resize(target, 800, 600) == 0
        check_edges()
