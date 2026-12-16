"""Explicit styling the native theme cannot show is refused, not silently dropped."""

import pytest
from matplotlib.colors import to_rgb

pytest.importorskip("matplotlib")


def _compile(build, **figure_kw):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100, **figure_kw)
    build(figure, figure.subplots())
    return compile_figure(figure)


@pytest.mark.parametrize(
    ("build", "figure_kw", "reason"),
    [
        (
            lambda f, ax: (ax.plot([0, 1]), ax.grid(ls="--", dash_capstyle="round")),
            {},
            "x grid line style",
        ),
        (
            lambda f, ax: (ax.plot([0, 1]), ax.spines["left"].set(ls=":", capstyle="round")),
            {},
            "left spine style",
        ),
        (
            lambda f, ax: (ax.plot([0, 1]), ax.spines["left"].set_position(("outward", 10))),
            {},
            "left spine position",
        ),
        (
            lambda f, ax: (ax.plot([0, 1]), ax.spines["bottom"].set_bounds(0, 0.5)),
            {},
            "bottom spine bounds",
        ),
    ],
)
def test_lost_styling_is_refused_with_the_property_named(build, figure_kw, reason):
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match=reason):
        _compile(build, **figure_kw)


def test_default_styling_and_plain_grid_import():
    compiled = _compile(lambda f, ax: (ax.plot([0, 1]), ax.grid(True)))
    assert compiled.scene.axis_guides


def test_frame_off_hides_the_native_spines():
    compiled = _compile(lambda f, ax: ax.pie([1, 2, 3]))
    assert compiled.scene.axis_guides
    assert not any(guide.spine_visible for guide in compiled.scene.axis_guides)


def test_shared_hand_placed_colorbar_is_refused():
    import numpy as np
    from vispy2.mpl_bridge.semantic import SemanticImportError

    def build(f, ax):
        f.clf()
        top, bottom = f.subplots(2, 1)
        top.imshow(np.zeros((4, 4)), interpolation="nearest")
        image = bottom.imshow(np.zeros((4, 4)), interpolation="nearest")
        f.subplots_adjust(right=0.8)
        f.colorbar(image, cax=f.add_axes((0.85, 0.1, 0.05, 0.8)))

    with pytest.raises(SemanticImportError, match="shared colorbar"):
        _compile(build)


def test_ganged_axes_without_gaps_become_a_zero_gap_aligned_grid():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_bridge.semantic import ZERO_GAP_DIAGNOSTIC

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axes = figure.subplots(3, 1, sharex=True, gridspec_kw={"hspace": 0})
    for ax in axes:
        ax.plot([0, 1])
    compiled = compile_figure(figure)
    (grid,) = compiled.scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols, grid.row_gap_px) == (3, 1, 0.0)
    assert [c.row for c in grid.cells] == [0, 1, 2]
    assert any(item.code == ZERO_GAP_DIAGNOSTIC for item in compiled.report)


def test_explicit_tick_and_grid_sizes_travel_in_canvas_px():
    def build(f, ax):
        ax.plot([0, 1])
        ax.tick_params(width=3, length=6, labelsize=15)
        ax.grid(True, linewidth=2)

    compiled = _compile(build)
    x = next(g for g in compiled.scene.axis_guides if g.dimension.value == "x")
    px = 100 / 72
    assert x.style.tick_width_px == pytest.approx(3 * px)
    assert x.style.tick_length_px == pytest.approx(6 * px)
    assert x.style.tick_label_font_size_px == pytest.approx(15 * px)
    assert x.style.grid_width_px == pytest.approx(2 * px)
    plain = _compile(lambda f, ax: ax.plot([0, 1]))
    assert all(g.style.tick_label_font_size_px is None for g in plain.scene.axis_guides)


