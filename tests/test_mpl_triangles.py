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
                    [[(0, 0), (1, 0), (1, 1), (0, 1)]], facecolors="k"
                )
            ),
            "other than flat triangles",
        ),
    ],
)
def test_triangle_refusals(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    tri, x, _ = _setup()
    with pytest.raises(SemanticImportError, match=match):
        _compile(lambda ax: build(ax, tri, x))
