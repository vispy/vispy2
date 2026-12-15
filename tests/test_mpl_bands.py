"""Solid fill_between bands, verified simple rings, gaps and refusals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    artists = build(figure.subplots())
    return compile_figure(figure), artists


def _membership(paths, triangles, bounds, n=220):
    """Compare Matplotlib's own path containment with the emitted triangles."""
    from matplotlib.path import Path

    (x0, x1), (y0, y1) = bounds
    gx, gy = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    points = np.c_[gx.ravel(), gy.ravel()]
    source = np.zeros(len(points), bool)
    for path in paths:
        source |= path.contains_points(points)
    ours = np.zeros(len(points), bool)
    for tri in np.asarray(triangles).reshape(-1, 3, 2):
        u, v = tri[1] - tri[0], tri[2] - tri[0]
        if u[0] * v[1] - u[1] * v[0] != 0:
            ours |= Path(np.r_[tri, tri[:1]], closed=True).contains_points(points)
    return int(np.count_nonzero(source != ours))


@pytest.mark.parametrize("seed", range(5))
def test_random_crossing_bands_match_source_containment(seed):
    rng = np.random.default_rng(seed)
    x = np.sort(rng.uniform(0, 10, 30))
    compiled, band = _compile(
        lambda ax: ax.fill_between(x, rng.normal(0, 1, 30), rng.normal(0, 1, 30))
    )
    (visual,) = compiled.scene.visuals
    assert visual.topology.value == "triangle_list"
    assert _membership(band.get_paths(), visual.positions, ((0, 10), (-3, 3))) == 0
    assert any(d.code == "native-bands" for d in compiled.report)


def test_steps_where_gaps_interpolation_and_betweenx():
    x = np.linspace(0, 4, 9)
    y = np.sin(x * 2)
    y[4] = np.nan  # Finite gap: two separate regions.
    for build, bounds in (
        (lambda ax: ax.fill_between(x, y, 0, step="mid"), ((-0.5, 4.5), (-1.5, 1.5))),
        (
            lambda ax: ax.fill_between(x, np.cos(x), 0, where=np.cos(x) > 0, interpolate=True),
            ((-0.5, 4.5), (-1.5, 1.5)),
        ),
        (lambda ax: ax.fill_betweenx(x, np.cos(x), np.sin(x)), ((-1.5, 1.5), (-0.5, 4.5))),
    ):
        compiled, band = _compile(build)
        (visual,) = compiled.scene.visuals
        assert len(band.get_paths()) >= 1
        assert _membership(band.get_paths(), visual.positions, bounds) == 0


def test_vertex_count_depends_on_breakpoints_not_values():
    x = np.linspace(0, 1, 6)
    first, _ = _compile(lambda ax: ax.fill_between(x, x, 0))
    second, _ = _compile(lambda ax: ax.fill_between(x, -x, x**2))  # Crossing at x=0 only.
    assert len(first.scene.visuals[0].positions) == len(second.scene.visuals[0].positions) == 30


