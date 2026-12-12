"""ARCH-POLAR-1 P7: Matplotlib PolarAxes as a GSP polar projected view (CPU).

Mapping and serialization of the view, transform and ``PolarAxisGuide``; an independent
Matplotlib transform oracle (random angles and radii, offset, direction, origin, log,
symlog and sector variants); CHORD line and DATA bar-arc parity against Matplotlib's own
drawn paths; hidden-radius breaks; immutable source rows; strict named refusals.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")

from gsp.protocol import (  # noqa: E402
    AspectAdjustable,
    AspectPolicy,
    AxisScaleKind,
    CoordinateTransform,
    Interpolation,
    PathVisual,
    PolarAxisGuide,
    PrimitiveVisual,
    StrokeDash,
    TickSpecKind,
    ViewKind,
    view_project,
)
from matplotlib.figure import Figure  # noqa: E402

from vispy2.mpl_bridge import SemanticImportError, compile_figure  # noqa: E402
from vispy2.mpl_bridge import polar as P  # noqa: E402


def _figure(size=(4.8, 4.8), **kwargs):
    figure = Figure(figsize=size, dpi=100)
    return figure, figure.add_subplot(projection="polar", **kwargs)


def _refused(figure, code):
    with pytest.raises(SemanticImportError) as error:
        compile_figure(figure)
    assert code in str(error.value), str(error.value)
    return str(error.value)


def _attachment(scene, visual_id):
    return next(a for a in scene.attachments if a.visual_id == visual_id)


def _codes(compiled):
    return [d.code for d in compiled.report]


def _pre_affine(ax, points):
    """Matplotlib's polar plane before the final affine (scale, shift, projection)."""
    return (ax.transScale + ax.transShift + ax.transProjection).transform(points)


def _display_from_plane(ax, plane):
    """Matplotlib's own final affine (projection affine, wedge, axes) applied to a plane."""
    return (ax.transProjectionAffine + ax.transWedge + ax.transAxes).transform(plane)


def _spiral(ax, **kwargs):
    r = np.linspace(0.05, 1.9, 120)
    return ax.plot(2 * np.pi * r, r, **kwargs)[0]


# ---------------------------------------------------------------------------------------------
# View, transform and guide mapping
# ---------------------------------------------------------------------------------------------


def test_default_polar_axes_become_a_live_projected_view_with_a_polar_guide():
    figure, ax = _figure()
    line = _spiral(ax)
    compiled = compile_figure(figure)
    scene = compiled.scene
    (view,) = scene.views2d
    assert view.kind is ViewKind.VIEW2D_PROJECTED
    assert view.projection == CoordinateTransform.polar()
    assert view.x_range == tuple(ax.get_xlim()) and view.y_range == tuple(ax.get_ylim())
    assert view.aspect_policy is AspectPolicy.EQUAL
    assert view.aspect_adjustable is AspectAdjustable.BOX and view.data_aspect == 1.0
    assert view.y_scale.kind is AxisScaleKind.LINEAR and view.plot_background_rgba is None
    assert compiled.adaptations == ()  # Live registry entry, never transform.producer_static.
    assert scene.axis_guides == ()
    (guide,) = scene.polar_axis_guides
    assert guide.view_id == view.id
    assert guide.theta_ticks.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
    assert guide.r_ticks.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
    assert guide.rlabel_position_rad == pytest.approx(math.radians(22.5), abs=1e-15)
    assert guide.theta_grid_visible and guide.r_grid_visible
    (visual,) = scene.visuals
    assert np.array_equal(visual.positions, line.get_xydata())
    assert _attachment(scene, visual.id).interpolation is Interpolation.CHORD
    assert "native-polar-view" in _codes(compiled)
    from gsp.protocol import polar_guide_required_capabilities, xform_required_capabilities

    assert xform_required_capabilities(scene) == ("transform.polar.v1",)
    assert polar_guide_required_capabilities(scene) == ("guide.polar.v1",)


