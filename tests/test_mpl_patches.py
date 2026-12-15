"""General opaque patches: exact DATA geometry, verified fills, closed edges, refusals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure(dpi=100):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(4, 4), dpi=dpi)
    axes = figure.subplots()
    axes.set_xlim(-3, 3)
    axes.set_ylim(-3, 3)
    return figure, axes


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def _area(triangles):
    t = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 2)
    return 0.5 * np.sum(
        (t[:, 1, 0] - t[:, 0, 0]) * (t[:, 2, 1] - t[:, 0, 1])
        - (t[:, 1, 1] - t[:, 0, 1]) * (t[:, 2, 0] - t[:, 0, 0])
    )


def _coverage(triangles, points):
    """How many triangles contain each point (strictly)."""
    t = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 2)
    a, b, c = (t[None, :, k] for k in range(3))
    p = np.asarray(points)[:, None]

    def side(u, v):
        return (v[..., 0] - u[..., 0]) * (p[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (
            p[..., 0] - u[..., 0]
        )

    return np.sum((side(a, b) > 0) & (side(b, c) > 0) & (side(c, a) > 0), axis=1)


def _segment_distance(points, polyline):
    polyline = polyline[np.r_[True, np.any(polyline[1:] != polyline[:-1], axis=1)]]
    a, b = polyline[:-1][None], polyline[1:][None]
    p = points[:, None]
    ab = b - a
    t = np.clip(np.sum((p - a) * ab, axis=2) / np.sum(ab * ab, axis=2), 0, 1)
    return np.min(np.hypot(*(a + t[..., None] * ab - p).transpose(2, 0, 1)), axis=1)


@pytest.mark.parametrize(
    "make",
    [
        lambda p: p.Circle((0.5, -0.2), 1.7),
        lambda p: p.Ellipse((0.1, 0.3), 4.0, 1.2, angle=35),
        lambda p: p.Wedge((0, 0), 2.0, 20, 300),
        lambda p: p.Wedge((0.2, 0), 2.5, -40, 75, width=0.8),
        lambda p: p.RegularPolygon((0, 0), 7, radius=2, orientation=0.3),
        lambda p: p.Rectangle((-1, -1), 2, 1, angle=30),
    ],
)
def test_patch_faces_are_exact_flattened_matplotlib_paths(make):
    import matplotlib.patches as patches
    from gsp.protocol import PrimitiveTopology

    figure, axes = _figure()
    patch = axes.add_patch(make(patches))
    compiled = _compile(figure)
    (fill,) = compiled.scene.visuals
    assert fill.topology is PrimitiveTopology.TRIANGLE_LIST
    np.testing.assert_array_equal(fill.colors, np.tile([31, 119, 180, 255], (len(fill.colors), 1)))
    # Dense samples of Matplotlib's own (Bezier) path, in DATA.
    path = patch.get_path()
    dense = []
    for segment, _ in path.iter_bezier(simplify=False):
        if len(segment.control_points) > 1:
            dense.append(segment(np.linspace(0, 1, 400)))
    dense = patch.get_patch_transform().transform(np.concatenate(dense))
    to_px = axes.transData.get_affine().get_matrix()[:2, :2]
    vertices = np.unique(np.asarray(fill.positions), axis=0)
    # Every native vertex lies on the source path (to the dense sampling error).
    near = _segment_distance(vertices @ to_px.T, dense @ to_px.T)
    assert near.max() < 0.02
    # Coverage equals the flattened polygon area; interior points are covered once.
    # contains_points flattens curves coarsely in DATA units: use the dense samples.
    from matplotlib.path import Path

    inside = Path(dense)
    grid = np.stack(np.meshgrid(np.linspace(-3, 3, 61), np.linspace(-3, 3, 61)), -1).reshape(-1, 2)
    grid = grid + (0.01234567, 0.00765432)  # Off internal triangle edges.
    contained = inside.contains_points(grid)
    covered = _coverage(fill.positions, grid)
    away = _segment_distance(grid @ to_px.T, dense @ to_px.T) > 0.5
    assert np.all(covered[contained & away] == 1)
    assert np.all(covered[~contained & away] == 0)
    assert any(d.code == "native-patches" for d in compiled.report)


def test_flattening_tolerance_bounds_chord_deviation():
    from matplotlib.patches import Circle
    from vispy2.mpl_bridge.patches import TOLERANCE_PX, flatten_path

    circle = Circle((0, 0), 1.0)
    for scale in (10.0, 300.0, 3000.0):
        found, ((ring, closed),) = flatten_path(
            circle.get_path(), circle.get_patch_transform().get_matrix(), np.eye(2) * scale
        )
        assert not found and closed
        dense = np.concatenate(
            [
                s(np.linspace(0, 1, 2000))
                for s, _ in circle.get_path().iter_bezier(simplify=False)
                if len(s.control_points) > 1
            ]
        )
        closed_ring = np.r_[ring, ring[:1]]
        deviation = _segment_distance(dense * scale, closed_ring * scale)
        assert deviation.max() <= TOLERANCE_PX + 1e-9
    assert 40 < len(ring) < 2000


def test_nonzero_fill_rule_for_nested_rings_and_touching_compound_paths():
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path

    square = lambda x, y, s: [(x, y), (x + s, y), (x + s, y + s), (x, y + s), (x, y)]  # noqa: E731
    codes = [Path.MOVETO, Path.LINETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY]
    for inner, expected in ((square(-1, -1, 2)[::-1], 16 - 4), (square(-1, -1, 2), 16)):
        figure, axes = _figure()
        axes.add_patch(PathPatch(Path(square(-2, -2, 4) + inner, codes * 2), ec="none"))
        (fill,) = _compile(figure).scene.visuals
        assert _area(fill.positions) == pytest.approx(expected)
        covered = _coverage(fill.positions, [(0.1, 0.2), (1.5, 0.3)])
        assert list(covered) == ([0, 1] if expected == 12 else [1, 1])
    # Histogram-style bars sharing edges are separate filled regions.
    figure, axes = _figure()
    verts = sum((square(i - 2.5, -2, 1)[:4] + [(0, 0)] for i in range(5)), [])
    axes.add_patch(PathPatch(Path(verts, codes * 5), ec="none"))
    (fill,) = _compile(figure).scene.visuals
    assert _area(fill.positions) == pytest.approx(5)


def test_nonconvex_polygon_and_wedge_triangulation_cover_their_area():
    from matplotlib.patches import Polygon
    from vispy2.mpl_bridge.patches import fill_triangles, signed_area

    star = np.array(
        [
            (np.cos(t) * r, np.sin(t) * r)
            for t, r in zip(np.linspace(0, 2 * np.pi, 21)[:-1], [2, 0.7] * 10)
        ]
    )
    found, triangles = fill_triangles([star])
    assert not found and _area(triangles) == pytest.approx(abs(signed_area(star)), rel=1e-12)
    figure, axes = _figure()
    axes.add_patch(Polygon(star[::-1]))  # Clockwise input is filled the same.
    (fill,) = _compile(figure).scene.visuals
    assert _area(fill.positions) == pytest.approx(abs(signed_area(star)), rel=1e-12)


def test_edges_are_closed_paths_painted_after_their_face():
    import matplotlib.patches as patches
    from gsp.protocol import PathVisual, PrimitiveVisual

    figure, axes = _figure(dpi=144)
    axes.add_patch(
        patches.RegularPolygon(
            (0, 0), 5, radius=2, facecolor="gold", edgecolor="navy", linewidth=3, joinstyle="round"
        )
    )
    compiled = _compile(figure)
    fill, edge = compiled.scene.visuals
    assert isinstance(fill, PrimitiveVisual) and isinstance(edge, PathVisual)
    assert [a.z_order for a in compiled.scene.attachments] == [0, 1]
    # Five corners, opened and closed at the midpoint of one (equal-length) edge.
    assert edge.path_lengths == (7,)
    np.testing.assert_allclose(edge.positions[0], edge.positions[-1])
    corners = patches.RegularPolygon((0, 0), 5, radius=2).get_verts()[:-1]
    start = int(np.argmin(np.hypot(*(corners - edge.positions[1]).T)))
    np.testing.assert_allclose(edge.positions[1:6], np.roll(corners, -start, axis=0), atol=1e-12)
    np.testing.assert_allclose(edge.positions[0], (corners[start - 1] + corners[start]) / 2)
    assert edge.widths == pytest.approx(3 * 144 / 72)
    assert edge.join.value == "round" and edge.cap.value == "butt"
    np.testing.assert_array_equal(edge.colors, [[0, 0, 128, 255]])


def test_zero_area_closed_rings_stroke_as_butt_bands_between_extremes():
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path

    figure, axes = _figure()
    # An empty histogram bin: a closed ring with no height.
    ring = [(0, 0), (1, 0), (1, 0), (0, 0), (0, 0)]
    codes = [Path.MOVETO, Path.LINETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY]
    square = [(1, 0), (2, 0), (2, 1), (1, 1), (1, 0)]
    axes.add_patch(PathPatch(Path(ring + square, codes * 2), fc="C0", ec="k"))
    fill, edge = _compile(figure).scene.visuals
    assert _area(fill.positions) == pytest.approx(1)
    assert edge.path_lengths == (2, 6) and edge.cap.value == "butt"
    np.testing.assert_allclose(edge.positions[:2], [(0, 0), (1, 0)])


def test_stock_arrows_and_fancy_boxes_are_patches():
    import matplotlib.patches as patches

    figure, axes = _figure()
    axes.add_patch(patches.Arrow(-2, -2, 1, 1, width=0.5, ec="none"))
    axes.add_patch(patches.FancyArrow(0, 0, 1, 1, width=0.1, ec="none"))
    axes.add_patch(
        patches.FancyBboxPatch(
            (1, -2), 1, 1, boxstyle=patches.BoxStyle("Round", pad=0.2), ec="none"
        )
    )
    compiled = _compile(figure)
    assert sum(d.code == "native-patches" for d in compiled.report) == 1
    (fill,) = compiled.scene.visuals
    fancy = patches.FancyBboxPatch((1, -2), 1, 1, boxstyle=patches.BoxStyle("Round", pad=0.2))
    dense = [
        segment(np.linspace(0, 1, 2000))
        for segment, _ in fancy.get_path().iter_bezier(simplify=False)
        if len(segment.control_points) > 1
    ]
    from vispy2.mpl_bridge.patches import signed_area

    box = abs(signed_area(np.concatenate(dense)))  # Quadratic corners, densely sampled.
    arrow = patches.Arrow(-2, -2, 1, 1, width=0.5)

    expected = abs(
        signed_area(arrow.get_patch_transform().transform(arrow.get_path().vertices[:-1]))
    )
    expected += abs(signed_area(patches.FancyArrow(0, 0, 1, 1, width=0.1).get_xy()[:-1]))
    # Chords lose at most TOLERANCE_PX times the curved length: ~1e-3 DATA units^2 here.
    assert _area(fill.positions) == pytest.approx(expected + box, abs=1e-3)
    assert _area(fill.positions) < expected + box


def test_open_unfilled_polygon_keeps_its_cap_and_open_ends():
    from matplotlib.patches import Polygon

    figure, axes = _figure()
    axes.add_patch(
        Polygon([(0, 0), (1, 1), (2, 0)], closed=False, fill=False, capstyle="round", lw=2)
    )
    (edge,) = _compile(figure).scene.visuals
    np.testing.assert_allclose(edge.positions, [(0, 0), (1, 1), (2, 0)])
    assert edge.cap.value == "round"


def test_painter_adjacent_patches_merge_without_reordering_overlaps():
    from matplotlib.patches import Circle

    figure, axes = _figure()
    axes.set_xlim(0, 40)
    axes.set_ylim(0, 40)
    for x in range(2, 40, 4):
        for y in range(2, 40, 4):
            axes.add_patch(Circle((x, y), 1.2, facecolor="C1", edgecolor="k"))
    visuals = _compile(figure).scene.visuals
    assert len(visuals) == 2 and visuals[1].path_lengths.count(visuals[1].path_lengths[0]) == 100
    # Overlapping, differently coloured patches keep each edge before later faces.
    figure, axes = _figure()
    for x in (-1, 0, 1):
        axes.add_patch(Circle((x, 0), 1, facecolor="C0", edgecolor="w"))
    assert len(_compile(figure).scene.visuals) == 6


def test_unclipped_pie_wedges_inside_the_view_are_native():
    from matplotlib.figure import Figure

    figure = Figure(dpi=100)
    axes = figure.subplots()
    wedges, *_ = axes.pie([15, 30, 45, 10])
    assert not wedges[0].get_clip_on()
    compiled = _compile(figure)
    (fill,) = compiled.scene.visuals
    assert _area(fill.positions) == pytest.approx(np.pi, rel=1e-3)


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax, p: ax.add_patch(p.Circle((0, 0), 1, hatch="//")), "hatch"),
        (
            lambda ax, p: ax.add_patch(p.Circle((0, 0), 1, ec=(0, 0, 0, 0.5), ls="--")),
            "transparent",
        ),
        (
            lambda ax, p: ax.add_patch(p.Circle((0.5, 0.5), 0.2, transform=ax.transAxes)),
            "data coordinates",
        ),
        (
            lambda ax, p: ax.add_patch(p.Circle((0, 0), 1)).set_clip_path(
                p.Circle((0, 0), 0.5, transform=ax.transData)
            ),
            "clip path",
        ),
        (lambda ax, p: ax.add_patch(p.Circle((2.9, 0), 1, clip_on=False)), "clipping disabled"),
        (
            lambda ax, p: ax.add_patch(p.Polygon([(0, 0), (1, 1), (1, 0), (0, 1)])),
            "self-intersecting",
        ),
        (
            lambda ax, p: ax.add_patch(
                p.PathPatch(
                    __import__("matplotlib.path").path.Path.make_compound_path(
                        p.Rectangle((0, 0), 2, 2).get_path(),
                        p.Rectangle((1, 1), 2, 2).get_path(),
                    )
                )
            ),
            "overlapping",
        ),
        (lambda ax, p: ax.add_patch(p.Wedge((0, 0), 2, 0, 10, ec="k")), "miter limit"),
        (lambda ax, p: ax.add_patch(p.Wedge((0, 0), 2, 10, 10)), "zero-area"),
        (lambda ax, p: ax.add_patch(p.Shadow(p.Circle((0, 0), 1), 0.1, -0.1)), "Shadow"),
        (
            lambda ax, p: ax.add_patch(p.Circle((0, 0), 1)).set_path_effects(
                [__import__("matplotlib.patheffects").patheffects.withStroke(linewidth=3)]
            ),
            "path effects",
        ),
        (lambda ax, p: ax.add_patch(p.Annulus((0, 0), 2, 1)), "Annulus"),
        (
            lambda ax, p: ax.add_patch(
                p.Polygon([(0, 0), (1, 0)], fill=False, ec="k", joinstyle="round")
            ),
            "round joins",
        ),
    ],
)
def test_unsupported_patches_are_refused(build, match):
    import matplotlib.patches as patches
    from vispy2.mpl_bridge import SemanticImportError

    figure, axes = _figure()
    build(axes, patches)
    with pytest.raises(SemanticImportError, match=match):
        _compile(figure)


def test_patch_data_affine_precedes_live_projection():
    from matplotlib.patches import Ellipse
    from matplotlib.transforms import Affine2D

    figure, axes = _figure()
    local = Affine2D().rotate_deg(45).scale(1.7, 0.6).translate(0.7, -0.5)
    patch = axes.add_patch(Ellipse((0.2, 0.1), 2, 1, angle=15, transform=local + axes.transData))
    for bound in (3, 5):
        axes.set_xlim(-bound, bound)
        (fill,) = _compile(figure).scene.visuals
        points = np.asarray(fill.positions)[:, :2]
        mapped = local.inverted().transform(points)
        unit = patch.get_patch_transform().inverted().transform(mapped)
        np.testing.assert_allclose(np.linalg.norm(unit, axis=1), 1, atol=0.002)


@pytest.mark.parametrize("post", [True, False])
def test_patch_view_dependent_affines_stay_unsupported(post):
    from matplotlib.patches import Circle
    from matplotlib.transforms import Affine2D
    from vispy2.mpl_bridge import SemanticImportError

    figure, axes = _figure()
    transform = axes.transData + Affine2D() if post else axes.transAxes + axes.transData
    axes.add_patch(Circle((0, 0), 1, transform=transform))
    with pytest.raises(SemanticImportError, match="data coordinates"):
        _compile(figure)
