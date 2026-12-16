"""ARCH-3D-1 stage 3D-6: native import of Matplotlib mplot3d figures.

GPU-free tests check the camera against Matplotlib's own projection, the DATA box, the
guide record, source immutability and every named refusal. Native tests (matched runtime
with ``view3d.data_box.v1`` and ``guide.axes3d.v1``; run under the GPU lock) render
offscreen and compare marker pixels with Matplotlib's projection.
"""

from __future__ import annotations

import importlib.util
import itertools

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from gsp.protocol import (  # noqa: E402
    CoordinateSpace,
    DepthMode,
    MarkerVisual,
    MeshColorMode,
    MeshShading,
    MeshVisual,
    OrthographicProjection3D,
    PathVisual,
    PerspectiveProjection3D,
    PointVisual,
    StrokeCap,
    StrokeJoin,
    SurfaceQuadVisual,
    TextVisual,
    TickSpecKind,
    project_view3d_data_point,
)
from mpl_toolkits.mplot3d import proj3d  # noqa: E402

from vispy2.mpl_bridge.mplot3d import Mplot3DImportError  # noqa: E402
from vispy2.mpl_bridge.mplot3d_camera import (  # noqa: E402
    axes_data_box,
    axes_view3d,
    principal_point_px,
)
from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure  # noqa: E402


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _axes(**figure):
    fig = plt.figure(**figure)
    return fig, fig.add_subplot(projection="3d")


def _panel_px(scene, panel_id, fig):
    """Panel rectangle in display pixels (x0, y0, w, h), y up, from the scene placement."""
    width, height = fig.bbox.width, fig.bbox.height
    rect = next(p for p in scene.panel_layout.placements if p.panel_id == panel_id)
    r = rect.allocation_rect
    return (r.left * width, (1.0 - r.top - r.height) * height, r.width * width, r.height * height)


def _gsp_px(view, rect, points):
    x0, y0, w, h = rect
    out = []
    for point in points:
        n = project_view3d_data_point(view, tuple(point), aspect_ratio=w / h)
        out.append((x0 + (n[0] + 1) * 0.5 * w, y0 + (n[1] + 1) * 0.5 * h))
    return np.asarray(out)


def _mpl_px(ax, points):
    # Matplotlib's own pipeline: projection matrix, then the axes data transform.
    x, y, _ = proj3d.proj_transform(*np.asarray(points).T, ax.get_proj())
    return ax.transData.transform(np.column_stack([x, y]))


# ---------------------------------------------------------------------------------------
# Camera projection oracle
# ---------------------------------------------------------------------------------------

VIEWS = [(30, -60, 0), (-45, 130, 0), (89, 10, 0), (120, 30, 0), (20, 40, 25), (0, 0, -30)]
PROJECTIONS = [("ortho", None), ("persp", 1.0), ("persp", 0.5), ("persp", 3.0)]
FIGURES = [((6.4, 4.8), 100), ((4.0, 6.0), 100), ((8.0, 3.0), 100), ((6.4, 4.8), 200)]
OFFSETS = [(0.0, 0.0), (1.0e6, 5.0e7)]


@pytest.mark.parametrize("figure", FIGURES, ids=lambda f: f"{f[0][0]}x{f[0][1]}@{f[1]}")
@pytest.mark.parametrize("offset", OFFSETS, ids=lambda o: f"offset{o[0]:g}")
def test_projection_matches_matplotlib_over_views_sizes_dpi_and_offsets(figure, offset):
    """The native camera of the panel projects DATA points onto Matplotlib's pixels.

    Orthographic is exact. GSP perspective has no lens shift, so the panel is centred on
    Matplotlib's principal point and the camera looks along Matplotlib's view axis; the
    only residual is the half-pixel snap of the panel edges (well under 0.05 px).
    """
    rng = np.random.default_rng(3)
    worst = {"ortho": 0.0, "persp": 0.0}
    for (elev, azim, roll), (kind, focal), box in itertools.product(
        VIEWS, PROJECTIONS, (None, (2.0, 1.0, 0.6))
    ):
        fig, ax = _axes(figsize=figure[0], dpi=figure[1])
        limits = ((-2 + offset[0], 5 + offset[0]), (10.0, 14.0), (-0.5 + offset[1], 30 + offset[1]))
        points = np.column_stack([rng.uniform(lo, hi, 25) for lo, hi in limits])
        ax.plot(*points[:2].T, color="k")
        ax.set_xlim(*limits[0]), ax.set_ylim(*limits[1]), ax.set_zlim(*limits[2])
        if box:
            ax.set_box_aspect(box)
        ax.view_init(elev, azim, roll)
        ax.set_proj_type(kind, **({} if focal is None else {"focal_length": focal}))
        scene = compile_figure(fig).scene
        fig.canvas.draw()
        view = scene.views3d[0]
        expected = PerspectiveProjection3D if kind == "persp" else OrthographicProjection3D
        assert isinstance(view.projection, expected)
        rect = _panel_px(scene, view.panel_id, fig)
        error = np.hypot(*(_gsp_px(view, rect, points) - _mpl_px(ax, points)).T).max()
        worst[kind] = max(worst[kind], float(error))
        plt.close(fig)
    assert worst["ortho"] < 1e-5
    assert worst["persp"] < 0.05


@pytest.mark.parametrize("focal", [0.5, 1.0, 3.0])
@pytest.mark.parametrize("box", [None, (2.0, 1.0, 0.6), (1.0, 1.0, 3.0)])
@pytest.mark.parametrize("zoom", [0.7, 1.0, 1.3])
def test_perspective_is_exact_on_the_view_axis_and_the_w3_aim_is_not(focal, box, zoom):
    """Negative control: the earlier W3 camera (panel centred on the axes box, aimed at the
    window centre) misses Matplotlib by up to about half a pixel; centring the same-size
    panel on the principal point makes the projection exact."""
    rng = np.random.default_rng(11)
    exact = w3 = 0.0
    for elev, azim, roll in VIEWS:
        fig, ax = _axes(figsize=(6.4, 4.8), dpi=200)
        ax.set_xlim(0, 1), ax.set_ylim(0, 1), ax.set_zlim(0, 1)
        corners = np.array(list(itertools.product((0.0, 1.0), repeat=3)))
        points = np.concatenate([corners, rng.uniform(0.0, 1.0, (30, 3))])
        ax.plot(*points[:2].T, color="k")
        ax.set_box_aspect(box, zoom=zoom)
        ax.view_init(elev, azim, roll)
        ax.set_proj_type("persp", focal_length=focal)
        fig.canvas.draw()
        b = ax.bbox
        cx, cy = principal_point_px(ax)
        on_axis = (cx - b.width / 2, cy - b.height / 2, b.width, b.height)
        on_box = (b.x0, b.y0, b.width, b.height)
        expected = _mpl_px(ax, points)
        for rect, name in ((on_axis, "exact"), (on_box, "w3")):
            view = axes_view3d(ax, "v", "p", axes_data_box(ax), rect)
            error = np.hypot(*(_gsp_px(view, rect, points) - expected).T).max()
            if name == "exact":
                exact = max(exact, float(error))
            else:
                w3 = max(w3, float(error))
        plt.close(fig)
    assert exact < 1e-6
    assert w3 > 1e-3
    if focal == 0.5 and zoom == 1.3:
        assert w3 > 0.5  # the old formula fails the 0.5 px acceptance here


