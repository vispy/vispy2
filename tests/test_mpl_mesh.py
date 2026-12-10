"""pcolormesh: exact cell boundaries, resolved colours, masks, curvilinear and Gouraud cells."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    build(figure.subplots())
    return compile_figure(figure)


def _cells(visual):
    return np.asarray(visual.positions).reshape(-1, 6, 2)


def test_nonuniform_cells_keep_boundaries_and_independent_normalization():
    from matplotlib import colormaps
    from matplotlib.colors import Normalize

    x, y = np.array([0.0, 1.0, 3.0, 7.0]), np.array([-1.0, 0.0, 2.5])
    z = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 9.0]])
    compiled = _compile(lambda ax: ax.pcolormesh(x, y, z, cmap="plasma", vmin=0, vmax=8))
    (mesh,) = compiled.scene.visuals
    assert mesh.topology.value == "triangle_list" and mesh.coordinate_space.value == "data"
    cells = _cells(mesh)
    assert len(cells) == 6
    # Row-major cell (1, 2) spans x 3..7 and y 0..2.5.
    np.testing.assert_allclose(cells[5].min(0), [3, 0])
    np.testing.assert_allclose(cells[5].max(0), [7, 2.5])
    expected = colormaps["plasma"](Normalize(0, 8)(z.ravel()))  # 9 clips to the over colour.
    np.testing.assert_array_equal(
        np.asarray(mesh.colors).reshape(-1, 6, 4)[:, 0], np.rint(expected * 255)
    )
    assert any(d.code == "native-mesh" for d in compiled.report)


def test_masked_cells_are_omitted_and_opaque_bad_colours_are_kept():
    from matplotlib import colormaps

    z = np.ma.masked_invalid([[1.0, np.nan], [2.0, 3.0]])
    (mesh,) = _compile(lambda ax: ax.pcolormesh(z)).scene.visuals
    assert len(_cells(mesh)) == 3
    cmap = colormaps["viridis"].with_extremes(bad="gray")
    (mesh,) = _compile(lambda ax: ax.pcolormesh(z, cmap=cmap)).scene.visuals
    assert len(_cells(mesh)) == 4
    np.testing.assert_array_equal(mesh.colors[6], [128, 128, 128, 255])


def test_nearest_shading_resolves_to_centred_flat_cells():
    (mesh,) = _compile(
        lambda ax: ax.pcolormesh([0, 1, 2], [0, 10], np.ones((2, 3)), shading="nearest")
    ).scene.visuals
    cells = _cells(mesh)
    np.testing.assert_allclose(cells[0].min(0), [-0.5, -5])
    np.testing.assert_allclose(cells[-1].max(0), [2.5, 15])


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (
            lambda ax: ax.pcolormesh(np.ones((2, 2)), shading="gouraud", alpha=0.5),
            "translucent",
        ),
        (lambda ax: ax.pcolormesh(np.ones((2, 2)), edgecolors="k"), "edges"),
        (lambda ax: ax.pcolormesh(np.ones((2, 2)), alpha=0.5), "translucent"),
        (
            # Cell 0 is the non-convex dart (0,0) (2,0) (0.5,0.5) (0,2).
            lambda ax: ax.pcolormesh(
                [[0, 2, 3], [0, 0.5, 3]], [[0, 0, 0], [2, 0.5, 2]], np.ones((1, 2))
            ),
            "non-convex",
        ),
        (lambda ax: ax.pcolormesh(np.ma.masked_all((2, 2))), "no opaque cells"),
    ],
)
def test_unsupported_meshes_are_refused(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)


def test_pcolor_cells_match_pcolormesh_and_masked_cells_paint_nothing():
    x, y = np.array([0.0, 1.0, 3.0, 7.0]), np.array([-1.0, 0.0, 2.5])
    z = np.ma.masked_array([[1.0, 2.0, 3.0], [4.0, 5.0, 9.0]], mask=[[0, 1, 0], [0, 0, 0]])
    (poly,) = _compile(lambda ax: ax.pcolor(x, y, z, vmin=0, vmax=8)).scene.visuals
    (mesh,) = _compile(lambda ax: ax.pcolormesh(x, y, z, vmin=0, vmax=8)).scene.visuals
    assert len(_cells(poly)) == 5  # the masked cell is not drawn by pcolor
    np.testing.assert_array_equal(poly.positions, mesh.positions)
    np.testing.assert_array_equal(poly.colors, mesh.colors)


def test_pcolor_cell_edges_become_one_closed_ring_per_drawn_cell():
    from gsp.protocol.visuals import PathVisual, PrimitiveVisual

    x, y = np.array([0.0, 1.0, 3.0, 7.0]), np.array([-1.0, 0.0, 2.5])
    z = np.ma.masked_array([[1.0, 2.0, 3.0], [4.0, 5.0, 9.0]], mask=[[0, 1, 0], [0, 0, 0]])
    compiled = _compile(lambda ax: ax.pcolor(x, y, z, edgecolors="k", linewidths=4))
    fill, edges = compiled.scene.visuals
    assert isinstance(fill, PrimitiveVisual) and isinstance(edges, PathVisual)
    assert len(_cells(fill)) == 5
    # Five drawn cells (the masked one paints nothing), each a ring opened at the
    # midpoint of its longest edge and walked once around (six vertices).
    assert edges.path_lengths == (6,) * 5
    rings = np.asarray(edges.positions).reshape(5, 6, 2)
    np.testing.assert_array_equal(rings[:, 0], rings[:, -1])
    boxes = {(*map(float, r.min(axis=0)), *map(float, r.max(axis=0))) for r in rings}
    cells = {(x[j], y[i], x[j + 1], y[i + 1]) for i in range(2) for j in range(3)}
    assert boxes == cells - {(1.0, -1.0, 3.0, 0.0)}  # every drawn cell, not the masked one
    assert np.all(np.asarray(edges.colors) == [0, 0, 0, 255])
    assert edges.join.value == "round" and edges.cap.value == "butt"
    np.testing.assert_allclose(edges.widths, 4 * 100 / 72)  # points at the figure dpi
    assert any("pcolor cell edges" in d.message for d in compiled.report)


def test_pcolor_cell_edges_keep_an_explicit_miter_join_and_agg_limit():
    (_, edges) = _compile(
        lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors="r", linewidths=0.5, joinstyle="miter")
    ).scene.visuals
    assert edges.join.value == "miter"
    assert edges.miter_limit == 1.0  # Agg's limit is the width in pixels (0.69 px, floored)


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax: ax.pcolormesh(np.ones((2, 2)), edgecolors="k"), "pcolormesh cell edges"),
        (
            lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors=["k", "r", "k", "r"]),
            "one colour and one width",
        ),
        (lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors=(0, 0, 0, 0.5)), "transparent"),
        (lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors="k", linestyles="--"), "dashed"),
        (lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors="k", snap=True), "snapping"),
        (
            lambda ax: ax.pcolor(
                np.array([[0.0, 1.0, 2.0], [0.5, 1.5, 2.5]]),
                np.array([[0.0, 0.0, 0.0], [1.0, 1.2, 1.0]]),
                np.array([[1.0, 2.0]]),
                edgecolors="k",
            ),
            "non-rectilinear",
        ),
    ],
)
def test_unqualified_mesh_cell_edges_are_refused(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)


def test_curvilinear_convex_cells_keep_their_source_corners():
    x = np.array([[0.0, 1.0, 2.0], [0.5, 1.5, 2.5]])
    y = np.array([[0.0, 0.0, 0.0], [1.0, 1.2, 1.0]])
    (mesh,) = _compile(lambda ax: ax.pcolormesh(x, y, np.array([[1.0, 2.0]]))).scene.visuals
    cells = _cells(mesh)
    assert len(cells) == 2
    # Cell (0, 1): corners (1,0) (2,0) (2.5,1) (1.5,1.2) as triangles a-b-c, a-c-d.
    np.testing.assert_allclose(cells[1], [[1, 0], [2, 0], [2.5, 1], [1, 0], [2.5, 1], [1.5, 1.2]])


def test_rectilinear_cells_are_unchanged_by_the_general_corner_path():
    x, y = np.array([0.0, 1.0, 3.0]), np.array([-1.0, 0.0, 2.5])
    (mesh,) = _compile(lambda ax: ax.pcolormesh(x, y, np.arange(4.0).reshape(2, 2))).scene.visuals
    np.testing.assert_array_equal(
        _cells(mesh)[3], [[1, 0], [3, 0], [3, 2.5], [1, 0], [3, 2.5], [1, 2.5]]
    )


def test_gouraud_matches_matplotlibs_triangle_fan_and_vertex_colours():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    x, y = np.meshgrid([0.0, 1.0, 3.0], [0.0, 2.0])
    z = np.array([[0.0, 1.0, 2.0], [3.0, 4.0, 5.0]])
    quadmesh = ax.pcolormesh(x, y, z, shading="gouraud")
    compiled = compile_figure(figure)
    (mesh,) = compiled.scene.visuals
    quadmesh.update_scalarmappable()
    triangles, colors = quadmesh._convert_mesh_to_triangles(quadmesh.get_coordinates())
    np.testing.assert_allclose(np.asarray(mesh.positions), triangles.reshape(-1, 2))
    np.testing.assert_array_equal(
        np.asarray(mesh.colors), np.rint(np.clip(colors.reshape(-1, 4), 0, 1) * 255)
    )
    assert any(d.code == "native-mesh" for d in compiled.report)


def test_gouraud_drops_cells_touching_a_masked_vertex():
    # Only the top-right of the 2x2 cells touches the masked corner vertex.
    z = np.ma.masked_invalid([[0.0, 1.0, np.nan], [3.0, 4.0, 5.0], [6.0, 7.0, 8.0]])
    (mesh,) = _compile(lambda ax: ax.pcolormesh(z, shading="gouraud")).scene.visuals
    assert np.asarray(mesh.positions).shape == (3 * 12, 2)


def test_gouraud_tripcolor_matches_trimesh_draw():
    from matplotlib.figure import Figure
    from matplotlib.tri import Triangulation
    from vispy2.mpl_bridge import compile_figure

    x, y = np.array([0.0, 1.0, 0.0, 1.0, 2.0]), np.array([0.0, 0.0, 1.0, 1.0, 0.5])
    tri = Triangulation(x, y, [[0, 1, 2], [1, 3, 2], [1, 4, 3]])
    tri.set_mask([False, True, False])
    figure = Figure()
    trimesh = figure.subplots().tripcolor(tri, np.arange(5.0), shading="gouraud")
    compiled = compile_figure(figure)
    (mesh,) = compiled.scene.visuals
    triangles = tri.get_masked_triangles()
    np.testing.assert_array_equal(
        np.asarray(mesh.positions), np.c_[x[triangles.ravel()], y[triangles.ravel()]]
    )
    trimesh.update_scalarmappable()
    np.testing.assert_array_equal(
        np.asarray(mesh.colors), np.rint(trimesh.get_facecolor()[triangles.ravel()] * 255)
    )


def test_translucent_tripcolor_is_refused():
    from matplotlib.tri import Triangulation
    from vispy2.mpl_bridge import SemanticImportError

    tri = Triangulation([0.0, 1.0, 0.0], [0.0, 0.0, 1.0])
    with pytest.raises(SemanticImportError, match="translucent"):
        _compile(lambda ax: ax.tripcolor(tri, [0.0, 1.0, 2.0], shading="gouraud", alpha=0.5))
