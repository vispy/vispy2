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
        ("d", "thin_diamond", 0.0, np.sqrt(2.0)),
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
        ({"marker": "*"}, None),
        ({"marker": "P"}, None),
        ({"marker": "+", "markevery": 2}, None),
        ({"marker": "^", "antialiased": False}, "stroked triangle"),
        # Line alpha also reaches the automatic edge, which Agg blends over the face.
        ({"marker": "o", "alpha": 0.5, "snap": True}, "translucent marker edges"),
        ({"marker": "s", "markeredgecolor": (0, 0, 0, 0.5)}, "translucent marker edges"),
        ({"marker": "^", "markerfacecolor": "none", "snap": True}, "stroked triangle"),
        ({"marker": "s", "markeredgecolor": "black", "markeredgewidth": 2}, None),
        ({"marker": "o", "markerfacecolor": "none", "markeredgewidth": 0}, "paint nothing"),
        ({"marker": "o", "fillstyle": "top"}, "partially filled"),
        ({"marker": "o", "markevery": 0.2}, "display-distance markevery"),
    ],
)
def test_unsupported_line_markers_are_refused(options, match):
    from vispy2.mpl_bridge import SemanticImportError

    if match is None:  # Supported counterpart kept beside its refusals.
        _compile(lambda ax: ax.plot([0, 1], [0, 1], **options))
        return
    with pytest.raises(SemanticImportError, match=match):
        _compile(lambda ax: ax.plot([0, 1], [0, 1], **options))


@pytest.mark.parametrize(
    ("marker", "shape", "extent", "growth"),
    [
        ("o", "disc", 1.0, 1.0),
        ("s", "square", 1.0, 1.0),
        ("D", "diamond", np.sqrt(2), np.sqrt(2)),
        ("d", "thin_diamond", np.sqrt(2), np.sqrt(34) / 3),
    ],
)
def test_hollow_and_edged_line_markers_use_an_inset_stroke(marker, shape, extent, growth):
    """Agg centres the edge; GSP-VIS-008 insets it, so outer extent = size + growth * width."""
    from gsp.protocol import MarkerVisual

    def build(ax):
        ax.plot(
            [0, 1, 2],
            [0, 1, 0],
            marker,
            markersize=10,
            markerfacecolor="none",
            markeredgecolor="tab:blue",
            markeredgewidth=2,
            linestyle="none",
        )

    compiled = _compile(build)
    (visual,) = compiled.scene.visuals
    assert isinstance(visual, MarkerVisual) and visual.shape.value == shape
    np.testing.assert_allclose(visual.sizes, 10 * extent + 2 * growth, rtol=1e-6)
    assert visual.stroke_width == pytest.approx(2.0)  # points at 72 dpi
    np.testing.assert_array_equal(visual.stroke_color, [31, 119, 180, 255])
    np.testing.assert_array_equal(visual.fill_colors[:, 3], 0)  # 'none' face stays empty
    assert any(d.code == "native-marker-edges" for d in compiled.report)


def test_edged_filled_markers_keep_face_and_scale_stroke_with_dpi():
    def build(ax):
        ax.plot(
            [0, 1],
            [0, 1],
            "s",
            markersize=8,
            markerfacecolor="red",
            markeredgecolor="black",
            markeredgewidth=1.5,
        )

    (visual,) = _compile(build, dpi=144).scene.visuals
    np.testing.assert_array_equal(visual.fill_colors, [[255, 0, 0, 255]] * 2)
    np.testing.assert_array_equal(visual.stroke_color, [0, 0, 0, 255])
    np.testing.assert_allclose(visual.sizes, (8 + 1.5) * 2, rtol=1e-6)  # px at 144 dpi
    assert visual.stroke_width == pytest.approx(3.0)


def test_stem_plot_with_hollow_diamond_markers_compiles():
    """The upstream stem_plot second figure: markerfmt='D', facecolor 'none'."""
    from gsp.protocol import MarkerVisual

    x = np.linspace(0.1, 2 * np.pi, 41)

    def build(ax):
        markerline, _, _ = ax.stem(x, np.exp(np.sin(x)), linefmt="grey", markerfmt="D", bottom=1.1)
        markerline.set_markerfacecolor("none")

    markers = [v for v in _compile(build).scene.visuals if isinstance(v, MarkerVisual)]
    assert len(markers) == 1 and markers[0].positions.shape[0] == 41
    assert markers[0].stroke_width > 0 and markers[0].shape.value == "diamond"