def test_perspective_panel_is_centred_on_the_principal_point_and_room_for_guides():
    fig, axs = plt.subplots(2, 3, subplot_kw={"projection": "3d"}, figsize=(9, 6))
    for ax in axs.flat:
        ax.plot([0, 1], [0, 1], [0, 1])
    axs.flat[1].set_proj_type("ortho")
    compiled = compile_figure(fig)
    scene = compiled.scene
    fig.canvas.draw()
    assert not [
        d for d in compiled.report if d.code == "mpl.mplot3d.adapted" and "view axis" in d.message
    ]
    rects = [_panel_px(scene, f"mpl:panel:{i}", fig) for i in range(6)]
    for ax, (x0, y0, w, h) in zip(axs.flat, rects):
        box = ax.bbox
        centre = (
            ((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)
            if ax._focal_length == np.inf
            else principal_point_px(ax)
        )
        # Edges are whole logical pixels, so the centre is within half a pixel.
        assert abs(x0 + w / 2 - centre[0]) <= 0.5 + 1e-6
        assert abs(y0 + h / 2 - centre[1]) <= 0.5 + 1e-6
        for edge in (x0, x0 + w, y0, y0 + h):
            assert abs(edge - round(edge)) < 1e-6
        assert x0 <= box.x0 + 1e-6 and x0 + w >= box.x1 - 1e-6
        assert y0 <= box.y0 + 1e-6 and y0 + h >= box.y1 - 1e-6
    for a, b in itertools.combinations(rects, 2):
        apart_x = a[0] + a[2] <= b[0] + 1e-6 or b[0] + b[2] <= a[0] + 1e-6
        apart_y = a[1] + a[3] <= b[1] + 1e-6 or b[1] + b[3] <= a[1] + 1e-6
        assert apart_x or apart_y


def test_perspective_box_at_the_figure_edge_keeps_the_aimed_camera_and_reports_it():
    """A box touching the figure cannot have a panel centred on the view axis that covers
    it; the panel stays on the box centre, the camera aims (W3, sub-pixel) and the report
    says so."""
    fig = plt.figure(figsize=(6, 4))
    ax = fig.add_axes((0, 0, 1, 1), projection="3d")
    points = np.random.default_rng(5).uniform(0.0, 1.0, (30, 3))
    ax.plot(*points[:2].T, color="k")
    compiled = compile_figure(fig)
    fig.canvas.draw()
    notes = [
        d for d in compiled.report if d.code == "mpl.mplot3d.adapted" and "view axis" in d.message
    ]
    assert [d.source_id for d in notes] == ["axes:0"]
    view = compiled.scene.views3d[0]
    rect = _panel_px(compiled.scene, view.panel_id, fig)
    assert np.hypot(*(_gsp_px(view, rect, points) - _mpl_px(ax, points)).T).max() < 1.0


# ---------------------------------------------------------------------------------------
# DATA box, data and guides
# ---------------------------------------------------------------------------------------


def test_data_box_is_matplotlib_limits_with_margins_and_box_aspect():
    fig, ax = _axes()
    ax.plot([0, 3], [1, 2], [10, 40])
    ax.set_box_aspect((3, 1, 2), zoom=1.3)
    scene = compile_figure(fig).scene
    box = scene.views3d[0].data_box
    fig.canvas.draw()
    assert box.limits == tuple(
        (float(lo), float(hi)) for lo, hi in (ax.get_xlim(), ax.get_ylim(), ax.get_zlim())
    )
    assert box.limits[0][0] < 0.0 and box.limits[0][1] > 3.0  # Matplotlib's own margins
    assert np.allclose(box.box_aspect, ax._box_aspect, rtol=0, atol=0)
    assert scene.axes3d_guides[0].limits == box.limits


@pytest.mark.parametrize("antialiased", [False, True])
def test_trisurf_default_edges_remain_unstroked_and_seams_are_reported(antialiased):
    fig, ax = _axes()
    x, y = np.meshgrid(np.linspace(-1, 1, 4), np.linspace(-1, 1, 4))
    source = ax.plot_trisurf(
        x.ravel(), y.ravel(), (x * x - y * y).ravel(), linewidth=0.2, antialiased=antialiased
    )
    compiled = compile_figure(fig)
    assert np.asarray(source._edgecolor3d).size == 0
    assert compiled.scene.panels[0].msaa_samples == 4
    assert len(compiled.scene.visuals) == 1
    assert isinstance(compiled.scene.visuals[0], MeshVisual)
    notes = [d for d in compiled.report if d.code == "mpl.mplot3d.antialiased_polygon_seams"]
    assert len(notes) == int(antialiased)


def test_colormapped_surface_only_strokes_explicit_edges():
    fig, ax = _axes()
    x, y = np.meshgrid(np.arange(3.0), np.arange(3.0))
    surface = ax.plot_surface(x, y, x + y, cmap="YlGnBu_r")
    compiled = compile_figure(fig)
    (mesh,) = compiled.scene.visuals
    assert isinstance(mesh, MeshVisual)
    assert np.asarray(surface._edgecolor3d).size == 0
    assert np.array_equal(mesh.positions, surface._faces.reshape(-1, 3))
    assert len(mesh.faces) == 2 * len(surface._faces)
    assert any(d.code == "mpl.mplot3d.antialiased_polygon_seams" for d in compiled.report)

    surface.set_edgecolor("white")
    stroked = compile_figure(fig)
    (quads,) = stroked.scene.visuals
    assert isinstance(quads, SurfaceQuadVisual)
    assert np.array_equal(quads.positions, surface._faces)
    assert np.all(quads.edge_rgba8 == 255)
    assert np.all(quads.widths_px > 0)
    codes = {d.code for d in stroked.report}
    assert "mpl.mplot3d.surface_quad" in codes
    assert "mpl.mplot3d.antialiased_polygon_seams" not in codes


def test_trisurf_explicit_white_edges_are_still_refused():
    fig, ax = _axes()
    with pytest.raises(Mplot3DImportError, match="stroked polygon edges"):
        ax.plot_trisurf([0, 1, 0], [0, 0, 1], [0, 0, 1], edgecolor="white", linewidth=0.2)
        compile_figure(fig)


def test_line_keeps_source_float64_vertices_colour_width_and_gaps():
    fig, ax = _axes(dpi=100)
    x = np.array([1e6 + 0.5, 1e6 + 1.25, np.nan, 1e6 + 2.0, 1e6 + 3.0, 1e6 + 3.5])
    y = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 5.0])
    z = np.array([5.0, 4.0, 3.0, 2.0, 1.0, 0.0])
    before = x.copy(), y.copy(), z.copy()
    ax.plot(x, y, z, color="#123456", linewidth=2.0)
    scene = compile_figure(fig).scene
    (path,) = [v for v in scene.visuals if isinstance(v, PathVisual)]
    assert path.coordinate_space.value == "data"
    assert path.positions.dtype == np.float64
    assert path.path_lengths == (2, 3)
    keep = np.isfinite(x)
    assert np.array_equal(path.positions, np.column_stack([x, y, z])[keep])
    assert tuple(path.colors[0]) == (0x12, 0x34, 0x56, 255)
    assert path.widths == pytest.approx(2.0 * 100 / 72)
    for original, now in zip(before, (x, y, z)):
        assert np.array_equal(original, now, equal_nan=True)
    assert not np.shares_memory(path.positions, x)


def test_scatter_keeps_source_order_sizes_and_colours_not_depth_sorted():
    fig, ax = _axes(dpi=72)
    xyz = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0], [2.0, 0.5, -1.0], [-1.0, 2.0, 3.0]])
    sizes = np.array([10.0, 40.0, 90.0, 160.0])
    ax.scatter(*xyz.T, s=sizes, c=[0.0, 1.0, 2.0, 3.0], cmap="viridis", depthshade=False)
    ax.view_init(10, 200)
    fig.canvas.draw()  # Matplotlib's draw depth-sorts its private draw-time state.
    scene = compile_figure(fig).scene
    (points,) = [v for v in scene.visuals if isinstance(v, PointVisual)]
    assert np.array_equal(points.positions, xyz)
    expected = plt.get_cmap("viridis")(np.linspace(0, 1, 4))
    assert np.array_equal(points.colors, np.rint(expected * 255).astype(np.uint8))
    # Default scatter edges are face-coloured 1 pt strokes: an exactly larger disc.
    assert np.allclose(points.sizes, np.sqrt(sizes) + 1.0)


def test_scatter_marker_shapes_map_exactly_or_refuse():
    fig, ax = _axes()
    ax.scatter([0, 1], [0, 1], [0, 1], marker="s", linewidths=0, depthshade=False)
    ax.scatter([0, 1], [1, 0], [0, 1], marker="D", linewidths=0, depthshade=False)
    visuals = compile_figure(fig).scene.visuals
    assert [v.shape.value for v in visuals if isinstance(v, MarkerVisual)] == [
        "square",
        "diamond",
    ]
    fig, ax = _axes()
    ax.scatter([0, 1], [0, 1], [0, 1], marker="*", depthshade=False)
    with pytest.raises(Mplot3DImportError, match=r"^mpl\.mplot3d\.marker\.unsupported"):
        compile_figure(fig)


def test_surface_becomes_an_unlit_depth_tested_mesh_with_source_vertices_and_colours():
    fig, ax = _axes()
    x, y = np.meshgrid(np.linspace(0.0, 1.0, 4), np.linspace(10.0, 12.0, 3))
    z = x * y
    surface = ax.plot_surface(x, y, z, cmap="viridis", linewidth=0, antialiased=False)
    scene = compile_figure(fig).scene
    (mesh,) = [v for v in scene.visuals if isinstance(v, MeshVisual)]
    assert mesh.coordinate_space.value == "data" and mesh.positions.dtype == np.float64
    assert mesh.shading is MeshShading.UNLIT_RGBA and mesh.color_mode is MeshColorMode.FACE
    assert mesh.depth_test is DepthMode.ENABLED and mesh.depth_write is DepthMode.ENABLED
    quads = surface._faces  # source polygons, in source order (not depth-sorted)
    assert np.array_equal(mesh.positions, quads.reshape(-1, 3))
    assert len(mesh.faces) == 2 * len(quads)
    expected = np.rint(np.repeat(surface._facecolor3d, 2, axis=0) * 255).astype(np.uint8)
    assert np.array_equal(mesh.color, expected)


def _check_planar_coverage(xy, faces):
    """Check signed area and separating edges independently of the tessellator."""
    ring = np.asarray(xy, dtype=float)
    ring = ring - ring[0]
    expected = 0.5 * (ring[:, 0] @ np.roll(ring[:, 1], -1) - ring[:, 1] @ np.roll(ring[:, 0], -1))
    tris = ring[faces]
    areas = np.linalg.det(tris[:, 1:] - tris[:, :1]) / 2
    assert np.all(areas * expected > 0)
    assert areas.sum() == pytest.approx(expected, rel=1e-12)
    # A pair of triangles overlaps in positive area iff every edge normal has
    # overlapping projection intervals. Shared vertices and edges are allowed.
    for left, right in itertools.combinations(tris, 2):
        edges = np.concatenate([np.roll(t, -1, axis=0) - t for t in (left, right)])
        normals = edges[:, ::-1] * [1, -1]
        a, b = left @ normals.T, right @ normals.T
        overlap = np.minimum(a.max(axis=0), b.max(axis=0)) - np.maximum(
            a.min(axis=0), b.min(axis=0)
        )
        assert np.any(overlap <= 1e-12)


