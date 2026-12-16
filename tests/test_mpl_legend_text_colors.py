"""Matplotlib legend label and title colours as guide.legend.v1 text colours."""

import pytest

pytest.importorskip("matplotlib")

RED = (1.0, 0.0, 0.0, 1.0)
BLUE = (0.0, 0.0, 1.0, 1.0)
BLACK = (0.0, 0.0, 0.0, 1.0)


def _guide(style=None, **legend):
    from matplotlib.figure import Figure

    from vispy2.mpl_bridge import compile_figure

    ax = Figure(figsize=(6.4, 4.8), dpi=100).subplots()
    ax.plot([0, 1], color="red", label="up")
    ax.plot([1, 0], color="blue", label="down")
    drawn = ax.legend(**legend)
    if style is not None:
        style(drawn)
    (guide,) = compile_figure(ax.figure).scene.legend_guides
    return guide


def _colors(guide):
    """Return the resolved label colours and title colour."""
    labels = [entry.text_rgba or guide.text_rgba for entry in guide.entries]
    return labels, guide.title_rgba or guide.text_rgba


def test_labels_take_their_line_colour_beside_a_different_title():
    def style(legend):
        legend.get_title().set_color("green")

    guide = _guide(style, labelcolor="linecolor", title="T")
    labels, title = _colors(guide)
    assert labels == [RED, BLUE]
    assert title == pytest.approx((0.0, 128 / 255, 0.0, 1.0))
    assert [entry.handle.rgba for entry in guide.entries] == labels
    assert all(entry.linked_visual_ids for entry in guide.entries)


@pytest.mark.parametrize("title", [None, "T"])
def test_uniform_text_keeps_only_the_guide_colour(title):
    guide = _guide(title=title)
    assert guide.text_rgba == BLACK
    assert guide.title_rgba is None
    assert [entry.text_rgba for entry in guide.entries] == [None, None]


def test_text_alpha_follows_matplotlib_precedence():
    def style(legend):
        first, second = legend.get_texts()
        first.set_color((1.0, 0.0, 0.0, 0.5))
        second.set_color((0.0, 0.0, 1.0, 0.5))
        second.set_alpha(0.25)  # The artist alpha replaces the colour's alpha.
        legend.get_title().set_alpha(0.75)

    labels, title = _colors(_guide(style, title="T"))
    assert labels == [(1.0, 0.0, 0.0, 0.5), (0.0, 0.0, 1.0, 0.25)]
    assert title == (0.0, 0.0, 0.0, 0.75)


def test_hidden_title_colour_is_ignored():
    def style(legend):
        legend.get_title().set_color("green")
        legend.get_title().set_visible(False)

    guide = _guide(style, title="T")
    assert guide.title is None and guide.title_rgba is None


def test_coloured_labels_do_not_relax_other_text_guards():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match="share the legend font size"):
        _guide(lambda legend: legend.get_texts()[1].set_fontsize(20), labelcolor="linecolor")
    with pytest.raises(SemanticImportError, match="rotated legend title"):
        _guide(lambda legend: legend.get_title().set_rotation(30), title="T", labelcolor="mfc")
