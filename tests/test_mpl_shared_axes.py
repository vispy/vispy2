"""Shared axes as GSP-SCENE-021 view links and hidden inner tick labels (GSP-SCENE-020)."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from vispy2.mpl_bridge.semantic import SemanticImportError  # noqa: E402


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def _subplots(*args, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axes = figure.subplots(*args, **kwargs)
    x = np.linspace(0.0, 10.0, 50)
    for index, ax in enumerate(np.ravel(axes)):
        ax.plot(x, (index + 1) * np.sin(x))
    return figure, axes


def _guide(scene, view_id, dimension):
    return next(
        g for g in scene.axis_guides if g.view_id == view_id and g.dimension.value == dimension
    )


def test_sharex_column_links_x_and_hides_only_inner_tick_labels():
    figure, (top, bottom) = _subplots(2, 1, sharex=True)
    bottom.set_xlabel("time")
    compiled = _compile(figure)
    scene = compiled.scene
    (link,) = scene.view2d_links
    assert link.dimension.value == "x"
    assert link.view_ids == ("mpl:view:0", "mpl:view:1")
    inner, outer = _guide(scene, "mpl:view:0", "x"), _guide(scene, "mpl:view:1", "x")
    assert inner.tick_marks_visible and not inner.tick_labels_visible
    assert outer.tick_marks_visible and outer.tick_labels_visible
    assert outer.label_text == "time" and inner.label_text is None
    assert all(_guide(scene, v.id, "y").tick_labels_visible for v in scene.views2d)
    codes = {d.code for d in compiled.report}
    assert {"native-shared-axes", "native-tick-visibility"} <= codes


def test_grid_sharing_by_row_and_column_makes_one_link_per_group():
    figure, _ = _subplots(2, 2, sharex="col", sharey="row")
    scene = _compile(figure).scene
    groups = {(link.dimension.value, link.view_ids) for link in scene.view2d_links}
    assert groups == {
        ("x", ("mpl:view:0", "mpl:view:2")),
        ("x", ("mpl:view:1", "mpl:view:3")),
        ("y", ("mpl:view:0", "mpl:view:1")),
        ("y", ("mpl:view:2", "mpl:view:3")),
    }
    hidden_y = {g.view_id for g in scene.axis_guides if g.dimension.value == "y"}
    hidden_y = {v for v in hidden_y if not _guide(scene, v, "y").tick_labels_visible}
    assert hidden_y == {"mpl:view:1", "mpl:view:3"}


def test_label_outer_without_sharing_hides_labels_without_links():
    figure, axes = _subplots(1, 2)
    for ax in axes:
        ax.label_outer()
    axes[1].tick_params(left=False)
    scene = _compile(figure).scene
    assert scene.view2d_links == ()
    left, right = _guide(scene, "mpl:view:0", "y"), _guide(scene, "mpl:view:1", "y")
    assert left.tick_marks_visible and left.tick_labels_visible
    # label_outer hid the inner column's labels; tick_params then hid its marks.
    assert not right.tick_marks_visible and not right.tick_labels_visible


def test_partially_hidden_tick_labels_are_refused():
    figure, ax = _subplots()
    ax.get_xticklabels()[1].set_visible(False)
    with pytest.raises(SemanticImportError, match="only some ticks"):
        _compile(figure)


def test_shared_fixed_aspect_and_twin_on_equal_aspect_stay_refused():
    figure, axes = _subplots(1, 2, sharey=True)
    axes[0].set_aspect("equal")
    with pytest.raises(SemanticImportError, match="fixed aspect"):
        _compile(figure)
    # ARCH-AXES-2 imports twin axes (test_mpl_axes2.py); an equal-aspect host stays refused.
    figure, ax = _subplots()
    ax.set_aspect("equal")
    ax.twinx().plot([0, 1], [0, 1])
    with pytest.raises(SemanticImportError, match="mpl.axes.twin.aspect.unsupported"):
        _compile(figure)


def test_left_and_right_titles_become_aligned_title_guides():
    from gsp.protocol import TitleAlignment

    figure, ax = _subplots()
    ax.set_title("Left", loc="left")
    ax.set_title("Centre")
    ax.set_title("Right", loc="right")
    titles = {g.alignment: g.text for g in _compile(figure).scene.panel_text_guides}
    assert titles == {
        TitleAlignment.LEFT: "Left",
        TitleAlignment.CENTER: "Centre",
        TitleAlignment.RIGHT: "Right",
    }


def test_left_title_with_custom_pad_is_refused():
    figure, ax = _subplots()
    ax.set_title("Left", loc="left", pad=-14)
    with pytest.raises(SemanticImportError, match="custom position or pad"):
        _compile(figure)


def test_constrained_spanning_grid_with_suptitle_has_touching_not_overlapping_panels():
    from matplotlib.figure import Figure
    from matplotlib.gridspec import GridSpec

    figure = Figure(layout="constrained")
    grid = GridSpec(3, 3, figure=figure)
    for spec in (grid[0, :], grid[1, :-1], grid[1:, -1], grid[-1, 0], grid[-1, -2]):
        ax = figure.add_subplot(spec)
        ax.plot([0, 1], [0, 1])
        ax.tick_params(labelbottom=False, labelleft=False)
    figure.suptitle("GridSpec")
    figure.canvas.draw()
    placements = _compile(figure).scene.panel_layout.placements
    assert len(placements) == 5


@pytest.mark.parametrize("shape", [(1, 2), (2, 1), (2, 2)])
def test_shared_images_keep_equal_aspect_both_links_and_inverted_y(shape):
    from matplotlib.figure import Figure

    f = Figure()
    axes = f.subplots(*shape, sharex=True, sharey=True)
    for a in axes.flat:
        a.imshow(np.arange(24).reshape(4, 6), interpolation="nearest")
    scene = _compile(f).scene
    assert len(scene.view2d_links) == 2
    assert all(len(link.view_ids) == axes.size for link in scene.view2d_links)
    assert all(v.fixed_aspect and v.y_range == (3.5, -0.5) for v in scene.views2d)


def test_shared_equal_aspect_requires_equal_tracks():
    from matplotlib.figure import Figure

    f = Figure()
    axes = f.subplots(1, 2, sharex=True, sharey=True, width_ratios=[1, 2])
    for a in axes:
        a.set_aspect("equal")
    with pytest.raises(SemanticImportError, match="fixed aspect"):
        _compile(f)