@pytest.mark.parametrize("reverse", [False, True])
def test_translucent_planar_fill_between_covers_each_point_once(reverse):
    x = np.linspace(0, 10, 31)
    upper = np.exp(-x) / (1 + x**2)
    if reverse:
        x, upper = x[::-1], upper[::-1]
    fig, ax = _axes()
    source = ax.fill_between(x, 2, upper, x, 2, 0, facecolors="red", alpha=0.7)
    vertices = source._faces[0].copy()
    (mesh,) = compile_figure(fig).scene.visuals
    np.testing.assert_array_equal(mesh.positions, vertices)
    np.testing.assert_array_equal(source._faces[0], vertices)
    _check_planar_coverage(vertices[:, [0, 2]], mesh.faces)
    assert mesh.depth_test is DepthMode.ENABLED and mesh.depth_write is DepthMode.DISABLED
    assert len(mesh.faces) == len(vertices) - 2
    np.testing.assert_array_equal(mesh.color, np.tile([255, 0, 0, 178], (len(mesh.faces), 1)))


@pytest.mark.parametrize("reverse", [False, True])
def test_rotated_concave_planar_faces_keep_xyz_duplicates_colours_and_winding(reverse):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    # A notched polygon, a quad with its reflex vertex off the fan diagonal,
    # and a triangle. Include a repeated corner and an explicit closing point.
    rings = [
        [(0, 0), (4, 0), (4, 4), (3, 4), (3, 1), (3, 1), (1, 1), (1, 4), (0, 4), (0, 0)],
        [(0, 0), (1, 1), (4, 0), (0, 4)],
        [(0, 0), (1, 0), (0, 1)],
    ]
    basis = np.array([[1.0, 2.0, -1.0], [1.0, 1.0, 3.0]]) / np.sqrt([6.0, 11.0])[:, None]
    origin = np.array([1e7, -3e6, 8e6])
    rings = [np.asarray(ring[::-1] if reverse else ring) for ring in rings]
    polygons = [origin + ring @ basis + i * 10 for i, ring in enumerate(rings)]
    colors = [(1, 0, 0, 0.5), (0, 1, 0, 0.75), (0, 0, 1, 1)]
    fig, ax = _axes()
    ax.add_collection3d(Poly3DCollection(polygons, facecolors=colors))
    (mesh,) = compile_figure(fig).scene.visuals
    np.testing.assert_array_equal(mesh.positions, np.concatenate(polygons))
    assert mesh.positions.dtype == np.float64 and mesh.color_mode is MeshColorMode.FACE
    start = 0
    for ring, rgba in zip(rings, colors, strict=True):
        used = (mesh.faces[:, 0] >= start) & (mesh.faces[:, 0] < start + len(ring))
        faces = mesh.faces[used].astype(int) - start
        assert np.all((0 <= faces) & (faces < len(ring)))
        _check_planar_coverage(ring, faces)
        expected = np.tile(np.rint(np.asarray(rgba) * 255), (len(faces), 1))
        np.testing.assert_array_equal(mesh.color[used], expected)
        start += len(ring)


@pytest.mark.parametrize(
    "ring",
    [
        [(0, 0), (2, 2), (0, 2), (2, 0)],
        [(0, 0), (2, 0), (2, 2), (1, 1), (0, 2), (1, 1)],
    ],
)
def test_crossing_and_self_touching_planar_fills_are_refused(ring):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    fig, ax = _axes()
    ax.add_collection3d(Poly3DCollection([[(x, y, 0) for x, y in ring]]))
    with pytest.raises(Mplot3DImportError, match="self-intersecting or self-touching"):
        compile_figure(fig)


def test_planar_tessellation_bound_preserves_convex_and_nonplanar_fans():
    from vispy2.mpl_bridge.mplot3d import _planar_faces
    from vispy2.mpl_bridge.patches import MAX_VERTICES

    angle = np.linspace(0, 2 * np.pi, MAX_VERTICES + 1, endpoint=False)
    ring = np.column_stack((np.cos(angle), np.sin(angle), np.zeros_like(angle)))
    indices = _planar_faces(ring, "test")
    assert len(indices) == len(ring) - 2 and np.all(indices[:, 0] == 0)
    ring[2] *= 0.1
    with pytest.raises(Mplot3DImportError, match="planar tessellation exceeds"):
        _planar_faces(ring, "test")
    ring[3, 2] = 0.5
    assert _planar_faces(ring, "test") is None


def test_sphere_pole_quads_drop_only_their_zero_area_triangles():
    fig, ax = _axes()
    u, v = np.linspace(0, 2 * np.pi, 12), np.linspace(0, np.pi, 8)
    x, y = np.outer(np.cos(u), np.sin(v)), np.outer(np.sin(u), np.sin(v))
    ax.plot_surface(x, y, np.outer(np.ones(12), np.cos(v)))
    (mesh,) = [v for v in compile_figure(fig).scene.visuals if isinstance(v, MeshVisual)]
    corners = mesh.positions[mesh.faces]
    area = np.linalg.norm(
        np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1
    )
    assert np.all(area > 0) and len(mesh.faces) < 2 * 11 * 7


def test_wireframe_keeps_each_source_line_colour_and_width():
    fig, ax = _axes(dpi=72)
    x, y = np.meshgrid(np.linspace(0, 1, 5), np.linspace(0, 1, 5))
    wire = ax.plot_wireframe(
        x, y, x + y, rstride=2, cstride=2, colors=["r", "g"], linewidths=[1, 3]
    )
    (path,) = [v for v in compile_figure(fig).scene.visuals if isinstance(v, PathVisual)]
    lines = [np.asarray(line) for line in wire._segments3d]
    assert path.path_lengths == tuple(len(line) for line in lines)
    assert np.array_equal(path.positions, np.concatenate(lines))
    reds = np.array([255, 0, 0, 255], dtype=np.uint8)
    assert np.array_equal(path.colors[0], reds) and path.colors[1][1] > 0
    assert np.allclose(path.widths[:2], [1.0, 3.0])


def _contour(ax, family, *, levels, plane=False, **kwargs):
    x, y = np.meshgrid(np.linspace(-2, 2, 11), np.linspace(-2, 2, 11))
    z = x + 2 * y if plane else x**2 + y**2
    data = (x, y, z)
    if family.startswith("tri"):
        data = tuple(a.ravel() for a in data)
    return getattr(ax, family)(*data, levels=levels, **kwargs)


@pytest.mark.parametrize("family", ["contour", "tricontour"])
def test_contour_source_runs_keep_empty_levels_disjoint_paths_and_closure(family):
    from matplotlib.path import Path

    fig, ax = _axes(dpi=144)
    contours = _contour(ax, family, levels=[-1, 0.8, 6, 9], linewidths=[1, 2, 3], cmap="plasma")
    original_paths = contours.get_paths()
    original_edges = contours.get_edgecolors()
    source = []
    for level, path in enumerate(original_paths):
        for part in path._iter_connected_components():
            if not len(part.vertices):
                continue
            closed = part.codes[-1] == Path.CLOSEPOLY
            xy = part.vertices.copy()
            if closed:
                xy[-1] = xy[0]
            source.append(
                (level, closed, np.column_stack((xy, np.full(len(xy), contours.levels[level]))))
            )
    assert [level for level, _, _ in source] == [1, 2, 2, 2, 2]
    assert source[0][1] and not any(closed for _, closed, _ in source[1:])
    scene = compile_figure(fig).scene
    assert contours.get_paths() is original_paths and contours.get_edgecolors() is original_edges
    assert len(scene.visuals) == 2
    assert all(a.view_id == scene.views3d[0].id for a in scene.attachments)
    expected_colors = np.rint(original_edges * 255).astype(np.uint8)
    index = 0
    for visual in scene.visuals:
        assert isinstance(visual, PathVisual) and visual.coordinate_space is CoordinateSpace.DATA
        assert visual.join is StrokeJoin.ROUND and visual.positions.dtype == np.float64
        start = 0
        for i, count in enumerate(visual.path_lengths):
            level, closed, xyz = source[index]
            assert visual.cap is (StrokeCap.ROUND if closed else StrokeCap.BUTT)
            np.testing.assert_array_equal(visual.positions[start : start + count], xyz)
            np.testing.assert_array_equal(visual.colors[i], expected_colors[level])
            assert visual.widths[i] == 2 * contours.get_linewidths()[level]
            start += count
            index += 1
    assert index == len(source)


@pytest.mark.parametrize("family", ["contour", "tricontour"])
@pytest.mark.parametrize("zdir", ["x", "y", "z"])
@pytest.mark.parametrize("offset", [None, -1.25])
def test_contour_uses_original_plane_after_draw_and_camera_change(family, zdir, offset):
    fig, ax = _axes()
    level = 0.35
    contours = _contour(
        ax, family, levels=[level], plane=True, zdir=zdir, offset=offset, colors="red"
    )
    reference = contours._3dverts_codes[0][0].copy()
    dim = "xyz".index(zdir)
    np.testing.assert_allclose(reference[:, dim], level if offset is None else offset)
    xyz = reference.copy()
    xyz[:, dim] = level
    np.testing.assert_allclose(xyz[:, 2], xyz[:, 0] + 2 * xyz[:, 1], atol=1e-12)
    fig.draw_without_rendering()
    paths = contours.get_paths()
    for elevation, azimuth in [(20, 45), (50, -120)]:
        ax.view_init(elevation, azimuth)
        (visual,) = compile_figure(fig).scene.visuals
        np.testing.assert_array_equal(visual.positions, reference)
        assert not np.shares_memory(visual.positions, contours._3dverts_codes[0][0])
        assert contours.get_paths() is paths


