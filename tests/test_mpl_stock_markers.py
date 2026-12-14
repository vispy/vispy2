"""Centered marker source identity, dimensions, paint and conservative refusals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")
from matplotlib.figure import Figure
from matplotlib.markers import MarkerStyle
from vispy2.mpl_bridge import SemanticImportError, compile_figure
from vispy2.mpl_bridge.paint_order import scene_needs_paint_order
from gsp.protocol import StockMarkerBatchV1, StockMarkerProfile


@pytest.mark.parametrize("key", ["o", "^", "<", "v", ">"])
@pytest.mark.parametrize("dpi", [72, 144])
def test_stock_collection_rows_keep_indices_and_centered_width(key, dpi):
    f = Figure(dpi=dpi)
    a = f.subplots()
    artist = a.scatter(
        np.ma.array([1.0, 2.0, 3.0, 4.0], mask=[0, 1, 0, 0]),
        [1, 2, 3, 4],
        s=[0.0625, 16, 64, 100],
        marker=key,
        c=[0.1, 0.2, 0.3, 0.4],
        alpha=0.5,
        linewidths=2,
    )
    scene = compile_figure(f).scene
    assert scene_needs_paint_order(scene)
    (v,) = scene.visuals
    assert type(v) is StockMarkerBatchV1 and v.source_count == 4
    assert v.style.profile is (
        StockMarkerProfile.DISC if key == "o" else StockMarkerProfile.TRIANGLE_ROUND
    )
    assert v.style.quarter_turns == (0 if key == "o" else "^<v>".index(key))
    assert v.style.stroke_width_px == 2 * dpi / 72
    np.testing.assert_array_equal(v.source_indices, [0, 2, 3])
    np.testing.assert_array_equal(v.nominal_sizes_px, np.array([0.25, 8, 10]) * dpi / 72)
    np.testing.assert_array_equal(v.positions, [[1, 1], [3, 3], [4, 4]])
    artist.update_scalarmappable()
    expected = np.rint(artist.get_facecolors()[[0, 2, 3]] * 255).astype(np.uint8)
    np.testing.assert_array_equal(v.face_rgba8, expected)
    np.testing.assert_array_equal(v.edge_rgba8, expected)
    artist.set_facecolors("red")
    np.testing.assert_array_equal(v.face_rgba8, expected)


@pytest.mark.parametrize("key", ["o", "+", "^", "<", "v", ">"])
@pytest.mark.parametrize("face", ["none", (0.1, 0.2, 0.3, 0.25)])
def test_stock_line_path_and_independent_edge_alpha(key, face):
    f = Figure(dpi=144)
    a = f.subplots()
    a.plot(
        [0, 1, np.nan, 2],
        [0, 1, 2, 3],
        marker=key,
        markerfacecolor=face,
        markeredgecolor="auto",
        linewidth=3,
        markersize=7,
        markeredgewidth=1.5,
        alpha=0.5 if key == "o" else None,
    )
    if key == "o":
        # Alpha on the line itself is unsupported. Only the marker is drawn.
        a.lines[0].set_linestyle("none")
    scene = compile_figure(f).scene
    v = scene.visuals[-1]
    assert type(v) is StockMarkerBatchV1
    assert len(scene.visuals) == (1 if key == "o" else 2)
    np.testing.assert_array_equal(v.source_indices, [0, 1, 3])
    assert np.all(v.nominal_sizes_px == 14) and v.style.stroke_width_px == 3
    assert np.all(v.edge_rgba8[:, 3] == (128 if key == "o" else 255 if face == "none" else 64))
    if key == "+":
        assert v.style.profile is StockMarkerProfile.OPEN_PLUS and v.face_rgba8 is None
    elif key != "o":
        assert v.style.profile is StockMarkerProfile.TRIANGLE_MITER
        assert v.style.quarter_turns == "^<v>".index(key)
        assert np.all(v.face_rgba8[:, 3] == (0 if face == "none" else 64))


@pytest.mark.parametrize(
    "case",
    [
        "colorbar",
        "legend",
        "hatched",
        "widths",
        "snap",
        "disabled-aa",
        "method-shadow",
        "rotation",
        "log",
    ],
)
def test_stock_marker_unsupported_combinations(case):
    f = Figure()
    a = f.subplots()
    c = a.scatter([1, 2], [1, 2], s=[1, 4], c=[1, 2], alpha=0.5, label="sample")
    if case == "colorbar":
        f.colorbar(c)
    if case == "legend":
        a.legend()
    if case == "hatched":
        c.set_hatch("x")
    if case == "widths":
        c.set_linewidths([1, 2])
    if case == "snap":
        c.set_snap(True)
    if case == "disabled-aa":
        c.set_antialiased(False)
    if case == "method-shadow":
        c.get_linewidth = lambda: np.array([1.0])
    if case == "rotation":
        m = MarkerStyle("^").rotated(deg=15)
        c.set_paths([m.get_path().transformed(m.get_transform())])
    if case == "log":
        a.set_xscale("log")
    with pytest.raises(SemanticImportError):
        compile_figure(f)


def test_separate_translucent_collection_edge_over_opaque_face():
    f = Figure()
    f.subplots().scatter([0, 1], [1, 0], facecolors="blue", edgecolors=(0, 0, 0, 0.5))
    (v,) = compile_figure(f).scene.visuals
    np.testing.assert_array_equal(v.edge_rgba8, [[0, 0, 0, 128]] * 2)
    np.testing.assert_array_equal(v.face_rgba8, [[0, 0, 255, 255]] * 2)


def test_stock_marker_automatic_edge_uses_face_alpha_and_keeps_line_opaque():
    f = Figure()
    f.subplots().plot(
        [0.0, 1.0],
        [1.0, 0.0],
        marker="o",
        markerfacecolor=(1.0, 0.0, 0.0, 0.25),
        markeredgecolor="auto",
        color="blue",
    )
    line, batch = compile_figure(f).scene.visuals
    assert np.asarray(line.colors).reshape(-1, 4)[0, 3] == 255
    assert np.all(batch.face_rgba8[:, 3] == 64)
    assert np.all(batch.edge_rgba8[:, 3] == 64)


def test_stock_marker_host_requires_shape_and_ordered_paint_together():
    from types import SimpleNamespace
    from vispy2.mpl_native import _require_paint_order

    f = Figure()
    f.subplots().plot([0, 1], [1, 2], "+")
    scene = compile_figure(f).scene
    caps = {"scene.paint_order_2d.v1", "marker.stock.plus.v1"}
    for omitted in caps:
        host = SimpleNamespace(
            capabilities=SimpleNamespace(supports_extension=(caps - {omitted}).__contains__)
        )
        with pytest.raises(SemanticImportError, match=omitted):
            _require_paint_order(host, scene)
    _require_paint_order(
        SimpleNamespace(capabilities=SimpleNamespace(supports_extension=caps.__contains__)), scene
    )