def test_masked_and_nonfinite_scatter_points_are_skipped_keeping_property_order():
    from matplotlib import colormaps
    from matplotlib.colors import Normalize

    x = np.array([0.0, 1.0, 2.0, np.nan, 4.0, 5.0])
    sizes = np.ma.masked_where(x < 1.5, np.array([10.0, 20, 30, 40, 50, 60]) ** 2)
    compiled = _compile(
        lambda ax: ax.scatter(x, x, s=sizes, c=np.arange(6.0), marker="^", linewidths=0)
    )
    (visual,) = compiled.scene.visuals
    # Matplotlib drops masked rows (x < 1.5) and the nonfinite row, but colours
    # and sizes stay indexed by the original point index.
    np.testing.assert_array_equal(visual.positions[:, 0], [2, 4, 5])
    np.testing.assert_allclose(visual.sizes, [30, 50, 60], rtol=1e-6)
    rgba = colormaps["viridis"](Normalize(2, 5)([2.0, 4.0, 5.0]))
    np.testing.assert_allclose(visual.fill_colors, np.round(rgba * 255), atol=1)


def test_scatter_with_no_finite_point_is_refused():
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match="no finite positions"):
        _compile(lambda ax: ax.scatter(np.ma.masked_all(3), [0, 1, 2]))


def test_thin_diamond_miters_offset_each_authored_edge_by_half_the_linewidth():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge.extraction import _line, _scatter

    ax = Figure().subplots()
    (line,) = ax.plot([0, 1], [1, 0], marker="d", markersize=9, markeredgewidth=2)
    scatter = ax.scatter([0, 1], [1, 0], marker="d", s=[81, 64], linewidths=[2, 1])
    scatter.set_joinstyle("miter")
    reasons, line_data = _line(line, ax)
    assert not reasons
    reasons, scatter_data = _scatter(scatter, ax)
    assert not reasons
    assert line_data["marker"] == scatter_data["marker"] == "thin_diamond"
    assert line_data["marker_stroke_width"] == 0  # same-colour edge folded into the shape
    np.testing.assert_allclose(line_data["marker_sizes"], scatter_data["sizes"][0])

    # Compare perpendicular distances to Matplotlib's edges, independently
    # of the angle formula used by the importer.
    path = scatter.get_paths()[0].vertices[:-1]
    outer_unit = np.array([(0, -0.5), (0.3, 0), (0, 0.5), (-0.3, 0)])
    for size, width, extent in zip([9, 8], [2, 1], np.sqrt(scatter_data["sizes"]), strict=True):
        inner = size * path
        edges = np.roll(inner, -1, axis=0) - inner
        normals = edges[:, [1, 0]] * [1, -1] / np.linalg.norm(edges, axis=1)[:, None]
        offsets = (outer_unit * extent - inner) * normals
        np.testing.assert_allclose(offsets.sum(axis=1), width / 2, atol=1e-12)


@pytest.mark.parametrize("change", ["ratio", "shift", "crossed", "horizontal", "round"])
def test_thin_diamond_near_misses_are_refused(change):
    from matplotlib.path import Path
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        scatter = ax.scatter([0], [1], marker="d", linewidths=1 if change == "round" else 0)
        source = scatter.get_paths()[0]
        vertices = source.vertices.copy()
        if change == "ratio":
            vertices[:, 0] *= 1.0001
        elif change == "shift":
            vertices[:, 1] += 0.0001
        elif change == "crossed":
            vertices[[1, 2]] = vertices[[2, 1]]
        elif change == "horizontal":
            vertices = vertices[:, ::-1]
        scatter.set_paths([Path(vertices, source.codes)])

    reason = "round-joined" if change == "round" else "no exact existing native"
    with pytest.raises(SemanticImportError, match=reason):
        _compile(build)


def test_thin_diamond_native_vertical_and_horizontal_diameters():
    import io

    from matplotlib.figure import Figure
    from PIL import Image
    from vispy2.mpl_native import FigureCanvasNative

    dvz = pytest.importorskip("datoviz")
    if not hasattr(dvz, "dvz_symbol_builtin_supported"):
        pytest.skip("requires native symbol capability query")
    fig = Figure(figsize=(4, 3), dpi=100)
    ax = fig.subplots()
    ax.set_axis_off()
    ax.plot([0.5], [0.5], "d", markersize=36, markeredgewidth=0, color="red")
    canvas = FigureCanvasNative(fig)
    try:
        png = canvas.capture_png_bytes()
    finally:
        canvas.close()
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    y, x = np.where((rgb[:, :, 0] > 170) & (rgb[:, :, 1] < 120) & (rgb[:, :, 2] < 120))
    diameter = 36 * np.sqrt(2) * rgb.shape[1] / (4 * 72)
    assert np.ptp(y) + 1 == pytest.approx(diameter, abs=4)
    assert np.ptp(x) + 1 == pytest.approx(0.6 * diameter, abs=4)


