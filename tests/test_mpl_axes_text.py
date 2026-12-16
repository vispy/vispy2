"""Axes Text and arrowless Annotation import as DATA GSP TextVisuals."""

from __future__ import annotations

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")


@pytest.fixture(autouse=True)
def isolated_rcparams():
    with matplotlib.rc_context():
        yield


def _axes(dpi=100):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=dpi)
    ax = figure.subplots()
    ax.plot([0.0, 10.0], [0.0, 10.0])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    return figure, ax


def _texts(scene):
    from gsp.protocol import TextVisual

    return [v for v in scene.visuals if isinstance(v, TextVisual)]


def test_data_text_keeps_string_position_style_and_anchors():
    from gsp.protocol import CoordinateSpace, TextAnchorX, TextAnchorY
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes(dpi=100)
    ax.text(4.2, 5.0, "'C0': 'tab:blue'", color="tab:orange", va="center", fontsize=12)
    compiled = compile_figure(figure)
    (text,) = _texts(compiled.scene)
    assert text.texts == ("'C0': 'tab:blue'",)
    assert text.coordinate_space is CoordinateSpace.DATA
    np.testing.assert_array_equal(text.positions, [[4.2, 5.0]])
    assert text.rgba.tolist() == [255, 127, 14, 255]
    assert text.font_size_values()[0] == pytest.approx(12 * 100 / 72)
    # The vertical alignment is normalised to the baseline with Matplotlib's offset.
    assert text.anchor_x is TextAnchorX.LEFT and text.anchor_y is TextAnchorY.BASELINE
    (rise,) = text.offset_values()[:, 1]
    assert text.offset_values()[0, 0] == 0.0 and -12 * 100 / 72 < rise < 0.0
    assert float(text.rotation_rad) == 0.0
    # Painted after the data line, in the same panel/view.
    assert compiled.scene.attachments[-1].visual_id == text.id
    assert any(d.code == "native-text" for d in compiled.report)


def test_offset_annotation_and_bar_labels_become_pixel_offsets():
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes(dpi=100)
    ax.annotate("peak", (5, 5), xytext=(0, 3), textcoords="offset points", ha="center")
    ax.annotate("px", (2, 2), xytext=(4, -2), textcoords="offset pixels")
    ax.annotate("moved", (1, 1), xytext=(3, 4))
    peak, pixels, moved = _texts(compile_figure(figure).scene)
    np.testing.assert_array_equal(peak.positions, [[5.0, 5.0]])
    # Default va="baseline": the offsets are the annotation offsets alone.
    np.testing.assert_allclose(peak.offset_values(), [[0.0, 3 * 100 / 72]])
    np.testing.assert_allclose(pixels.offset_values(), [[4.0, -2.0]])
    np.testing.assert_array_equal(moved.positions, [[3.0, 4.0]])
    assert moved.offset_px is None

    figure, ax = _axes()
    bars = ax.bar([2, 5], [3, 6])
    ax.bar_label(bars, padding=4)
    labels = _texts(compile_figure(figure).scene)
    assert [t.texts[0] for t in labels] == ["3", "6"]
    np.testing.assert_allclose([t.positions[0] for t in labels], [[2, 3], [5, 6]])


def test_rotated_text_in_every_stock_rotation_mode():
    from vispy2.mpl_bridge import compile_figure

    for mode in ("anchor", "default", "xtick", "ytick"):
        figure, ax = _axes()
        ax.text(5, 5, "up", rotation=90, rotation_mode=mode)
        (text,) = _texts(compile_figure(figure).scene)
        assert float(text.rotation_rad) == pytest.approx(np.pi / 2)