def test_explicit_guide_text_sizes_travel_in_canvas_px():
    def build(f, ax):
        ax.plot([0, 1])
        ax.set_title("t", fontsize=14)
        ax.set_xlabel("x", fontsize=12)
        ax.set_ylabel("y")

    compiled = _compile(build)
    px = 100 / 72
    (title,) = compiled.scene.panel_text_guides
    assert title.style.title_font_size_px == pytest.approx(14 * px)
    guides = {g.dimension.value: g for g in compiled.scene.axis_guides}
    assert guides["x"].style.axis_label_font_size_px == pytest.approx(12 * px)
    assert guides["y"].style.axis_label_font_size_px is None  # rc default: native theme


def test_axes_filling_the_figure_with_offcanvas_labels_are_refused():
    import numpy as np
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure = Figure(figsize=(2, 2), dpi=100)
    figure.add_axes((0, 0, 1, 1)).imshow(np.zeros((4, 4)), interpolation="nearest")
    with pytest.raises(SemanticImportError, match="outside the canvas"):
        compile_figure(figure)


@pytest.mark.parametrize("direction", ["out", "in", "inout"])
def test_source_tick_direction_travels_to_both_axis_guides(direction):
    from gsp.protocol import TickDirection
    from matplotlib.figure import Figure

    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.plot([0, 1], [0, 1])
    ax.tick_params(direction=direction)
    guides = compile_figure(figure).scene.axis_guides
    assert {guide.style.tick_direction for guide in guides} == {TickDirection(direction)}


def test_default_ticks_point_outward():
    from gsp.protocol import TickDirection
    from matplotlib.figure import Figure

    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    figure.subplots().plot([1, 2])
    guides = compile_figure(figure).scene.axis_guides
    assert {guide.style.tick_direction for guide in guides} == {TickDirection.OUT}


def _faced_figure(figure_face, axes_face):
    from matplotlib.figure import Figure

    figure = Figure(facecolor=figure_face)
    ax = figure.subplots()
    ax.set_facecolor(axes_face)
    ax.plot([0, 1], [0, 1])
    return figure


def test_figure_face_becomes_the_scene_background_and_axes_face_the_plot_face():
    from vispy2.mpl_bridge import compile_figure

    compiled = compile_figure(_faced_figure("0.8", "white"))
    assert compiled.scene.background_rgba == pytest.approx((0.8, 0.8, 0.8, 1.0))
    (view,) = compiled.scene.views2d
    assert view.plot_background_rgba == (1.0, 1.0, 1.0, 1.0)
    assert not any(v.id.startswith("mpl:face:") for v in compiled.scene.visuals)
    codes = {item.code for item in compiled.report}
    assert {"native-figure-face", "native-axes-face"} <= codes


def test_default_faces_add_nothing():
    from vispy2.mpl_bridge import compile_figure

    compiled = compile_figure(_faced_figure("white", "white"))
    assert compiled.scene.background_rgba == (1.0, 1.0, 1.0, 1.0)
    assert compiled.scene.views2d[0].plot_background_rgba is None


def test_translucent_axes_face_is_composited_over_the_figure_face():
    from vispy2.mpl_bridge import compile_figure

    compiled = compile_figure(_faced_figure("white", (0.0, 0.0, 1.0, 0.5)))
    assert compiled.scene.views2d[0].plot_background_rgba == pytest.approx((0.5, 0.5, 1.0, 1.0))


def test_translucent_figure_face_is_refused():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    with pytest.raises(SemanticImportError, match="translucent figure facecolor"):
        compile_figure(_faced_figure((1.0, 0.0, 0.0, 0.5), "white"))


@pytest.mark.parametrize("hide", ["axis_off", "frame_off"])
def test_axes_without_a_drawn_patch_show_the_figure_face(hide):
    from vispy2.mpl_bridge import compile_figure

    figure = _faced_figure("#eefade", "white")
    ax = figure.axes[0]
    ax.axis("off") if hide == "axis_off" else ax.set_frame_on(False)
    compiled = compile_figure(figure)
    assert compiled.scene.views2d[0].plot_background_rgba is None


