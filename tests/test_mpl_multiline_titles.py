"""Multi-line axes titles imported as GSP-SCENE-022 multi-line title guides."""

import pytest

pytest.importorskip("matplotlib")


def _figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot([0.0, 1.0], [0.0, 1.0])
    return figure, ax


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def test_multi_line_centre_and_left_titles_are_kept():
    figure, ax = _figure()
    ax.set_title("first line\nsecond line")
    ax.set_title("left\ntitle", loc="left")
    titles = {t.alignment.value: t.text for t in _compile(figure).scene.panel_text_guides}
    assert titles == {"center": "first line\nsecond line", "left": "left\ntitle"}


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"label": "a\nb", "linespacing": 2.0}, "default linespacing"),
        ({"label": "a\nb", "multialignment": "left"}, "realigned"),
        ({"label": "a\n\nb"}, "blank"),
        ({"label": "a\rb"}, "carriage"),
    ],
)
def test_unsupported_multi_line_titles_are_refused(kwargs, reason):
    from vispy2.mpl_bridge import SemanticImportError

    figure, ax = _figure()
    ax.set_title(**kwargs)
    with pytest.raises(SemanticImportError, match=reason):
        _compile(figure)


def test_matplotlib_310_text_layout_and_spacing():
    from types import SimpleNamespace

    from vispy2.mpl_bridge.text_extraction import _line_metrics, default_line_spacing

    assert _line_metrics(("a", (32, 12), 2, -4)) == _line_metrics(("a", (32, 12, 3), (2, -4)))
    assert default_line_spacing(SimpleNamespace(_linespacing=1.2))
    assert not default_line_spacing(SimpleNamespace(_linespacing=1.8))
