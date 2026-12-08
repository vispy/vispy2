"""Existing native marker shapes and solid line-and-marker plots."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build, dpi=72):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(dpi=dpi)
    build(figure.subplots())
    return compile_figure(figure)


@pytest.mark.parametrize(
    ("marker", "shape", "angle", "extent"),
    [
        ("s", "square", 0.0, 1.0),
        ("D", "diamond", 0.0, np.sqrt(2.0)),
        ("^", "triangle", 0.0, 1.0),
        ("<", "triangle", np.pi / 2, 1.0),
        ("v", "triangle", np.pi, 1.0),
        (">", "triangle", 3 * np.pi / 2, 1.0),
    ],
)
def test_scatter_shapes_map_exactly_with_point_sized_extent(marker, shape, angle, extent):
    from gsp.protocol import MarkerVisual

    compiled = _compile(
        lambda ax: ax.scatter([0, 1], [0, 1], s=[100, 64], marker=marker, linewidths=0),
        dpi=144,
    )
    (visual,) = compiled.scene.visuals
    assert isinstance(visual, MarkerVisual)
    assert visual.shape.value == shape and visual.stroke_width == 0
    assert visual.angle == pytest.approx(angle)
    np.testing.assert_allclose(visual.sizes, np.array([10, 8]) * extent * 2, rtol=1e-6)
    assert visual.coordinate_space.value == "data"
    assert any(d.code == "native-markers" for d in compiled.report)


def test_scatter_discs_stay_qualified_points():
    from gsp.protocol import PointVisual

    (visual,) = _compile(lambda ax: ax.scatter([0], [0], s=100)).scene.visuals
    assert isinstance(visual, PointVisual)
    np.testing.assert_allclose(visual.sizes, [11])  # 10 pt disc plus 1 pt face-coloured edge


def test_stroked_scatter_shapes_need_exact_mitred_growth():
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match="round-joined"):
        _compile(lambda ax: ax.scatter([0], [0], s=100, marker="s"))

    def mitred(ax):
        ax.scatter([0], [0], s=100, marker="D", linewidths=2).set_joinstyle("miter")

    (visual,) = _compile(mitred).scene.visuals
    np.testing.assert_allclose(visual.sizes, [10 * np.sqrt(2) + 2 * np.sqrt(2)], rtol=1e-6)


def test_line_and_markers_keep_order_gaps_and_mitred_edges():
    from gsp.protocol import MarkerVisual, PathVisual

    y = np.array([0.0, 1.0, np.nan, 2.0, 1.0, np.nan, 3.0])
    compiled = _compile(lambda ax: ax.plot(np.arange(7), y, "s-", markersize=8, color="red"))
    line, markers = compiled.scene.visuals
    assert isinstance(line, PathVisual) and isinstance(markers, MarkerVisual)
    assert markers.id == f"{line.id}:markers"
    assert [a.z_order for a in compiled.scene.attachments] == [0, 1]
    assert line.path_lengths == (2, 2)  # The isolated last sample has no segment.
    np.testing.assert_array_equal(markers.positions[:, 0], [0, 1, 3, 4, 6])
    np.testing.assert_allclose(markers.sizes, 9)  # 8 pt side grown by the 1 pt mitred edge
    np.testing.assert_array_equal(markers.fill_colors, [[255, 0, 0, 255]] * 5)


def test_marker_only_lines_use_points_or_markers():
    from gsp.protocol import MarkerVisual, PointVisual

    discs = _compile(lambda ax: ax.plot([0, 1], [0, 1], "o")).scene.visuals
    assert [type(v) for v in discs] == [PointVisual]
    (diamonds,) = _compile(
        lambda ax: ax.plot([0, 1], [0, 1], "D", markersize=10, markeredgewidth=0)
    ).scene.visuals
    assert isinstance(diamonds, MarkerVisual)
    np.testing.assert_allclose(diamonds.sizes, 10 * np.sqrt(2), rtol=1e-6)
    (triangles,) = _compile(
        lambda ax: ax.plot([0, 1], [0, 1], "v", markeredgewidth=0)
    ).scene.visuals
    assert triangles.shape.value == "triangle" and triangles.angle == pytest.approx(np.pi)


def test_markers_interleave_with_other_artists_by_painter_order():
    compiled = _compile(
        lambda ax: (
            ax.plot([0, 1], [0, 1], "s-", zorder=3),
            ax.scatter([0.5], [0.5], marker="^", linewidths=0, zorder=2),
        )
    )
    names = [type(v).__name__ for v in compiled.scene.visuals]
    assert names == ["MarkerVisual", "PathVisual", "MarkerVisual"]


@pytest.mark.parametrize(
    ("options", "match"),
    [
        ({"marker": "*"}, "no exact existing native"),
        ({"marker": "P"}, "no exact existing native"),
        ({"marker": "d"}, "no exact existing native"),
        ({"marker": "+"}, "unfilled"),
        ({"marker": "^"}, "stroked triangle"),
        ({"marker": "s", "markeredgecolor": "black"}, "edge colour differs"),
        ({"marker": "o", "markerfacecolor": "none"}, "transparent"),
        ({"marker": "o", "alpha": 0.5}, "transparent"),
        ({"marker": "o", "fillstyle": "top"}, "partially filled"),
        ({"marker": "o", "markevery": 2}, "markevery"),
    ],
)
def test_unsupported_line_markers_are_refused(options, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(lambda ax: ax.plot([0, 1], [0, 1], **options))
