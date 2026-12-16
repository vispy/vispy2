"""Figure.suptitle import: semantics, band layout and explicit refusals."""

from __future__ import annotations

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")


@pytest.fixture(autouse=True)
def isolated_rcparams():
    with matplotlib.rc_context():
        yield


def _figure(rows=2, cols=1, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(**kwargs)
    axes = figure.subplots(rows, cols, squeeze=False).ravel()
    x = np.linspace(0.0, 1.0, 20)
    for index, ax in enumerate(axes):
        ax.plot(x, np.sin(x + index))
    return figure, axes


def _rects(scene):
    return {p.panel_id: p.allocation_rect for p in scene.panel_layout.placements}


def test_stacked_panels_get_a_centred_band_and_keep_their_titles():
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_bridge.figure_title import LINE_BOX_EM

    figure, axes = _figure(2, 1, figsize=(6.4, 4.8), dpi=100)
    figure.suptitle("Vertically stacked subplots")
    axes[0].set_title("upper")
    compiled = compile_figure(figure)
    scene = compiled.scene

    (guide,) = scene.figure_title_guides
    assert guide.text == "Vertically stacked subplots"
    # Rc defaults stay theme-relative, like panel titles.
    assert guide.style.font_size_px is None and guide.style.color_rgba is None
    assert not guide.style.bold
    font_px = 12 * 100 / 72  # figure.titlesize "large" at the default 10 pt base
    band = (LINE_BOX_EM * font_px + 2 * 0.02 * 480) / 480
    assert (guide.rect.left, guide.rect.top, guide.rect.width) == (0.0, 0.0, 1.0)
    assert guide.rect.height == pytest.approx(band)
    rects = _rects(scene)
    upper, lower = rects["mpl:axes:0"], rects["mpl:axes:1"]
    assert upper.top == pytest.approx(band)
    assert lower.top + lower.height == pytest.approx(1.0)
    assert upper.top + upper.height == pytest.approx(lower.top)
    # Panel titles stay panel guides; the figure title does not replace them.
    assert [g.text for g in scene.panel_text_guides] == ["upper"]
    assert any(d.code == "native-figure-title" for d in compiled.report)


def test_side_by_side_panels_share_the_band_and_keep_columns():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(1, 2)
    figure.suptitle("Horizontally stacked subplots")
    scene = compile_figure(figure).scene
    band = scene.figure_title_guides[0].rect.height
    rects = _rects(scene)
    for rect in rects.values():
        assert rect.top == pytest.approx(band)
        assert rect.top + rect.height == pytest.approx(1.0)
    assert rects["mpl:axes:0"].left == 0.0
    assert rects["mpl:axes:1"].left + rects["mpl:axes:1"].width == pytest.approx(1.0)


def test_explicit_size_weight_and_colour_are_preserved():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(1, 1, dpi=100)
    figure.suptitle("Styled", fontsize=14, fontweight="bold", color="tab:red")
    guide = compile_figure(figure).scene.figure_title_guides[0]
    assert guide.style.font_size_px == pytest.approx(14 * 100 / 72)
    assert guide.style.bold
    assert guide.style.color_rgba == pytest.approx(matplotlib.colors.to_rgba("tab:red"))


def test_figures_without_title_are_unchanged():
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(2, 1)
    scene = compile_figure(figure).scene
    assert scene.figure_title_guides == ()
    rects = _rects(scene)
    assert rects["mpl:axes:0"].top == 0.0
    figure.suptitle("")  # an empty title draws nothing
    assert compile_figure(figure).scene.figure_title_guides == ()


@pytest.mark.parametrize(
    ("kwargs", "text", "reason"),
    [
        ({"math_fontfamily": "stix"}, "$x^2$ title", "fontset"),
        ({}, "two\nlines", "multi-line"),
        ({"rotation": 10}, "rotated", "rotated"),
        ({"x": -0.2}, "left", "outside"),
        ({"ha": "left", "x": 0.999}, "left", "width"),
        ({"va": "center"}, "middle", "top-anchored"),
        ({"style": "italic"}, "italic", "italic"),
        ({"fontweight": "light"}, "light", "weight"),
        ({"family": "monospace"}, "mono", "font famil"),
        ({"bbox": {"facecolor": "y"}}, "boxed", "background"),
        ({"alpha": 0.5}, "faint", "alpha"),
        ({"fontsize": 120}, "huge", "40%"),
    ],
)
def test_unsupported_title_semantics_are_refused(kwargs, text, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, _ = _figure(1, 1)
    figure.suptitle(text, **kwargs)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


@pytest.mark.parametrize("kind", ["supxlabel", "supylabel", "text", "legend"])
def test_other_figure_level_artists_remain_refused(kind):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, axes = _figure(1, 1)
    figure.suptitle("Title")
    if kind == "text":
        figure.text(0.1, 0.1, "note")
    elif kind == "legend":
        axes[0].lines[0].set_label("line")
        figure.legend()
    else:
        getattr(figure, kind)("label")
    with pytest.raises(SemanticImportError, match="figure-level artists"):
        compile_figure(figure)


@pytest.mark.parametrize(
    ("ha", "x", "left", "width"),
    [("left", 0.05, 0.05, 0.95), ("center", 0.3, 0, 0.6), ("right", 0.95, 0, 0.95)],
)
def test_fractional_figure_title_uses_band_alignment(ha, x, left, width):
    from vispy2.mpl_bridge import compile_figure

    figure, _ = _figure(1, 1)
    figure.suptitle("Rate", x=x, ha=ha)
    (title,) = compile_figure(figure).scene.figure_title_guides
    assert title.alignment.value == ha
    assert (title.rect.left, title.rect.width) == pytest.approx((left, width))