@pytest.mark.parametrize(
    "setup",
    [
        lambda ax: ax.set_theta_zero_location("N"),
        lambda ax: ax.set_theta_zero_location("W", offset=10),
        lambda ax: ax.set_theta_offset(0.3),
        lambda ax: (ax.set_theta_zero_location("N"), ax.set_theta_direction(-1)),
        lambda ax: ax.set_rorigin(-2.5),
        lambda ax: (ax.set_rmin(1.0), ax.set_rorigin(0.0)),
        lambda ax: (ax.set_thetamin(45), ax.set_thetamax(135)),
        lambda ax: (ax.set_thetamin(0), ax.set_thetamax(225), ax.set_rmin(1), ax.set_rorigin(0)),
    ],
    ids=["north", "west+10", "offset", "compass", "origin", "hole", "sector", "demo-sector"],
)
def test_offset_direction_limits_and_origin_map_to_the_polar_transform(setup):
    figure, ax = _figure()
    _spiral(ax)
    ax.set_rmax(2.0)
    setup(ax)
    view = compile_figure(figure).scene.views2d[0]
    params = view.projection.params
    assert params["theta_offset"] == pytest.approx(ax.get_theta_offset(), abs=0)
    assert params["theta_direction"] == ax.get_theta_direction()
    rmin = ax.get_ylim()[0]
    assert params.get("r_origin", rmin) == ax.get_rorigin()
    assert view.x_range == pytest.approx(ax.get_xlim(), abs=0)
    assert view.y_range == pytest.approx(ax.get_ylim(), abs=0)


@pytest.mark.parametrize("scale", ["log", "symlog"])
def test_radius_scales_map_to_the_view_scale_and_native_automatic_ticks(scale):
    figure, ax = _figure()
    theta = np.linspace(0, 2 * np.pi, 50)
    ax.plot(theta, 10 ** (1 + 2 * theta / (2 * np.pi)))
    ax.set_rscale(scale)
    ax.set_rlim(1, 1000)
    compiled = compile_figure(figure)
    view = compiled.scene.views2d[0]
    guide = compiled.scene.polar_axis_guides[0]
    assert view.y_scale.kind is AxisScaleKind(scale)
    expected = TickSpecKind.AUTO_LOG_V1 if scale == "log" else TickSpecKind.AUTO_SYMLOG_V1
    assert guide.r_ticks.kind is expected and not guide.r_ticks.minor_visible
    assert view.x_scale.kind is AxisScaleKind.LINEAR


def test_explicit_angle_and_radius_ticks_keep_matplotlib_values_and_labels():
    figure, ax = _figure()
    _spiral(ax)
    ax.set_thetagrids([0, 90, 180, 270], labels=["E", "N", "W", "S"])
    ax.set_rgrids([0.5, 1.0, 1.5], labels=["near", "mid", "far"])
    ax.set_rlabel_position(45)
    guide = compile_figure(figure).scene.polar_axis_guides[0]
    assert guide.theta_ticks.kind is TickSpecKind.EXPLICIT
    assert guide.theta_ticks.explicit_values == pytest.approx(
        np.deg2rad([0, 90, 180, 270]), abs=1e-15
    )
    assert guide.theta_ticks.explicit_labels == ("E", "N", "W", "S")
    assert guide.r_ticks.explicit_values == (0.5, 1.0, 1.5)
    assert guide.r_ticks.explicit_labels == ("near", "mid", "far")
    assert guide.rlabel_position_rad == pytest.approx(math.radians(45), abs=1e-15)


def test_fixed_radius_ticks_keep_the_scalar_formatter_labels():
    figure, ax = _figure()
    _spiral(ax)
    ax.set_rmax(2)
    ax.set_rticks([0.5, 1, 1.5, 2])
    ax.set_rlabel_position(-22.5)
    guide = compile_figure(figure).scene.polar_axis_guides[0]
    assert guide.r_ticks.explicit_values == (0.5, 1.0, 1.5, 2.0)
    assert guide.r_ticks.explicit_labels == ("0.5", "1.0", "1.5", "2.0")
    assert guide.rlabel_position_rad == pytest.approx(math.radians(-22.5), abs=1e-15)


