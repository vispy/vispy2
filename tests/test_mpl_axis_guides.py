"""axis("off"), no-tick axes, per-axis grids and hidden spines as AxisGuide fields."""

import pytest

pytest.importorskip("matplotlib")


def _guides(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.plot([0, 1], [0, 1])
    build(ax)
    compiled = compile_figure(figure)
    return {g.dimension.value: g for g in compiled.scene.axis_guides}, compiled.report


def test_axis_off_hides_both_guides():
    from gsp.protocol import TickSpecKind

    guides, _ = _guides(lambda ax: (ax.set(xlabel="x", ylabel="y", title="T"), ax.axis("off")))
    for guide in guides.values():
        assert not guide.visible and not guide.spine_visible and not guide.grid_visible
        assert guide.label_text is None and guide.tick_spec.kind is TickSpecKind.NONE


@pytest.mark.parametrize("hide", ["set_xticks", "null_locator"])
def test_unlabelled_axis_without_ticks_is_none(hide):
    from gsp.protocol import TickSpecKind
    from matplotlib.ticker import NullLocator

    def build(ax):
        ax.grid(True)
        if hide == "set_xticks":
            ax.set_xticks([])
        else:
            ax.xaxis.set_major_locator(NullLocator())

    guides, report = _guides(build)
    assert guides["x"].tick_spec.kind is TickSpecKind.NONE
    assert guides["x"].visible and guides["x"].spine_visible and not guides["x"].grid_visible
    assert (
        guides["y"].tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0 and guides["y"].grid_visible
    )
    assert any(d.code == "native-no-ticks" for d in report)


@pytest.mark.parametrize("axis", ["x", "y"])
def test_single_axis_grid(axis):
    guides, _ = _guides(lambda ax: ax.grid(True, axis=axis))
    assert guides[axis].grid_visible
    assert not guides["y" if axis == "x" else "x"].grid_visible


def test_hidden_spines():
    guides, _ = _guides(lambda ax: ax.spines[["left", "top", "right"]].set_visible(False))
    assert guides["x"].spine_visible and not guides["y"].spine_visible


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (
            lambda ax: (ax.xaxis.set_visible(False), ax.spines["bottom"].set_bounds(0, 1)),
            "bottom spine bounds",
        ),
        (
            lambda ax: (ax.yaxis.set_visible(False), ax.spines["left"].set_position("zero")),
            "left spine position",
        ),
        (
            lambda ax: (
                ax.set_xscale("function", functions=(lambda x: x, lambda x: x)),
                ax.yaxis.set_visible(False),
            ),
            "hidden axes on static scales",
        ),
        (lambda ax: ax.set_visible(False), "hidden axes"),
    ],
)
def test_axis_guide_refusals(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _guides(build)


def test_fixed_ticks_keep_labels_from_any_stock_formatter():
    from matplotlib.figure import Figure
    from matplotlib.ticker import FixedLocator, StrMethodFormatter
    from gsp.protocol import TickSpecKind
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.barh([0, 1, 2], [3, 1, 2])
    ax.set_yticks([0, 1, 2], labels=["Tom", "Dick", "Harry"])  # FuncFormatter in 3.11
    ax.xaxis.set_major_locator(FixedLocator([0, 1.5, 3]))
    ax.xaxis.set_major_formatter(StrMethodFormatter("${x:.1f}"))
    compiled = compile_figure(figure)
    specs = {g.dimension.value: g.tick_spec for g in compiled.scene.axis_guides}
    assert specs["y"].kind is TickSpecKind.EXPLICIT
    assert specs["y"].explicit_labels == ("Tom", "Dick", "Harry")
    assert specs["x"].explicit_values == (0.0, 1.5, 3.0)
    assert specs["x"].explicit_labels == ("$0.0", "$1.5", "$3.0")
    codes = [d.code for d in compiled.report]
    assert codes.count("native-fixed-tick-labels") == 2


def test_math_fixed_tick_labels_stay_refused():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.plot([0, 1], [0, 1])
    ax.set_xticks([0, 1], labels=[r"$\alpha$", "b"])
    with pytest.raises(SemanticImportError, match="math tick labels"):
        compile_figure(figure)


@pytest.mark.parametrize("dimension", ["x", "y"])
def test_endpoint_label_without_ticks(dimension):
    from gsp.protocol import GuideLabelPosition, TickSpecKind

    def build(ax):
        getattr(ax, f"set_{dimension}ticks")([])
        getattr(ax, f"set_{dimension}label")("Time", loc="right" if dimension == "x" else "top")

    guides, _ = _guides(build)
    guide = guides[dimension]
    assert guide.tick_spec.kind is TickSpecKind.NONE
    assert guide.label_text == "Time"
    assert guide.label_position is GuideLabelPosition.END
    assert guide.visible and guide.spine_visible and not guide.grid_visible


@pytest.mark.parametrize(("hidden", "side"), [("x", "bottom"), ("y", "left")])
@pytest.mark.parametrize("spine_visible", [True, False])
def test_hidden_axis_keeps_only_its_independent_spine(hidden, side, spine_visible):
    from gsp.protocol import TickSpecKind
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure(dpi=144)
    ax = fig.subplots()
    ax.plot([0, 1], [1, 0])
    ax.set(xlim=(1, 0), ylim=(1, 0), xlabel="x", ylabel="y", title="Descending")
    ax.set_xticks([0, 1], labels=["begin", "end"])
    ax.set_yticks([0, 1], labels=["begin", "end"])
    ax.grid(True)
    axis = ax.xaxis if hidden == "x" else ax.yaxis
    axis.set_visible(False)
    ax.spines[side].set(visible=spine_visible, color="red", linewidth=2, linestyle="--")
    scene = compile_figure(fig).scene
    (view,) = scene.views2d
    assert view.x_range == view.y_range == (1, 0)
    assert [title.text for title in scene.panel_text_guides] == ["Descending"]
    guides = {g.dimension.value: g for g in scene.axis_guides}
    guide = guides.pop(hidden)
    assert guide.side.value == side
    assert guide.visible == guide.spine_visible == spine_visible
    assert guide.label_text is None and guide.tick_spec.kind is TickSpecKind.NONE
    assert not guide.grid_visible and not guide.minor_grid_visible
    assert not guide.tick_marks_visible and not guide.tick_labels_visible
    if spine_visible:
        assert guide.style.spine_rgba == (1, 0, 0, 1)
        assert guide.style.spine_width_px == 4
        assert guide.style.spine_dash is not None
    (other,) = guides.values()
    assert other.visible and other.label_text == other.dimension.value
    assert other.tick_marks_visible and other.tick_labels_visible and other.grid_visible
    assert other.tick_spec.explicit_labels == ("begin", "end")
    assert not axis.get_visible()


@pytest.mark.parametrize("frame", [False, True])
def test_both_axes_hidden_follow_frame(frame):
    from gsp.protocol import TickSpecKind

    def build(ax):
        ax.set_frame_on(frame)
        ax.grid(True)
        ax.xaxis.set_visible(False)
        ax.yaxis.set_visible(False)

    guides, _ = _guides(build)
    assert set(guides) == {"x", "y"}
    for guide in guides.values():
        assert guide.visible == guide.spine_visible == frame
        assert guide.tick_spec.kind is TickSpecKind.NONE and not guide.grid_visible


@pytest.mark.parametrize("hidden", ["host", "twin"])
def test_hidden_axis_on_a_twin_keeps_domain_and_shared_axis_owner(hidden):
    from gsp.protocol import TickSpecKind
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    host = fig.subplots()
    host.plot([0, 1], [0, 1])
    twin = host.twinx()
    twin.plot([0, 1], [10, 20])
    host.set(xlabel="shared", ylabel="host")
    twin.set_ylabel("twin")
    (host if hidden == "host" else twin).yaxis.set_visible(False)
    scene = compile_figure(fig).scene
    (domain,) = scene.axis_domains
    guides = {g.side.value: g for g in scene.axis_guides}
    assert len(scene.axis_guides) == 3 and guides["bottom"].label_text == "shared"
    assert guides["right"].domain_id == domain.id
    assert guides["left"].domain_id is None
    for side, owner in (("left", "host"), ("right", "twin")):
        guide = guides[side]
        assert guide.visible and guide.spine_visible
        assert guide.label_text == (None if owner == hidden else owner)
        assert (guide.tick_spec.kind is TickSpecKind.NONE) == (hidden == owner)