@pytest.mark.parametrize("family", ["contour", "tricontour"])
@pytest.mark.parametrize(
    "offsets",
    [np.empty((0, 2)), np.ma.array([[0, 0]], mask=[[False, True]]), np.zeros((2, 2))],
    ids=["empty", "masked", "repeated"],
)
def test_contour_rejects_noncanonical_collection_offsets(family, offsets):
    fig, ax = _axes()
    contours = _contour(ax, family, levels=[1, 2], plane=True)
    contours.set_offsets(offsets)
    with pytest.raises(Mplot3DImportError, match="one unmasked zero collection offset"):
        compile_figure(fig)


@pytest.mark.parametrize("family", ["contour", "tricontour"])
@pytest.mark.parametrize("reject", [False, True])
def test_contour_draw_restores_mappable_state(family, reject):
    fig, ax = _axes()
    contours = _contour(ax, family, levels=[1, 2], plane=True)
    # A draw recomputes mapping flags for explicit colours and reshapes
    # the alpha array. A face colour triggers refusal after this draw.
    contours.set_edgecolor("red")
    contours.set_alpha(np.ones(2))
    if reject:
        contours.set_facecolor("blue")
    before = vars(contours).copy()
    if reject:
        with pytest.raises(Mplot3DImportError, match="contour faces"):
            compile_figure(fig)
    else:
        compile_figure(fig)
    assert vars(contours).keys() == before.keys()
    assert [key for key, value in before.items() if vars(contours)[key] is not value] == []


@pytest.mark.parametrize("family", ["contour", "tricontour"])
def test_open_miter_contours_split_only_at_width_changes(family):
    fig, ax = _axes(dpi=144)
    contours = _contour(
        ax, family, levels=[0.35, 0.75, 1.1, 1.5], plane=True, linewidths=[1, 3, 3, 1]
    )
    contours.set_joinstyle("miter")
    contours.set_offsets([[0, 0]])
    paths = compile_figure(fig).scene.visuals
    assert [path.miter_limit for path in paths] == [2.0, 6.0, 2.0]
    assert [len(path.path_lengths) for path in paths] == [1, 2, 1]
    assert all(path.join is StrokeJoin.MITER for path in paths)
    np.testing.assert_array_equal(
        np.concatenate([path.positions for path in paths]),
        np.concatenate([xyz for xyz, _ in contours._3dverts_codes]),
    )


@pytest.mark.parametrize("family", ["contour", "tricontour"])
def test_contour_all_empty_levels_leave_the_data_box_and_guide(family):
    fig, ax = _axes()
    _contour(ax, family, levels=[10, 11])
    scene = compile_figure(fig).scene
    assert scene.visuals == () and scene.attachments == ()
    assert scene.views3d[0].data_box is not None and len(scene.axes3d_guides) == 1


@pytest.mark.parametrize("family", ["contour", "tricontour"])
@pytest.mark.parametrize(
    "case, code",
    [
        ("hatched_fill", "contour"),
        ("labelled", "contour"),
        ("dashed", "contour"),
        ("alpha", "transparency"),
        ("clip", "contour"),
        ("limits", "axlim_clip"),
        ("bevel", "contour"),
        ("offsets", "contour"),
    ],
)
def test_contour_unsupported_styles_are_named_and_restore_paths(family, case, code):
    from matplotlib.transforms import Bbox

    fig, ax = _axes()
    if case == "hatched_fill":
        family += "f"
    style = {
        "hatched_fill": {"hatches": ["//"]},
        "dashed": {"linestyles": "--"},
        "alpha": {"alpha": 0.5},
        "limits": {"axlim_clip": True},
    }
    contours = _contour(ax, family, levels=[0.8, 6], **style.get(case, {}))
    if case == "labelled":
        contours.clabel()
    elif case == "clip":
        contours.set_clip_box(Bbox.from_bounds(10, 10, 70, 90))
    elif case == "bevel":
        contours.set_joinstyle("bevel")
    elif case == "offsets":
        contours.set_offsets([[1, 1]])
    paths = contours.get_paths()
    with pytest.raises(Mplot3DImportError) as caught:
        compile_figure(fig)
    assert caught.value.code == f"mpl.mplot3d.{code}.unsupported"
    assert contours.get_paths() is paths


def test_guide_labels_ticks_panes_grid_and_title():
    fig, ax = _axes()
    ax.plot([0, 4], [0, 2], [0, 1])
    ax.set_xlim(0, 4)
    ax.set_xticks([0, 1.5, 4])
    ax.set_xlabel("time"), ax.set_zlabel("height")
    ax.xaxis.set_pane_color((1.0, 0.0, 0.0, 1.0))
    ax.grid(False)
    ax.set_title("A title")
    scene = compile_figure(fig).scene
    (guide,) = scene.axes3d_guides
    x, y, z = guide.axes
    assert (x.label_text, y.label_text, z.label_text) == ("time", None, "height")
    assert x.tick_spec.kind is TickSpecKind.EXPLICIT
    assert x.tick_spec.explicit_values == (0.0, 1.5, 4.0)
    assert x.tick_spec.explicit_labels == ("0.0", "1.5", "4.0")
    assert y.tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
    assert z.tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
    assert x.pane_color == (1.0, 0.0, 0.0, 1.0)
    assert not any(axis.grid_visible for axis in guide.axes)
    (title,) = [v for v in scene.visuals if isinstance(v, TextVisual)]
    assert title.texts == ("A title",) and title.coordinate_space.value == "ndc"
    assert scene.panel_text_guides == ()


def test_linear_locator_surface_keeps_ticks_on_camera_changes():
    fig, ax = _axes()
    x, y = np.meshgrid(np.linspace(-1, 1, 5), np.linspace(-1, 1, 5))
    colors = np.where(np.indices(x.shape).sum(axis=0) % 2, "r", "b")
    ax.plot_surface(x, y, x * y, facecolors=colors, linewidth=0)
    ax.set_zlim(-1, 1)
    locator = matplotlib.ticker.LinearLocator(6)
    ax.zaxis.set_major_locator(locator)
    limits = axes_data_box(ax).limits
    specs = []
    for elevation, azimuth in [(30, -60), (50, 25)]:
        ax.view_init(elevation, azimuth)
        scene = compile_figure(fig).scene
        assert scene.views3d[0].data_box.limits == limits == axes_data_box(ax).limits
        assert ax.zaxis.get_major_locator() is locator
        fig.canvas.draw()
        spec = scene.axes3d_guides[0].axes[2].tick_spec
        assert spec.kind is TickSpecKind.EXPLICIT
        assert spec.explicit_values == tuple(ax.get_zticks()) == tuple(np.linspace(-1, 1, 6))
        assert spec.explicit_labels == tuple(label.get_text() for label in ax.get_zticklabels())
        specs.append(spec)
    assert specs[0] == specs[1]


def test_linear_locator_retains_stock_formatted_labels_and_capacity():
    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_locator(matplotlib.ticker.LinearLocator(64))
    ax.xaxis.set_major_formatter("{x:.3f} m")
    spec = compile_figure(fig).scene.axes3d_guides[0].axes[0].tick_spec
    assert spec.explicit_labels == tuple(f"{v:.3f} m" for v in np.linspace(0, 1, 64))


@pytest.mark.parametrize("case", ["offset", "math", "hidden", "minor", "presets", "shared", "long"])
def test_linear_locator_rejects_unrepresentable_ticks(case):
    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])
    locator = matplotlib.ticker.LinearLocator(5)
    ax.xaxis.set_major_locator(locator)
    if case == "offset":
        ax.set_xlim(1e8, 1e8 + 1)
    elif case == "math":
        ax.xaxis.set_major_formatter("${x:.1f}$")
    elif case == "hidden":
        ax.xaxis.get_major_ticks()[0].label1.set_visible(False)
    elif case == "minor":
        ax.xaxis.set_minor_locator(matplotlib.ticker.AutoMinorLocator())
    elif case == "long":
        ax.xaxis.set_major_formatter("{x:.1f}" + "µ" * 64)
    elif case == "presets":
        locator.presets = {(0, 1): [0, 0.1, 1]}
    else:
        ax.yaxis.set_major_locator(locator)
    with pytest.raises(Mplot3DImportError, match="offset text" if case == "offset" else "tick"):
        compile_figure(fig)


@pytest.mark.parametrize(
    "case", ["locator", "override", "formatter", "minor", "count", "empty", "presets"]
)
def test_linear_locator_preflight_before_capture_or_draw(case):
    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])

    def forbidden(*args):
        pytest.fail("unexpected tick callback or draw")

    class Custom(matplotlib.ticker.LinearLocator):
        __call__ = forbidden

    class Presets(dict):
        __contains__ = forbidden

    locator = Custom() if case == "locator" else matplotlib.ticker.LinearLocator()
    ax.zaxis.set_major_locator(locator)
    if case == "override":
        locator.tick_values = forbidden
    elif case == "formatter":
        ax.zaxis.set_major_formatter(forbidden)
    elif case == "minor":
        ax.yaxis.set_minor_formatter(forbidden)
    elif case == "count":
        locator.numticks = 65
    elif case == "empty":
        locator.numticks = 0
    elif case == "presets":
        locator.presets = Presets()
    fig.draw_without_rendering = forbidden
    with pytest.raises(Mplot3DImportError, match="mpl.mplot3d.ticks.unsupported"):
        compile_figure(fig)