def test_grid_spine_and_label_styles_map_to_the_restricted_polar_style():
    figure, ax = _figure()
    _spiral(ax)
    ax.grid(color="tab:green", linestyle="--", linewidth=1.5)
    ax.spines["polar"].set_color("tab:purple")
    ax.spines["polar"].set_linewidth(2.5)
    ax.tick_params(labelsize=12, pad=6)
    style = compile_figure(figure).scene.polar_axis_guides[0].style
    px = 100 / 72
    assert style.grid_width_px == pytest.approx(1.5 * px)
    assert style.grid_rgba == pytest.approx(matplotlib.colors.to_rgba("tab:green"))
    assert isinstance(style.grid_dash, StrokeDash) and style.grid_dash.pattern
    assert style.spine_rgba == pytest.approx(matplotlib.colors.to_rgba("tab:purple"))
    assert style.spine_width_px == pytest.approx(2.5 * px)
    assert style.tick_label_font_size_px == pytest.approx(12 * px)
    assert style.tick_label_padding_px == pytest.approx(6 * px)
    # Defaults stay unset so the adapters apply Matplotlib's polar defaults.
    default = compile_figure(_figure()[0]).scene.polar_axis_guides[0].style
    assert default.grid_rgba is None and default.spine_width_px is None


def test_hidden_spine_grid_and_axis_off():
    figure, ax = _figure()
    _spiral(ax)
    ax.spines["polar"].set_visible(False)
    ax.grid(False)
    guide = compile_figure(figure).scene.polar_axis_guides[0]
    assert guide.style.spine_width_px == 0.0
    assert not guide.theta_grid_visible and not guide.r_grid_visible
    figure, ax = _figure()
    _spiral(ax)
    ax.set_axis_off()
    guide = compile_figure(figure).scene.polar_axis_guides[0]
    assert guide.theta_ticks.kind is TickSpecKind.NONE and guide.r_ticks.kind is TickSpecKind.NONE


def test_polar_guide_and_transform_records_round_trip_through_json():
    figure, ax = _figure()
    _spiral(ax)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_rorigin(-1.0)
    ax.set_thetagrids([0, 90, 180, 270], labels=["N", "E", "S", "W"])
    ax.grid(linestyle=":")
    scene = compile_figure(figure).scene
    guide = scene.polar_axis_guides[0]
    assert PolarAxisGuide.from_dict(json.loads(json.dumps(guide.to_dict()))) == guide
    transform = scene.views2d[0].projection
    assert CoordinateTransform.from_dict(json.loads(json.dumps(transform.to_dict()))) == transform


def test_polar_face_colour_is_refused_instead_of_hiding_data():
    figure = Figure(figsize=(4.8, 4.8), dpi=100)
    ax = figure.add_subplot(projection="polar", facecolor="black")
    _spiral(ax, color="white")
    _refused(figure, P.POLAR_FACE)


# ---------------------------------------------------------------------------------------------
# Independent Matplotlib transform oracle
# ---------------------------------------------------------------------------------------------


def _variant(name, ax):
    if name == "offset-cw":
        ax.set_theta_offset(0.7)
        ax.set_theta_direction(-1)
    elif name == "compass":
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
    elif name == "hole":
        ax.set_rlim(1.0, 5.0)
        ax.set_rorigin(0.0)
    elif name == "negative-origin":
        ax.set_rlim(0.0, 5.0)
        ax.set_rorigin(-4.0)
    elif name == "log":
        ax.set_rscale("log")
        ax.set_rlim(1.0, 1000.0)
    elif name == "log-origin":
        ax.set_rscale("log")
        ax.set_rlim(10.0, 1000.0)
        ax.set_rorigin(1.0)
    elif name == "symlog":
        ax.set_rscale("symlog")
        ax.set_rlim(0.0, 100.0)
    elif name == "sector":
        ax.set_thetamin(30)
        ax.set_thetamax(120)
        ax.set_theta_offset(-0.4)
    elif name == "west+10":
        ax.set_theta_zero_location("W", offset=10)
        ax.set_rorigin(-2.5)


