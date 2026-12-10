"""Empty axes import as guide-only panels; guide text refuses fonts the theme would lose."""

import pytest

pytest.importorskip("matplotlib")


def _figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    return figure, figure.subplots(1, 2)


def test_empty_axes_keep_their_limits_and_guides():
    from vispy2.mpl_bridge import compile_figure

    figure, (left, right) = _figure()
    left.plot([0, 1], [2, 3])
    right.set_xlim(300, 400)
    right.set_title("empty")
    compiled = compile_figure(figure)
    views = {v.panel_id: v for v in compiled.scene.views2d}
    assert len(views) == 2
    assert views["mpl:axes:1"].x_range == (300.0, 400.0)
    assert [d.source_id for d in compiled.report if d.code == "native-empty-axes"] == ["axes:1"]


@pytest.mark.parametrize(
    ("configure", "reason"),
    [
        (lambda ax: ax.set_title("t", fontstyle="italic"), "italic"),
        (lambda ax: ax.set_title("t", fontweight="bold"), "font weight"),
        (lambda ax: ax.set_xlabel("x", family="monospace"), "font family"),
    ],
)
def test_guide_text_with_a_lost_font_is_refused(configure, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, axes = _figure()
    for ax in axes:
        ax.plot([0, 1], [0, 1])
    configure(axes[0])
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)