def test_completed_tight_layout_preserves_two_one_direction_wireframes():
    fig, axes = plt.subplots(2, 1, figsize=(7, 10), subplot_kw={"projection": "3d"})
    x, y = np.meshgrid(np.linspace(0, 1, 7), np.linspace(0, 1, 6))
    wires = []
    for ax, rows, cols in zip(axes, (2, 0), (0, 2)):
        wires.append(ax.plot_wireframe(x, y, x - y, rstride=rows, cstride=cols))
        ax.set_title(f"Strides {rows}, {cols}")
    fig.tight_layout()
    engine = fig.get_layout_engine()
    before = [ax.get_position().bounds for ax in axes]
    scene = compile_figure(fig).scene
    assert fig.get_layout_engine() is engine
    assert [ax.get_position().bounds for ax in axes] == before
    paths = [v for v in scene.visuals if isinstance(v, PathVisual)]
    assert len(paths) == len(scene.views3d) == 2
    for path, wire in zip(paths, wires):
        assert np.array_equal(path.positions, np.concatenate(wire._segments3d))
    top, bottom = [p.allocation_rect for p in scene.panel_layout.placements]
    assert top.top + top.height <= bottom.top
    assert len([v for v in scene.visuals if isinstance(v, TextVisual)]) == 2


@pytest.mark.parametrize("case", ["tight", "constrained", "override", "subclass", "overlap"])
def test_3d_layout_refuses_live_custom_and_unsafe_placements(case):
    from matplotlib.layout_engine import PlaceHolderLayoutEngine

    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])

    def forbidden(*args):
        pytest.fail("unexpected layout engine execution")

    class Custom(PlaceHolderLayoutEngine):
        execute = forbidden

    if case in ("tight", "constrained"):
        fig.set_layout_engine(case)
        fig.draw_without_rendering = forbidden
    elif case == "subclass":
        fig.set_layout_engine(Custom(True, True))
    else:
        fig.tight_layout()
        if case == "override":
            fig.get_layout_engine().execute = forbidden
        else:
            fig.add_axes(ax.get_position(), projection="3d")
    with pytest.raises(Mplot3DImportError, match="mpl.mplot3d.layout.unsupported"):
        compile_figure(fig)


def test_axis_off_keeps_the_box_without_a_guide():
    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])
    ax.set_axis_off()
    compiled = compile_figure(fig)
    assert compiled.scene.views3d[0].data_box is not None
    assert compiled.scene.axes3d_guides == ()
    assert any("axes switched off" in d.message for d in compiled.report)


def test_auto_ticks_report_the_dropped_matplotlib_offset_text():
    fig, ax = _axes()
    ax.plot([1e5, 1e5 + 20], [0, 1], [0, 1])
    compiled = compile_figure(fig)
    x = compiled.scene.axes3d_guides[0].axes[0]
    assert x.tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
    (note,) = [d.message for d in compiled.report if "offset text" in d.message]
    assert "x: +1e5" in note and "y:" not in note


def test_compile_leaves_the_source_figure_unchanged():
    fig, ax = _axes()
    line = ax.plot([0, 1, 2], [0, 1, 0], [1, 2, 3])[0]
    points = ax.scatter([0, 1], [2, 3], [4, 5], depthshade=False)
    orders = [c.zorder for c in ax.get_children()]
    view = (ax.elev, ax.azim, ax.roll, ax.get_xlim(), ax.get_zlim())
    offsets = [np.array(v, copy=True) for v in points._offsets3d]
    compile_figure(fig)
    assert [c.zorder for c in ax.get_children()] == orders
    assert (ax.elev, ax.azim, ax.roll, ax.get_xlim(), ax.get_zlim()) == view
    assert all(np.array_equal(a, b) for a, b in zip(offsets, points._offsets3d))
    assert np.array_equal(line.get_data_3d()[2], [1, 2, 3])


def test_report_declares_native_depth_and_preblended_panes():
    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])
    codes = {d.code for d in compile_figure(fig).report}
    assert {"mpl.mplot3d.depth.native", "mpl.mplot3d.adapted"} <= codes


# ---------------------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------------------


def _scatter(ax, **kwargs):
    return ax.scatter([0, 1], [0, 1], [0, 1], **kwargs)


def _surface(ax, **kwargs):
    x, y = np.meshgrid(np.linspace(0, 1, 4), np.linspace(0, 1, 4))
    ax.plot_surface(x, y, x * y, **kwargs)


REFUSALS = [
    ("limits.reversed", lambda ax: (ax.plot([0, 1], [0, 1], [0, 1]), ax.invert_zaxis())),
    (
        "vertical_axis",
        lambda ax: (ax.plot([0, 1], [0, 1], [0, 1]), ax.view_init(vertical_axis="y")),
    ),
    ("axlim_clip", lambda ax: ax.plot([0, 1], [0, 1], [0, 1], axlim_clip=True)),
    ("scale", lambda ax: (ax.plot([1, 2], [1, 2], [1, 2]), ax.set_zscale("log"))),
    (
        "computed_zorder",
        lambda ax: (ax.plot([0, 1], [0, 1], [0, 1]), setattr(ax, "computed_zorder", False)),
    ),
    ("depthshade", lambda ax: _scatter(ax)),
    ("transparency", lambda ax: ax.plot([0, 1], [0, 1], [0, 1], alpha=0.5)),
    ("transparency", lambda ax: _scatter(ax, alpha=0.4, depthshade=False)),
    ("line", lambda ax: ax.plot([0, 1], [0, 1], [0, 1], "--")),
    (
        "legend",
        lambda ax: (
            ax.plot([0, 1], [0, 1], [0, 1], label="a"),
            ax.legend(shadow={"ox": 3, "oy": -2}),
        ),
    ),
    ("poly3d", lambda ax: _surface(ax, edgecolor="k", linewidth=0.5)),
    (
        "transparency",
        lambda ax: ax.plot_wireframe(
            *np.meshgrid([0.0, 1.0], [0.0, 1.0]), np.array([[0.0, 1.0], [1.0, 0.0]]), alpha=0.5
        ),
    ),
    ("poly3d", lambda ax: _surface(ax, alpha=0.5, edgecolor="k", linewidth=0.5)),
    ("contour", lambda ax: ax.contourf(*np.meshgrid([0, 1], [0, 1]), [[0, 1], [1, 2]], alpha=0.4)),
    ("text", lambda ax: ax.text(0, 0, 0, "label")),
    ("text", lambda ax: (ax.plot([0, 1], [0, 1], [0, 1]), ax.set_xticks([0, 1], ["$a$", "$b$"]))),
    (
        "ticks",
        lambda ax: (
            ax.plot([0, 1], [0, 1], [0, 1]),
            ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(3)),
        ),
    ),
    ("ticks", lambda ax: (ax.plot([0, 1], [0, 1], [0, 1]), ax.set_yticks([]))),
    ("figure_title", lambda ax: (ax.plot([0, 1], [0, 1], [0, 1]), ax.figure.suptitle("S"))),
]


@pytest.mark.parametrize(
    "code, author", REFUSALS, ids=[f"{c}-{i}" for i, (c, _) in enumerate(REFUSALS)]
)
def test_unsupported_semantics_are_refused_with_stable_codes(code, author):
    fig, ax = _axes()
    author(ax)
    with pytest.raises(SemanticImportError) as caught:
        compile_figure(fig)
    assert isinstance(caught.value, Mplot3DImportError)
    assert str(caught.value).startswith(f"mpl.mplot3d.{code}.") and caught.value.code.startswith(
        f"mpl.mplot3d.{code}."
    )


def test_stock_3d_line_legend_resolves_best_and_keeps_source():
    fig, ax = _axes()
    t = np.linspace(-1, 1, 41)
    (line,) = ax.plot(t, t**2, np.sin(t), label="trajectory", color="red", linewidth=2)
    legend = ax.legend()
    original_canvas = fig.canvas
    before = tuple(a.copy() for a in line.get_data_3d())
    compiled = compile_figure(fig)
    (guide,) = compiled.scene.legend_guides
    (entry,) = guide.entries
    (visual,) = compiled.scene.visuals
    assert guide.panel_id == compiled.scene.panels[0].id
    assert entry.label == "trajectory"
    assert entry.linked_visual_ids == (visual.id,)
    assert entry.handle.rgba == (1, 0, 0, 1)
    assert entry.handle.width_px == pytest.approx(2 * fig.dpi / 72)
    assert guide == compile_figure(fig).scene.legend_guides[0]
    assert any(d.code == "native-legend" for d in compiled.report)
    assert fig.canvas is original_canvas and ax.get_legend() is legend
    assert legend._loc == 0
    np.testing.assert_array_equal(line.get_data_3d(), before)
    np.testing.assert_array_equal(visual.positions, np.column_stack(before))


