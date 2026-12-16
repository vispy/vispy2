"""Marker paths compiled to one semantic GSP symbol per artist, without tessellation."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import (  # noqa: E402
    CoordinateSpace,
    MarkerVisual,
    PathVisual,
    PrimitiveVisual,
)
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.markers import CapStyle, JoinStyle, MarkerStyle  # noqa: E402
from matplotlib.path import Path  # noqa: E402
from matplotlib.transforms import Affine2D  # noqa: E402

from vispy2.mpl_bridge import SemanticImportError, compile_figure  # noqa: E402

ANGLES = (0, 10, 20, 30, 45, 60, 90)
BLUE = (31, 119, 180, 255)


def _visuals(draw, dpi=72):
    figure = Figure(dpi=dpi)
    draw(figure.subplots())
    return compile_figure(figure).scene.visuals


def _marks(draw, dpi=72):
    """All marker visuals of a figure, none of which may be tessellated."""
    visuals = _visuals(draw, dpi)
    assert not any(isinstance(v, PrimitiveVisual) for v in visuals)
    return [v for v in visuals if not isinstance(v, PathVisual)]


def _symbol(draw, dpi=72) -> MarkerVisual:
    (visual,) = _marks(draw, dpi)
    assert isinstance(visual, MarkerVisual) and visual.symbol is not None
    assert visual.shape is visual.symbol
    assert visual.coordinate_space is CoordinateSpace.DATA
    return visual


def _cut_star() -> Path:
    star, circle = Path.unit_regular_star(6), Path.unit_circle()
    return Path(
        np.concatenate([circle.vertices, star.vertices[::-1]]),
        np.concatenate([circle.codes, star.codes]),
    )


def _outline(marker) -> np.ndarray:
    style = MarkerStyle(marker)
    return style.get_path().transformed(style.get_transform()).vertices


# One line series per marker, as in Matplotlib's marker reference.


@pytest.mark.parametrize("marker", list(Line2D.markers))
def test_every_named_line_marker_avoids_tessellation(marker):
    if Line2D.markers[marker] == "nothing":
        pytest.skip("paints nothing")
    *below, visual = _marks(
        lambda ax: ax.plot(
            [1, 1, 1],
            ":",
            marker=marker,
            color="0.8",
            markersize=10,
            markerfacecolor="tab:blue",
            markeredgecolor="tab:blue",
        )
    )
    assert isinstance(visual, MarkerVisual) or marker in (
        *(".", "o", "^", "v", "<", ">"),  # Points and stock markers.
        *("+", "x", "|", "_", "1", "2", "3", "4", 0, 1, 2, 3),  # Segments.
    )
    assert not below


@pytest.mark.parametrize(
    ("marker", "kind", "join", "count"),
    [
        ("*", "star", "bevel", 10),
        ("p", "polygon", "miter", 5),
        ("h", "polygon", "miter", 6),
        ("H", "polygon", "miter", 6),
        ("8", "polygon", "miter", 8),
        ("P", "polygon", "miter", 12),
        ("X", "polygon", "miter", 12),
    ],
)
def test_line_outlines_keep_source_vertices_size_join_and_edge(marker, kind, join, count):
    visual = _symbol(
        lambda ax: ax.plot(
            [0, 1],
            [2, 3],
            linestyle="none",
            marker=marker,
            markersize=10,
            markerfacecolor="tab:blue",
            markeredgecolor="black",
            markeredgewidth=3,
        ),
        dpi=144,
    )
    symbol = visual.symbol
    assert (symbol.kind, symbol.join, len(symbol.vertices)) == (kind, join, count)
    np.testing.assert_allclose(symbol.vertices, _outline(marker)[:count], atol=1e-12)
    np.testing.assert_array_equal(visual.positions, [[0, 2], [1, 3]])
    np.testing.assert_allclose(visual.sizes, 20)  # Nominal, without the centred stroke.
    assert visual.stroke_width == pytest.approx(6) and visual.angle == 0
    np.testing.assert_array_equal(visual.fill_colors, [BLUE] * 2)
    np.testing.assert_array_equal(visual.stroke_color, [0, 0, 0, 255])
    assert not symbol.edge_matches_face


def test_hollow_outlines_keep_a_transparent_fill():
    visual = _symbol(
        lambda ax: ax.plot([1], [1], "p", markerfacecolor="none", markeredgecolor="red")
    )
    assert visual.symbol.kind == "polygon" and visual.fill_colors[0, 3] == 0
    np.testing.assert_array_equal(visual.stroke_color, [255, 0, 0, 255])


@pytest.mark.parametrize("fillstyle", ["left", "right", "top", "bottom"])
@pytest.mark.parametrize("theta", [0, 30, 90])
def test_half_filled_circles_are_split_discs_with_a_separate_rotation(fillstyle, theta):
    marker = MarkerStyle("o", fillstyle, Affine2D().rotate_deg(theta))
    visual = _symbol(
        lambda ax: ax.plot(
            [1],
            [2],
            linestyle="none",
            marker=marker,
            markersize=15,
            markerfacecolor="tab:blue",
            markerfacecoloralt="lightsteelblue",
            markeredgecolor="brown",
        )
    )
    symbol = visual.symbol
    assert (symbol.kind, symbol.split, symbol.vertices) == ("disc", fillstyle, ())
    assert symbol.alternate_rgba == (176, 196, 222, 255)
    assert visual.angle == pytest.approx(np.radians(theta))
    np.testing.assert_array_equal(visual.fill_colors, [BLUE])
    np.testing.assert_array_equal(visual.stroke_color, [165, 42, 42, 255])
    np.testing.assert_allclose(visual.sizes, 15)

    # The named half holds the source vertices of the primary face.
    half = marker.get_path().transformed(marker.get_transform() + Affine2D().rotate_deg(-theta))
    x, y = half.vertices[:-1].mean(axis=0)
    side = {"left": -x, "right": x, "top": y, "bottom": -y}[fillstyle]
    assert side > 0.1


def test_split_disc_alternate_alpha_needs_painter_order():
    from vispy2.mpl_bridge.paint_order import visual_is_translucent

    visual = _symbol(
        lambda ax: ax.plot(
            [1], [1], "o", fillstyle="left", markerfacecoloralt=(0, 0, 1, 0.5), color="red"
        )
    )
    assert visual.symbol.alternate_rgba == (0, 0, 255, 128)
    assert visual_is_translucent(visual)


def test_rotated_markers_share_one_symbol():
    def stars(ax):
        for x, theta in enumerate(ANGLES):
            marker = MarkerStyle("*", transform=Affine2D().rotate_deg(theta))
            ax.plot(x, 0, marker=marker, markersize=35, markeredgewidth=8, markeredgecolor="brown")

    marks = _marks(stars)
    assert len({v.symbol for v in marks}) == 1
    np.testing.assert_allclose([v.angle for v in marks], np.radians(ANGLES))
    symbol = np.array(marks[0].symbol.vertices)
    for visual, theta in zip(marks, ANGLES, strict=True):
        c, s = np.cos(visual.angle), np.sin(visual.angle)
        rotated = MarkerStyle("*", transform=Affine2D().rotate_deg(theta))
        source = rotated.get_path().transformed(rotated.get_transform()).vertices[:-1]
        np.testing.assert_allclose(symbol @ [[c, s], [-s, c]], source, atol=1e-12)


@pytest.mark.parametrize("join", list(JoinStyle))
def test_marker_join_styles(join):
    visual = _symbol(
        lambda ax: ax.plot(
            0,
            0,
            marker=MarkerStyle("*", joinstyle=join),
            markersize=35,
            markeredgecolor="brown",
            markeredgewidth=8,
        )
    )
    assert (visual.symbol.kind, visual.symbol.join) == ("star", join.value)


def test_round_tripods_rotate_once_and_other_caps_stay_segments():
    def draw(cap):
        marker = MarkerStyle("1", transform=Affine2D().rotate_deg(30), capstyle=cap)
        return lambda ax: ax.plot(
            0, 0, marker=marker, markersize=35, markeredgecolor="brown", markeredgewidth=8
        )

    visual = _symbol(draw(CapStyle.round))
    assert (visual.symbol.kind, visual.symbol.cap) == ("spokes", "round")
    np.testing.assert_allclose(visual.symbol.vertices, _outline("1"), atol=1e-12)
    assert visual.angle == pytest.approx(np.radians(30))
    assert visual.fill_colors[0, 3] == 0 and visual.stroke_width == 8
    np.testing.assert_array_equal(visual.stroke_color, [165, 42, 42, 255])
    for cap, name in ((CapStyle.butt, "butt"), (CapStyle.projecting, "square")):
        (segments,) = _marks(draw(cap))
        assert segments.cap.value == name and len(segments.start_offsets_px) == 3


def test_a_straight_glyph_is_an_analytic_polygon():
    visual = _symbol(
        lambda ax: ax.plot([1], [1], linestyle="none", marker="$1$", markeredgecolor="none")
    )
    assert visual.symbol.kind == "polygon" and len(visual.symbol.vertices) == 11


@pytest.mark.parametrize("marker", [r"$\frac{1}{2}$", "$f$", "$♫$", r"$\mathcal{A}$"])
def test_mathtext_markers_are_vector_paths(marker):
    visual = _symbol(
        lambda ax: ax.plot(
            [1] * 3, marker=marker, markersize=15, linestyle="none", markeredgecolor="none"
        )
    )
    symbol = visual.symbol
    assert symbol.kind == "path" and visual.stroke_width == 0
    codes = np.array(symbol.codes)
    assert np.count_nonzero(codes == 1) == np.count_nonzero(codes == 79)
    # Same extent and centre as the source glyphs.
    source = MarkerStyle(marker).get_path().transformed(MarkerStyle(marker).get_transform())
    box = Path(symbol.vertices, codes).get_extents()
    np.testing.assert_allclose(box.extents, source.get_extents().extents, atol=1e-12)


def test_mathtext_holes_keep_their_winding():
    visual = _symbol(
        lambda ax: ax.plot([1], [1], linestyle="none", marker="$0$", markeredgewidth=0)
    )
    path = Path(visual.symbol.vertices, visual.symbol.codes)
    areas = []
    for ring in path.to_polygons():
        x, y = ring.T
        areas.append(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]) / 2)
    assert len(areas) == 2 and areas[0] * areas[1] < 0


def test_path_marker_with_a_cut_out_star_keeps_both_contours():
    visual = _symbol(
        lambda ax: ax.plot(
            [1] * 3,
            linestyle="none",
            marker=_cut_star(),
            markersize=10,
            markerfacecolor="tab:blue",
            markeredgecolor="tab:blue",
        )
    )
    symbol = visual.symbol
    assert symbol.kind == "path" and symbol.edge_matches_face and symbol.join == "round"
    assert symbol.codes.count(1) == symbol.codes.count(79) == 2
    assert visual.stroke_width == 1
    np.testing.assert_allclose(np.abs(symbol.vertices).max(), 0.5)


# Collections: one colour and size per point.


@pytest.mark.parametrize(
    ("marker", "kind", "count"),
    [
        (r"$\clubsuit$", "path", None),
        ((5, 0), "polygon", 5),
        ((5, 1), "star", 10),
        ((5, 2), "spokes", 10),
    ],
)
def test_scatter_symbols_keep_mapped_colours_on_fills_and_edges(marker, kind, count):
    x = np.linspace(0, 1, 10)
    held = {}

    def draw(ax):
        held["points"] = ax.scatter(x, x**2, s=80, c=x, marker=marker)

    visual = _symbol(draw)
    symbol = visual.symbol
    assert symbol.kind == kind and symbol.edge_matches_face and symbol.join == "round"
    if count is not None:
        assert len(symbol.vertices) == count
    np.testing.assert_array_equal(visual.positions, np.column_stack([x, x**2]))
    np.testing.assert_allclose(visual.sizes, np.sqrt(80), rtol=1e-6)
    assert visual.stroke_width == pytest.approx(held["points"].get_linewidths()[0])
    expected = np.rint(held["points"].get_cmap()(x) * 255)
    np.testing.assert_array_equal(visual.fill_colors, expected)


TRIANGLE = [[-1, -1], [1, -1], [1, 1], [-1, -1]]  # Closed by its vertices, not by its codes.


def test_an_unclosed_outline_paints_its_area_below_a_stroke_with_two_ends():
    stroke = _symbol(lambda ax: ax.scatter([0, 1], [2, 3], s=100, marker=TRIANGLE, color="red"))
    assert stroke.symbol.kind == "open_polygon" and stroke.symbol.cap == "butt"
    assert stroke.symbol.vertices[0] == stroke.symbol.vertices[-1]
    np.testing.assert_array_equal(stroke.fill_colors, [[255, 0, 0, 255]] * 2)
    assert stroke.symbol.edge_matches_face

    unstroked = _symbol(lambda ax: ax.scatter([0], [0], marker=TRIANGLE, edgecolors="none"))
    assert unstroked.symbol.kind == "polygon" and len(unstroked.symbol.vertices) == 3


def test_filled_open_outlines_of_several_colours_keep_the_order_of_each_marker():
    mark = _symbol(lambda ax: ax.scatter([0, 1], [0, 1], marker=TRIANGLE, c=["red", "blue"]))
    assert mark.symbol.kind == "open_polygon" and mark.symbol.edge_matches_face
    np.testing.assert_array_equal(mark.fill_colors, [[255, 0, 0, 255], [0, 0, 255, 255]])
    caret = _symbol(
        lambda ax: ax.plot([0, 1], [0, 1], linestyle="none", marker=4, markeredgecolor="black")
    )
    assert caret.symbol.kind == "open_polygon" and not caret.symbol.edge_matches_face


def test_mathtext_independent_edge():
    mark = _symbol(
        lambda ax: ax.plot(
            [1], [1], marker=r"$\frac{1}{x}$", markersize=30, markeredgecolor="brown"
        )
    )
    assert mark.symbol.kind == "path" and not mark.symbol.edge_matches_face
    np.testing.assert_array_equal(mark.stroke_color, [165, 42, 42, 255])


def test_asterisk_spokes_share_the_centre_with_round_ends():
    visual = _symbol(lambda ax: ax.scatter([0], [0], s=100, marker=(5, 2), color="red"))
    pairs = np.array(visual.symbol.vertices).reshape(-1, 2, 2)
    np.testing.assert_allclose(pairs[:, 0], 0, atol=1e-12)
    np.testing.assert_allclose(np.linalg.norm(pairs[:, 1], axis=1), 0.5)
    assert visual.symbol.cap == "round"
    # One edge colour is the stroke colour, and spokes have no fill.
    assert not visual.symbol.edge_matches_face and visual.fill_colors[0, 3] == 0
    np.testing.assert_array_equal(visual.stroke_color, [255, 0, 0, 255])


def test_scatter_symbols_take_varied_sizes_and_skip_masked_rows():
    visual = _symbol(
        lambda ax: ax.scatter(
            [0, np.nan, 2], [0, 1, 2], s=[16, 25, 36], c=["red", "lime", "blue"], marker=(5, 1)
        ),
        dpi=144,
    )
    np.testing.assert_array_equal(visual.positions, [[0, 0], [2, 2]])
    np.testing.assert_allclose(visual.sizes, [8, 12])
    np.testing.assert_array_equal(visual.fill_colors, [[255, 0, 0, 255], [0, 0, 255, 255]])


def test_hollow_scatter_discs_are_disc_symbols():
    visual = _symbol(
        lambda ax: ax.scatter([0], [0], s=100, facecolors="none", edgecolors="red", linewidths=2)
    )
    assert visual.symbol.kind == "disc" and visual.fill_colors[0, 3] == 0
    np.testing.assert_allclose(visual.sizes, 10)
    assert visual.stroke_width == 2


# Outside the symbol subset: the bounded mesh or a refusal, never an approximate symbol.


def _tessellated(draw):
    (visual,) = _visuals(draw)
    return isinstance(visual, PrimitiveVisual)


@pytest.mark.parametrize(
    "options",
    [
        {"marker": "s", "fillstyle": "left", "markerfacecoloralt": "blue"},
        {"marker": (5, 2)},  # Bevelled reversals at the tips.
        {
            "marker": MarkerStyle("o", "left", Affine2D().scale(1, 0.5)),
            "markerfacecoloralt": "blue",
        },
    ],
)
def test_other_line_templates_keep_the_mesh(options):
    assert _tessellated(
        lambda ax: ax.plot([0, 1], [0, 1], linestyle="none", markerfacecolor="red", **options)
    )


def test_scatter_rows_with_unrelated_edges_keep_the_mesh():
    assert _tessellated(
        lambda ax: ax.scatter([0, 1], [0, 1], marker="p", c="red", edgecolors=["blue", "black"])
    )


@pytest.mark.parametrize(
    "marker",
    [
        Path([[-1, -1], [1, 1], [1, -1], [-1, 1], [0, 0]], [1, 2, 2, 2, 79]),  # Bow tie.
        Path(  # Two bars that cross each other.
            [[-3, -1], [3, -1], [3, 1], [-3, 1], [0, 0]]
            + [[-1, -3], [1, -3], [1, 3], [-1, 3], [0, 0]],
            [1, 2, 2, 2, 79] * 2,
        ),
        Path(  # Two squares that share an edge.
            [[-2, -1], [0, -1], [0, 1], [-2, 1], [0, 0], [0, -1], [2, -1], [2, 1], [0, 1], [0, 0]],
            [1, 2, 2, 2, 79] * 2,
        ),
    ],
    ids=["bow-tie", "crossing", "shared-edge"],
)
def test_contours_without_a_plain_area_are_not_symbols(marker):
    from vispy2.mpl_bridge.marker_symbols import symbol_paint

    style = MarkerStyle(marker)
    path = style.get_path().transformed(style.get_transform())
    red = np.array([[1.0, 0, 0, 1]])
    for width in (0.0, 1.0):
        found = symbol_paint(path, np.array([10.0]), red, red, width, "round", "butt", 72)
        assert found is None


@pytest.mark.parametrize("marker", ["*", "$x$", (5, 0)])
def test_translucent_edges_stay_refused(marker):
    with pytest.raises(SemanticImportError):
        _visuals(lambda ax: ax.scatter([0], [0], marker=marker, color="red", alpha=0.5))


@pytest.mark.parametrize("axes", ["log", "twin", "dates"])
def test_other_axes_keep_the_routes_that_support_them(axes):
    def draw(ax):
        x = np.array([1.0, 10.0])
        if axes == "log":
            ax.set_xscale("log")
        elif axes == "twin":
            ax = ax.twinx()
        else:
            x = np.array(["2024-01-01", "2024-03-01"], dtype="datetime64[D]")
        ax.plot(x, [1, 2], "*", color="red")
        ax.plot(x, [1, 2], linestyle="none", marker=r"$\clubsuit$", color="red")

    star, club = _visuals(draw)
    assert isinstance(star, PrimitiveVisual)
    assert isinstance(club, MarkerVisual) and club.symbol.kind == "path"


def test_strokes_too_wide_for_a_distance_field_keep_the_mesh():
    def draw(size):
        return lambda ax: ax.plot([0], [0], linestyle="none", marker="$f$", markersize=size)

    assert _symbol(draw(6)).symbol.kind == "path"
    assert _tessellated(draw(3))
