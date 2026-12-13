"""One GSP scalar per emitted triangle vertex, linked to the source colorbar."""

from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure
from matplotlib.tri import Triangulation
from vispy2.mpl_bridge import SemanticImportError, compile_figure


def _triangles():
    return Triangulation(
        [0, 1, 1, 0, 0.5],
        [0, 0, 1, 1, 0.5],
        triangles=[[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]],
        mask=[False, True, False, False],
    )


def _trip(shading, **kwargs):
    figure = Figure()
    ax = figure.subplots()
    tri = _triangles()
    values = np.array([-1.0, 0.25, 0.5, 1.5, 0.75])
    style = {"alpha": 1.0, "cmap": "plasma", "vmin": 0.0, "vmax": 1.0} | kwargs
    if shading == "faces":
        values = values[:4]
        mesh = ax.tripcolor(tri, facecolors=values, **style)
    else:
        mesh = ax.tripcolor(tri, values, shading=shading, **style)
    figure.colorbar(mesh, ax=ax, label="Height")
    return figure, mesh, tri, values


def _check_mapping(figure, mesh, expected):
    from gsp.protocol import PrimitiveVisual, ScalarColorDomain, ScalarColorSlot
    from gsp.protocol.color_mapping import map_scalar_values

    compiled = compile_figure(figure)
    (visual,) = compiled.scene.visuals
    (scale,) = compiled.scene.color_scales
    (guide,) = compiled.scene.colorbar_guides
    assert isinstance(visual, PrimitiveVisual) and visual.colors is None
    encoding = visual.color_encoding
    assert encoding.slot is ScalarColorSlot.COLOR
    assert encoding.domain is ScalarColorDomain.VERTEX
    assert encoding.color_scale_id == scale.id == guide.color_scale_id
    assert guide.linked_visual_ids == (visual.id,) and guide.label == "Height"
    assert (scale.normalize.vmin, scale.normalize.vmax) == mesh.get_clim()
    assert scale.colormap.id.value == mesh.get_cmap().name
    assert not encoding.values.flags.writeable
    np.testing.assert_array_equal(encoding.values, expected)
    np.testing.assert_allclose(
        map_scalar_values(encoding.values, scale), mesh.to_rgba(expected), atol=1 / 255, rtol=0
    )
    codes = {entry.code for entry in compiled.report}
    assert {"native-scalar-mesh", "native-colorbar"} <= codes
    assert not {"native-mesh", "native-triangles"} & codes
    return compiled


@pytest.mark.parametrize("shading", ["flat", "faces", "gouraud"])
def test_tripcolor_preserves_masked_triangle_order_and_source_scalars(shading):
    figure, mesh, tri, values = _trip(shading)
    triangles = tri.get_masked_triangles()
    if shading == "faces":
        expected = np.repeat(values[~tri.mask], 3)
    elif shading == "flat":
        expected = np.repeat(values[triangles].mean(axis=1), 3)
    else:
        expected = values[triangles.ravel()]
    compiled = _check_mapping(figure, mesh, expected)
    assert compiled.scene.visuals[0].color_encoding.source_cell_ids is None
    np.testing.assert_array_equal(
        compiled.scene.visuals[0].positions, np.c_[tri.x, tri.y][triangles.ravel()]
    )


@pytest.mark.parametrize("name", ["pcolor", "pcolormesh"])
def test_flat_quad_mapping_is_row_major_with_six_vertices_per_cell(name):
    figure = Figure()
    ax = figure.subplots()
    values = np.array([[10.0, 0.5, 1.5], [2.5, 5.5, -1.0]])
    mesh = getattr(ax, name)(values, cmap="viridis", vmin=0.0, vmax=6.0)
    figure.colorbar(mesh, label="Height", orientation="horizontal")
    compiled = _check_mapping(figure, mesh, np.repeat(values.ravel(), 6))
    ids = compiled.scene.visuals[0].color_encoding.source_cell_ids
    np.testing.assert_array_equal(ids, np.repeat(np.arange(6), 2))
    assert not ids.flags.writeable