def test_stackplot_layers_keep_order_and_colours():
    from gsp.protocol import PrimitiveVisual

    x = np.arange(5)
    compiled, _ = _compile(
        lambda ax: ax.stackplot(x, [1, 2, 1, 2, 1], [2, 1, 2, 1, 2], colors=["red", "blue"])
    )
    layers = compiled.scene.visuals
    assert [type(v) for v in layers] == [PrimitiveVisual, PrimitiveVisual]
    assert tuple(layers[0].colors[0]) == (255, 0, 0, 255)
    assert tuple(layers[1].colors[0]) == (0, 0, 255, 255)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"edgecolor": "black", "linewidth": -1}, "edge"),
        ({"hatch": "//"}, "hatch"),
    ],
)
def test_unsupported_band_styles_are_refused(kwargs, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(lambda ax: ax.fill_between([0, 1, 2], [0, 1, 0], **kwargs))


def test_non_band_polygons_are_rejected_by_the_decomposition():
    from vispy2.mpl_bridge.bands import triangulate_band

    spiral = np.array([[0, 0], [4, 0], [4, 4], [1, 4], [1, 1], [3, 1], [3, 3], [2, 3], [2, 2]])
    assert triangulate_band(spiral, 0) is None and triangulate_band(spiral, 1) is None
    assert triangulate_band(np.array([[0, 0], [1, 1], [np.nan, 0]]), 0) is None


@pytest.mark.parametrize("vertical", [False, True])
def test_nonmonotone_regions_keep_coverage_alpha_and_path_order(vertical):
    from vispy2.mpl_bridge.bands import band_area, triangulate_band
    from vispy2.mpl_bridge.patches import signed_area

    # Both chains double back. Each ring is simple, and the two separate
    # paths overlap, so the second paint must still blend over the first.
    t = np.array([0, 5, 4, 8])
    a, b = np.array([9, 4, 6, 1]), np.array([10, 8, 11, 2])

    def build(ax):
        fill = ax.fill_betweenx if vertical else ax.fill_between
        return fill(
            np.r_[t, np.nan, t[::-1]],
            np.r_[a, np.nan, a[::-1] + 0.125],
            np.r_[b, np.nan, b[::-1] + 0.125],
            facecolor=[(1, 0, 0, 0.4), (0, 0, 1, 0.8)],
        )

    compiled, band = _compile(build)
    (visual,) = compiled.scene.visuals
    assert len(band.get_paths()) == 2
    bounds = ((-0.123, 8.31), (0.32, 11.47))
    for path, vertices, colors, rgba in zip(
        band.get_paths(),
        np.split(visual.positions, 2),
        np.split(visual.colors, 2),
        [(255, 0, 0, 102), (0, 0, 255, 204)],
        strict=True,
    ):
        ring = path.vertices[:-1]
        assert all(triangulate_band(ring, dim) is None for dim in (0, 1))
        assert _membership([path], vertices, bounds[::-1] if vertical else bounds) == 0
        assert band_area(vertices) == pytest.approx(abs(signed_area(ring)))
        np.testing.assert_array_equal(np.unique(vertices, axis=0), np.unique(ring, axis=0))
        np.testing.assert_array_equal(colors, np.tile(rgba, (len(vertices), 1)))


@pytest.mark.parametrize("vertical", [False, True])
@pytest.mark.parametrize("coincident", [False, True])
def test_isolated_where_sample_has_no_ink_and_does_not_shift_colours(vertical, coincident):
    from vispy2.mpl_bridge.bands import band_area

    def build(ax):
        fill = ax.fill_betweenx if vertical else ax.fill_between
        return fill(
            np.arange(7),
            [1, 1, 1, 0 if coincident else 2, 1, 1, 1],
            where=[True, True, False, True, False, True, True],
            facecolor=["red", "green", "blue"],
            alpha=0.5,
        )

    compiled, band = _compile(build)
    (visual,) = compiled.scene.visuals
    assert len(band.get_paths()) == 3
    assert band_area(visual.positions) == pytest.approx(2)
    single = visual.positions[6:-6]
    assert band_area(single) == 0
    np.testing.assert_array_equal(
        np.unique(single, axis=0), np.unique(band.get_paths()[1].vertices, axis=0)
    )
    np.testing.assert_array_equal(visual.colors[[0, -1]], [[255, 0, 0, 128], [0, 0, 255, 128]])


@pytest.mark.parametrize("case", ["crossing", "compound", "stroke", "budget", "offsets"])
def test_nonmonotone_bands_fail_closed(case, monkeypatch):
    from matplotlib.path import Path
    from vispy2.mpl_bridge import SemanticImportError, patches

    def build(ax):
        band = ax.fill_between([0, 5, 4, 8], [9, 4, 6, 1], [10, 8, 11, 2], alpha=0.5)
        (path,) = band.get_paths()
        if case == "crossing":
            path.vertices[2, 1] = 9
        elif case == "compound":
            band.get_paths()[0] = Path.make_compound_path(path, path)
        elif case == "stroke":
            band.set_edgecolor("black")
            band.set_linestyle("--")
        elif case == "budget":
            monkeypatch.setattr(patches, "MAX_VERTICES", 7)
        else:
            band.set_offsets([[0, 0], [0, 0]])
        return band

    reason = {
        "crossing": "self-intersecting",
        "compound": "single closed",
        "stroke": "edge strokes",
        "budget": "exceed 7 vertices",
        "offsets": "band offsets",
    }[case]
    with pytest.raises(SemanticImportError, match=reason):
        _compile(build)


@pytest.mark.parametrize("vertical", [False, True])
def test_interpolated_single_sample_keeps_both_intersections(vertical):
    from vispy2.mpl_bridge.bands import band_area

    def build(ax):
        fill = ax.fill_betweenx if vertical else ax.fill_between
        return fill([0, 1, 3], [-1, 1, -3], where=[False, True, False], interpolate=True)

    compiled, _ = _compile(build)
    (visual,) = compiled.scene.visuals
    assert band_area(visual.positions) == pytest.approx(0.5)
    np.testing.assert_array_equal(np.unique(visual.positions[:, int(vertical)]), [0.5, 1, 1.5])


@pytest.mark.parametrize("vertical", [False, True])
@pytest.mark.parametrize("join", ["round", "miter", "bevel"])
def test_band_outlines_preserve_face_order_source_boundary_and_points(vertical, join):
    from gsp.protocol import PathVisual, PrimitiveVisual

    def build(ax):
        plot = ax.fill_betweenx if vertical else ax.fill_between
        return plot(
            [0, 1, 2, np.nan, 1, 2, 3, np.nan, 2, 3, 4],
            [1, 2, 1, np.nan, 2, 3, 2, np.nan, 1, 2, 1],
            facecolor=[(0, 0, 1, 0.4), "yellow"],
            edgecolor=["red", "none", "black"],
            linewidth=[2, 3, 4],
            joinstyle=join,
        )

    compiled, band = _compile(build)
    a, stroke_a, b, c, stroke_c = compiled.scene.visuals
    assert all(isinstance(v, PrimitiveVisual) for v in [a, b, c])
    assert tuple(a.colors[0]) == tuple(c.colors[0]) == (0, 0, 255, 102)
    assert tuple(b.colors[0]) == (255, 255, 0, 255)
    for index, edge, color, width in [
        (0, stroke_a, [255, 0, 0, 255], 2),
        (2, stroke_c, [0, 0, 0, 255], 4),
    ]:
        assert isinstance(edge, PathVisual)
        assert edge.cap.value == "butt" and edge.join.value == join
        assert edge.widths == pytest.approx(width * band.figure.dpi / 72.0)
        np.testing.assert_array_equal(edge.colors, [color])
        # Every authored corner remains; only the split on the longest edge
        # adds two identical points. Triangulation diagonals are absent.
        xy = band.get_paths()[index].vertices[:-1]
        assert set(map(tuple, edge.positions[1:-1])) == set(map(tuple, xy))
        np.testing.assert_array_equal(edge.positions[0], edge.positions[-1])
        np.testing.assert_allclose(edge.positions[0], (edge.positions[1] + edge.positions[-2]) / 2)
    band.set_edgecolor("white")
    np.testing.assert_array_equal(stroke_a.colors, [[255, 0, 0, 255]])


def test_violin_body_keeps_opaque_edge():
    from gsp.protocol import PathVisual, PrimitiveVisual

    def build(ax):
        body = ax.violinplot([1.0, 2.0, 3.0, 5.0, 8.0], showextrema=False)["bodies"][0]
        body.set_edgecolor("black")
        body.set_linewidth(1.0)
        body.set_alpha(1.0)
        return body

    compiled, body = _compile(build)
    fill, outline = compiled.scene.visuals
    assert isinstance(fill, PrimitiveVisual) and isinstance(outline, PathVisual)
    assert set(map(tuple, outline.positions[1:-1])) == set(
        map(tuple, body.get_paths()[0].vertices[:-1])
    )


@pytest.mark.parametrize(
    "style,reason",
    [
        ({"linestyle": "--"}, "dashed"),
        ({"edgecolor": (0, 0, 0, 0.7), "linestyle": ":"}, "dashed"),
        ({"where": [False, True, False]}, "isolated"),
        ({"snap": True}, "snap"),
        ({"antialiased": False}, "non-antialiased"),
    ],
)
def test_unrepresentable_band_strokes_stay_refused(style, reason):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=reason):
        _compile(
            lambda ax: ax.fill_between([0, 1, 2], [1, 2, 1], **{"edgecolor": "black", **style})
        )


def test_nonlinear_band_midpoint_stays_refused():
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        ax.set_xscale("log")
        return ax.fill_between([1, 2, 3], [1, 2, 1], edgecolor="black")

    with pytest.raises(SemanticImportError, match="FillBetweenPolyCollection on a log axis"):
        _compile(build)