def test_tick_mark_colours_and_minor_tick_style_are_carried():
    """GSP-SCENE-035: explicit tick mark colours and minor tick sizes become guide style."""
    from matplotlib.ticker import AutoMinorLocator

    def build(f, ax):
        ax.plot([0, 1])
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        ax.tick_params(which="major", color="b")
        ax.tick_params(which="minor", length=4, width=2, color="r")

    compiled = _compile(build)
    x = next(g for g in compiled.scene.axis_guides if g.dimension.value == "x")
    y = next(g for g in compiled.scene.axis_guides if g.dimension.value == "y")
    assert x.style.tick_rgba == (0.0, 0.0, 1.0, 1.0)
    assert y.style.tick_label_rgba == (0.0, 0.0, 0.0, 1.0)
    assert x.style.minor_tick_rgba == (1.0, 0.0, 0.0, 1.0)
    assert x.style.minor_tick_length_px == pytest.approx(4 * 100 / 72)
    assert x.style.minor_tick_width_px == pytest.approx(2 * 100 / 72)
    # The y axis has no minor ticks: its (restyled) minor ticks are not drawn.
    assert y.style.minor_tick_rgba is None and y.style.tick_rgba == (0.0, 0.0, 1.0, 1.0)


def test_grid_and_spine_colours_and_spine_width_are_carried():
    """GSP-SCENE-035: grid colour with its alpha, spine colour and width become guide style."""

    def build(f, ax):
        ax.plot([0, 1])
        ax.grid(color="r", alpha=0.5)
        ax.spines["left"].set_color("b")
        ax.spines["bottom"].set_linewidth(2.0)

    compiled = _compile(build)
    x = next(g for g in compiled.scene.axis_guides if g.dimension.value == "x")
    y = next(g for g in compiled.scene.axis_guides if g.dimension.value == "y")
    assert x.style.grid_rgba == (1.0, 0.0, 0.0, 0.5) and y.style.grid_rgba == (1.0, 0.0, 0.0, 0.5)
    assert y.style.spine_rgba == (0.0, 0.0, 1.0, 1.0) and x.style.spine_rgba is None
    assert x.style.spine_width_px == pytest.approx(2.0 * 100 / 72)
    assert y.style.spine_width_px is None


def test_default_grid_and_spines_carry_no_style():
    compiled = _compile(lambda f, ax: (ax.plot([0, 1]), ax.grid(True)))
    for guide in compiled.scene.axis_guides:
        assert guide.style.grid_rgba is None and guide.style.spine_rgba is None
        assert guide.style.spine_width_px is None


def test_grid_over_a_coloured_axes_face_is_carried():
    """GSP-VIEW-013 paints the face below the grid, as Matplotlib does."""

    def build(f, ax):
        ax.plot([0, 1])
        ax.set_facecolor("0.9")
        ax.grid(True)

    compiled = _compile(build)
    assert compiled.scene.views2d[0].plot_background_rgba == pytest.approx((0.9, 0.9, 0.9, 1.0))
    assert all(g.grid_visible for g in compiled.scene.axis_guides)


def test_tick_label_and_axis_label_colours_are_carried():
    """GSP-SCENE-036: explicit tick label and axis label colours become guide style."""

    def build(f, ax):
        ax.plot([0, 1])
        ax.tick_params(axis="x", labelcolor="red")
        ax.set_ylabel("volts", color="tab:blue")
        ax.set_xlabel("time")

    compiled = _compile(build)
    x, y = sorted(compiled.scene.axis_guides, key=lambda g: g.dimension.value)
    assert x.style.tick_label_rgba == (1.0, 0.0, 0.0, 1.0)
    assert x.style.axis_label_rgba is None and y.style.tick_label_rgba is None
    assert y.style.axis_label_rgba == pytest.approx((*to_rgb("tab:blue"), 1.0))


def test_style_sheet_label_colours_are_carried():
    import matplotlib

    with matplotlib.rc_context({"xtick.color": "0.3", "axes.labelcolor": "0.2"}):
        compiled = _compile(lambda f, ax: (ax.plot([0, 1]), ax.set_xlabel("x")))
    x = next(g for g in compiled.scene.axis_guides if g.dimension.value == "x")
    assert x.style.tick_label_rgba == pytest.approx((0.3, 0.3, 0.3, 1.0))
    assert x.style.tick_rgba == pytest.approx((0.3, 0.3, 0.3, 1.0))
    assert x.style.axis_label_rgba == pytest.approx((0.2, 0.2, 0.2, 1.0))


