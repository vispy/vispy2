"""Rectangular plot clipping keeps text anchors and clips crossing glyphs."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6, 4), dpi=100)
    ax = figure.subplots()
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    return figure, ax


@pytest.mark.parametrize("space", ["data", "annotation"])
def test_crossing_text_keeps_native_anchor_and_plot_scope_after_resize(space):
    from gsp.protocol import ClipScope, CoordinateSpace, TextVisual
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _figure()
    if space == "annotation":
        source = ax.annotate(
            "crossing the edge", (9.9, 5), xytext=(3, 0), textcoords="offset pixels", clip_on=True
        )
        point = (9.9, 5)
    else:
        point = (9.9, 5)
        source = ax.text(
            *point,
            "crossing the edge",
            transform=ax.transData,
            clip_on=True,
        )
    for width in (6, 8):
        figure.set_size_inches(width, 4)
        compiled = compile_figure(figure)
        (text,) = [v for v in compiled.scene.visuals if isinstance(v, TextVisual)]
        (attachment,) = compiled.scene.attachments
        assert attachment.clip_scope is ClipScope.PLOT
        assert text.coordinate_space is CoordinateSpace.DATA
        np.testing.assert_array_equal(text.positions, [point])
        if space == "annotation":
            np.testing.assert_array_equal(text.offset_values(), [[3, 0]])
        else:
            assert source.get_transform() is ax.transData
        assert source.get_clip_on()
        assert not any(d.code == "native-unclipped-text" for d in compiled.report)


@pytest.mark.parametrize("kind", ["text", "annotation"])
def test_crossing_axes_fraction_text_requires_plot_scissoring(kind):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _figure()
    if kind == "text":
        ax.text(0.99, 0.5, "crossing", transform=ax.transAxes, clip_on=True)
    else:
        ax.annotate("crossing", (0.99, 0.5), xycoords="axes fraction", clip_on=True)
    with pytest.raises(SemanticImportError, match="outside the axes rectangle"):
        compile_figure(figure)


@pytest.mark.parametrize("custom", ["path", "box"])
@pytest.mark.parametrize("x", [5, 9.9])
def test_text_with_nonplot_clip_is_refused(custom, x):
    from matplotlib.patches import Circle
    from matplotlib.transforms import Bbox
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _figure()
    text = ax.text(x, 5, "clipped", clip_on=True)
    if custom == "path":
        text.set_clip_path(Circle((0.5, 0.5), 0.4, transform=ax.transAxes))
    else:
        text.set_clip_box(Bbox.from_extents(0, 0, 10, 10))
    with pytest.raises(
        SemanticImportError, match="custom clip path|clip is not the axes rectangle"
    ):
        compile_figure(figure)


def test_clip_on_without_raster_clip_requires_full_plot_containment():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _figure()
    text = ax.annotate("annotation", (5, 5))
    assert text.get_clip_on() and text.get_clip_box() is None
    compile_figure(figure)
    text.set_position((9.9, 5))
    with pytest.raises(SemanticImportError, match="clip is not the axes rectangle"):
        compile_figure(figure)


def test_plot_clipped_text_can_extend_beyond_panel():
    from gsp.protocol import ClipScope
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _figure()
    ax.text(9.9, 5, "long crossing text " * 20, clip_on=True)
    compiled = compile_figure(figure)
    assert compiled.scene.attachments[0].clip_scope is ClipScope.PLOT


def test_polar_crossing_text_is_still_refused():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure(figsize=(4, 4), dpi=100)
    ax = figure.add_subplot(projection="polar")
    ax.set_ylim(0, 1)
    ax.text(0, 0.99, "crossing the edge", clip_on=True)
    with pytest.raises(SemanticImportError, match="outside the axes rectangle"):
        compile_figure(figure)


def test_cpu_adapter_clips_crossing_glyphs_at_plot_edge():
    pytest.importorskip("gsp_matplotlib")
    from gsp.protocol import TextVisual
    from gsp_matplotlib.protocol_renderer import render_text_visual
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _figure()
    ax.text(9.5, 5, "MMMMMMMM", fontsize=24, clip_on=True)
    (text,) = [v for v in compile_figure(figure).scene.visuals if isinstance(v, TextVisual)]
    target, target_ax = _figure()
    target_ax.set_axis_off()
    render_text_visual(target_ax, text)
    canvas = FigureCanvasAgg(target)
    canvas.draw()
    pixels = np.asarray(canvas.buffer_rgba())
    right = int(np.ceil(target_ax.bbox.x1))
    assert np.all(pixels[:, right:, :3] == 255)
    assert np.any(pixels[:, right - 25 : right, :3] < 128)


def test_axes_fraction_annotation_without_clip_can_use_panel_padding():
    from gsp.protocol import ClipScope
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _figure()
    label = ax.annotate(
        "title", (0.5, 1), xycoords="axes fraction", xytext=(0, 4), textcoords="offset points"
    )
    assert label.get_clip_on() and label.get_clip_box() is None
    assert compile_figure(figure).scene.attachments[0].clip_scope is ClipScope.PANEL
    label.set_clip_box(ax.bbox)
    with pytest.raises(SemanticImportError, match="clipped text"):
        compile_figure(figure)
    label.set_clip_box(None)
    label.set_position((0, 500))
    with pytest.raises(SemanticImportError, match="outside its native panel"):
        compile_figure(figure)