def test_disc_scatter_edges_follow_masked_rows_and_artist_order():
    from gsp.protocol import MarkerShape, MarkerVisual, PathVisual

    def build(ax):
        ax.plot([0, 3], [0, 1], zorder=1)
        ax.scatter(
            np.ma.array([1, 2, 1, 3], mask=[False, True, False, False]),
            [0, 1, 0, np.nan],
            s=[100, 25, 64, 36],
            c=["red", "green", "blue", "cyan"],
            edgecolors=["black", "yellow", "black", "red"],
            linewidths=[2, 9, 2, 0],
            zorder=2,
        )
        ax.plot([0, 3], [1, 0], zorder=3)

    compiled = _compile(build, dpi=144)
    before, discs, after = compiled.scene.visuals
    assert isinstance(before, PathVisual) and isinstance(after, PathVisual)
    assert [a.z_order for a in compiled.scene.attachments] == [0, 1, 2]
    assert isinstance(discs, MarkerVisual) and discs.shape is MarkerShape.DISC
    np.testing.assert_array_equal(discs.positions, [[1, 0], [1, 0]])
    np.testing.assert_array_equal(discs.fill_colors, [[255, 0, 0, 255], [0, 0, 255, 255]])
    np.testing.assert_array_equal(discs.stroke_color, [0, 0, 0, 255])
    np.testing.assert_allclose(discs.sizes, [24, 20])
    assert discs.stroke_width == 4
    assert any(d.code == "native-marker-edges" for d in compiled.report)


def test_disc_scatter_colorbar_preserves_scalar_fill_and_constant_outline():
    from gsp.protocol import MarkerVisual, ScalarColorDomain, ScalarColorSlot
    from gsp.protocol.color_mapping import map_scalar_values

    held = {}

    def build(ax):
        ax.set_xscale("log")
        points = ax.scatter(
            [1, 10, 100], [3, 2, 1], c=[1, 4, 8], cmap="plasma", edgecolors="k", linewidths=1.5
        )
        points.set_clim(0, 10)
        ax.figure.colorbar(points, ax=ax)
        held["points"] = points

    compiled = _compile(build)
    (visual,) = compiled.scene.visuals
    assert isinstance(visual, MarkerVisual) and visual.fill_colors is None
    encoding = visual.fill_color_encoding
    assert encoding.slot is ScalarColorSlot.FILL and encoding.domain is ScalarColorDomain.ITEM
    np.testing.assert_array_equal(encoding.values, [1, 4, 8])
    np.testing.assert_array_equal(visual.positions[:, 0], [1, 10, 100])
    np.testing.assert_array_equal(visual.stroke_color, [0, 0, 0, 255])
    assert visual.stroke_width == 1.5
    (scale,) = compiled.scene.color_scales
    (guide,) = compiled.scene.colorbar_guides
    assert guide.linked_visual_ids == (visual.id,)
    assert encoding.color_scale_id == scale.id
    assert (scale.normalize.vmin, scale.normalize.vmax) == (0, 10)
    expected = held["points"].to_rgba(encoding.values, bytes=True)
    np.testing.assert_allclose(map_scalar_values(encoding.values, scale) * 255, expected, atol=1)


def test_disc_scatter_legend_retains_face_and_edge():
    def build(ax):
        ax.scatter([0], [1], c="red", s=100, edgecolors="blue", linewidths=2, label="A")
        ax.legend(loc="upper left", markerscale=1.5)

    compiled = _compile(build, dpi=144)
    (entry,) = compiled.scene.legend_guides[0].entries
    assert entry.linked_visual_ids == (compiled.scene.visuals[0].id,)
    marker = entry.handle.marker
    assert marker.face_rgba == (1, 0, 0, 1)
    assert marker.edge_rgba == (0, 0, 1, 1)
    assert marker.size_px == pytest.approx((15 + 2) * 2)
    assert marker.edge_width_px == pytest.approx(4)


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"marker": "s"}, "non-disc scatter"),
        ({"edgecolors": ["red", "black"]}, "uniform colour and width"),
        ({"linewidths": [2, 0]}, "uniform colour and width"),
        ({"linewidths": [2, 1]}, "uniform colour and width"),
        ({"marker": "s", "edgecolors": (0, 0, 0, 0.5)}, "finite and opaque"),
        ({"linestyles": "--"}, "dashed edge stroke"),
        ({"transform": "axes"}, "offsets are not in data coordinates"),
    ],
)
def test_incompatible_scatter_outlines_are_refused(kwargs, reason):
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        options = {"facecolors": "blue", "edgecolors": "black", **kwargs}
        if "transform" in options:
            options["transform"] = ax.transAxes
        ax.scatter([0, 1], [1, 0], **options)

    with pytest.raises(SemanticImportError, match=reason):
        _compile(build)