def test_default_label_colours_carry_nothing():
    compiled = _compile(lambda f, ax: (ax.plot([0, 1]), ax.set_xlabel("x")))
    for guide in compiled.scene.axis_guides:
        assert guide.style.tick_label_rgba is None and guide.style.axis_label_rgba is None


def test_style_sheet_font_size_is_carried_not_taken_for_the_default():
    """A style that raises font.size makes 'medium' tick labels explicit (fivethirtyeight)."""
    import matplotlib

    with matplotlib.rc_context({"font.size": 14.0}):
        compiled = _compile(
            lambda f, ax: (
                ax.plot([0, 1]),
                ax.set_xlabel("x"),
                ax.set_title("t"),
                f.suptitle("s"),
            )
        )
    x = next(g for g in compiled.scene.axis_guides if g.dimension.value == "x")
    px = 100 / 72
    assert x.style.tick_label_font_size_px == pytest.approx(14 * px)
    assert x.style.axis_label_font_size_px == pytest.approx(14 * px)
    title = next(t for t in compiled.scene.panel_text_guides if t.text == "t")
    assert title.style.title_font_size_px == pytest.approx(14 * 1.2 * px)
    suptitle = compiled.scene.figure_title_guides[0]
    assert suptitle.style.font_size_px == pytest.approx(14 * 1.2 * px)


def test_style_sheet_text_colour_reaches_the_figure_title():
    import matplotlib

    with matplotlib.rc_context({"text.color": "#ff0000"}):
        compiled = _compile(lambda f, ax: (ax.plot([0, 1]), f.suptitle("s")))
    assert compiled.scene.figure_title_guides[0].style.color_rgba == (1.0, 0.0, 0.0, 1.0)


def test_axes_title_colour_is_carried():
    """GSP-SCENE-036: a dark style's white title stays readable."""
    import matplotlib

    with matplotlib.rc_context({"text.color": "white"}):
        compiled = _compile(lambda f, ax: (ax.plot([0, 1]), ax.set_title("t")))
    (title,) = compiled.scene.panel_text_guides
    assert title.style.title_rgba == (1.0, 1.0, 1.0, 1.0)
    compiled = _compile(lambda f, ax: (ax.plot([0, 1]), ax.set_title("t")))
    assert compiled.scene.panel_text_guides[0].style.title_rgba is None


def test_saved_figure_face_colour_wins_like_the_gallery_picture():
    """grayscale: savefig.facecolor white over a grey figure face."""
    import matplotlib

    from vispy2.mpl_bridge import compile_figure

    with matplotlib.rc_context({"figure.facecolor": "0.75", "savefig.facecolor": "white"}):
        figure = _faced_figure("0.75", "white")
        compiled = compile_figure(figure)
    assert compiled.scene.background_rgba == (1.0, 1.0, 1.0, 1.0)
    assert compiled.scene.views2d[0].plot_background_rgba is None


def test_tick_marks_covered_by_a_later_axes_face_are_hidden():
    """ganged_plots: stacked shared-x axes with hspace=0 hide the upper bottom ticks."""
    from matplotlib.figure import Figure

    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axs = figure.subplots(3, 1, sharex=True)
    figure.subplots_adjust(hspace=0)
    for ax in axs:
        ax.plot([0, 1], [0, 1])
    compiled = compile_figure(figure)
    xs = sorted(
        (g for g in compiled.scene.axis_guides if g.dimension.value == "x"), key=lambda g: g.id
    )
    assert [g.tick_marks_visible for g in xs] == [False, False, True]
    assert all(g.tick_marks_visible for g in compiled.scene.axis_guides if g.dimension.value == "y")
    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axs = figure.subplots(3, 1, sharex=True)  # default hspace: nothing covers the ticks
    for ax in axs:
        ax.plot([0, 1], [0, 1])
    assert all(g.tick_marks_visible for g in compile_figure(figure).scene.axis_guides)