def test_empty_and_clipped_annotations_paint_nothing():
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes()
    ax.text(5, 5, "")
    ax.annotate("outside", (20, 20), xytext=(0, 0), textcoords="offset points")
    assert _texts(compile_figure(figure).scene) == []


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (
            lambda ax: ax.text(0.5, 0.5, "fig", transform=ax.figure.transFigure),
            "other than data or axes",
        ),
        (lambda ax: ax.text(5, 5, r"$\alpha$", math_fontfamily="cm"), "fontset"),
        (lambda ax: ax.text(5, 5, "two\r\nlines"), "carriage return"),
        (lambda ax: ax.text(5, 5, "box", bbox={"fc": "w", "hatch": "x"}), "background box"),
        (lambda ax: ax.text(5, 5, "bold", weight="bold"), "font weight"),
        (lambda ax: ax.text(5, 5, "it", style="italic"), "italic"),
        (lambda ax: ax.text(5, 5, "named", family="cmr10"), "font family"),
        (lambda ax: ax.text(5, 5, "faint", alpha=0.5), "translucent"),
        # GSP-SCENE-026 keeps unclipped text inside its panel; past the panel it is refused.
        (lambda ax: ax.text(9.9, 5, "overflowing text " * 8), "outside its native panel"),
        (lambda ax: ax.text(5, 5, "cb", va="center_baseline"), "vertical alignment"),
        (lambda ax: ax.annotate("a", (5, 5), xytext=(6, 6), arrowprops={}), "arrow"),
        (
            lambda ax: ax.annotate("a", (0.5, 0.5), xycoords="figure fraction"),
            "point coordinates",
        ),
        (
            lambda ax: ax.annotate("a", (5, 5), xytext=(0.1, 0.1), textcoords="axes fraction"),
            "text coordinates",
        ),
    ],
)
def test_unsupported_text_is_refused_with_a_reason(build, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _axes()
    build(ax)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


def test_data_painted_above_text_is_refused():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _axes()
    ax.text(5, 5, "under", zorder=0)
    with pytest.raises(SemanticImportError, match="painted above axes text"):
        compile_figure(figure)


def test_centre_bar_labels_anchor_at_the_bar_centre():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _axes()
    bars = ax.bar([2, 5], [3, 6], bottom=[1, 2], width=0.8)
    ax.bar_label(bars, label_type="center")
    labels = _texts(compile_figure(figure).scene)
    np.testing.assert_allclose([t.positions[0] for t in labels], [[2, 2.5], [5, 5]])
    # va="center": the baseline lies below the bar centre.
    assert all(t.offset_values()[0, 0] == 0.0 and t.offset_values()[0, 1] < 0 for t in labels)

    figure, ax = _axes()
    ax.annotate("cb", (0.5, 0.5), xycoords=lambda renderer: ax.bbox)
    with pytest.raises(SemanticImportError, match="point coordinates"):
        compile_figure(figure)


def test_generic_families_become_font_roles():
    from gsp.protocol import FontRole
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes()
    ax.text(1, 1, "serif", family="serif")
    ax.text(1, 3, "mono", family="monospace")
    ax.text(1, 5, "sans")
    compiled = compile_figure(figure)
    assert [t.font_role for t in _texts(compiled.scene)] == [
        FontRole.SERIF,
        FontRole.MONOSPACE,
        FontRole.DEFAULT,
    ]
    assert any("font role kept" in d.message for d in compiled.report)


@pytest.mark.parametrize("rotation", [0.0, 90.0])
def test_bottom_alignment_lifts_the_baseline_by_the_descent(rotation):
    from gsp.protocol import TextAnchorY
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes(dpi=100)
    ax.text(5, 5, "gap", va="bottom", rotation=rotation, rotation_mode="anchor", fontsize=20)
    from matplotlib.backends.backend_agg import RendererAgg

    descent = RendererAgg(640, 480, 100).get_text_width_height_descent(
        "gap", ax.texts[0].get_fontproperties(), ismath=False
    )[2]
    (text,) = _texts(compile_figure(figure).scene)
    assert text.anchor_y is TextAnchorY.BASELINE
    # Up the glyph's own vertical axis, which a quarter turn points along -x.
    expected = [[0.0, descent]] if rotation == 0.0 else [[-descent, 0.0]]
    np.testing.assert_allclose(text.offset_values(), expected, atol=1.0)  # Agg rounds the query


def test_spaced_multi_line_axes_title_is_refused_before_lowering():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _axes()
    ax.set_title("first line\nsecond line", linespacing=1.5)
    with pytest.raises(SemanticImportError, match="default linespacing"):
        compile_figure(figure)


@pytest.mark.parametrize("ha", ["left", "center", "right"])
@pytest.mark.parametrize("multialignment", [None, "left", "center", "right"])
@pytest.mark.parametrize("rotation", [0.0, 30.0])
@pytest.mark.parametrize("rotation_mode", ["anchor", "default"])
def test_multiline_text_becomes_one_string_per_line_on_matplotlib_baselines(
    ha, multialignment, rotation, rotation_mode
):
    from gsp.protocol import TextAnchorX, TextAnchorY
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes(dpi=100)
    artist = ax.text(
        5.0,
        5.0,
        "short\na longer line\n\nend",
        ha=ha,
        va="center",
        multialignment=multialignment,
        rotation=rotation,
        rotation_mode=rotation_mode,
    )
    compiled = compile_figure(figure)
    (text,) = _texts(compiled.scene)
    assert text.texts == ("short", "a longer line", "end")  # the blank line paints nothing
    align = multialignment or ha
    assert text.anchor_x is TextAnchorX(align) and text.anchor_y is TextAnchorY.BASELINE
    np.testing.assert_array_equal(text.positions, [[5.0, 5.0]] * 3)
    # Each offset is the line's multialignment point on Matplotlib's own baseline.
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    _, info, _ = artist._get_layout(FigureCanvasAgg(figure).get_renderer())
    share = {"left": 0.0, "center": 0.5, "right": 1.0}[align]
    theta = np.deg2rad(rotation)
    expected = [
        (dx + np.cos(theta) * share * w, dy + np.sin(theta) * share * w)
        for line, (w, _, _), (dx, dy) in info
        if line.strip()
    ]
    np.testing.assert_allclose(text.offset_values(), expected, atol=1e-4)
    # Lines are stacked downwards along the rotated vertical.
    across = (
        -np.sin(theta) * text.offset_values()[:, 0] + np.cos(theta) * text.offset_values()[:, 1]
    )
    assert across[0] > across[1] > across[2]


def test_single_line_text_offsets_are_unchanged_by_multiline_support():
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes(dpi=100)
    ax.text(5.0, 5.0, "one line", ha="center", va="top")
    (text,) = _texts(compile_figure(figure).scene)
    assert text.offset_values()[0, 0] == 0.0 and text.offset_values()[0, 1] < 0.0


def test_default_mode_rotated_single_line_keeps_matplotlib_line_position():
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes(dpi=100)
    artist = ax.text(5.0, 5.0, "rotated", rotation=45, ha="right", va="bottom")
    (text,) = _texts(compile_figure(figure).scene)
    _, info, _ = artist._get_layout(FigureCanvasAgg(figure).get_renderer())
    (_, (w, _, _), (dx, dy)), theta = info[0], np.deg2rad(45)
    np.testing.assert_allclose(
        text.offset_values(), [(dx + np.cos(theta) * w, dy + np.sin(theta) * w)], atol=1e-4
    )


@pytest.mark.parametrize(
    "configure",
    [
        # Left alignment is incompatible with positive 30 degree rotation.
        lambda ax: ax.set_xticks([2, 5], ["a", "b"], rotation=30, ha="left"),
        lambda ax: ax.set_xticks([2, 5], ["a", "b"], ha="right"),
        lambda ax: ax.tick_params("y", rotation=90),
    ],
)
def test_rotated_or_realigned_tick_labels_are_refused(configure):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _axes()
    configure(ax)
    with pytest.raises(SemanticImportError, match="(rotated|realigned) tick labels|xtick"):
        compile_figure(figure)


def test_plain_axes_watermark_preserves_alpha():
    from gsp.protocol import CoordinateSpace
    from vispy2.mpl_bridge import compile_figure

    figure, ax = _axes()
    ax.text(0.5, 0.5, "proof", transform=ax.transAxes, rotation=30, alpha=0.5, color="gray")
    (text,) = _texts(compile_figure(figure).scene)
    assert text.coordinate_space is CoordinateSpace.AXES
    assert text.rgba.tolist() == [128, 128, 128, 128]


def test_side_labels_split_frameless_strip_in_whitespace():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    left, right = fig.subplots(ncols=2)
    for ax in (left, right):
        ax.text(-0.5, 0, "'x'", ha="right", va="center", fontsize=12, fontfamily="monospace")
        ax.plot([0, 1, 2])
        ax.margins(0.2)
        ax.set_axis_off()
    layout = compile_figure(fig).scene.panel_layout
    assert len(layout.aligned_grids) == 2
    cut = layout.placements[1].allocation_rect.left * fig.bbox.width
    assert left.bbox.x1 < cut < right.texts[0].get_window_extent().x0


def test_tight_layout_keeps_space_for_unclipped_label():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.text(-0.5, 0, "A long side label", ha="right", fontsize=12, fontfamily="monospace")
    ax.plot([0, 6], [0, 2])
    ax.margins(0.2)
    ax.set_axis_off()
    fig.tight_layout()
    (grid,) = compile_figure(fig).scene.panel_layout.aligned_grids
    assert grid.min_plot_margins.left == pytest.approx(ax.get_position().x0)