def test_disc_scatter_retained_fill_changes_keep_stroke_style_fixed():
    from gsp.retained import prepare_retained_2d_update

    def scene(face, width):
        return _compile(
            lambda ax: ax.scatter([1], [1], c=face, edgecolors="black", linewidths=width)
        ).scene

    old = scene("red", 2)
    updated = prepare_retained_2d_update(old, scene("blue", 2))
    np.testing.assert_array_equal(updated.visuals[0].fill_colors, [[0, 0, 255, 255]])
    with pytest.raises(ValueError, match="stroke_width"):
        prepare_retained_2d_update(old, scene("red", 3))


def test_matplotlib_disc_scatter_reference_restores_centered_width_and_diameter():
    import matplotlib.pyplot as plt
    from vispy2.session import require_session

    compiled = _compile(
        lambda ax: ax.scatter([1, 2], [1, 2], s=[100, 64], c="red", edgecolors="k", linewidths=2)
    )
    with require_session("matplotlib", extra="matplotlib") as session:
        figure = session.render(compiled.scene).figure
        try:
            collections = figure.axes[0].collections
            assert len(collections) == 2
            for collection, diameter in zip(collections, [10, 8], strict=True):
                np.testing.assert_allclose(collection.get_facecolors(), [[1, 0, 0, 1]])
                np.testing.assert_allclose(collection.get_edgecolors(), [[0, 0, 0, 1]])
                scale = figure.dpi / 72
                assert np.sqrt(collection.get_sizes()[0]) * scale == pytest.approx(diameter)
                assert collection.get_linewidths()[0] * scale == pytest.approx(2)
        finally:
            plt.close(figure)


def test_disc_scatter_refuses_masked_colorbar_rows():
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        colors = np.ma.array([1.0, 2.0, 3.0], mask=[False, True, False])
        points = ax.scatter([0, 1, 2], [0, 1, 2], c=colors, edgecolors="k")
        ax.figure.colorbar(points, ax=ax)

    with pytest.raises(SemanticImportError, match="masked colour-mapped values"):
        _compile(build)


def test_unfilled_line_markers_keep_selected_anchors_and_clear_centres():
    (visual,) = _compile(
        lambda ax: ax.plot(
            [0, 1, 2, 3], [0, np.nan, 2, 3], "o", fillstyle="none", markevery=[3, 1, 0]
        )
    ).scene.visuals
    np.testing.assert_array_equal(visual.positions, [[3, 3], [0, 0]])
    assert np.all(visual.fill_colors[:, 3] == 0)
    assert visual.stroke_width == 1


def test_two_tone_faces_and_edges_paint_together_at_each_anchor():
    from matplotlib.markers import MarkerStyle

    (visual,) = _compile(
        lambda ax: ax.plot(
            [0, 1],
            [2, 3],
            marker=MarkerStyle("o", "left").rotated(deg=90),
            linestyle="none",
            markerfacecolor="red",
            markerfacecoloralt="blue",
            markeredgecolor="black",
        )
    ).scene.visuals
    np.testing.assert_array_equal(visual.positions, [[0, 2], [1, 3]])
    np.testing.assert_array_equal(visual.fill_colors, [[255, 0, 0, 255]] * 2)
    np.testing.assert_array_equal(visual.stroke_color, [0, 0, 0, 255])
    assert visual.symbol.alternate_rgba == (0, 0, 255, 255)
    # The left half turned a quarter counter-clockwise: red is at the bottom.
    assert visual.symbol.split == "left" and visual.angle == pytest.approx(np.pi / 2)


