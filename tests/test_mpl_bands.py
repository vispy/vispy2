"""Opaque fill_between bands: exact monotone decomposition, gaps and refusals."""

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
        ({"alpha": 0.4}, "transparent"),
        ({"edgecolor": "black", "linewidth": 1}, "edge"),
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