@pytest.mark.parametrize(
    "variant",
    [
        "default",
        "offset-cw",
        "compass",
        "hole",
        "negative-origin",
        "log",
        "log-origin",
        "symlog",
        "sector",
        "west+10",
    ],
)
def test_projected_points_equal_matplotlib_trans_data_before_the_final_affine(variant):
    figure, ax = _figure()
    ax.plot([0.0, 1.0], [1.0, 2.0])
    ax.set_rlim(0.0, 5.0)
    _variant(variant, ax)
    view = compile_figure(figure).scene.views2d[0]
    rng = np.random.default_rng(20261212)
    lo, hi = view.y_range
    if view.y_scale.kind is AxisScaleKind.LOG:
        r = 10 ** rng.uniform(np.log10(lo) - 0.5, np.log10(hi) + 0.5, 10_000)
    else:
        r = rng.uniform(lo - 0.3 * (hi - lo), hi + 0.3 * (hi - lo), 10_000)
    # Unwrapped angles, including negative and past one turn (never wrapped on input).
    theta = rng.uniform(-7.0, 14.0, 10_000)
    points = np.column_stack([theta, r])
    before = points.copy()
    ours = view_project(view, points)
    theirs = _pre_affine(ax, points)
    assert np.array_equal(points, before)
    hidden = np.isnan(theirs).any(axis=1)
    assert np.array_equal(np.isnan(ours).any(axis=1), hidden)
    if variant in ("default", "offset-cw", "compass", "sector"):
        assert hidden.any()  # radii below r_origin = 0 are hidden in both
    scale = float(np.nanmax(np.abs(theirs)))
    np.testing.assert_allclose(ours[~hidden], theirs[~hidden], rtol=1e-9, atol=1e-12 * scale)


def test_matplotlib_final_affine_is_a_similarity_of_the_projected_plane():
    """Offset and direction act before the affine in both: the remaining map is uniform."""
    figure, ax = _figure()
    ax.plot([0.0, 1.0], [1.0, 2.0])
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    view = compile_figure(figure).scene.views2d[0]
    figure.canvas.draw()
    plane = view_project(view, np.array([[0.0, 1.0], [1.0, 1.5], [4.0, 0.5]]))
    display = _display_from_plane(ax, plane)
    via_data = ax.transData.transform([[0.0, 1.0], [1.0, 1.5], [4.0, 0.5]])
    np.testing.assert_allclose(display, via_data, rtol=0, atol=1e-9)
    matrix = (ax.transProjectionAffine + ax.transWedge + ax.transAxes).get_matrix()
    assert matrix[0, 1] == 0 and matrix[1, 0] == 0
    assert matrix[0, 0] == pytest.approx(matrix[1, 1], rel=1e-12)


# ---------------------------------------------------------------------------------------------
# CHORD and DATA parity against Matplotlib's drawn paths
# ---------------------------------------------------------------------------------------------


def _polar_demo():
    figure = Figure(figsize=(5, 8), dpi=100, layout="constrained")
    axs = figure.subplots(2, 1, subplot_kw={"projection": "polar"})
    r = np.arange(0, 2, 0.01)
    theta = 2 * np.pi * r
    for index, ax in enumerate(axs):
        ax.plot(theta, r)
        ax.set_rmax(2)
        ax.set_rlabel_position(-22.5)
        ax.grid(True)
        if index:
            ax.set_rmin(1)
            ax.set_rorigin(0)
            ax.set_thetamin(0)
            ax.set_thetamax(225)
            ax.set_rticks([1, 1.5, 2])
        else:
            ax.set_rticks([0.5, 1, 1.5, 2])
        ax.set_title(["A line plot on a polar axis", "Reduced limits"][index], va="bottom")
    return figure, axs