@pytest.mark.parametrize("kind", ["line", "scatter"])
def test_round_caps_have_fixed_radius_and_keep_data_positions(kind):
    from matplotlib.markers import MarkerStyle

    def draw(ax):
        if kind == "line":
            ax.plot(
                [1],
                [2],
                marker=MarkerStyle("_", capstyle="round"),
                linestyle="none",
                markersize=10,
                markeredgewidth=2,
                alpha=0.5,
            )
        else:
            ax.scatter([1], [2], marker="_", s=100, linewidths=2, capstyle="round", alpha=0.5)

    (visual,) = _compile(draw, dpi=144).scene.visuals
    assert np.all(visual.positions == [1, 2])
    assert visual.symbol.kind == "spokes" and visual.symbol.cap == "round"
    ends = np.abs(visual.symbol.vertices) * visual.sizes + visual.stroke_width / 2
    np.testing.assert_allclose(ends, [[12, 2]] * 2)
    assert visual.stroke_color[3] == 128


def test_unclosed_outline_template_keeps_masked_color_cycle():
    marker = [[-1, -1], [1, -1], [1, 1], [-1, -1]]
    (visual,) = _compile(
        lambda ax: ax.scatter(
            [0, np.nan, 2], [0, 1, 2], marker=marker, c=["red", "green", "blue"], s=81
        )
    ).scene.visuals
    assert visual.symbol.kind == "open_polygon"
    np.testing.assert_array_equal(visual.positions, [[0, 0], [2, 2]])
    np.testing.assert_array_equal(visual.fill_colors[:, :3], [[255, 0, 0], [0, 0, 255]])
    np.testing.assert_allclose(visual.symbol.vertices, np.asarray(marker) * 0.5)


@pytest.mark.parametrize("marker", [(5, 1), (6, 2)])
def test_polygon_and_retraced_spoke_symbols_keep_masked_color_cycle(marker):
    (visual,) = _compile(
        lambda ax: ax.scatter(
            [0, np.nan, 2], [0, 1, 2], marker=marker, c=["red", "green", "blue"], s=81
        )
    ).scene.visuals
    np.testing.assert_array_equal(visual.positions, [[0, 0], [2, 2]])
    np.testing.assert_array_equal(visual.fill_colors[:, :3], [[255, 0, 0], [0, 0, 255]])
    assert visual.symbol.edge_matches_face


def test_translucent_point_marker_uses_half_size_disc_with_centered_edge():
    (visual,) = _compile(
        lambda ax: ax.plot([1], [2], ".", markersize=10, markeredgewidth=1, alpha=0.5),
        dpi=144,
    ).scene.visuals
    np.testing.assert_array_equal(visual.nominal_sizes_px, [10])
    assert visual.style.stroke_width_px == 2
    assert visual.edge_rgba8[0, 3] == visual.face_rgba8[0, 3] == 128


@pytest.mark.parametrize("dpi", [72, 144])
def test_pixel_marker_ignores_point_size_and_stroke(dpi):
    compiled = _compile(
        lambda ax: ax.plot([0, 1], [0, 1], ",", markersize=12, markeredgewidth=2), dpi=dpi
    )
    (visual,) = compiled.scene.visuals
    assert visual.shape.value == "square" and visual.stroke_width == 0
    np.testing.assert_allclose(visual.sizes, [1, 1])


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_color_packing_matches_rounding_and_leaves_snapshot_untouched(dtype):
    from vispy2.mpl_bridge.visual_compiler import _pack_marker_colors

    colors = np.random.default_rng(42).uniform(-0.2, 1.2, (32771, 4)).astype(dtype)[::-1]
    colors[-1] = [0.5, 1.5 / 255, 2.5 / 255, 1]
    colors.flags.writeable = False
    expected = np.rint(np.clip(colors, 0, 1) * 255).astype(np.uint8)
    np.testing.assert_array_equal(_pack_marker_colors(colors), expected)


def test_scatter_aligned_styles_detach_and_refresh():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure(dpi=72)
    dots = fig.subplots().scatter([0, 1], [1, 0], c=["red", "blue"], s=[9, 16], linewidths=0)
    (first,) = compile_figure(fig).scene.visuals
    dots.set_facecolors(["green", "red"])
    dots.get_sizes()[0] = 25
    dots.set_offsets([[1, 0], [0, 1]])
    (second,) = compile_figure(fig).scene.visuals
    np.testing.assert_array_equal(first.colors[:, 0], [255, 0])
    np.testing.assert_array_equal(second.colors[:, 0], [0, 255])
    np.testing.assert_array_equal(first.sizes, [3, 4])
    np.testing.assert_array_equal(second.sizes, [5, 4])