def test_3d_legends_link_lines_and_markers_only_on_their_own_panel():
    fig = plt.figure(figsize=(10, 5))
    for index in (1, 2):
        ax = fig.add_subplot(1, 2, index, projection="3d")
        ax.plot([0, 1], [1, 0], [1, 1], label="curve", marker="o")
        ax.plot([0, 1], [1, 1], [0, 1], label="second")
        ax.legend(loc="lower left")
    scene = compile_figure(fig).scene
    assert len(scene.legend_guides) == 2
    for panel, guide in zip(scene.panels, scene.legend_guides, strict=True):
        assert guide.panel_id == panel.id and guide.location.value == "lower-left"
        first, second = guide.entries
        ids = tuple(a.visual_id for a in scene.attachments if a.panel_id == panel.id)
        assert len(ids) == 3
        assert first.linked_visual_ids == ids[:2]
        assert second.linked_visual_ids == ids[2:]


@pytest.mark.parametrize(
    "case", ["proxy", "same_label", "scatter", "extra", "hidden_line", "anchor"]
)
def test_3d_legends_refuse_unsupported_entries(case):
    fig, ax = _axes()
    (line,) = ax.plot([0, 1], [0, 1], [1, 0], label="curve")
    if case == "scatter":
        ax.scatter([0], [0], [0], label="points", depthshade=False)
    if case == "hidden_line":
        line.set_visible(False)
    if case == "proxy":
        ax.legend(handles=[matplotlib.lines.Line2D([], [], label="proxy")])
    elif case == "same_label":
        ax.legend(handles=[matplotlib.lines.Line2D([], [], label="curve", color="red")])
    elif case == "anchor":
        ax.legend(bbox_to_anchor=(0, 0))
    else:
        legend = ax.legend()
        if case == "extra":
            ax.add_artist(legend)
            ax.legend()
    with pytest.raises(Mplot3DImportError, match="mpl.mplot3d.legend.unsupported"):
        compile_figure(fig)


@pytest.mark.parametrize("case", ["global", "local", "draw", "effect", "filter", "subclass"])
def test_3d_legend_rejects_custom_handlers_and_children_before_draw(case, monkeypatch):
    from matplotlib.legend import Legend
    from matplotlib.legend_handler import HandlerLine2D
    from matplotlib.lines import Line2D
    from matplotlib.patheffects import AbstractPathEffect

    fig, ax = _axes()
    (line,) = ax.plot([0, 1], [1, 0], [0, 1], label="curve")
    calls = []

    class CustomHandler(HandlerLine2D):
        pass

    class CustomLine(Line2D):
        def draw(self, renderer):
            calls.append("line")

    class CustomEffect(AbstractPathEffect):
        def draw_path(self, *args):
            calls.append("effect")

    options = {}
    if case == "global":
        monkeypatch.setitem(Legend.get_default_handler_map(), type(line), CustomHandler())
    elif case == "local":
        options["handler_map"] = {line: CustomHandler()}
    legend = ax.legend(**options)
    (handle,) = legend.legend_handles
    if case == "draw":
        handle.draw = lambda renderer: calls.append("draw")
    elif case == "effect":
        handle.set_path_effects([CustomEffect()])
    elif case == "filter":
        handle.set_agg_filter(lambda *args: calls.append("filter"))
    elif case == "subclass":
        # A custom artist may sit beside the first handle in its drawing area.
        from matplotlib.offsetbox import DrawingArea

        (area,) = legend.findobj(DrawingArea)
        area.add_artist(CustomLine([0, 1], [0, 1]))

    def unexpected_draw():
        calls.append("layout")

    monkeypatch.setattr(fig, "draw_without_rendering", unexpected_draw)
    with pytest.raises(Mplot3DImportError, match="mpl.mplot3d.legend.unsupported"):
        compile_figure(fig)
    assert calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"markerfacecolor": "blue"},
        {"markeredgecolor": "blue"},
        {"markersize": 7},
        {"markeredgewidth": 2},
        {"solid_capstyle": "round"},
    ],
)
def test_3d_legend_same_label_proxy_must_match_marker_and_line_style(change):
    fig, ax = _axes()
    options = dict(label="curve", color="red", marker="o", markersize=5, solid_capstyle="butt")
    ax.plot([0, 1], [1, 0], [0, 1], **options)
    proxy = matplotlib.lines.Line2D([], [], **(options | change))
    ax.legend(handles=[proxy])
    with pytest.raises(Mplot3DImportError, match="matching stock 3D line handle"):
        compile_figure(fig)


def test_3d_legend_marker_scale_keeps_the_source_link():
    fig, ax = _axes()
    ax.plot([0, 1], [1, 0], [0, 1], label="curve", marker="o", markersize=5, markeredgewidth=0)
    ax.legend(markerscale=2)
    scene = compile_figure(fig).scene
    (entry,) = scene.legend_guides[0].entries
    assert entry.linked_visual_ids == tuple(v.id for v in scene.visuals)
    assert entry.handle.marker.size_px == pytest.approx(10 * fig.dpi / 72)


@pytest.mark.parametrize("code", ["depthshade", "axlim_clip"])
def test_3d_legend_keeps_independent_data_refusals(code):
    fig, ax = _axes()
    if code == "depthshade":
        ax.scatter([0], [0], [0], label="points", depthshade=True)
    else:
        ax.plot([0, 1], [1, 0], [0, 1], label="curve", axlim_clip=True)
    ax.legend()
    with pytest.raises(Mplot3DImportError, match=f"mpl.mplot3d.{code}.unsupported"):
        compile_figure(fig)


def test_3d_line_legend_requires_guide_capability():
    from types import SimpleNamespace

    from vispy2.mpl_bridge.mplot3d import require_mplot3d_capabilities

    fig, ax = _axes()
    ax.plot([0, 1], [1, 0], [0, 1], label="curve")
    ax.legend()
    scene = compile_figure(fig).scene
    host = SimpleNamespace(capabilities=_Capabilities(("view3d.data_box.v1", "guide.axes3d.v1")))
    with pytest.raises(Mplot3DImportError, match="guide.legend.v1"):
        require_mplot3d_capabilities(host, scene)
    host.capabilities.guide_layout_capability = SimpleNamespace(legend="adapted")
    require_mplot3d_capabilities(host, scene)


def test_mixed_2d_and_3d_axes_are_refused():
    fig = plt.figure()
    fig.add_subplot(1, 2, 1).plot([0, 1])
    fig.add_subplot(1, 2, 2, projection="3d").plot([0, 1], [0, 1], [0, 1])
    with pytest.raises(Mplot3DImportError, match=r"^mpl\.mplot3d\.mixed_axes\.unsupported"):
        compile_figure(fig)


def test_untested_matplotlib_version_is_refused(monkeypatch):
    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])
    monkeypatch.setattr(matplotlib, "__version__", "3.99.0")
    with pytest.raises(Mplot3DImportError, match=r"^mpl\.mplot3d\.version\.untested"):
        compile_figure(fig)


def test_two_dimensional_figures_never_enter_the_3d_importer(monkeypatch):
    from vispy2.mpl_bridge import mplot3d

    monkeypatch.setattr(
        mplot3d, "compile_mplot3d_figure", lambda source: pytest.fail("3D path entered")
    )
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    assert compile_figure(fig).scene.views2d


class _Capabilities:
    def __init__(self, names):
        self.names = set(names)

    def supports_view3d_capability(self, name):
        return name in self.names


@pytest.mark.parametrize(
    "advertised, expected",
    [((), "view3d_data_box_not_supported"), (("view3d.data_box.v1",), "axes3d_not_supported")],
)
def test_sessions_without_native_3d_capabilities_refuse_by_name(advertised, expected):
    from types import SimpleNamespace

    from vispy2.mpl_bridge.mplot3d import require_mplot3d_capabilities

    fig, ax = _axes()
    ax.plot([0, 1], [0, 1], [0, 1])
    scene = compile_figure(fig).scene
    host = SimpleNamespace(capabilities=_Capabilities(advertised))
    with pytest.raises(Mplot3DImportError, match=rf"capability\.missing.*{expected}"):
        require_mplot3d_capabilities(host, scene)
    full = SimpleNamespace(capabilities=_Capabilities(("view3d.data_box.v1", "guide.axes3d.v1")))
    require_mplot3d_capabilities(full, scene)


def _translucent_surfaces(order=("a", "b")):
    """Two crossing plot_surface calls with nonuniform per-face alpha."""
    fig, ax = _axes(figsize=(6.4, 4.8), dpi=100)
    x, y = np.meshgrid(np.linspace(-1, 1, 7), np.linspace(-1, 1, 7))
    alphas = np.linspace(0.35, 0.65, 36).reshape(6, 6)
    reds = np.zeros((6, 6, 4))
    reds[..., 0], reds[..., 1], reds[..., 3] = 0.85, 0.15, alphas
    surfaces = {}
    for name in order:
        if name == "a":
            surfaces[name] = ax.plot_surface(x, y, 0.5 * x, facecolors=reds, linewidth=0)
        else:
            surfaces[name] = ax.plot_surface(
                x, y, -0.5 * x, color=(0.1, 0.25, 0.9, 0.45), linewidth=0
            )
    return fig, ax, surfaces


