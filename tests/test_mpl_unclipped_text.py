"""Unclipped DATA and AXES text past the plot imports with GSP-SCENE-026 PANEL clipping."""

import pytest

pytest.importorskip("matplotlib")


def test_text_past_the_plot_edge_gets_panel_clip_scope():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot([0, 10], [0, 10])
    ax.text(9.5, 5, "past the edge")
    ax.text(5, 5, "inside")
    compiled = compile_figure(figure)
    scopes = {
        a.visual_id: a.clip_scope
        for a in compiled.scene.attachments
        if a.visual_id.startswith("mpl:artist")
    }
    assert sorted(s.value for s in scopes.values()) == ["panel", "plot", "plot"]
    assert any(d.code == "native-unclipped-text" for d in compiled.report)


def _host(layout, *, aligned=True):
    from types import SimpleNamespace

    return SimpleNamespace(
        capabilities=SimpleNamespace(layout_capability=layout, supports_extension=lambda _: aligned)
    )


def test_panel_axes_text_requires_its_own_capability():
    from types import SimpleNamespace

    from gsp.protocol import LayoutCapability
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure
    from vispy2.mpl_native import _layout_for_host

    figure = Figure()
    ax = figure.subplots()
    ax.text(0.5, 0.5, "inside", transform=ax.transAxes)
    ax.text(1.01, 0.5, "data")
    old = SimpleNamespace(axes_text=True, panel_clip_text=True)
    ordinary = compile_figure(figure)
    assert _layout_for_host(_host(old), ordinary) is ordinary
    ax.text(0.5, 1.02, "above", transform=ax.transAxes)
    compiled = compile_figure(figure)
    for capability in (None, old, LayoutCapability(axes_text=True, panel_clip_text=True)):
        with pytest.raises(SemanticImportError, match="panel_clip_axes_text.capability.missing"):
            _layout_for_host(_host(capability), compiled)
    full = LayoutCapability(axes_text=True, panel_clip_text=True, panel_clip_axes_text=True)
    assert _layout_for_host(_host(full), compiled) is compiled


@pytest.mark.parametrize("aspect", ["auto", "equal"])
def test_image_grid_keeps_axes_labels_titles_and_explicit_outer_margins(aspect):
    import numpy as np
    from gsp.protocol import ClipScope, CoordinateSpace, ImageVisual, LayoutCapability, TextVisual
    from gsp.scene import is_panel_clippable_text
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure
    from vispy2.mpl_native import _layout_for_host

    figure = Figure(figsize=(8, 6), dpi=100)
    axes = figure.subplots(2, 2)
    figure.subplots_adjust(left=0.18, right=0.84, bottom=0.15, top=0.82)
    for i, ax in enumerate(axes.flat):
        ax.imshow(np.arange(16).reshape(4, 4), aspect=aspect)
        ax.set_axis_off()
        ax.set_title(f"Image {i}")
    ax = axes[0, 0]
    label = ax.text(-0.06, 0.5, "Row\none", ha="right", va="center", transform=ax.transAxes)
    original_canvas = figure.canvas
    for width in (8, 10):
        figure.set_size_inches(width, 6)
        ax.set_xlim(0, width)
        compiled = compile_figure(figure)
        scene = compiled.scene
        assert figure.canvas is original_canvas
        assert label.get_transform() is ax.transAxes and not label.get_clip_on()
        assert label.get_position() == (-0.06, 0.5) and label.get_text() == "Row\none"
        assert not ax.axison and all(not g.visible for g in scene.axis_guides)
        assert [g.text for g in scene.panel_text_guides] == [f"Image {i}" for i in range(4)]
        assert sum(isinstance(v, ImageVisual) for v in scene.visuals) == 4
        (text,) = [v for v in scene.visuals if isinstance(v, TextVisual)]
        assert text.coordinate_space is CoordinateSpace.AXES
        assert text.texts == ("Row", "one")
        np.testing.assert_array_equal(text.positions, [[-0.06, 0.5]] * 2)
        assert text.offset_px[0, 1] > text.offset_px[1, 1]
        (attachment,) = [a for a in scene.attachments if a.visual_id == text.id]
        assert attachment.clip_scope is ClipScope.PANEL
        assert is_panel_clippable_text(scene, attachment)
        (grid,) = scene.panel_layout.aligned_grids
        m = grid.min_plot_margins
        assert (m.left, m.right, m.top, m.bottom) == pytest.approx((0.18, 0.16, 0.18, 0.15))
        host = _host(LayoutCapability(axes_text=True, panel_clip_axes_text=True), aligned=False)
        with pytest.raises(SemanticImportError, match="layout.aligned_reserves"):
            _layout_for_host(host, compiled)


def test_axes_text_checks_full_extent_even_for_subpixel_crossings():
    from gsp.protocol import ClipScope
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure(figsize=(8, 4), dpi=100)
    ax, _ = figure.subplots(1, 2)
    label = ax.text(-0.5 / ax.bbox.width, 0.5, "edge", transform=ax.transAxes)
    (attachment,) = compile_figure(figure).scene.attachments
    assert attachment.clip_scope is ClipScope.PANEL
    label.set_clip_on(True)
    (attachment,) = compile_figure(figure).scene.attachments
    assert attachment.clip_scope is ClipScope.PLOT
    label.set_clip_on(False)
    label.set_x(1.01)
    label.set_text("crosses the gap")
    with pytest.raises(SemanticImportError, match="outside its native panel allocation"):
        compile_figure(figure)
    label.set_x((-ax.bbox.x0 - 0.5) / ax.bbox.width)
    with pytest.raises(SemanticImportError, match="outside its native panel allocation"):
        compile_figure(figure)