def test_chord_polar_demo_lines_keep_matplotlib_vertices_within_half_a_pixel():
    figure, axs = _polar_demo()
    sources = [ax.lines[0].get_xydata().copy() for ax in axs]
    compiled = compile_figure(figure)
    figure.canvas.draw()
    scene = compiled.scene
    paths = [v for v in scene.visuals if isinstance(v, PathVisual)]
    assert len(paths) == 2
    for ax, view, path, source in zip(axs, scene.views2d, paths, sources):
        assert _attachment(scene, path.id).interpolation is Interpolation.CHORD
        assert np.array_equal(path.positions, source)  # Original rows, same count.
        assert path.path_lengths == (len(source),)
        line = ax.lines[0]
        tpath, affine = line._get_transformed_path().get_transformed_path_and_affine()
        drawn = affine.transform(tpath.vertices)  # Matplotlib's drawn vertices (display px)
        ours = _display_from_plane(ax, view_project(view, path.positions))
        assert drawn.shape == ours.shape
        hidden = np.isnan(drawn).any(axis=1)
        assert np.array_equal(hidden, np.isnan(ours).any(axis=1))
        error = np.hypot(*(drawn[~hidden] - ours[~hidden]).T)
        assert error.max() <= 0.5, error.max()


def _polar_bar(edge=False):
    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.add_subplot(projection="polar")
    rng = np.random.RandomState(19680801)
    n = 20
    theta = np.linspace(0.0, 2 * np.pi, n, endpoint=False)
    radii = 10 * rng.rand(n)
    width = np.pi / 4 * rng.rand(n)
    colors = matplotlib.colormaps["viridis"](radii / 10.0)
    kwargs = {"edgecolor": "black", "linewidth": 1.0} if edge else {"alpha": 0.5}
    ax.bar(theta, radii, width=width, bottom=0.0, color=colors, **kwargs)
    return figure, ax


def _hausdorff(a, b):
    def directed(p, q):
        # Distance from each point of p to the polyline q.
        q0, q1 = q[:-1], q[1:]
        d = q1 - q0
        length = np.maximum((d**2).sum(axis=1), 1e-30)
        t = np.clip(((p[:, None, :] - q0[None]) * d[None]).sum(axis=2) / length, 0, 1)
        closest = q0[None] + t[..., None] * d[None]
        return np.sqrt(((p[:, None, :] - closest) ** 2).sum(axis=2)).min(axis=1).max()

    return max(directed(a, b), directed(b, a))


def _drawn_patch_outline(patch):
    transform = patch.get_transform()
    tpath = transform.transform_path_non_affine(patch.get_path())
    polygons = tpath.to_polygons(transform.get_affine(), closed_only=False)
    return np.concatenate(polygons)


def _densified(points, step=math.radians(0.05)):
    out = [points[:1]]
    for a, b in zip(points[:-1], points[1:]):
        n = max(1, math.ceil(abs(b[0] - a[0]) / step))
        out.append(
            np.column_stack([np.linspace(a[0], b[0], n + 1), np.linspace(a[1], b[1], n + 1)])[1:]
        )
    return np.concatenate(out)


