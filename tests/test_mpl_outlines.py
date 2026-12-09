"""Opaque bar outlines and unfilled step outlines keep painter order and exact geometry."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build, dpi=72):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(dpi=dpi)
    build(figure.subplots())
    return compile_figure(figure)


def test_each_outline_follows_its_own_fill_before_later_fills():
    from gsp.protocol import PathVisual, PrimitiveVisual

    # Touching bars: each edge reaches the next fill, so painter order interleaves.
    compiled = _compile(
        lambda ax: ax.bar(
            [0, 1, 2], [1, -3, 2], bottom=[0, 1, 0], width=1, edgecolor="black", linewidth=2
        ),
        dpi=144,
    )
    visuals = compiled.scene.visuals
    assert [type(v) for v in visuals] == [PrimitiveVisual, PathVisual] * 3
    assert [a.z_order for a in compiled.scene.attachments] == list(range(6))
    outline = visuals[3]
    # Closed loop from the signed corners: baseline 1, height -3.
    np.testing.assert_allclose(
        outline.positions, [[0.5, 1], [1.5, 1], [1.5, -2], [0.5, -2], [0.5, 1]]
    )
    assert outline.path_lengths == (5,) and outline.widths == pytest.approx(4)
    assert outline.cap.value == "square" and outline.join.value == "miter"
    np.testing.assert_array_equal(outline.colors, [[0, 0, 0, 255]])
    assert any(d.code == "native-outlines" for d in compiled.report)


def test_separated_stroked_bars_share_one_fill_list_and_one_edge_path():
    from gsp.protocol import PathVisual, PrimitiveVisual

    compiled = _compile(
        lambda ax: ax.bar([0, 1, 2], [1, -3, 2], bottom=[0, 1, 0], edgecolor="black", linewidth=2),
        dpi=144,
    )
    fill, edges = compiled.scene.visuals
    assert isinstance(fill, PrimitiveVisual) and isinstance(edges, PathVisual)
    assert len(fill.positions) == 18 and edges.path_lengths == (5, 5, 5)
    np.testing.assert_allclose(
        edges.positions[5:10], [[0.6, 1], [1.4, 1], [1.4, -2], [0.6, -2], [0.6, 1]]
    )
    assert edges.widths == pytest.approx(4) and edges.cap.value == "square"


def test_unstroked_bars_batch_and_a_stroked_bar_closes_the_group_only_when_reached():
    compiled = _compile(
        lambda ax: (
            ax.bar([0, 1], [1, 2], edgecolor="none"),
            ax.bar([2], [1], edgecolor="red"),
            ax.bar([3, 4], [1, 2], edgecolor="none"),
        )
    )
    names = [type(v).__name__ for v in compiled.scene.visuals]
    assert names == ["PrimitiveVisual", "PathVisual"]
    assert len(compiled.scene.visuals[0].positions) == 30  # Five fills, then one outline.
    touching = _compile(
        lambda ax: (
            ax.bar([0, 1], [1, 2], edgecolor="none", width=1),
            ax.bar([2], [1], edgecolor="red", width=1),
            ax.bar([3, 4], [1, 2], edgecolor="none", width=1),
        )
    )
    names = [type(v).__name__ for v in touching.scene.visuals]
    assert names == ["PrimitiveVisual", "PathVisual", "PrimitiveVisual"]
    assert len(touching.scene.visuals[0].positions) == 18  # Three fills, then one outline.


def test_same_colour_faces_may_cover_earlier_edges_in_one_group():
    # Source-over blending of one opaque colour commutes, so order does not matter.
    compiled = _compile(
        lambda ax: (
            ax.bar([0], [1], width=1, color="k", edgecolor="k"),
            ax.bar([1], [1], width=1, color="k", edgecolor="k"),
            ax.bar([2], [1], width=1, color="r", edgecolor="k"),
        )
    )
    names = [type(v).__name__ for v in compiled.scene.visuals]
    assert names == ["PrimitiveVisual", "PathVisual", "PrimitiveVisual", "PathVisual"]
    assert compiled.scene.visuals[1].path_lengths == (5, 5)


def test_empty_bins_are_butt_capped_bands_like_agg():
    from gsp.protocol import PathVisual

    visuals = _compile(lambda ax: ax.bar([2], [0], width=2, edgecolor="black")).scene.visuals
    (outline,) = [v for v in visuals if isinstance(v, PathVisual)]
    np.testing.assert_allclose(outline.positions, [[1, 0], [3, 0]])
    assert outline.cap.value == "butt" and outline.path_lengths == (2,)


def test_unfilled_bars_are_outline_only():
    from gsp.protocol import PathVisual

    (visual,) = _compile(lambda ax: ax.bar([0], [2], fill=False, edgecolor="blue")).scene.visuals
    assert isinstance(visual, PathVisual) and visual.path_lengths == (5,)


def test_step_histogram_and_stairs_keep_open_exact_vertices():
    edges = np.array([0.0, 1.0, 2.0, 3.0])
    compiled = _compile(
        lambda ax: (
            ax.hist([0.5, 1.5, 1.5, 2.5], bins=edges, histtype="step", color="green"),
            ax.stairs([1, np.nan, 2], edges, baseline=None, color="red", linewidth=3),
        )
    )
    step, stairs = sorted(compiled.scene.visuals, key=lambda v: len(v.path_lengths))
    np.testing.assert_allclose(
        step.positions, [[0, 0], [0, 1], [1, 1], [1, 2], [2, 2], [2, 1], [3, 1], [3, 0]]
    )
    assert step.path_lengths == (8,) and step.cap.value == "butt"
    # NaN splits the stairs; repeated vertices are removed instead of joined.
    assert stairs.path_lengths == (2, 2)
    np.testing.assert_allclose(stairs.positions, [[0, 1], [1, 1], [2, 2], [3, 2]])
    assert stairs.widths == pytest.approx(3)


def test_horizontal_stairs_and_stacked_step_histograms():
    compiled = _compile(
        lambda ax: (
            ax.stairs([1, 3], [0, 1, 2], orientation="horizontal"),
            ax.hist([[0.5, 1.5], [1.5, 1.5]], bins=[0, 1, 2], histtype="step", stacked=True),
        )
    )
    assert len(compiled.scene.visuals) == 3
    np.testing.assert_allclose(
        compiled.scene.visuals[0].positions, [[0, 0], [1, 0], [1, 1], [3, 1], [3, 2], [0, 2]]
    )


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax: ax.stairs([1, 2], linestyle="--"), "dashed"),
        (lambda ax: ax.stairs([1, 2], alpha=0.5), "transparent"),
        (lambda ax: ax.stairs([1, 2], hatch="//"), "hatch"),
        (lambda ax: ax.bar([0], [0], width=0, edgecolor="black"), "no segment"),
    ],
)
def test_unsupported_outlines_are_refused(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)


def test_boxplot_patch_artist_boxes_are_rectangles_with_mitred_edges():
    from gsp.protocol import PathVisual, PrimitiveVisual

    data = np.array([[1.0, 4.0], [2.0, 5.0], [3.0, 6.0], [4.0, 9.0]])
    compiled = _compile(
        lambda ax: ax.boxplot(data, patch_artist=True, boxprops={"facecolor": "bisque"})
    )
    fills = [v for v in compiled.scene.visuals if isinstance(v, PrimitiveVisual)]
    assert len(fills) == 2
    np.testing.assert_array_equal(fills[0].colors[0], [255, 228, 196, 255])
    q1, q3 = np.percentile(data[:, 0], [25, 75])
    np.testing.assert_allclose(
        np.unique(np.asarray(fills[0].positions), axis=0),
        [[0.925, q1], [0.925, q3], [1.075, q1], [1.075, q3]],
        atol=1e-6,
    )
    outlines = [
        v for v in compiled.scene.visuals if isinstance(v, PathVisual) and v.path_lengths == (5,)
    ]
    assert len(outlines) == 2
    assert outlines[0].cap.value == "square" and outlines[0].join.value == "miter"
    np.testing.assert_allclose(outlines[0].positions[0], outlines[0].positions[-1])


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (
            # Notches reaching beyond the quartiles make the box ring self-intersect.
            lambda ax: ax.boxplot([[1.0, 2, 3, 4, 5]], patch_artist=True, notch=True),
            "self-intersecting",
        ),
    ],
)
def test_other_path_patches_are_refused(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)
