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
        (
            lambda ax, t, x: ax.tripcolor(t, x, edgecolors="k", linewidth=1, linestyle="--"),
            "edge strokes",
        ),
        (lambda ax, t, x: ax.tricontourf(t, x, antialiased=True), "antialiased filled contours"),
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


def test_stroked_tripcolor_preserves_masked_triangle_order_and_boundary():
    from gsp.protocol import PathVisual, StrokeCap, StrokeJoin

    tri, x, y = _setup()
    compiled, _ = _compile(lambda ax: ax.tripcolor(tri, x, edgecolors="k", linewidth=1))
    fill, edges = compiled.scene.visuals
    kept = tri.get_masked_triangles()
    triangles = np.stack([x[kept], y[kept]], axis=-1)
    np.testing.assert_array_equal(fill.positions, triangles.reshape(-1, 2))
    assert isinstance(edges, PathVisual)
    assert edges.cap is StrokeCap.ROUND and edges.join is StrokeJoin.ROUND
    assert edges.path_lengths == (4,) * len(kept)
    np.testing.assert_array_equal(edges.positions, triangles[:, [0, 1, 2, 0]].reshape(-1, 2))


@pytest.mark.parametrize("kind", ["triangle", "cell"])
def test_colorbar_preserves_independent_mesh_stroke_and_face_queries(kind):
    from gsp.protocol.color_mapping import inspect_scalar_color
    from matplotlib.colors import LogNorm

    def build(ax):
        kwargs = dict(edgecolors="red", linewidth=2, norm=LogNorm(1.0, 10.0))
        if kind == "triangle":
            c = ax.tripcolor(
                [0, 1, 1, 0], [0, 0, 1, 1], [[0, 1, 2], [0, 2, 3]], facecolors=[1.0, 10.0], **kwargs
            )
        else:
            c = ax.pcolor([[1.0, 10.0]], **kwargs)
        ax.figure.colorbar(c)
        return c

    compiled, source = _compile(build)
    scene = compiled.scene
    fill, edges = scene.visuals
    assert edges.widths == pytest.approx(2 * source.figure.dpi / 72)
    assert edges.color_encoding is None
    assert len(edges.path_lengths) == 2
    source.set_edgecolors("blue")
    np.testing.assert_array_equal(edges.colors, [[255, 0, 0, 255]] * 2)
    scales = {scale.id: scale for scale in scene.color_scales}
    for i, index in enumerate([0, 1] if kind == "triangle" else [0, 0, 1, 1]):
        result = inspect_scalar_color(fill, scales, index=i)
        assert result.source_value == [1.0, 10.0][index]
        assert result.item_kind == kind and result.item_id == index and result.face_index == i
        assert result.color_scale_id == scene.colorbar_guides[0].color_scale_id


@pytest.mark.parametrize(
    "options",
    [
        dict(edgecolors=(0, 0, 0, 0.7)),
        dict(edgecolors="face"),
        dict(joinstyle="miter"),
        dict(linewidths=[1, 2]),
        dict(antialiased=False),
        dict(snap=True),
    ],
)
def test_triangle_edges_reject_nonuniform_or_unqualified_paint(options):
    from matplotlib.collections import PolyCollection
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match="triangle edge strokes"):
        _compile(
            lambda ax: ax.add_collection(
                PolyCollection(
                    [[(0, 0), (1, 0), (0, 1)], [(1, 0), (1, 1), (0, 1)]],
                    **({"edgecolors": "k"} | options),
                )
            )
        )


def test_triangle_edge_contacts_require_exact_separation_and_stable_native_winding():
    from matplotlib.collections import PolyCollection
    from vispy2.mpl_bridge import SemanticImportError

    def build(verts):
        return _compile(lambda ax: ax.add_collection(PolyCollection(verts, edgecolors="k")))

    t = [(0, 0), (1, 0), (0, 1)]
    # Opposite winding and shared side, plus a point contact.
    build([t, [(0, 1), (1, 1), (1, 0)], [(1, 1), (2, 1), (2, 2)]])
    for other in (
        [(0, 1), (1, 1), (np.nextafter(1.0, 0.0), 0)],
        [(0.1, 0.1), (0.2, 0.1), (0.2, 0.2)],
        [(1, 0), (1 + 1e-10, 0), (1, 1)],
        [(0, 0), (0, 1), (0, 2)],
    ):
        with pytest.raises(SemanticImportError, match="verified disjoint"):
            build([t, other])


def test_patch_collection_preserves_rectangle_geometry_and_translucent_order():
    from matplotlib.collections import PatchCollection
    from matplotlib.patches import Rectangle

    boxes = [Rectangle((0, 0), 2, 1), Rectangle((1, 0), 2, 1)]
    collection = PatchCollection(boxes, facecolors=["red", "blue"], edgecolors="none", alpha=0.5)
    compiled, _ = _compile(lambda ax: ax.add_collection(collection))
    (visual,) = compiled.scene.visuals
    for i, patch in enumerate(boxes):
        corners = patch.get_corners()
        np.testing.assert_array_equal(
            visual.positions[i * 6 : (i + 1) * 6], corners[[0, 1, 2, 0, 2, 3]]
        )
    np.testing.assert_array_equal(
        visual.colors, np.repeat([[255, 0, 0, 128], [0, 0, 255, 128]], 6, axis=0)
    )


def test_patch_collection_with_offsets_is_refused():
    from matplotlib.collections import PatchCollection
    from matplotlib.patches import Rectangle
    from vispy2.mpl_bridge import SemanticImportError

    collection = PatchCollection([Rectangle((0, 0), 2, 1)], offsets=[[0, 0], [1, 2]])
    with pytest.raises(SemanticImportError, match="offsets"):
        _compile(lambda ax: ax.add_collection(collection))