def test_data_polar_bar_arcs_stay_within_half_a_pixel_of_matplotlib():
    figure, ax = _polar_bar()
    patches = [p for p in ax.patches]
    assert all(P.interpolation_steps(p) == 100 for p in patches)
    compiled = compile_figure(figure)
    figure.canvas.draw()
    scene = compiled.scene
    view = scene.views2d[0]
    fills = [v for v in scene.visuals if isinstance(v, PrimitiveVisual)]
    assert len(fills) == len(patches)  # one single-colour fill per bar, in painter order
    orders = [_attachment(scene, v.id).z_order for v in fills]
    assert orders == sorted(orders)
    worst = 0.0
    for patch, fill in zip(patches, fills):
        assert _attachment(scene, fill.id).interpolation is Interpolation.CHORD
        x0, y0 = patch.get_xy()
        corners = np.array(
            [
                (x0, y0),
                (x0 + patch.get_width(), y0),
                (x0 + patch.get_width(), y0 + patch.get_height()),
                (x0, y0 + patch.get_height()),
            ]
        )
        positions = np.asarray(fill.positions)
        # Every fill vertex stays in DATA on the bar's own (theta, r) rectangle.
        assert np.all(np.isin(positions[:, 1], corners[[0, 3], 1]))
        assert positions[:, 0].min() >= x0 - 1e-15
        assert positions[:, 0].max() <= x0 + patch.get_width() + 1e-15
        assert len(np.unique(fill.colors, axis=0)) == 1 and fill.colors[0, 3] == 128
        # Boundary of the drawn fill (chords between projected vertices), display px.
        thetas = np.unique(positions[:, 0])
        outer = np.column_stack([thetas, np.full(len(thetas), corners[2, 1])])
        inner = np.column_stack([thetas[::-1], np.full(len(thetas), corners[0, 1])])
        boundary = np.concatenate([outer, inner, outer[:1]])
        ours = _display_from_plane(ax, view_project(view, boundary))
        theirs = _drawn_patch_outline(patch)
        worst = max(worst, _hausdorff(ours, theirs))
    assert worst <= 0.5, worst


def test_data_bar_edges_attach_data_interpolation_and_follow_matplotlib_arcs():
    figure, ax = _polar_bar(edge=True)
    compiled = compile_figure(figure)
    figure.canvas.draw()
    scene = compiled.scene
    view = scene.views2d[0]
    edges = [v for v in scene.visuals if isinstance(v, PathVisual)]
    assert len(edges) == len(ax.patches)
    worst = 0.0
    for patch, edge in zip(ax.patches, edges):
        assert _attachment(scene, edge.id).interpolation is Interpolation.DATA
        assert len(edge.positions) == 5  # the DATA corner loop; adapters curve it
        # DATA interpolation: straight in (theta, f_r(r)), then projected.
        curve = _densified(np.asarray(edge.positions))
        ours = _display_from_plane(ax, view_project(view, curve))
        worst = max(worst, _hausdorff(ours, _drawn_patch_outline(patch)))
    assert worst <= 0.5, worst
    assert "native-polar-interpolation" in _codes(compiled)


def test_interpolated_line_paths_attach_data_interpolation():
    figure, ax = _figure()
    line = _spiral(ax)
    line.get_path()._interpolation_steps = 50
    scene = compile_figure(figure).scene
    assert scene.attachments[0].interpolation is Interpolation.DATA


def test_hidden_radius_points_stay_in_the_rows_and_break_the_line_like_matplotlib():
    figure, ax = _figure()
    theta = np.linspace(0, 2 * np.pi, 200)
    r = np.sin(2 * theta)  # negative half below r_origin = 0
    ax.plot(theta, r)
    ax.set_rlim(0, 1.0)
    compiled = compile_figure(figure)
    figure.canvas.draw()
    view = compiled.scene.views2d[0]
    (path,) = compiled.scene.visuals
    assert np.array_equal(path.positions, np.column_stack([theta, r]))
    assert path.path_lengths == (200,)
    ours = view_project(view, path.positions)
    tpath, affine = ax.lines[0]._get_transformed_path().get_transformed_path_and_affine()
    theirs = affine.transform(tpath.vertices)
    hidden = np.isnan(ours).any(axis=1)
    assert hidden.sum() > 50
    assert np.array_equal(hidden, np.isnan(theirs).any(axis=1))
    runs = np.diff(np.r_[0, (~hidden).astype(int), 0])
    assert (runs == 1).sum() == 2  # two visible lobes: the run breaks at hidden points


def test_compile_keeps_source_arrays_immutable_and_detached():
    figure, ax = _figure()
    line = _spiral(ax)
    scatter = ax.scatter([0.3, 2.0], [1.0, 1.5], s=40, edgecolors="none")
    ax.bar([1.0], [1.2], width=0.5)
    before = (line.get_xydata().copy(), scatter.get_offsets().copy(), ax.patches[0].get_xy())
    scene = compile_figure(figure).scene
    assert np.array_equal(line.get_xydata(), before[0])
    assert np.array_equal(scatter.get_offsets(), before[1])
    assert ax.patches[0].get_xy() == before[2]
    for visual in scene.visuals:
        positions = np.asarray(visual.positions)
        assert not positions.flags.writeable
        assert not np.shares_memory(positions, line.get_xydata())


