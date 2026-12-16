"""Open markers and error-bar caps as data-anchored screen-space strokes."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure  # noqa: E402

from vispy2.mpl_bridge.extraction import ArtistSnapshot, extract_figure  # noqa: E402
from vispy2.mpl_bridge.markers import OPEN_STROKES, compile_strokes  # noqa: E402

DPI = 144.0
PX = DPI / 72.0


def _artists(draw, *, scale="linear"):
    figure = Figure(figsize=(4, 3), dpi=DPI)
    ax = figure.subplots()
    ax.set_xscale(scale)
    draw(ax)
    return extract_figure(figure).axes[0].artists


def _strokes(draw, **kwargs) -> list[ArtistSnapshot]:
    artists = _artists(draw, **kwargs)
    assert not [a.reasons for a in artists if a.reasons]
    return [a for a in artists if a.marker == OPEN_STROKES]


def _offsets(visual):
    return np.stack([visual.start_offsets_px, visual.end_offsets_px], axis=1)


@pytest.mark.parametrize("container", ["errorbar", "bar"])
def test_vertical_error_bar_caps_keep_pixel_length_and_width(container):
    x, y, yerr = [1.0, 2.0, 3.0], [2.0, 4.0, 3.0], [0.5, 0.25, 1.0]
    caps = _strokes(lambda ax: getattr(ax, container)(x, y, yerr=yerr, capsize=4))
    assert len(caps) == 2  # Lower and upper cap lines.
    ends = []
    for artist in caps:
        visual = compile_strokes(artist, "caps", DPI)
        np.testing.assert_array_equal(visual.start_positions, visual.end_positions)
        # errorbar may turn a cap by 180 degrees: compare the ends without direction.
        offsets = np.sort(_offsets(visual), axis=1)
        np.testing.assert_allclose(offsets, [[[-4 * PX, 0], [4 * PX, 0]]] * 3, atol=1e-12)
        assert visual.widths == pytest.approx(1.0 * PX)  # lines.markeredgewidth
        assert visual.cap.value == "butt"
        np.testing.assert_allclose(visual.start_positions[:, 0], x)
        ends.append(visual.start_positions[:, 1])
    np.testing.assert_allclose(np.sort(ends, axis=0), [np.subtract(y, yerr), np.add(y, yerr)])


def test_horizontal_error_bar_caps_are_vertical_and_use_capthick_and_colour():
    caps = _strokes(
        lambda ax: ax.errorbar(
            [1, 2], [1, 2], xerr=0.2, fmt="none", ecolor="red", capsize=3, capthick=2.5
        )
    )
    assert len(caps) == 2
    for artist in caps:
        visual = compile_strokes(artist, "caps", DPI)
        np.testing.assert_allclose(_offsets(visual), [[[0, -3 * PX], [0, 3 * PX]]] * 2, atol=1e-12)
        assert visual.widths == pytest.approx(2.5 * PX)
        np.testing.assert_array_equal(visual.colors, [[255, 0, 0, 255]] * 2)


@pytest.mark.parametrize("kind", ["plot", "scatter"])
def test_x_markers_are_two_diagonal_strokes_per_point(kind):
    def draw(ax):
        if kind == "plot":
            ax.plot([0, 1], [0, 1], "x", markersize=6, markeredgewidth=2)
        else:
            ax.scatter([0, 1], [0, 1], s=36, marker="x", linewidths=2)

    (artist,) = _strokes(draw)
    visual = compile_strokes(artist, "x", DPI)
    half = 3 * PX
    np.testing.assert_allclose(
        _offsets(visual),
        [[[-half, -half], [half, half]], [[-half, half], [half, -half]]] * 2,
    )
    np.testing.assert_array_equal(visual.start_positions, [[0, 0], [0, 0], [1, 1], [1, 1]])
    assert visual.widths == pytest.approx(2 * PX)


def test_scatter_crosses_keep_per_point_sizes_and_colours():
    (artist,) = _strokes(
        lambda ax: ax.scatter([0, 1], [0, 1], s=[16, 64], c=["red", "blue"], marker="x")
    )
    visual = compile_strokes(artist, "x", DPI)
    np.testing.assert_allclose(np.abs(visual.start_offsets_px[:, 0]), np.multiply([2, 2, 4, 4], PX))
    np.testing.assert_array_equal(visual.colors[[0, 2]], [[255, 0, 0, 255], [0, 0, 255, 255]])


def test_masked_points_are_omitted_and_markevery_selects():
    (artist,) = _strokes(lambda ax: ax.plot([0, 1, 2, 3], [0, np.nan, 2, 3], "x", markevery=2))
    np.testing.assert_array_equal(artist.marker_positions, [[0, 0], [2, 2]])


def test_log_axis_caps_keep_data_anchors():
    caps = _strokes(
        lambda ax: ax.errorbar([1, 10, 100], [1, 2, 3], yerr=0.5, fmt="none", capsize=4),
        scale="log",
    )
    assert len(caps) == 2
    np.testing.assert_array_equal(caps[0].marker_positions[:, 0], [1, 10, 100])


def test_one_sided_tick_marker_starts_at_the_anchor():
    from matplotlib.markers import TICKUP

    (artist,) = _strokes(lambda ax: ax.plot([0, 1], [0, 1], linestyle="none", marker=TICKUP))
    visual = compile_strokes(artist, "tick", DPI)
    np.testing.assert_allclose(visual.start_offsets_px, 0, atol=1e-12)
    np.testing.assert_allclose(visual.end_offsets_px, [[0, 6 * PX]] * 2, atol=1e-12)


def test_translucent_single_strokes_are_exact():
    (artist,) = _strokes(
        lambda ax: ax.plot([1, 2], [1, 2], linestyle="none", marker="_", alpha=0.5)
    )
    assert compile_strokes(artist, "caps", DPI).colors[0, 3] == 128


@pytest.mark.parametrize(
    ("draw", "match"),
    [
        (lambda ax: ax.plot([0, 1], [0, 1], "x", alpha=0.5), "crossing strokes"),
        (lambda ax: ax.scatter([0, 1], [0, 1], marker="x", alpha=0.5), "crossing strokes"),
        (lambda ax: ax.plot([0, 1], [0, 1], "x", markeredgewidth=0), "paint nothing"),
        (
            lambda ax: ax.scatter([0, 1], [0, 1], marker="x", linewidths=[1, 2]),
            "one finite stroke width",
        ),
    ],
)
def test_unrepresented_open_markers_stay_refused(draw, match):
    reasons = [reason for a in _artists(draw) for reason in a.reasons]
    assert any(match in reason for reason in reasons), reasons


@pytest.mark.parametrize("container", ["errorbar", "bar"])
def test_compiled_caps_paint_after_their_error_bars(container):
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(dpi=DPI)
    ax = figure.subplots()
    getattr(ax, container)([1, 2], [3, 4], yerr=0.5, capsize=4)
    visuals = compile_figure(figure).scene.visuals
    strokes = [getattr(v, "start_offsets_px", None) is not None for v in visuals]
    assert sum(strokes) == 2 and len(strokes) > 2


def test_colorbar_linked_crosses_stay_refused():
    figure = Figure()
    ax = figure.subplots()
    figure.colorbar(ax.scatter([0, 1], [0, 1], c=[0.0, 1.0], marker="x"), ax=ax)
    reasons = [r for a in extract_figure(figure).axes[0].artists for r in a.reasons]
    assert any("colorbar" in reason for reason in reasons), reasons


@pytest.mark.parametrize("caret", range(4, 12))
@pytest.mark.parametrize("face", ["red", "none"])
def test_caret_faces_follow_line_paint_independently_of_the_open_outline(caret, face):
    from matplotlib.markers import MarkerStyle

    (line,) = _artists(
        lambda ax: ax.plot(
            [0.5], [0.5], marker=caret, markerfacecolor=face, markeredgecolor="red", markersize=12
        )
    )

    style = MarkerStyle(caret)
    assert not style.is_filled()
    path = style.get_path().transformed(style.get_transform())
    paint = line.marker_symbol
    assert paint.symbol.kind == ("open_polygon" if face == "red" else "polyline")
    assert paint.symbol.cap == "butt"
    np.testing.assert_allclose(paint.symbol.vertices, path.vertices)
    np.testing.assert_array_equal(paint.edge, [1, 0, 0, 1])
    assert paint.symbol.edge_matches_face == (face == "red")