def test_mesh_guide_requires_advertised_primitive_scalar_support():
    from gsp.protocol import PRIMITIVE_VISUAL_SCALAR_COLOR_CAPABILITY
    from vispy2.mpl_native import _layout_for_host

    figure, *_ = _trip("flat")
    compiled = compile_figure(figure)
    caps = SimpleNamespace(supports_extension=lambda name: True)
    host = SimpleNamespace(capabilities=caps)
    with pytest.raises(SemanticImportError, match="primitivevisual.scalar_color.v1"):
        _layout_for_host(host, compiled)
    available = set()
    caps.supports_view3d_capability = available.__contains__
    with pytest.raises(SemanticImportError, match="primitivevisual.scalar_color.v1"):
        _layout_for_host(host, compiled)
    available.add(PRIMITIVE_VISUAL_SCALAR_COLOR_CAPABILITY)
    assert _layout_for_host(host, compiled) is compiled


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("edge", "tripcolor edges"),
        ("alpha", "translucent"),
        ("transform", "not in data coordinates"),
        ("bad", "masked or nonfinite"),
        ("norm", "linear Normalize|discrete colorbars"),
    ],
)
def test_mesh_guide_rejects_nonrepresentable_sources(case, reason):
    from matplotlib.colors import PowerNorm
    from matplotlib.transforms import Affine2D

    figure, mesh, _, values = _trip("gouraud")
    if case == "edge":
        mesh.set_edgecolor("red")
        mesh.set_linewidth(1)
    elif case == "alpha":
        mesh.set_alpha(0.5)
    elif case == "transform":
        mesh.set_transform(Affine2D().translate(1, 0) + mesh.axes.transData)
    elif case == "bad":
        values[0] = np.nan
        mesh.set_array(values)
    elif case == "norm":
        mesh.set_norm(PowerNorm(0.5, 0.1, 2.0))
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


def test_masked_cell_cannot_silently_shift_vertex_scalars():
    figure = Figure()
    ax = figure.subplots()
    mesh = ax.pcolormesh(np.ma.masked_equal(np.arange(6.0).reshape(2, 3), 2))
    figure.colorbar(mesh)
    with pytest.raises(SemanticImportError, match="masked colour-mapped values"):
        compile_figure(figure)


def test_scale_change_requires_new_scene_and_preserves_old_values():
    from gsp.retained import prepare_retained_2d_update

    figure, mesh, tri, values = _trip("gouraud")
    original = compile_figure(figure).scene
    mesh.set_clim(-2.0, 2.0)
    mesh.set_cmap("viridis")
    changed = _check_mapping(figure, mesh, values[tri.get_masked_triangles().ravel()]).scene
    with pytest.raises(ValueError, match="color_scales|colorbar_guides"):
        prepare_retained_2d_update(original, changed)
    assert original.color_scales[0].normalize.vmin == 0
    assert original.color_scales[0].colormap.id.value == "plasma"


def test_changed_scalar_payload_is_detached_and_requires_recreation():
    from gsp.retained import prepare_retained_2d_update

    figure, mesh, tri, values = _trip("gouraud")
    first = compile_figure(figure).scene
    mesh.set_array(values[::-1])
    order = tri.get_masked_triangles().ravel()
    second = _check_mapping(figure, mesh, values[::-1][order]).scene
    with pytest.raises(ValueError, match="color_encoding|scalar"):
        prepare_retained_2d_update(first, second)
    np.testing.assert_array_equal(first.visuals[0].color_encoding.values, values[order])


def test_mesh_guide_rejects_resolved_colors_that_do_not_match_scalars():
    from vispy2.mpl_bridge.colorbars import mesh_scalar_values, scale_reasons

    _, mesh, tri, values = _trip("gouraud")
    order = tri.get_masked_triangles().ravel()
    colors = mesh.to_rgba(values[order])
    colors[0] = colors[1]
    reasons, scalars = mesh_scalar_values(
        mesh,
        {"positions": np.c_[tri.x, tri.y][order], "colors": colors},
        scale_reasons(mesh)[1],
    )
    assert scalars is None
    assert any("not the colour mapping" in reason for reason in reasons)