# ---------------------------------------------------------------------------------------------
# Paint order, text and scatter
# ---------------------------------------------------------------------------------------------


def test_translucent_polar_bars_keep_source_paint_order_one_visual_per_bar():
    from vispy2.mpl_bridge.paint_order import scene_needs_paint_order

    figure, ax = _polar_bar()
    _spiral(ax, color="black")
    compiled = compile_figure(figure)
    scene = compiled.scene
    orders = [a.z_order for a in scene.attachments]
    assert orders == sorted(orders)
    assert isinstance(scene.visuals[-1], PathVisual)  # the line drawn last, above the bars
    assert scene_needs_paint_order(scene)
    assert "native-polar-grid-order" in _codes(compiled)


def test_hidden_polar_grids_do_not_report_a_painter_order_difference():
    figure, ax = _polar_bar()
    ax.grid(False)
    assert "native-polar-grid-order" not in _codes(compile_figure(figure))


def test_polar_grid_order_report_uses_the_visible_component():
    figure, ax = _figure()
    _spiral(ax)
    ax.xaxis.set_zorder(0)
    ax.yaxis.set_zorder(3)
    ax.xaxis.grid(False)
    ax.yaxis.grid(True)
    assert "native-polar-grid-order" in _codes(compile_figure(figure))


def test_polar_text_and_scatter_keep_data_positions():
    figure, ax = _figure()
    ax.scatter([0.5, 2.0], [1.0, 0.5], s=30, color="red", edgecolors="none")
    ax.text(1.0, 0.8, "label")
    ax.set_rmax(2.0)
    scene = compile_figure(figure).scene
    kinds = {type(v).__name__: v for v in scene.visuals}
    assert np.array_equal(kinds["PointVisual"].positions, [[0.5, 1.0], [2.0, 0.5]])
    assert np.array_equal(kinds["TextVisual"].positions, [[1.0, 0.8]])


def test_nonpolar_figures_compile_as_before():
    figure = Figure(figsize=(4, 3), dpi=100)
    ax = figure.add_subplot()
    ax.plot([0, 1], [1, 2])
    scene = compile_figure(figure).scene
    assert scene.views2d[0].kind is ViewKind.VIEW2D_LINEAR
    assert scene.polar_axis_guides == () and scene.axis_guides


# ---------------------------------------------------------------------------------------------
# Strict named refusals
# ---------------------------------------------------------------------------------------------


def test_reversed_radius_is_refused_by_name():
    figure, ax = _figure()
    _spiral(ax)
    ax.set_rlim(2, 0)
    _refused(figure, P.POLAR_R_REVERSED)


def test_nonlinear_angle_scale_is_refused_by_name():
    from matplotlib.scale import LogScale

    figure, ax = _figure()
    _spiral(ax)
    with pytest.raises(NotImplementedError):
        ax.set_xscale("log")  # Matplotlib's public API refuses it too.
    ax.xaxis._scale = LogScale(ax.xaxis)
    _refused(figure, P.POLAR_THETA_SCALE)


def test_unsupported_radius_scale_is_refused_by_name():
    figure, ax = _figure()
    ax.plot([0.5, 1.0], [0.2, 0.8])
    ax.set_rscale("asinh")  # Matplotlib itself refuses logit on a radial axis.
    _refused(figure, P.POLAR_R_SCALE)


def test_twin_axes_on_a_polar_axes_are_refused_by_name():
    figure, ax = _figure()
    _spiral(ax)
    with pytest.raises(ValueError):
        ax.twinx()  # Matplotlib's public API refuses it (polar overrides get_data_ratio).
    # Matplotlib cannot even lay out a forced twin of a polar axes ("box" adjustable), so the
    # importer's link check is exercised directly on the injected grouping.
    twin = figure.add_axes(ax.get_position(), projection="polar")
    ax._twinned_axes.join(ax, twin)
    reasons = P.polar_link_reasons(figure)
    assert reasons and all(P.POLAR_TWIN in reason for reason in reasons), reasons


