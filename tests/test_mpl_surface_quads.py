"""Preservation and rejection cases for unlit, opaque source quad rings."""

from types import SimpleNamespace
import numpy as np
import pytest
from gsp.protocol import MeshVisual, StrokeJoin, SurfaceQuadVisual
from vispy2.mpl_bridge import compile_figure
from vispy2.mpl_bridge.mplot3d import Mplot3DImportError, require_mplot3d_capabilities

Figure = pytest.importorskip("matplotlib.figure").Figure
Poly3DCollection = pytest.importorskip("mpl_toolkits.mplot3d.art3d").Poly3DCollection


def _quad_figure(**kwargs):
    f = Figure(figsize=(5, 4), dpi=144)
    a = f.add_subplot(projection="3d")
    q = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
    faces = np.array([q, q[::-1] + [0, 0, 0.4], q + [0, 0, 0.8]])
    options = dict(
        facecolors=["red", "blue"], edgecolors=["k", "w"], linewidths=[1, 2], shade=False
    )
    col = Poly3DCollection(faces, **(options | kwargs))
    a.add_collection3d(col)
    return f, col, faces.copy()


@pytest.mark.parametrize("join", ["miter", "round", "bevel", None])
def test_quad_cycles_source_colors_widths_and_vertices(join):
    figure, col, faces = _quad_figure()
    if join is not None:
        col.set_joinstyle(join)
    compiled = compile_figure(figure)
    (v,) = compiled.scene.visuals
    assert isinstance(v, SurfaceQuadVisual)
    assert v.join is StrokeJoin(join or "round")
    assert v.polygon_ids == (0, 1, 2)
    np.testing.assert_array_equal(v.positions, faces)
    np.testing.assert_array_equal(v.widths_px, [2, 4, 2])
    np.testing.assert_array_equal(
        v.fill_rgba8, [[255, 0, 0, 255], [0, 0, 255, 255], [255, 0, 0, 255]]
    )
    np.testing.assert_array_equal(v.edge_rgba8, [[0, 0, 0, 255], [255] * 4, [0, 0, 0, 255]])
    assert any(d.code == "mpl.mplot3d.surface_quad" for d in compiled.report)
    col._faces[:] = 999.0
    np.testing.assert_array_equal(v.positions, faces)
    with pytest.raises(Mplot3DImportError, match="surfacequadvisual"):
        require_mplot3d_capabilities(
            SimpleNamespace(capabilities=SimpleNamespace()), compiled.scene
        )


@pytest.mark.parametrize("edge", ["implicit", "face", "black"])
def test_surface_preserves_source_shading_and_implicit_edges(edge):
    f = Figure()
    a = f.add_subplot(projection="3d")
    x, y = np.meshgrid(np.arange(3), np.arange(3))
    rgba = np.ones((3, 3, 4))
    rgba[:, :, 1] = np.arange(3) / 2
    col = a.plot_surface(x, y, x + y, facecolors=rgba)
    if edge != "implicit":
        col.set_edgecolor(edge)
    (visual,) = compile_figure(f).scene.visuals
    assert isinstance(visual, SurfaceQuadVisual)
    np.testing.assert_array_equal(
        visual.fill_rgba8, np.rint(col._facecolor3d * 255).astype(np.uint8)
    )
    if edge == "black":
        assert not visual.edge_rgba8[:, :3].any()
    else:
        np.testing.assert_array_equal(visual.edge_rgba8, visual.fill_rgba8)


def test_voxel_retains_each_original_polygon_and_no_diagonal():
    f = Figure()
    a = f.add_subplot(projection="3d")
    vox = a.voxels(np.ones((2, 2, 2), bool), edgecolor="k")
    scene = compile_figure(f).scene
    assert len(scene.visuals) == len(vox) == 8
    for v, artist in zip(scene.visuals, vox.values(), strict=True):
        assert v.positions.shape == (3, 4, 3)
        np.testing.assert_array_equal(v.positions, artist._faces)


@pytest.mark.parametrize("style", [dict(edgecolors="none"), dict(linewidths=0)])
def test_fill_only_path_is_unchanged(style):
    f, _, _ = _quad_figure(facecolors="red", **style)
    assert isinstance(compile_figure(f).scene.visuals[0], MeshVisual)


@pytest.mark.parametrize(
    "style",
    [
        dict(facecolors=(1, 0, 0, 0.999999)),
        dict(edgecolors=(0, 0, 0, 0.999999)),
        dict(linestyles="--"),
        dict(closed=False),
    ],
)
def test_unsupported_ring_profile_is_refused_before_quantization(style):
    figure, _, _ = _quad_figure(**style)
    with pytest.raises(Mplot3DImportError, match="polygon"):
        compile_figure(figure)
