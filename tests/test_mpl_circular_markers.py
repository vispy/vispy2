"""Exact centred circular marker paths retain their authored diameter."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build, dpi=72):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(dpi=dpi)
    build(figure.subplots())
    return compile_figure(figure)


@pytest.mark.parametrize("dpi", [72, 144])
@pytest.mark.parametrize("edge", ["red", "black", "none"])
def test_line_points_keep_half_diameter_and_centred_edges(dpi, edge):
    def build(ax):
        ax.plot(
            [1, 2, np.nan, 3],
            [3, 2, 1, 0],
            marker=".",
            markersize=12,
            markerfacecolor="red",
            markeredgecolor=edge,
            markeredgewidth=2,
        )

    compiled = _compile(build, dpi)
    line, points = compiled.scene.visuals
    np.testing.assert_array_equal(points.positions, [[1, 3], [2, 2], [3, 0]])
    colors = points.fill_colors if edge == "black" else points.colors
    np.testing.assert_array_equal(colors, [[255, 0, 0, 255]] * 3)
    np.testing.assert_allclose(points.sizes, (6 if edge == "none" else 8) * dpi / 72)
    assert [a.z_order for a in compiled.scene.attachments] == [0, 1]
    if edge == "black":
        assert points.stroke_width == 2 * dpi / 72
        np.testing.assert_array_equal(points.stroke_color, [0, 0, 0, 255])
    assert line.id + ":markers" == points.id


def test_scatter_points_keep_sizes_masked_rows_colors_and_painter_order():
    def build(ax):
        ax.plot([0, 1], [1, 0], zorder=1)
        ax.scatter(
            np.ma.array([1, 2, 1, 3], mask=[False, True, False, False]),
            [0, 1, 0, np.nan],
            marker=".",
            s=[144, 64, 100, 36],
            c=["red", "green", "blue", "cyan"],
            linewidths=0,
            zorder=2,
        )
        ax.plot([0, 1], [0, 1], zorder=3)

    compiled = _compile(build, dpi=144)
    _, points, _ = compiled.scene.visuals
    np.testing.assert_array_equal(points.positions, [[1, 0], [1, 0]])
    np.testing.assert_allclose(points.sizes, [12, 10])
    np.testing.assert_array_equal(points.colors, [[255, 0, 0, 255], [0, 0, 255, 255]])
    assert [a.z_order for a in compiled.scene.attachments] == [0, 1, 2]


@pytest.mark.parametrize("radius", [0.125, 0.25, 0.5, 2])
def test_custom_circle_path_scale_is_preserved(radius):
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _marker_geometry

    unit = Path.unit_circle()
    assert _marker_geometry(Path(unit.vertices * radius, unit.codes)) == (None, 0, 2 * radius)


@pytest.mark.parametrize("change", ["shift", "ellipse", "codes", "reverse", "zero", "nonfinite"])
@pytest.mark.parametrize("radius", [1e-100, 0.25, 1e100])
def test_near_circular_paths_remain_refused(change, radius):
    from matplotlib.path import Path
    from vispy2.mpl_bridge.extraction import _marker_geometry

    unit = Path.unit_circle()
    vertices, codes = unit.vertices.copy(), unit.codes.copy()
    if change == "shift":
        vertices[:, 0] += 1e-6
    elif change == "ellipse":
        vertices[:, 0] *= 1.000001
    elif change == "codes":
        codes[1] = Path.LINETO
    elif change == "reverse":
        vertices = vertices[::-1]
    elif change == "zero":
        vertices[:] = 0
    elif change == "nonfinite":
        vertices[1, 0] = np.inf
    assert isinstance(_marker_geometry(Path(vertices * radius, codes)), str)


@pytest.mark.parametrize("kind", ["line", "scatter"])
@pytest.mark.parametrize("scale", [1e-200, 1e-46, 1e39, 1e200])
def test_unrepresentable_circle_sizes_are_refused(kind, scale):
    from matplotlib.markers import MarkerStyle
    from matplotlib.transforms import Affine2D
    from vispy2.mpl_bridge import SemanticImportError

    marker = MarkerStyle("o", transform=Affine2D().scale(scale))

    def build(ax):
        if kind == "line":
            ax.plot([0], [0], marker=marker, markersize=1, markeredgewidth=0)
        else:
            ax.scatter([0], [0], marker=marker, s=1, linewidths=0)

    with pytest.raises(SemanticImportError, match="marker painted extent is not representable"):
        _compile(build)


@pytest.mark.parametrize("kind", ["line", "scatter"])
def test_point_translucent_edges_remain_refused(kind):
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        if kind == "line":
            ax.plot([0, 1], [1, 0], marker=".", alpha=0.5)
        else:
            ax.scatter([0, 1], [1, 0], marker=".", alpha=0.5)

    with pytest.raises(SemanticImportError, match="translucent marker"):
        _compile(build)


def test_point_diameter_survives_resize_without_becoming_data_sized():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(4, 3), dpi=144)
    figure.subplots().plot([0, 1], [0, 1], ".", markersize=12, markeredgewidth=0)
    before = compile_figure(figure).scene.visuals[0]
    figure.set_size_inches(8, 6)
    after = compile_figure(figure).scene.visuals[0]
    np.testing.assert_array_equal(before.positions, after.positions)
    np.testing.assert_allclose(before.sizes, [12, 12])
    np.testing.assert_array_equal(before.sizes, after.sizes)


@pytest.mark.parametrize(("extent", "dpi"), [(1e38, 1000), (1e-44, 1)])
def test_marker_size_range_checks_dpi_before_float32_conversion(extent, dpi):
    from vispy2.mpl_bridge.extraction import _marker_areas

    assert not isinstance(_marker_areas(extent, 72), str)
    assert "positive finite pixel size" in _marker_areas(extent, dpi)