def test_shared_polar_axes_are_refused_by_name():
    figure = Figure(figsize=(6, 3), dpi=100)
    axs = figure.subplots(1, 2, subplot_kw={"projection": "polar"}, sharey=True)
    for ax in axs:
        _spiral(ax)
    _refused(figure, P.POLAR_SHARED)


def test_inset_axes_on_a_polar_axes_are_refused_by_name():
    figure, ax = _figure()
    _spiral(ax)
    ax.inset_axes([0.0, 0.0, 0.2, 0.2])
    _refused(figure, P.POLAR_TWIN)


def test_axisartist_polar_helpers_stay_refused_as_parasite_axes():
    from matplotlib.projections import PolarAxes
    from matplotlib.transforms import Affine2D
    from mpl_toolkits.axisartist import GridHelperCurveLinear, HostAxes

    transform = Affine2D().scale(np.pi / 180.0, 1.0) + PolarAxes.PolarTransform()
    figure = Figure(figsize=(4, 4), dpi=100)
    host = figure.add_subplot(axes_class=HostAxes, grid_helper=GridHelperCurveLinear(transform))
    parasite = host.get_aux_axes(transform)
    parasite.plot(np.linspace(0, 90, 10), np.linspace(1, 5, 10))
    _refused(figure, "mpl.axes.parasite.unsupported")


@pytest.mark.parametrize(
    "family",
    ["fill", "imshow", "errorbar", "pathpatch", "annotation-arrow"],
)
def test_artist_families_outside_the_polar_profile_are_refused_by_name(family):
    figure, ax = _figure()
    if family == "fill":
        ax.fill([0, 1, 2], [0.5, 1.0, 0.5])
    elif family == "imshow":
        ax.imshow(np.zeros((2, 2)))
        ax.set_rlim(0.0, 2.0)  # imshow flips the radius limits; restore them.
    elif family == "errorbar":
        ax.errorbar([0.5, 1.0], [1.0, 1.5], yerr=0.1)
    elif family == "pathpatch":
        from matplotlib.patches import PathPatch
        from matplotlib.path import Path

        ax.add_patch(PathPatch(Path([(0, 0.5), (1, 0.5), (1, 1), (0, 0.5)])))
    else:
        ax.annotate("x", xy=(0.5, 0.5), xytext=(1.0, 1.0), arrowprops={})
    code = P.POLAR_FAMILY if family != "annotation-arrow" else "annotation arrow"
    _refused(figure, code)


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        (lambda ax: (ax.set_rmin(0.5), ax.set_rorigin(1.0)), P.POLAR_LIMITS),
        (lambda ax: (ax.bar([0.5], [1.0], bottom=-1.0), ax.set_rlim(0, 2)), P.POLAR_FAMILY),
        (lambda ax: ax.text(0.0, 5.0, "outside"), P.POLAR_CLIP),
        (lambda ax: ax.lines[0].set_clip_on(False), P.POLAR_CLIP),
        (lambda ax: ax.xaxis.grid(True, color="red"), P.POLAR_GUIDE),
        (lambda ax: ax.tick_params(axis="x", tick1On=True), P.POLAR_GUIDE),
        (lambda ax: ax.tick_params(axis="y", labelcolor="red"), P.POLAR_GUIDE),
        (lambda ax: ax.set_xlabel("theta"), "axis labels on a polar axes"),
    ],
    ids=[
        "origin-above-rmin",
        "bar-below-origin",
        "text-outside",
        "unclipped",
        "split-grid-style",
        "tick-marks",
        "label-colour",
        "axis-label",
    ],
)
def test_polar_profile_limits_are_refused_by_name(setup, code):
    figure, ax = _figure()
    _spiral(ax)
    ax.set_rmax(2.0)
    setup(ax)
    _refused(figure, code)
