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
    """Read back plot edges, oriented ranges and layout flags on the same offscreen view."""
    import ctypes

    from gsp.protocol import LogicalPixelRect, linked_view2d_updates, zoom_view2d_about
    from vispy2.mpl_native import _layout_for_host
    from vispy2.session import require_session

    figure, axes = _shared_pair(share_y)
    # Offscreen targets can clamp a small resize. Use a deliberately wide
    # tick column that still forces compression after that clamp.
    if share_y:
        axes[0].set_yticks([5], labels=["Long measurement label"])
    with require_session("datoviz", extra="datoviz") as session:
        scene = _layout_for_host(session, _compile(figure)).scene
        renderer = session.render(scene)
        dvz = renderer.dvz
        views = {v.id: v for v in scene.views2d}
        dim = dvz.DVZ_DIM_Y if share_y else dvz.DVZ_DIM_X
        (link,) = scene.view2d_links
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
                low, high = ctypes.c_double(), ctypes.c_double()
                assert dvz.dvz_panel_visible_domain(
                    panel, dim, ctypes.byref(low), ctypes.byref(high)
                )
                assert low.value > high.value
                assert (low.value, high.value) == pytest.approx(getattr(view, link.range_field))
            return plots, flags

        def check_edges():
            plots, flags = read_frame()
            assert not flags & overflow
            for rect in plots.values():
                assert rect.width == pytest.approx(rect.height, abs=0.5)
            first, second = plots.values()
            if share_y:
                assert first.y == pytest.approx(second.y, abs=0.5)
                assert first.y + first.height == pytest.approx(second.y + second.height, abs=0.5)
            else:
                assert first.x == pytest.approx(second.x, abs=0.5)
                assert first.x + first.width == pytest.approx(second.x + second.width, abs=0.5)
            return plots

        initial = check_edges()
        for source_id in tuple(views):
            rect = check_edges()[source_id]
            center = (rect.x + rect.width / 2, rect.y + rect.height / 2)
            changed = zoom_view2d_about(views[source_id], rect, center, 2.0, 2.0)
            (peer,) = linked_view2d_updates((link,), views, changed)
            for view in (changed, peer):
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