def test_translucent_surface_keeps_source_rgba_and_reports_the_weighted_adaptation():
    from vispy2.mpl_bridge.mplot3d import MPLOT3D_TRANSPARENCY_DIAGNOSTIC

    fig, ax, surfaces = _translucent_surfaces()
    sources = {name: s._faces.copy() for name, s in surfaces.items()}
    compiled = compile_figure(fig)
    meshes = [v for v in compiled.scene.visuals if isinstance(v, MeshVisual)]
    assert [m.id for m in meshes] == ["mpl:artist:0:0", "mpl:artist:0:1"]
    for mesh, name in zip(meshes, ("a", "b")):
        quads = surfaces[name]._faces
        assert np.array_equal(quads, sources[name])  # the source is left as it was
        assert np.array_equal(mesh.positions, quads.reshape(-1, 3))
        assert mesh.positions.dtype == np.float64 and len(mesh.faces) == 2 * len(quads)
        expected = np.rint(np.repeat(surfaces[name]._facecolor3d, 2, axis=0) * 255)
        assert np.array_equal(mesh.color, expected.astype(np.uint8))
        assert mesh.depth_test is DepthMode.ENABLED and mesh.depth_write is DepthMode.DISABLED
    assert len(np.unique(meshes[0].color[:, 3])) > 10  # nonuniform alpha is kept per face
    (note,) = [d for d in compiled.report if d.code == MPLOT3D_TRANSPARENCY_DIAGNOSTIC]
    assert "weighted" in note.message and "labels" in note.message


def test_opaque_surface_keeps_depth_write_and_reports_no_transparency():
    fig, ax = _axes()
    _surface(ax, cmap="viridis", linewidth=0)
    compiled = compile_figure(fig)
    (mesh,) = [v for v in compiled.scene.visuals if isinstance(v, MeshVisual)]
    assert mesh.depth_write is DepthMode.ENABLED and np.all(mesh.color[:, 3] == 255)
    assert not [d for d in compiled.report if "transparency" in d.code]


@pytest.mark.parametrize(
    "advertised",
    [(), ("view3d.data_box.v1", "guide.axes3d.v1")],
    ids=["no-3d", "old-3d-runtime"],
)
def test_translucent_surfaces_need_the_depth_order_capability(advertised):
    from types import SimpleNamespace

    from vispy2.mpl_bridge.mplot3d import require_mplot3d_capabilities

    fig, _, _ = _translucent_surfaces()
    scene = compile_figure(fig).scene
    host = SimpleNamespace(capabilities=_Capabilities(advertised))
    code = "capability" if not advertised else "transparency"
    with pytest.raises(Mplot3DImportError, match=rf"^mpl\.mplot3d\.{code}\."):
        require_mplot3d_capabilities(host, scene)
    full = ("view3d.data_box.v1", "guide.axes3d.v1", "view3d.depth_order.v1")
    require_mplot3d_capabilities(SimpleNamespace(capabilities=_Capabilities(full)), scene)


def test_reference_session_refuses_translucent_surfaces_by_name():
    """The Matplotlib reference adapter has no weighted transparency."""
    pytest.importorskip("gsp_matplotlib")
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession

    from vispy2.mpl_bridge.mplot3d import require_mplot3d_capabilities

    fig, _, _ = _translucent_surfaces()
    scene = compile_figure(fig).scene
    session = MatplotlibSession(request=SessionRequest())
    try:
        assert not session.capabilities.supports_view3d_capability("view3d.depth_order.v1")
        with pytest.raises(Mplot3DImportError):
            require_mplot3d_capabilities(session, scene)
    finally:
        session.close()


# ---------------------------------------------------------------------------------------
# Native (matched runtime, GPU lock)
# ---------------------------------------------------------------------------------------


def _native_3d_runtime() -> bool:
    if importlib.util.find_spec("gsp_datoviz") is None:
        return False
    try:
        import datoviz
    except Exception:  # noqa: BLE001
        return False
    return hasattr(datoviz, "dvz_panel_axes3d") and hasattr(datoviz, "dvz_panel_set_data_box3d")


native = pytest.mark.skipif(
    not _native_3d_runtime(), reason="native 3D runtime (matched Datoviz wheel) not installed"
)


def _native_png(fig):
    from vispy2.mpl_native import FigureCanvasNative

    canvas = FigureCanvasNative(fig)
    try:
        return canvas.capture_png_bytes(), canvas
    finally:
        canvas.close()


def _blob_centres(png, rgb, tolerance=40):
    """Centroids (x, y-up) of connected pixel blobs close to ``rgb``."""
    from io import BytesIO

    from PIL import Image

    image = np.asarray(Image.open(BytesIO(png)).convert("RGB"), dtype=np.int32)
    mask = np.abs(image - np.asarray(rgb)).sum(axis=2) < tolerance
    labels = np.zeros(mask.shape, dtype=np.int32)
    count = 0
    for start in zip(*np.nonzero(mask)):
        if labels[start]:
            continue
        count += 1
        stack = [start]
        labels[start] = count
        while stack:
            r, c = stack.pop()
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                rr, cc = r + dr, c + dc
                if 0 <= rr < mask.shape[0] and 0 <= cc < mask.shape[1]:
                    if mask[rr, cc] and not labels[rr, cc]:
                        labels[rr, cc] = count
                        stack.append((rr, cc))
    centres = []
    for index in range(1, count + 1):
        rows, cols = np.nonzero(labels == index)
        centres.append((cols.mean() + 0.5, image.shape[0] - (rows.mean() + 0.5), len(rows)))
    return centres


@native
@pytest.mark.parametrize("kind, focal", [("ortho", None), ("persp", 1.0), ("persp", 0.5)])
@pytest.mark.parametrize("dpi, offset", [(100, 0.0), (200, 0.0), (100, 1.0e6)])
def test_native_markers_land_on_matplotlib_pixels(kind, focal, dpi, offset):
    """Isolated opaque markers: native centroids within 1 device px of Matplotlib's."""
    fig, ax = _axes(figsize=(6.4, 4.8), dpi=dpi)
    points = np.array(
        [[0.2, 0.3, 0.2], [0.8, 0.2, 0.7], [0.5, 0.8, 0.5], [0.2, 0.7, 0.85], [0.75, 0.75, 0.15]]
    )
    points[:, 0] += offset
    ax.scatter(*points.T, s=60, color="#ff00ff", linewidths=0, depthshade=False)
    ax.set_xlim(offset, offset + 1), ax.set_ylim(0, 1), ax.set_zlim(0, 1)
    ax.set_proj_type(kind, **({} if focal is None else {"focal_length": focal}))
    ax.set_axis_off()  # no guide pixels near the markers
    png, _ = _native_png(fig)
    fig.canvas.draw()
    expected = _mpl_px(ax, points)
    found = [(x, y) for x, y, n in _blob_centres(png, (255, 0, 255)) if n > 10]
    assert len(found) == len(points)
    for target in expected:
        assert min(np.hypot(*(np.asarray(found) - target).T)) < 1.0


@native
def test_native_translucent_surfaces_blend_in_either_order_with_labels_on_top():
    import os
    from io import BytesIO

    from PIL import Image

    images = []
    for order in (("a", "b"), ("b", "a")):
        fig, _, _ = _translucent_surfaces(order)
        png, _ = _native_png(fig)
        shots = os.environ.get("GSP_AXES3D_SHOTS_DIR")
        if shots:
            os.makedirs(shots, exist_ok=True)
            with open(os.path.join(shots, f"mplot3d_translucent_{''.join(order)}.png"), "wb") as f:
                f.write(png)
        images.append(np.asarray(Image.open(BytesIO(png)).convert("RGB"), dtype=np.int32))
        plt.close(fig)
    a, b = images
    assert np.abs(a - b).max() <= 3  # weighted blending ignores attachment order
    red = (a[..., 0] > a[..., 2] + 40) & (a[..., 0] < 250)
    blue = (a[..., 2] > a[..., 0] + 40) & (a[..., 2] < 250)
    both = (np.abs(a[..., 0] - a[..., 2]) < 50) & (a[..., 0] > 90) & (a[..., 1] < 120)
    assert red.sum() > 2000 and blue.sum() > 2000 and both.sum() > 500
    # The background shows through: no surface pixel is the fully opaque source colour.
    assert not np.any((a[..., 0] > 210) & (a[..., 1] < 50) & (a[..., 2] < 50))


def test_planarity_accounts_for_independent_axes():
    from vispy2.mpl_bridge.mplot3d import _planar_faces

    ring = np.array([(0, 0, 0), (1, 1, 1e-16), (4, 0, 0), (0, 4, 0)])
    assert _planar_faces(ring, "test") is None


def test_planar_ear_work_is_bounded(monkeypatch):
    from vispy2.mpl_bridge import patches
    from vispy2.mpl_bridge.mplot3d import _planar_faces

    monkeypatch.setattr(patches, "MAX_EAR_TESTS", 1)
    ring = np.array([(0, 0, 0), (1, 1, 0), (4, 0, 0), (0, 4, 0)], dtype=float)
    with pytest.raises(Mplot3DImportError, match="candidate work limit"):
        _planar_faces(ring, "test")


@pytest.mark.parametrize("stroke_only", [True, False])
def test_polygon_placement_and_visible_edges_are_not_dropped(stroke_only):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    fig, ax = _axes()
    poly = Poly3DCollection([[(0, 0, 0), (1, 0, 0), (0, 1, 0)]])
    if stroke_only:
        poly.set_facecolor("none")
        poly.set_edgecolor("black")
    else:
        poly.set_offsets([[1, 2]])
    ax.add_collection3d(poly)
    with pytest.raises(Mplot3DImportError, match="polygon edges|polygon offset"):
        compile_figure(fig)


