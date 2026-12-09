"""Flat rectilinear pcolormesh: exact cell boundaries, resolved colours and masks."""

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
        (lambda ax: ax.pcolormesh(np.ones((2, 2)), shading="gouraud"), "gouraud"),
        (lambda ax: ax.pcolormesh(np.ones((2, 2)), edgecolors="k"), "edges"),
        (lambda ax: ax.pcolormesh(np.ones((2, 2)), alpha=0.5), "translucent"),
        (
            lambda ax: ax.pcolormesh(
                [[0, 1, 2], [0.5, 1.5, 2.5]], [[0, 0, 0], [1, 1, 1]], np.ones((1, 2))
            ),
            "curvilinear",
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


def test_pcolor_cell_edges_stay_refused():
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match="cell edges"):
        _compile(lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors="k", linewidths=2))
