"""Hexbin and other collections repeating one convex polygon at DATA offsets."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")

HEXAGON = [(0.5, -0.5), (0.5, 0.5), (0, 1), (-0.5, 0.5), (-0.5, -0.5), (0, -1)]
ADJACENT = [(0, 0), (1, 0), (0.5, 1.5)]


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    artist = build(ax)
    return compile_figure(figure), artist


def _points(n=3000):
    rng = np.random.default_rng(2)
    x = rng.standard_normal(n)
    return x, 2 + 3 * x + 4 * rng.standard_normal(n)


def _collection(ax, verts=HEXAGON, offsets=ADJACENT, **options):
    from matplotlib.collections import PolyCollection
    from matplotlib.transforms import AffineDeltaTransform

    options = {"facecolors": "r", "edgecolors": "k", "linewidths": 1} | options
    options.setdefault("offset_transform", AffineDeltaTransform(ax.transData))
    collection = PolyCollection([verts], offsets=offsets, **options)
    ax.set(xlim=(-2, 4), ylim=(-2, 4))
    return ax.add_collection(collection)


def _refuse(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)


@pytest.mark.parametrize("bins", [None, "log"])
def test_hexbin_colorbar_shares_one_scale_between_faces_and_edges(bins):
    from gsp.protocol import PathVisual, PrimitiveVisual, StrokeCap, StrokeJoin
    from gsp.protocol.color_mapping import inspect_scalar_color, map_scalar_values

    def build(ax):
        artist = ax.hexbin(*_points(), gridsize=50, bins=bins, cmap="inferno")
        ax.figure.colorbar(artist, label="counts")
        return artist

    compiled, artist = _compile(build)
    scene = compiled.scene
    fill, edges = scene.visuals
    assert isinstance(fill, PrimitiveVisual) and isinstance(edges, PathVisual)
    counts = np.asarray(artist.get_array())
    # LogNorm masks empty bins: Matplotlib paints neither their face nor their edge.
    shown = np.flatnonzero(counts > 0) if bins == "log" else np.arange(len(counts))
    ring = artist.get_paths()[0].vertices[:-1]
    cells = artist.get_offsets()[shown][:, None] + ring
    fan = [0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5]
    np.testing.assert_array_equal(fill.positions, cells[:, fan].reshape(-1, 2))
    np.testing.assert_array_equal(edges.positions, cells[:, [*range(6), 0]].reshape(-1, 2))
    assert edges.path_lengths == (7,) * len(shown)
    assert edges.cap is StrokeCap.ROUND and edges.join is StrokeJoin.ROUND

    (scale,), (guide,) = scene.color_scales, scene.colorbar_guides
    assert fill.color_encoding.color_scale_id == edges.color_encoding.color_scale_id
    assert guide.color_scale_id == scale.id == fill.color_encoding.color_scale_id
    assert fill.id in guide.linked_visual_ids
    np.testing.assert_array_equal(fill.color_encoding.values, np.repeat(counts[shown], 12))
    np.testing.assert_array_equal(edges.color_encoding.values, counts[shown])
    np.testing.assert_allclose(
        map_scalar_values(edges.color_encoding.values, scale),
        artist.to_rgba(counts[shown]),
        atol=1 / 255,
    )
    result = inspect_scalar_color(fill, {scale.id: scale}, index=4 * 7 + 3)
    assert (result.item_kind, result.item_id) == ("cell", shown[7])
    assert result.source_value == counts[shown[7]]


def test_two_panels_with_linear_and_log_hexbins_keep_separate_scales():
    from gsp.protocol import LinearNormalize, LogNormalize
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(9, 4))
    x, y = _points()
    for ax, bins in zip(figure.subplots(ncols=2, sharey=True), (None, "log")):
        artist = ax.hexbin(x, y, gridsize=20, bins=bins)
        ax.set(xlim=(x.min(), x.max()), ylim=(y.min(), y.max()))
        figure.colorbar(artist, ax=ax, label="counts")
    scene = compile_figure(figure).scene
    assert [type(s.normalize) for s in scene.color_scales] == [LinearNormalize, LogNormalize]
    used = [v.color_encoding.color_scale_id for v in scene.visuals]
    assert used == [s.id for s in scene.color_scales for _ in range(2)]


def test_visible_bad_bins_and_reduced_values_stay_linked():
    import matplotlib

    cmap = matplotlib.colormaps["viridis"].with_extremes(bad="gray")

    def build(ax):
        artist = ax.hexbin(*_points(), gridsize=12, bins="log", cmap=cmap)
        ax.figure.colorbar(artist)
        return artist

    compiled, artist = _compile(build)
    fill, edges = compiled.scene.visuals
    assert len(edges.path_lengths) == len(artist.get_offsets())
    assert np.any(fill.color_encoding.values == 0)

    def reduced(ax):
        x, y = _points()
        artist = ax.hexbin(x, y, C=x - y, gridsize=12, reduce_C_function=np.mean, mincnt=2)
        ax.figure.colorbar(artist)
        return artist

    compiled, artist = _compile(reduced)
    np.testing.assert_array_equal(
        compiled.scene.visuals[1].color_encoding.values, artist.get_array()
    )


def test_hexbin_without_colorbar_keeps_resolved_face_and_edge_colours():
    compiled, artist = _compile(lambda ax: ax.hexbin(*_points(), gridsize=12))
    fill, edges = compiled.scene.visuals
    rgba8 = np.rint(artist.to_rgba(artist.get_array()) * 255)
    np.testing.assert_array_equal(fill.colors, np.repeat(rgba8, 12, axis=0))
    np.testing.assert_array_equal(edges.colors, rgba8)
    assert any(d.code == "native-triangles" for d in compiled.report)


def test_constant_edges_stay_independent_and_outline_transparent_bins():
    def build(ax):
        artist = ax.hexbin(*_points(), gridsize=12, bins="log", edgecolors="red", linewidths=2)
        ax.figure.colorbar(artist)
        return artist

    compiled, artist = _compile(build)
    fill, edges = compiled.scene.visuals
    assert edges.color_encoding is None
    assert edges.widths == pytest.approx(2 * artist.figure.dpi / 72)
    np.testing.assert_array_equal(edges.colors, [[255, 0, 0, 255]] * len(artist.get_offsets()))
    assert len(fill.positions) == 12 * np.count_nonzero(artist.get_array())


def test_unstroked_translucent_overlapping_polygons_keep_offset_order():
    triangle = [(0, 0), (1, 0), (0, 1)]
    offsets = [(0, 0), (0.25, 0), (0.5, 0)]
    compiled, _ = _compile(
        lambda ax: _collection(
            ax, triangle, offsets, facecolors=["r", "g", "b"], edgecolors="none", alpha=0.5
        )
    )
    (fill,) = compiled.scene.visuals
    expected = np.asarray(offsets)[:, None] + triangle
    np.testing.assert_array_equal(fill.positions, expected.reshape(-1, 2))
    np.testing.assert_array_equal(fill.colors[::3, 3], [128] * 3)
    np.testing.assert_array_equal(np.argmax(fill.colors[::3, :3], axis=1), [0, 1, 2])


@pytest.mark.parametrize(
    ("options", "match"),
    [
        (dict(offsets=[(0, 0), (0.9, 0)]), "disjoint"),
        (dict(offsets=[(0, 0), (0, 0)]), "disjoint"),
        (dict(offsets=[(0, 0)] * 200), "disjoint"),
        (dict(offsets=[(0, 0), (np.nan, 0)]), "nonfinite polygon offsets"),
        (dict(verts=[(0, 0), (1, 0), (0.2, 0.2), (0, 1)]), "convex"),
        (dict(verts=[(0, 1), (0.6, -0.8), (-1, 0.3), (1, 0.3), (-0.6, -0.8)]), "convex"),
        (dict(verts=[(0, 0), (1, 0), (2, 0)]), "convex"),
        (dict(closed=False), "closed"),
        (dict(linestyles="--"), "dashed"),
        (dict(linewidths=[1, 2]), "one finite positive width"),
        (dict(joinstyle="miter"), "round joins"),
        (dict(antialiaseds=False), "antialiased"),
        (dict(edgecolors=(0, 0, 0, 0.5)), "opaque"),
        (dict(edgecolors=["k", "none"]), "opaque"),
        (dict(alpha=0.5), "opaque"),
        (dict(hatch="/"), "hatch"),
        (dict(sizes=[4]), "scaled polygon"),
        (dict(facecolors="none"), "unfilled"),
    ],
)
def test_offset_polygon_refusals(options, match):
    _refuse(lambda ax: _collection(ax, **options), match)


def test_offsets_must_use_the_axes_data_transform():
    from matplotlib.transforms import AffineDeltaTransform

    def foreign(ax):
        return _collection(ax, offset_transform=AffineDeltaTransform(ax.transAxes))

    _refuse(foreign, "offsets are not in data coordinates")
    _refuse(lambda ax: _collection(ax, offset_transform=ax.transData), "offsets are unsupported")


def test_far_offsets_are_refused_at_float32_precision():
    def build(ax):
        artist = _collection(ax, offsets=np.add(ADJACENT, 1e9))
        ax.set(xlim=(1e9 - 2, 1e9 + 4), ylim=(1e9 - 2, 1e9 + 4))
        return artist

    _refuse(build, "float32 precision")


def test_offset_polygon_triangle_budget(monkeypatch):
    from vispy2.mpl_bridge import _repeated_polygons

    monkeypatch.setattr(_repeated_polygons, "MAX_TRIANGLES", 11)
    _refuse(_collection, "more than 11 triangles")


@pytest.mark.parametrize(
    ("options", "match"),
    [
        (dict(marginals=True), "not in data coordinates"),
        (dict(alpha=0.5), "opaque"),
        (dict(xscale="log"), "log axis"),
    ],
)
def test_unsupported_hexbin_variants(options, match):
    x, y = _points()
    _refuse(lambda ax: ax.hexbin(np.exp(x), y, gridsize=12, **options), match)


def test_disjointness_matches_pairwise_separation():
    from vispy2.mpl_bridge._repeated_polygons import _disjoint

    rng = np.random.default_rng(0)
    ring = np.array([(0, 0), (2, 0.5), (1.5, 2), (0.2, 1)])
    sides = np.roll(ring, -1, axis=0) - ring
    normals = np.stack([sides[:, 1], -sides[:, 0]], axis=1)
    extents = np.ptp(ring @ normals.T, axis=0)
    outcomes = set()
    for _ in range(300):
        offsets = rng.uniform(-6, 6, (6, 2))
        i, j = np.triu_indices(6, 1)
        gaps = np.abs((offsets[i] - offsets[j]) @ normals.T) >= extents
        expected = bool(np.all(np.any(gaps, axis=1)))
        outcomes.add(expected)
        assert _disjoint(ring, offsets) is expected
    assert outcomes == {True, False}


def _lattice_polygon(sides):
    """A strictly convex integer polygon, so its vertices are exact in float32."""
    x, y = np.mgrid[1:200, 0:200].reshape(2, -1)
    primitive = np.gcd(x, y) == 1
    steps = np.stack([x[primitive], y[primitive]], axis=1)
    steps = steps[np.argsort(np.sum(steps**2, axis=1), kind="stable")][: sides // 4]
    steps = steps[np.argsort(np.arctan2(steps[:, 1], steps[:, 0]))]
    turns = [steps @ np.array([[c, s], [-s, c]]) for c, s in ((1, 0), (0, 1), (-1, 0), (0, -1))]
    ring = np.cumsum(np.concatenate(turns), axis=0)
    return (ring - ring.min(axis=0)).astype(float)


@pytest.mark.parametrize("count", [1, 2])
def test_many_sided_stroked_polygon_uses_bounded_memory(count):
    import tracemalloc

    ring = _lattice_polygon(16_384)
    width, height = ring.max(axis=0)

    def build(ax):
        artist = _collection(ax, ring, [(i * width, 0) for i in range(count)])
        ax.set(xlim=(0, count * width), ylim=(0, height))
        return artist

    tracemalloc.start()
    try:
        compiled, _ = _compile(build)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert compiled.scene.visuals[1].path_lengths == (16_385,) * count
    assert peak < 2**27  # Projecting every vertex on every side at once takes 2 GiB.


def test_chunked_projection_keeps_disjointness(monkeypatch):
    from vispy2.mpl_bridge import _repeated_polygons

    ring = _lattice_polygon(64)
    width = ring[:, 0].max()
    for budget in (1, 200, 2**20):
        monkeypatch.setattr(_repeated_polygons, "MAX_PROJECTED", budget)
        assert _repeated_polygons._disjoint(ring, np.array([(0, 0), (width, 0)]))
        assert not _repeated_polygons._disjoint(ring, np.array([(0, 0), (0.99 * width, 0)]))
