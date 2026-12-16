"""Axes legends placed with ``bbox_to_anchor``."""

import pytest

pytest.importorskip("matplotlib")


def _figure(right=None, **legend):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot([0, 1], label="first")
    ax.plot([1, 0], label="second")
    if right is not None:
        figure.subplots_adjust(right=right)
    ax.legend(**legend)
    return figure


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure).scene


def _refused(figure, reason):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=reason):
        _compile(figure)


def test_external_legend_keeps_anchor_links_and_source_margin():
    scene = _compile(_figure(right=0.7, loc="upper left", bbox_to_anchor=(1, 1)))
    (legend,) = scene.legend_guides
    assert legend.location.value == "upper-left"
    assert legend.anchor == (1.0, 0.0)
    ids = {visual.id for visual in scene.visuals}
    assert all(e.linked_visual_ids and set(e.linked_visual_ids) <= ids for e in legend.entries)
    (grid,) = scene.panel_layout.aligned_grids
    assert grid.min_plot_margins.right == pytest.approx(0.3)


@pytest.mark.parametrize(
    ("margins", "legend", "anchor"),
    [
        ({"left": 0.4}, {"loc": "upper right", "bbox_to_anchor": (-0.15, 1)}, (-0.15, 0.0)),
        ({"top": 0.7}, {"loc": "lower center", "bbox_to_anchor": (0.5, 1)}, (0.5, 0.0)),
        ({"bottom": 0.4}, {"loc": "upper center", "bbox_to_anchor": (0.5, -0.2)}, (0.5, 1.2)),
    ],
)
def test_external_legend_on_other_sides(margins, legend, anchor):
    figure = _figure(**legend)
    figure.subplots_adjust(**margins)
    (guide,) = _compile(figure).legend_guides
    assert guide.anchor == pytest.approx(anchor)


def test_anchor_inside_the_axes_needs_no_margin():
    figure = _figure(loc="center", bbox_to_anchor=(0.3, 0.6))
    (guide,) = _compile(figure).legend_guides
    assert guide.anchor == pytest.approx((0.3, 0.4))
    figure = _figure(loc="center", bbox_to_anchor=(0.3, 0.6))
    ax = figure.axes[0]
    ax.legend(loc="center", bbox_to_anchor=(0.3, 0.6), bbox_transform=ax.transAxes)
    (guide,) = _compile(figure).legend_guides
    assert guide.anchor == pytest.approx((0.3, 0.4))


def test_best_location_is_resolved_against_the_anchor():
    figure = _figure(loc="best", bbox_to_anchor=(0.5, 0.95))
    (guide,) = _compile(figure).legend_guides
    box, plot = figure.axes[0].get_legend().get_window_extent(), figure.axes[0].bbox
    fx, fy = guide.location.fractions
    pad = guide.layout.border_axes_pad_px
    anchor_x = plot.x0 + 0.5 * plot.width
    anchor_y = plot.y0 + 0.95 * plot.height
    assert box.x0 + fx * box.width == pytest.approx(anchor_x + pad * (1 - 2 * fx), abs=0.5)
    assert box.y1 - fy * box.height == pytest.approx(anchor_y - pad * (1 - 2 * fy), abs=0.5)


def test_native_resolver_matches_the_drawn_box():
    legends = pytest.importorskip("gsp_datoviz.legends")
    figure = _figure(right=0.7, loc="upper left", bbox_to_anchor=(1.02, 0.9))
    (guide,) = _compile(figure).legend_guides
    ax = figure.axes[0]
    drawn, plot = ax.get_legend(), ax.bbox
    widths = tuple(t.get_window_extent().width for t in drawn.get_texts())
    rect = (plot.x0, figure.bbox.height - plot.y1, plot.width, plot.height)
    box = legends.resolve_legend_box(guide, rect, legends._TextMetrics(widths, 0.0), 1.0)
    frame = drawn.get_window_extent()
    assert box.x == pytest.approx(frame.x0, abs=0.5)
    assert box.y == pytest.approx(figure.bbox.height - frame.y1, abs=0.5)
    assert box.width == pytest.approx(frame.width, abs=1.0)


OUTSIDE = {"loc": "upper left", "bbox_to_anchor": (1, 1)}


def test_external_legend_needs_room_the_native_layout_keeps():
    _refused(_figure(**OUTSIDE), "bbox_to_anchor outside the axes")
    _refused(_figure(right=0.89, **OUTSIDE), "past the figure edge")
    # The right margin is explicit, but the legend extends into the default top margin.
    above = _figure(right=0.7, loc="lower left", bbox_to_anchor=(1, 0.95))
    assert _compile(above).panel_layout.aligned_grids[0].min_plot_margins.top == pytest.approx(0.12)


def test_external_legend_is_refused_with_a_layout_engine():
    figure = _figure(**OUTSIDE)
    figure.set_layout_engine("constrained")
    _refused(figure, "explicit right margin")


def test_external_legend_is_refused_beside_other_panels_or_a_fixed_aspect():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(9, 4), dpi=100)
    first, second = figure.subplots(1, 2)
    figure.subplots_adjust(right=0.8, wspace=0.8)
    for ax in (first, second):
        ax.plot([0, 1], label="line")
    second.legend(**OUTSIDE)
    _refused(figure, "one 2D axes")

    figure = _figure(right=0.7, **OUTSIDE)
    figure.axes[0].set_aspect("equal")
    _refused(figure, "automatic aspect")


def test_other_anchor_forms_stay_refused():
    _refused(_figure(loc="upper left", bbox_to_anchor=(0.1, 0.1, -0.5, 0.5)), "width or height")
    figure = _figure()
    ax = figure.axes[0]
    for transform in (figure.transFigure, ax.transData):
        ax.legend(loc="center", bbox_to_anchor=(0.5, 0.5), bbox_transform=transform)
        _refused(figure, "outside axes fractions")


@pytest.mark.parametrize(
    ("loc", "anchor"),
    [("upper left", (0.1, 0.4)), ("center", (0.35, 0.65)), ("lower right", (0.6, 0.9))],
)
def test_named_location_selects_point_of_anchor_rectangle(loc, anchor):
    scene = _compile(_figure(loc=loc, bbox_to_anchor=(0.1, 0.1, 0.5, 0.5)))
    assert scene.legend_guides[0].anchor == pytest.approx(anchor)
