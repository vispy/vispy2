"""Filled contours preserve holes, empty intervals, mapping and native fill semantics."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _build(z=None, **options):
    from matplotlib.figure import Figure

    f = Figure()
    ax = f.subplots()
    x = np.linspace(-2, 2, 31)
    X, Y = np.meshgrid(x, x)
    cs = ax.contourf(X, Y, X**2 + Y**2 if z is None else z(X, Y), **options)
    f.canvas.draw()
    return f, cs


def _snapshot(f):
    from vispy2.mpl_bridge.extraction import extract_figure

    return next(a for ax in extract_figure(f).axes for a in ax.artists if a.kind == "contour-fill")


def _contains(triangles, point):
    t = triangles.reshape(-1, 3, 2)
    a, b = np.roll(t, -1, axis=1) - t, np.asarray(point) - t
    cross = a[:, :, 0] * b[:, :, 1] - a[:, :, 1] * b[:, :, 0]
    return bool(np.any(np.all(cross >= -1e-12, axis=1)))


def test_annular_interval_preserves_hole_and_source_area():
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_bridge.patches import signed_area
    from vispy2.mpl_bridge.bands import band_area
    from matplotlib.path import Path

    f, cs = _build(levels=[1, 2])
    a = _snapshot(f)
    assert a.eligible
    assert not _contains(a.positions, (0, 0))
    assert _contains(a.positions, (1.2, 0))
    path = cs.get_paths()[0]
    starts = np.flatnonzero(path.codes == Path.MOVETO)
    rings = [
        path.vertices[start : stop - 1]
        for start, stop in zip(starts, [*starts[1:], len(path.codes)])
    ]
    assert len(rings) == 2
    assert band_area(a.positions) == pytest.approx(abs(sum(map(signed_area, rings))))
    c = compile_figure(f)
    assert len(c.scene.visuals) == 1
    assert any(d.code == "native-filled-contours" for d in c.report)


def test_empty_levels_extensions_values_and_rgba_remain_aligned():
    f, cs = _build(levels=[-5, -4, 1, 2, 9, 10], extend="both", cmap="viridis")
    a = _snapshot(f)
    assert a.eligible
    np.testing.assert_array_equal(a.contour_boundaries, cs._levels)
    np.testing.assert_array_equal(a.contour_values, cs.cvalues)
    assert len(a.contour_interval_lengths) == len(cs.get_paths())
    assert a.contour_interval_lengths[0] == 0
    assert a.contour_interval_lengths[1] == 0
    assert a.contour_interval_lengths[-1] == 0
    start = 0
    for length, color in zip(a.contour_interval_lengths, cs.get_facecolor()):
        np.testing.assert_array_equal(a.colors[start : start + length], np.tile(color, (length, 1)))
        start += length
    assert start == len(a.positions)
    assert not a.contour_boundaries.flags.writeable


@pytest.mark.parametrize("corner_mask", [False, True])
def test_masked_center_remains_unpainted(corner_mask):
    def z(X, Y):
        return np.ma.array(X + Y, mask=(X**2 + Y**2 < 0.4))

    f, _ = _build(z, levels=[-5, 5], corner_mask=corner_mask)
    a = _snapshot(f)
    assert a.eligible
    assert not _contains(a.positions, (0, 0))
    assert _contains(a.positions, (1, 1))


def test_triangulated_contours_with_masked_triangle():
    from matplotlib.figure import Figure
    from matplotlib.tri import Triangulation
    from vispy2.mpl_bridge import compile_figure

    f = Figure()
    ax = f.subplots()
    tri = Triangulation(
        [0, 1, 1, 0], [0, 0, 1, 1], triangles=[[0, 1, 2], [0, 2, 3]], mask=[False, True]
    )
    ax.tricontourf(tri, [0, 1, 2, 1], levels=[-1, 3])
    a = _snapshot(f)
    assert a.eligible
    assert _contains(a.positions, (0.8, 0.2))
    assert not _contains(a.positions, (0.2, 0.8))
    assert len(compile_figure(f).scene.visuals) == 1


@pytest.mark.parametrize(
    "options,reason",
    [
        ({"antialiased": True}, "antialiased filled contours"),
        ({"alpha": 0.5}, "transparent filled contours"),
        ({"hatches": ["/"]}, "hatch"),
    ],
)
def test_unsupported_paint_semantics_fail_closed(options, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    f, _ = _build(levels=[1, 2], **options)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(f)


@pytest.mark.parametrize("spacing", ["uniform", "proportional"])
def test_colorbar_preserves_holes_and_empty_band_ordinals(spacing):
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol.color_mapping import guide_plan, inspect_scalar_color

    f, cs = _build(levels=[-3, -2, 1, 2, 3.8, 9, 10], cmap="PuBu_r")
    bar = f.colorbar(cs, spacing=spacing)
    bar.ax.invert_yaxis()
    scene = compile_figure(f).scene
    (bands,) = scene.contour_bands
    (guide,) = scene.colorbar_guides
    (visual,) = scene.visuals
    np.testing.assert_array_equal(bands.edges, cs.levels)
    np.testing.assert_array_equal(bands.representatives, cs.cvalues)
    assert guide.inverted and guide.body.bands_id == bands.id
    plan = guide_plan(scene.color_scales[0], guide, bands=bands)
    np.testing.assert_allclose(
        plan.edges, np.linspace(0, 1, 7) if spacing == "uniform" else (cs.levels + 3) / 13
    )
    np.testing.assert_allclose(plan.colors / 255, cs.get_facecolor(), atol=1 / 255)
    enc = visual.color_encoding
    assert enc.bands_id == bands.id
    assert set(enc.band_ordinals) == {1, 2, 3, 4}
    assert not _contains(visual.positions.reshape(-1, 3, 2)[enc.band_ordinals == 2], (0, 0))
    hit = inspect_scalar_color(
        visual, {scene.color_scales[0].id: scene.color_scales[0]}, index=0, bands={bands.id: bands}
    )
    assert hit.source_value is None and hit.band_ordinal == 1


@pytest.mark.parametrize("clip", [True, False])
def test_boundary_norm_keeps_source_endpoint_semantics(clip):
    from matplotlib.figure import Figure
    from matplotlib.colors import BoundaryNorm
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol.color_mapping import map_scalar_values

    f = Figure()
    ax = f.subplots()
    values = np.array([[-1.0, 0.0, 1.0], [2.0, 4.0, 5.0]])
    image = ax.imshow(
        values, cmap="RdBu_r", norm=BoundaryNorm([0, 1, 4], 256, clip=clip), interpolation="nearest"
    )
    f.colorbar(image, spacing="proportional")
    scene = compile_figure(f).scene
    (scale,) = scene.color_scales
    assert scene.colorbar_guides[0].body.kind.value == "bins"
    np.testing.assert_array_equal(scale.normalize.indices, [0, 255])
    np.testing.assert_allclose(
        map_scalar_values(values, scale), image.to_rgba(values), atol=1 / 255
    )


@pytest.mark.parametrize("origin", ["upper", "lower"])
def test_source_origin_is_preserved_in_resolved_interval_geometry(origin):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    f = Figure()
    ax = f.subplots()
    cs = ax.contourf([[0, 0, 0], [1, 1, 1], [2, 2, 2]], levels=[-1, 0.5], origin=origin)
    a = _snapshot(f)
    assert a.eligible
    source = cs.get_paths()[0].vertices
    np.testing.assert_array_equal(a.positions.min(axis=0), source.min(axis=0))
    np.testing.assert_array_equal(a.positions.max(axis=0), source.max(axis=0))
    assert _contains(a.positions, (1.5, 2.4 if origin == "upper" else 0.6))
    assert len(compile_figure(f).scene.visuals) == 1


def test_float32_collapse_of_hole_is_refused():
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _contour_filled

    f, cs = _build(levels=[1, 2])
    outer = np.array([[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]], dtype=float)
    # The hole is valid in float64 but its x coordinates all round to 2 in float32.
    hole = np.array([[2, 1], [2, 3], [2 + 1e-8, 3], [2 + 1e-8, 1], [2, 1]])
    cs.set_paths([Path(np.r_[outer, hole], [1, 2, 2, 2, 79] * 2)])
    reasons, _ = _contour_filled(cs, f.axes[0])
    assert any("float32" in r for r in reasons)


def test_explicit_listed_colors_use_integer_lut_indices():
    f, cs = _build(levels=[0, 1, 2, 3], colors=["red", "green", "blue"], extend="both")
    a = _snapshot(f)
    assert a.eligible
    start = 0
    for n, color in zip(a.contour_interval_lengths, cs.get_facecolor()):
        np.testing.assert_array_equal(a.colors[start : start + n], np.tile(color, (n, 1)))
        start += n


def test_wholly_empty_intervals_have_named_refusal():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    f, _ = _build(levels=[-5, -4])
    with pytest.raises(SemanticImportError, match="filled contour set paints no area"):
        compile_figure(f)


def test_large_interval_has_bounded_tessellation_refusal():
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _contour_filled

    f, cs = _build(levels=[1, 2])
    angle = np.linspace(0, 2 * np.pi, 2050, endpoint=False)
    ring = np.c_[np.cos(angle), np.sin(angle)]
    cs.set_paths([Path(np.r_[ring, ring[:1]], [1] + [2] * 2049 + [79])])
    reasons, _ = _contour_filled(cs, f.axes[0])
    assert reasons == ["filled contour interval exceeds 2048 vertices"]


def test_changed_resolved_face_mapping_is_refused():
    from vispy2.mpl_bridge.extraction import _contour_filled

    f, cs = _build(levels=[1, 2])
    cs.set_facecolor("red")
    reasons, _ = _contour_filled(cs, f.axes[0])
    assert reasons == ["filled contour scalar mapping differs from resolved colours"]


def test_large_offset_cannot_silently_discard_small_disconnected_region():
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _contour_filled

    f, cs = _build(levels=[1, 2])
    large = np.array([[0, 0], [3, 0], [3, 3], [0, 3], [0, 0]])
    small = np.array([[4, 2], [4.5, 2], [4.5, 2.5], [4, 2.5], [4, 2]])
    for offset in [0, 1_000_000]:
        cs.set_paths([Path(np.r_[large, small] + [offset, 0], [1, 2, 2, 2, 79] * 2)])
        reasons, data = _contour_filled(cs, f.axes[0])
        if offset:
            assert reasons == ["filled contour ring cannot be distinguished from a line"]
        else:
            assert not reasons
            assert _contains(data["positions"], (4.25, 2.25))


def test_exact_retraced_zero_level_spurs_keep_winding_and_masked_marker_columns():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    f = Figure()
    ax = f.subplots()
    x, y = np.meshgrid(np.arange(6), np.arange(8))
    ax.contourf(x, y, x * (y - 3.5), levels=[-100, 0, 100])
    # Only the middle column paints any markers.
    ax.plot(np.ma.array(x[:, :3], mask=x[:, :3] != 1), y[:, :3], "ro")
    a = _snapshot(f)
    split = a.contour_interval_lengths[0]
    assert _contains(a.positions[:split], (2, 1))
    assert not _contains(a.positions[:split], (2, 5))
    assert _contains(a.positions[split:], (2, 5))
    result = compile_figure(f)
    assert len(result.scene.visuals) == 2
    assert sum(d.code == "native-invisible" for d in result.report) == 2
    np.testing.assert_array_equal(result.scene.visuals[1].positions[:, 0], np.ones(8))


def test_point_touching_contour_lobes_keep_both_regions():
    from matplotlib.figure import Figure

    f = Figure()
    ax = f.subplots()
    x, y = np.meshgrid(np.arange(6), np.arange(8))
    ax.contourf(x, y, (x - 2) ** 2 - (y - 3) ** 2, levels=[-100, 0])
    a = _snapshot(f)
    assert _contains(a.positions, (2, 1))
    assert _contains(a.positions, (2, 6))
    assert not _contains(a.positions, (4, 3))


def test_self_crossing_contour_with_no_exact_vertex_stays_refused():
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _contour_filled

    f, cs = _build(levels=[1, 2])
    cs.set_paths([Path([[0, 0], [3, 3], [0, 3], [3, 0], [0, 0]], [1, 2, 2, 2, 79])])
    reasons, _ = _contour_filled(cs, f.axes[0])
    assert any("self-intersecting" in reason for reason in reasons)


def test_all_nan_markers_without_explicit_masks_stay_refused():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    f = Figure()
    f.subplots().plot([np.nan, np.nan], [1, 2], "ro")
    with pytest.raises(SemanticImportError, match="no finite marker positions"):
        compile_figure(f)


def test_contour_rounding_can_change_diagonal_without_changing_directed_boundary():
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _contour_filled
    from vispy2.mpl_bridge.patches import fill_triangles

    # A shallow corner reverses after float32 rounding. A fan from vertex 0
    # fails but a different diagonal covers the complete polygon in both spaces.
    ring = np.array([[0, 1.01], [1, 1.21 - 1e-8], [2, 1.41], [2, 3], [0, 3]])
    f, cs = _build(levels=[1, 2])
    cs.set_paths([Path(np.vstack([ring, ring[0]]), [1, 2, 2, 2, 2, 79])])

    def determinants(points):
        tri = points.reshape(-1, 3, 2)
        return np.linalg.det(tri[:, 1:] - tri[:, :1])

    _, fan = fill_triangles([ring])
    assert min(determinants(fan.astype(np.float32).astype(np.float64))) < 0
    reasons, data = _contour_filled(cs, f.axes[0])
    assert not reasons
    vertices = data["positions"]
    assert data["contour_interval_lengths"] == (9,)
    assert set(map(tuple, vertices)) == set(map(tuple, ring))
    for dtype in (np.float32, np.float64):
        areas = determinants(vertices.astype(dtype).astype(float))
        assert np.all(areas > 0)
        edges = ring.astype(dtype).astype(float)
        assert areas.sum() == pytest.approx(
            np.linalg.det(np.stack([edges, np.roll(edges, -1, axis=0)], axis=1)).sum(), abs=1e-12
        )


def test_alternate_contour_faces_refuse_aliases_unknown_points_and_boundary_changes():
    from vispy2.mpl_bridge.extraction import _alternate_contour_faces

    ring = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    source = ring[[0, 1, 2, 0, 2, 3]]
    native = ring[[0, 1, 3, 1, 2, 3]]
    np.testing.assert_array_equal(_alternate_contour_faces([ring], source, native), native)
    assert _alternate_contour_faces([ring], source, native[:3]) is None
    assert _alternate_contour_faces([ring], source, ring[[0, 1, 3, 0, 2, 3]]) is None
    assert _alternate_contour_faces([ring], source, native[::-1]) is None
    assert _alternate_contour_faces([ring], source, native + 1) is None
    assert _alternate_contour_faces([ring, np.array([[1.0 + 1e-9, 1.0]])], source, native) is None
