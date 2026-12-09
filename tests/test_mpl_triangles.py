"""Flat tripcolor triangles and tricontour lines."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _setup(seed=4, mask_first=True):
    import matplotlib.tri as mtri

    rng = np.random.default_rng(seed)
    x, y = rng.uniform(0, 1, (2, 30))
    tri = mtri.Triangulation(x, y)
    if mask_first:
        mask = np.zeros(len(tri.triangles), bool)
        mask[[0, 3]] = True
        tri.set_mask(mask)
    return tri, x, y


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    result = build(ax)
    return compile_figure(figure), result


@pytest.mark.parametrize("values", ["faces", "points"])
def test_flat_tripcolor_triangles_equal_triangulation(values):
    tri, x, y = _setup()
    kept = tri.triangles[~tri.mask]
    c = np.arange(len(tri.triangles), dtype=float) if values == "faces" else x + y
    compiled, collection = _compile(lambda ax: ax.tripcolor(tri, c, cmap="viridis"))
    (visual,) = compiled.scene.visuals
    expected = np.stack([x[kept], y[kept]], axis=-1).reshape(-1, 2)
    np.testing.assert_array_equal(visual.positions, expected)
    colors = np.rint(np.repeat(collection.to_rgba(collection.get_array()), 3, axis=0) * 255)
    np.testing.assert_array_equal(visual.colors, colors)
    codes = {d.code for d in compiled.report}
    assert "native-triangles" in codes


def test_tricontour_lines_follow_the_contour_path():
    tri, x, y = _setup(mask_first=False)
    compiled, contours = _compile(
        lambda ax: ax.tricontour(
            tri,
            np.sin(4 * x) + y,
            levels=5,
            colors="k",
            linewidths=1.5,
            negative_linestyles="solid",
        )
    )
    positions = np.concatenate([v.positions for v in compiled.scene.visuals])
    source = np.concatenate([p.vertices for p in contours.get_paths() if len(p.vertices)])
    # Every source vertex is present (closed runs repeat their first vertex).
    assert {tuple(v) for v in source} <= {tuple(v) for v in positions}


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax, t, x: ax.tripcolor(t, x, shading="gouraud"), "TriMesh"),
        (lambda ax, t, x: ax.tripcolor(t, x, edgecolors="k", linewidth=1), "edge strokes"),
        (lambda ax, t, x: ax.tripcolor(t, x, alpha=0.5), "translucent"),
        (lambda ax, t, x: ax.tricontourf(t, x), "filled contours"),
        (
            lambda ax, t, x: ax.add_collection(
                __import__("matplotlib.collections").collections.PolyCollection(
                    [[(0, 0), (1, 0), (1.5, 1), (0, 1)]], facecolors="k"
                )
            ),
            "other than flat triangles or axis-aligned rectangles",
        ),
    ],
)
def test_triangle_refusals(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    tri, x, _ = _setup()
    with pytest.raises(SemanticImportError, match=match):
        _compile(lambda ax: build(ax, tri, x))


def test_broken_barh_rectangles_become_two_triangles_each():
    from gsp.protocol import PathVisual, PrimitiveVisual, StrokeCap, StrokeJoin

    def build(ax):
        ax.broken_barh([(0, 3), (5, 1)], ("CPU 1", 0.4), align="center")
        ax.broken_barh([(1, 1.5), (4, 1)], ("disk", 0.4), align="center", color="tab:orange")
        ax.invert_yaxis()

    compiled, _ = _compile(build)
    visuals = compiled.scene.visuals
    fills = [v for v in visuals if isinstance(v, PrimitiveVisual)]
    assert [len(v.positions) for v in fills] == [12, 12]
    first = np.asarray(fills[0].positions, dtype=np.float64)
    np.testing.assert_allclose(
        first[:6], [[0, -0.2], [0, 0.2], [3, 0.2], [0, -0.2], [3, 0.2], [3, -0.2]], atol=1e-6
    )
    # Two DATA triangles cover exactly each rectangle's area.
    tri = first.reshape(-1, 3, 2)
    u, v = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    areas = 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    np.testing.assert_allclose(areas.sum(), 0.4 * 3 + 0.4 * 1, rtol=1e-6)
    np.testing.assert_array_equal(fills[1].colors[0], [255, 127, 14, 255])
    # color= also sets the 1 pt edge: a face-coloured round-joined loop after the fill.
    (outline,) = [v for v in visuals if isinstance(v, PathVisual)]
    assert visuals.index(outline) == visuals.index(fills[1]) + 1
    assert outline.path_lengths == (5, 5)
    np.testing.assert_allclose(
        outline.positions[:5], [[1, 0.8], [1, 1.2], [2.5, 1.2], [2.5, 0.8], [1, 0.8]], atol=1e-6
    )
    assert outline.cap is StrokeCap.ROUND and outline.join is StrokeJoin.ROUND
    np.testing.assert_array_equal(outline.colors, [[255, 127, 14, 255]] * 2)
    assert outline.widths == pytest.approx(100 / 72)
    assert any(d.code == "native-triangles" for d in compiled.report)


@pytest.mark.parametrize(
    ("options", "match"),
    [
        ({"edgecolor": "k", "linewidth": 2}, "repeat the opaque face"),
        ({"facecolors": ["r", "b"], "edgecolors": ["r", "b"]}, "one colour"),
        ({"color": "r", "linestyle": "--"}, "dashed"),
    ],
)
def test_stroked_rectangle_collections_need_one_face_coloured_solid_edge(options, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(lambda ax: ax.broken_barh([(0, 3), (4, 1)], (0, 1), **options))
