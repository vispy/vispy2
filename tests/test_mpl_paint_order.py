"""GSP-SCENE-031: translucent artists are imported in Matplotlib's paint order."""

from types import SimpleNamespace

import numpy as np
import pytest


def _scene(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    build(figure.subplots())
    return compile_figure(figure).scene


def _host(advertised):
    from gsp.protocol import SCENE_PAINT_ORDER_2D_CAPABILITY

    extensions = {SCENE_PAINT_ORDER_2D_CAPABILITY} if advertised else set()
    return SimpleNamespace(capabilities=SimpleNamespace(supports_extension=extensions.__contains__))


def _band_under_line(ax):
    ax.fill_between([0, 1, 2], [0, 1, 0], [1, 2, 1], alpha=0.4, zorder=1)
    ax.plot([0, 2], [0.5, 1.5], color="black", zorder=2)


@pytest.mark.parametrize(
    ("build", "needed"),
    [
        (_band_under_line, True),
        # Translucent last: any phased target draws it after the opaque line.
        (
            lambda ax: (
                ax.plot([0, 1], [0, 1]),
                ax.fill_between([0, 1], [0, 1], alpha=0.4, zorder=3),
            ),
            False,
        ),
        (lambda ax: (ax.fill_between([0, 1], [0, 1]), ax.plot([0, 1], [0, 1])), False),
        (lambda ax: (ax.bar([0, 1], [1, 2], alpha=0.5), ax.plot([0, 1], [1, 2])), True),
        (
            lambda ax: (
                ax.imshow(np.ma.masked_less(np.arange(4.0).reshape(2, 2), 1), aspect="auto"),
                ax.plot([0, 1], [0, 1]),
            ),
            True,
        ),
    ],
)
def test_scenes_that_depend_on_paint_order_are_detected(build, needed):
    from vispy2.mpl_bridge.paint_order import scene_needs_paint_order

    assert scene_needs_paint_order(_scene(build)) is needed


def test_translucent_artists_keep_their_matplotlib_order_and_alpha():
    from gsp.protocol import PathVisual, PrimitiveVisual

    scene = _scene(_band_under_line)
    band, line = scene.visuals_for_panel(scene.panels[0].id)
    assert isinstance(band, PrimitiveVisual) and isinstance(line, PathVisual)
    assert set(np.asarray(band.colors)[:, 3].tolist()) == {102}


def test_sessions_without_paint_order_refuse_with_a_code():
    from vispy2.mpl_bridge import SemanticImportError
    from vispy2.mpl_native import _require_paint_order

    scene = _scene(_band_under_line)
    _require_paint_order(_host(True), scene)
    with pytest.raises(SemanticImportError, match="^GSP_VIEW2D_PAINT_ORDER_UNSUPPORTED"):
        _require_paint_order(_host(False), scene)
    opaque = _scene(lambda ax: ax.plot([0, 1], [0, 1]))
    _require_paint_order(_host(False), opaque)  # no dependency, no refusal


@pytest.mark.parametrize(
    ("build", "match"),
    [
        # Agg blends the edge over the face, so a translucent stroke is painted twice.
        (
            lambda ax: ax.scatter([0, 1], [0, 1], alpha=0.5, linewidths=[1, 2]),
            "translucent markers with an edge",
        ),
        (
            lambda ax: ax.pcolor(
                np.ones((2, 2)),
                cmap=__import__("matplotlib.colors").colors.ListedColormap([(1, 0, 0, 0.5)]),
                edgecolors="k",
            ),
            "translucent pcolor cells with edges",
        ),
        (lambda ax: ax.plot([0, 1, 0, 1], [0, 1, 1, 0], alpha=0.5), "transparent lines"),
    ],
)
def test_translucent_strokes_stay_refused(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _scene(build)


def test_unstroked_translucent_scatter_is_imported():
    from gsp.protocol import PointVisual

    scene = _scene(lambda ax: ax.scatter([0, 1], [0, 1], alpha=0.5, edgecolors="none"))
    (points,) = scene.visuals
    assert isinstance(points, PointVisual)


def test_multi_line_x_labels_are_refused_not_clipped():
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match="multi-line x-axis labels"):
        _scene(lambda ax: (ax.bar([0, 1], [1, 2], alpha=0.3), ax.set_xlabel("two\nlines")))
    # One-line x labels and multi-line y labels are unchanged.
    _scene(lambda ax: (ax.bar([0, 1], [1, 2]), ax.set_ylabel("two\nlines")))


def test_translucent_bar_outlines_do_not_double_paint_closure_or_cross_fills():
    from gsp.protocol import PathVisual, PrimitiveVisual
    from vispy2.mpl_bridge.paint_order import scene_needs_paint_order

    scene = _scene(
        lambda ax: ax.bar(
            [0, 0.5], [2, -1], width=1, color="red", edgecolor=(0, 0, 1, 0.5), linewidth=4
        )
    )
    assert scene_needs_paint_order(scene)
    first, edge1, second, edge2 = scene.visuals
    for fill, edge in ((first, edge1), (second, edge2)):
        assert isinstance(fill, PrimitiveVisual) and isinstance(edge, PathVisual)
        assert tuple(fill.colors[0]) == (255, 0, 0, 255)
        assert tuple(edge.colors[0]) == (0, 0, 255, 128)
        assert edge.cap.value == "butt" and edge.path_lengths == (6,)
        np.testing.assert_array_equal(edge.positions[0], edge.positions[-1])
        np.testing.assert_allclose(edge.positions[0], edge.positions[[1, -2]].mean(axis=0))


@pytest.mark.parametrize("kind", ["circle", "stairs", "band", "nonmonotone"])
def test_solid_patch_and_band_strokes_preserve_alpha(kind):
    from gsp.protocol import PathVisual
    from matplotlib.patches import Circle

    def draw(ax):
        if kind == "circle":
            ax.add_patch(Circle((0, 0), 1, ec=(0, 0, 0, 0.5)))
        elif kind == "stairs":
            ax.stairs([1, 2], color="black", alpha=0.5)
        elif kind == "band":
            ax.fill_between([0, 1, 2], [0, 1, 0], edgecolor="black", alpha=0.5)
        else:
            ax.fill_between(
                [0, 5, 4, 8], [9, 4, 6, 1], [10, 8, 11, 2], edgecolor="black", alpha=0.5
            )

    scene = _scene(draw)
    edge = scene.visuals[-1]
    assert isinstance(edge, PathVisual)
    np.testing.assert_array_equal(edge.colors, [[0, 0, 0, 128]])
    if kind in {"band", "nonmonotone"}:
        assert set(scene.visuals[0].colors[:, 3]) == {128}


def test_translucent_line_markers_and_unrelated_legend_keep_separate_paint():
    from gsp.protocol import PathVisual, StockMarkerBatchV1

    def draw(ax):
        ax.step([0, 1, 2], [1, 0, 1], label="steps")
        ax.plot([0, 1, 2], [1, 0, 1], "o--", color="grey", alpha=0.3)
        ax.legend()

    scene = _scene(draw)
    step, line, markers = scene.visuals
    assert isinstance(line, PathVisual) and isinstance(markers, StockMarkerBatchV1)
    assert scene.legend_guides[0].linked_visual_ids == (step.id,)
    assert line.dash is not None
    assert set(line.colors[:, 3]) == {76}
    assert set(markers.face_rgba8[:, 3]) == set(markers.edge_rgba8[:, 3]) == {76}


@pytest.mark.parametrize("descending", [True, False])
def test_translucent_line_accepts_one_strictly_monotone_coordinate(descending):
    y = [2, 1, 0] if descending else [0, 1, 2]
    scene = _scene(lambda ax: ax.plot([1, 0, 1], y, alpha=0.5))
    np.testing.assert_array_equal(scene.visuals[0].colors[:, 3], [128])


@pytest.mark.parametrize("kind", ["coincident", "crossing", "band"])
def test_translucent_strokes_refuse_double_coverage(kind):
    from matplotlib.path import Path
    from matplotlib.patches import PathPatch
    from vispy2.mpl_bridge import SemanticImportError

    def draw(ax):
        if kind == "band":
            ax.fill_between([0, 1, 2], [1, -1, 1], edgecolor="black", alpha=0.5)
            return
        path = Path([(0, 0), (1, 1), (0, 1), (1, 0)])
        if kind == "coincident":
            path = Path.make_compound_path(path, path)
        ax.add_patch(PathPatch(path, fill=False, edgecolor="black", alpha=0.5))

    with pytest.raises(SemanticImportError, match="simple stroke"):
        _scene(draw)