def test_retained_position_change_keeps_scalar_encoding():
    from gsp.retained import prepare_retained_2d_update

    figure, _, tri, _ = _trip("gouraud")
    first = compile_figure(figure).scene
    tri.x[4] = 0.6
    updated = prepare_retained_2d_update(first, compile_figure(figure).scene)
    previous = first.visuals[0]
    current = updated.visuals[0]
    assert current.color_encoding is previous.color_encoding
    assert previous.positions[2, 0] == 0.5
    assert current.positions[2, 0] == 0.6


def test_native_flat_triangle_colors_follow_linked_scale():
    """Large constant-color faces remain identifiable independently of the guide."""
    import io
    import os

    from PIL import Image
    from vispy2.mpl_native import FigureCanvasNative

    if os.environ.get("GSP_NATIVE_AXIS_QUALIFICATION") != "1":
        pytest.skip("requires native wheel qualification and the shared GPU lease")
    figure, mesh, _, _ = _trip("faces")
    canvas = FigureCanvasNative(figure)
    try:
        png = canvas.capture_png_bytes()
    finally:
        canvas.close()
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.int16)
    # Exclude the right-hand colorbar. Each surviving face covers thousands
    # of pixels. The masked face's value must not appear as another triangle.
    plot = rgb[:, : int(0.7 * rgb.shape[1])]
    for value, visible in ((-1.0, True), (0.25, False), (0.5, True), (1.5, True)):
        color = np.rint(np.asarray(mesh.to_rgba(value)[:3]) * 255)
        pixels = np.count_nonzero(np.max(np.abs(plot - color), axis=2) <= 3)
        assert (pixels > 1000) == visible, (value, pixels)


@pytest.mark.parametrize("change", ["hide", "alpha", "remove"])
def test_colorbar_ramp_must_be_present_visible_and_opaque(change):
    figure, mesh, _, _ = _trip("flat")
    ramp = mesh.colorbar.solids
    if change == "hide":
        ramp.set_visible(False)
    elif change == "alpha":
        ramp.set_alpha(0.5)
    else:
        ramp.remove()
    with pytest.raises(SemanticImportError, match="colorbar ramp"):
        compile_figure(figure)


def test_reversed_palette_is_a_linked_vertex_scale():
    from gsp.protocol import ListedPalette
    from gsp.protocol.color_mapping import map_scalar_values

    figure, mesh, tri, values = _trip("gouraud")
    mesh.set_cmap("plasma_r")
    scene = compile_figure(figure).scene
    scale = scene.color_scales[0]
    assert isinstance(scale.colormap, ListedPalette)
    scalars = values[tri.get_masked_triangles().ravel()]
    np.testing.assert_array_equal(scene.visuals[0].color_encoding.values, scalars)
    np.testing.assert_allclose(
        map_scalar_values(scalars, scale), mesh.to_rgba(scalars), atol=1 / 255
    )


def test_scalar_host_must_negotiate_the_new_plan_before_allocation():
    from gsp.protocol import COLOR_PLAN_CAPABILITY
    from vispy2.mpl_native import _layout_for_host

    figure, *_ = _trip("flat", cmap="plasma_r")
    compiled = compile_figure(figure)
    caps = SimpleNamespace(
        supports_view3d_capability=lambda name: True,
        supports_extension=lambda name: name != COLOR_PLAN_CAPABILITY,
    )
    host = SimpleNamespace(capabilities=caps)
    with pytest.raises(SemanticImportError, match="linked scalar color plan"):
        _layout_for_host(host, compiled)
    caps.supports_extension = lambda name: True
    assert _layout_for_host(host, compiled) is compiled