def test_stacked_3d_panels_share_a_quantized_edge_without_overlap():
    fig, axes = plt.subplots(2, 1, figsize=(8, 12), subplot_kw={"projection": "3d"})
    for ax in axes:
        ax.plot([0, 1], [0, 1], [0, 1])
        ax.set_title("Stacked view")
    fig.tight_layout()
    scene = compile_figure(fig).scene
    upper, lower = [_panel_px(scene, f"mpl:panel:{i}", fig) for i in range(2)]
    assert upper[1] == pytest.approx(lower[1] + lower[3])


@pytest.mark.parametrize("family", ["contourf", "tricontourf"])
@pytest.mark.parametrize("zdir", ["x", "y", "z"])
@pytest.mark.parametrize("offset", [None, -1.25])
def test_contour_fills_keep_data_planes_faces_and_colors_through_camera_changes(
    family, zdir, offset
):
    fig, ax = _axes()
    x, y = np.meshgrid(np.linspace(-2, 2, 9), np.linspace(-2, 2, 9))
    # A bilinear surface breaks the collinearity of successive interpolated
    # edge vertices in the triangular fixture.
    if family == "tricontourf":
        data = (x.ravel(), y.ravel(), (x + 0.67 * y + 0.083 * x * y).ravel())
    else:
        data = (x, y, x + 2 * y)
    contours = getattr(ax, family)(
        *data,
        levels=[-1.6875, -0.625, 0.625, 1.6875],
        zdir=zdir,
        offset=offset,
        cmap="coolwarm",
    )
    source = [(xyz.copy(), codes.copy()) for xyz, codes in contours._3dverts_codes]
    fig.draw_without_rendering()
    paths = contours.get_paths()
    colors = contours.get_facecolors()
    resolved = np.rint(colors * 255).astype(np.uint8)
    first = None
    for elevation, azimuth in [(25, 60), (-32, -100)]:
        ax.view_init(elevation, azimuth)
        (mesh,) = compile_figure(fig).scene.visuals
        assert isinstance(mesh, MeshVisual)
        assert mesh.color_mode is MeshColorMode.FACE and mesh.shading is MeshShading.UNLIT_RGBA
        assert mesh.depth_write is mesh.depth_test is DepthMode.ENABLED
        assert mesh.positions.dtype == np.float64 and not mesh.positions.flags.writeable
        for (xyz, codes), rgba, (current, cc) in zip(
            source, resolved, contours._3dverts_codes, strict=True
        ):
            np.testing.assert_array_equal(xyz, current)
            np.testing.assert_array_equal(codes, cc)
            faces = mesh.faces[np.all(mesh.color == rgba, axis=1)]
            corners = mesh.positions[faces]
            assert len(corners) > 0
            assert set(map(tuple, corners.reshape(-1, 3))) <= set(map(tuple, xyz))
            assert np.all(corners[:, :, "xyz".index(zdir)] == xyz[0, "xyz".index(zdir)])
        assert contours.get_paths() is paths and contours.get_facecolors() is colors
        if first is not None:
            np.testing.assert_array_equal(mesh.positions, first.positions)
            np.testing.assert_array_equal(mesh.color, first.color)
        first = mesh


def test_contour_fills_preserve_empty_intervals_and_holes():
    fig, ax = _axes()
    contours = _contour(ax, "contourf", levels=[-3, -1, 0.6, 2.0, 9.0, 10.0], cmap="viridis")
    (mesh,) = compile_figure(fig).scene.visuals
    expected = np.rint(contours.get_facecolors() * 255).astype(np.uint8)
    assert set(map(tuple, mesh.color)) == set(map(tuple, expected[1:4]))
    ring = mesh.positions[mesh.faces[np.all(mesh.color == expected[2], axis=1)]]
    assert len(ring) > 0
    np.testing.assert_allclose(ring[:, :, 2], 1.3, rtol=0, atol=1e-14)
    # No triangle can cover the origin in the annular interval.
    x, y = ring[:, :, 0], ring[:, :, 1]
    det = x * np.roll(y, -1, axis=1) - y * np.roll(x, -1, axis=1)
    assert np.all((det.min(axis=1) < 0) & (det.max(axis=1) > 0))


@pytest.mark.parametrize(
    "case", ["nonplanar", "bad_plane", "translucent", "stroke", "antialias", "offset", "clip"]
)
def test_contour_fills_refuse_unsupported_geometry_or_effects_without_mutation(case):
    fig, ax = _axes()
    c = _contour(ax, "contourf", levels=[0.2, 1.3, 3.8])
    if case == "nonplanar":
        c._3dverts_codes[0][0][0, 2] += 1
    elif case == "bad_plane":
        for i, (vertices, _) in enumerate(c._3dverts_codes):
            vertices[:, 2] = 1 + i * 1e-10
    elif case == "translucent":
        c.set_alpha(0.5)
    elif case == "stroke":
        c.set_edgecolor("black")
        c.set_linewidth(1.0)
    elif case == "antialias":
        c.set_antialiased(True)
    elif case == "offset":
        c.set_offsets([[1.0, 0.0]])
    else:
        c.set_clip_on(False)
    paths = c.get_paths()
    colors = c.get_facecolors()
    with pytest.raises(Mplot3DImportError, match="contour"):
        compile_figure(fig)
    assert c.get_paths() is paths and c.get_facecolors() is colors


@pytest.mark.parametrize("family", ["contourf", "tricontourf"])
def test_contour_fills_reject_collapsed_plane_geometry(family):
    fig, ax = _axes()
    _contour(ax, family, levels=[-1.6, -0.6, 0.6, 1.6], plane=True)
    with pytest.raises(Mplot3DImportError, match="float32 precision"):
        compile_figure(fig)


def test_contour_fills_use_geometry_heights_not_log_color_representatives():
    from matplotlib.colors import LogNorm

    fig, ax = _axes()
    x, y = np.mgrid[-1:1:20j, -1:1:20j]
    c = ax.contourf(
        x,
        y,
        x**2 + y**2 + 0.01,
        levels=[0.1, 0.4, 1.3],
        norm=LogNorm(0.1, 1.3),
        extend="both",
        cmap="magma",
    )
    (mesh,) = compile_figure(fig).scene.visuals
    expected = np.rint(c.get_facecolors() * 255).astype(np.uint8)
    heights = [-0.05, 0.25, 0.85, 1.75]
    np.testing.assert_allclose(np.unique(mesh.positions[:, 2]), heights)
    assert not np.allclose(c.cvalues, heights)
    for height, color in zip(heights, expected, strict=True):
        mask = np.isclose(mesh.positions[mesh.faces[:, 0], 2], height)
        assert np.all(mesh.color[mask] == color)


@pytest.mark.parametrize("direction", ["x", "y", "z"])
def test_planar_bars_keep_data_and_alpha_across_camera_changes(direction):
    fig, ax = _axes()
    bars = ax.bar([1, 2], [2, -3], zs=4, zdir=direction, color=["red", "blue"], alpha=0.8)
    rings = [np.asarray(p._segment3d) for p in bars]
    original = [vars(p).copy() for p in bars]
    for angle in (30, 75):
        ax.view_init(azim=angle)
        scene = compile_figure(fig).scene
        assert len(scene.visuals) == 2
        for mesh, ring, color, patch, state in zip(
            scene.visuals, rings, [(255, 0, 0, 204), (0, 0, 255, 204)], bars, original, strict=True
        ):
            assert isinstance(mesh, MeshVisual)
            assert np.array_equal(mesh.positions, ring[:4])
            assert np.array_equal(mesh.color, [color, color])
            assert mesh.depth_write is DepthMode.DISABLED
            assert vars(patch).keys() == state.keys()
            assert np.array_equal(patch._segment3d, ring)


def test_planar_bar_preserves_solid_outline_and_skips_empty_fill():
    fig, ax = _axes(dpi=144)
    (bar,) = ax.bar([1], [3], color="red", edgecolor="black", linewidth=1.5)
    ax.bar([2], [0], edgecolor="none")
    (quad,) = compile_figure(fig).scene.visuals
    assert isinstance(quad, SurfaceQuadVisual)
    assert np.array_equal(quad.positions[0], bar._segment3d[:4])
    assert np.array_equal(quad.edge_rgba8[0], [0, 0, 0, 255])
    assert quad.widths_px[0] == pytest.approx(3)


@pytest.mark.parametrize("style", [dict(linestyle="--"), dict(alpha=0.5), dict(hatch="/")])
def test_planar_bar_refuses_unsupported_styles_without_projecting_source(style):
    fig, ax = _axes()
    (bar,) = ax.bar([1], [3], edgecolor="black", **style)
    with pytest.raises(Mplot3DImportError, match="dashed|opaque|hatch"):
        compile_figure(fig)
    assert not hasattr(bar, "_path2d")


@pytest.mark.parametrize("kind", ["clip box", "clipping disabled", "animated", "sketch"])
def test_planar_bar_refuses_unrepresentable_paint(kind):
    from matplotlib.transforms import Bbox

    fig, ax = _axes()
    (bar,) = ax.bar([1], [3])
    if kind == "clip box":
        bar.set_clip_box(Bbox.from_extents(0, 0, 1, 1))
    elif kind == "clipping disabled":
        bar.set_clip_on(False)
    elif kind == "animated":
        bar.set_animated(True)
    else:
        bar.set_sketch_params(1, 1, 1)
    with pytest.raises(Mplot3DImportError, match="clip|animated|sketch"):
        compile_figure(fig)
