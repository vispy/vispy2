"""Axes legends as GSP guide.legend.v1 guides: exact subset, mapping and refusals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure(build):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    build(ax)
    return figure


def _proxy():
    from matplotlib.lines import Line2D

    return Line2D([], [], label="proxy")


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def _bar_colors(ax):
    ax.bar(
        ["apple", "blueberry", "cherry", "orange"],
        [40, 100, 30, 55],
        label=["red", "blue", "_red", "orange"],
        color=["tab:red", "tab:blue", "tab:red", "tab:orange"],
    )
    ax.legend(title="Fruit color")


def test_bar_legend_keeps_labels_order_colours_and_links_bar_fill():
    from gsp.protocol import LegendHandleKind, LegendLocation
    from matplotlib.colors import to_rgba

    compiled = _compile(_figure(_bar_colors))
    (legend,) = compiled.scene.legend_guides
    assert [e.label for e in legend.entries] == ["red", "blue", "orange"]
    assert legend.title == "Fruit color"
    assert all(e.handle.kind is LegendHandleKind.PATCH for e in legend.entries)
    for entry, colour in zip(legend.entries, ("tab:red", "tab:blue", "tab:orange"), strict=True):
        assert entry.handle.rgba == pytest.approx(to_rgba(colour))
    # The four bars are one batched fill; every entry names it.
    fill = [v.id for v in compiled.scene.visuals if v.id.startswith("mpl:bars:")]
    assert all(e.linked_visual_ids == tuple(fill) for e in legend.entries)
    # Matplotlib resolved "best" to the upper right for this data.
    assert legend.location is LegendLocation.UPPER_RIGHT
    layout = legend.layout
    assert layout.font_size_px == pytest.approx(10 * 100 / 72)
    assert layout.handle_length_px == pytest.approx(2.0 * layout.font_size_px)
    assert legend.frame.face_rgba == pytest.approx((1, 1, 1, 0.8))
    assert legend.frame.corner_radius_px == pytest.approx(0.2 * layout.font_size_px)
    assert any(d.code == "native-legend" for d in compiled.report)


def test_line_marker_and_scatter_entries_map_to_their_visuals():
    from gsp.protocol import LegendHandleKind, MarkerShape

    def build(ax):
        x = np.linspace(0, 1, 8)
        ax.plot(x, x, "o-", label="line+marker")
        ax.plot(x, x**2, label="line", linewidth=3)
        ax.scatter([0.2], [0.8], s=49, label="points")
        ax.legend(loc="lower right")

    compiled = _compile(_figure(build))
    (legend,) = compiled.scene.legend_guides
    first, second, third = legend.entries
    assert legend.location.value == "lower-right"
    assert first.handle.kind is LegendHandleKind.LINE
    assert first.handle.marker is not None and first.handle.marker.shape is MarkerShape.DISC
    assert second.handle.marker is None
    assert second.handle.width_px == pytest.approx(3 * 100 / 72)
    assert third.handle.kind is LegendHandleKind.MARKER
    ids = {v.id for v in compiled.scene.visuals}
    for entry in legend.entries:
        assert entry.linked_visual_ids and set(entry.linked_visual_ids) <= ids
    assert first.linked_visual_ids != second.linked_visual_ids


def _multi_column_figure():
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    def build(ax):
        for index, label in enumerate(["a", "longer label", "b", "c", "dd"]):
            ax.bar([index], [index + 1], label=label)
        ax.set_ylim(0, 20)
        ax.legend(loc="upper left", ncols=3, columnspacing=1.5)

    figure = _figure(build)
    FigureCanvasAgg(figure).draw()
    return figure


def test_multi_column_legend_records_matplotlib_columns():
    """GSP-SCENE-027: the producer records Matplotlib's column count and spacing."""
    (legend,) = _compile(_multi_column_figure()).scene.legend_guides
    assert legend.layout.columns == 3
    assert legend.layout.column_spacing_px == pytest.approx(1.5 * legend.layout.font_size_px)


def test_multi_column_legend_matches_matplotlib_column_geometry():
    """GSP-SCENE-027: the gsp-datoviz legend resolver places columns where Matplotlib does.

    This checks the native adapter's layout of the producer's record, so it needs the
    optional gsp-datoviz package; the producer half runs everywhere (test above).
    """
    legends = pytest.importorskip(
        "gsp_datoviz.legends", reason="the legend layout resolver belongs to gsp-datoviz"
    )
    figure = _multi_column_figure()
    ax = figure.axes[0]
    drawn = ax.get_legend()
    (legend,) = _compile(figure).scene.legend_guides
    # Lay the guide out with Matplotlib's own text widths: the handle boxes must
    # land where Matplotlib drew them (x exactly; rows are top-aligned per column).
    widths = tuple(t.get_window_extent().width for t in drawn.get_texts())
    height = figure.bbox.height
    plot = (ax.bbox.x0, height - ax.bbox.y1, ax.bbox.width, ax.bbox.height)
    box = legends.resolve_legend_box(legend, plot, legends._TextMetrics(widths, 0.0), 1.0)
    frame = drawn.get_window_extent()
    assert box.x == pytest.approx(frame.x0, abs=0.5)
    assert box.width == pytest.approx(frame.width, abs=1.0)
    areas = [
        row.get_children()[0]
        for column in drawn._legend_handle_box.get_children()
        for row in column.get_children()
    ]
    assert len(areas) == 5
    for area, (hx, _, hw, _) in zip(areas, box.handle_boxes, strict=True):
        assert hx == pytest.approx(area.get_window_extent().x0, abs=1.0)
        assert hw == pytest.approx(area.get_window_extent().width, abs=1e-6)
    tops = [round(hy, 6) for _, hy, _, _ in box.handle_boxes]
    assert tops[0] == tops[2] == tops[4] and tops[1] == tops[3] > tops[0]


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (
            lambda ax: (ax.plot([0, 1], label="a"), ax.legend(bbox_to_anchor=(1, 1))),
            "bbox_to_anchor",
        ),
        (lambda ax: (ax.plot([0, 1], label="a"), ax.legend(loc=(0.1, 0.1))), "coordinates"),
        (
            lambda ax: (ax.plot([0, 1], "--", gapcolor="r", label="a"), ax.legend()),
            "gap-coloured",
        ),
        (
            lambda ax: (
                ax.plot([0, 1], label="$x^2$"),
                ax.legend().get_texts()[0].set_math_fontfamily("cm"),
            ),
            "fontset",
        ),
        (lambda ax: (ax.plot([0, 1], label="a\n$b$"), ax.legend()), "math on several lines"),
        (
            lambda ax: (ax.plot([0, 1], "d", label="a"), ax.legend()),
            "thin diamond legend markers",
        ),
        (
            lambda ax: (ax.scatter([0], [1], marker="d", linewidths=0, label="a"), ax.legend()),
            "thin diamond legend markers",
        ),
        (lambda ax: (ax.plot([0, 1], label="a"), ax.legend(shadow={"ox": 4})), "shadow"),
        (lambda ax: (ax.plot([0, 1], label="a"), ax.legend(markerfirst=False)), "markerfirst"),
        (lambda ax: (ax.bar([0], [1], hatch="//", label="a"), ax.legend()), "hatch"),
    ],
)
def test_unsupported_legends_are_refused_with_a_reason(build, reason):
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match=reason):
        _compile(_figure(build))


def test_legend_between_lines_is_refused_but_equal_top_order_is_representable():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    def build(ax):
        ax.plot([0, 1], label="below", zorder=2)
        ax.plot([1, 0], label="above", zorder=3)
        ax.legend().set_zorder(2.5)

    figure = _figure(build)
    with pytest.raises(SemanticImportError, match="legend below a plotted artist"):
        _compile(figure)
    figure.axes[0].get_legend().set_zorder(3)
    _compile(figure)


def test_refused_entries_do_not_also_report_an_empty_legend():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    def build(ax):
        ax.stem([0, 1], [0, 1], label="stem")
        ax.legend()

    with pytest.raises(SemanticImportError) as caught:
        _compile(_figure(build))
    message = str(caught.value)
    assert "does not name a plotted artist" in message
    assert "no entries" not in message


def test_figure_without_legend_has_no_legend_guide():
    compiled = _compile(_figure(lambda ax: ax.plot([0, 1], label="unused")))
    assert compiled.scene.legend_guides == ()


@pytest.mark.parametrize("drawstyle", ["steps", "steps-pre", "steps-mid", "steps-post"])
def test_step_drawstyle_legend_handle_paints_the_default_segment(drawstyle):
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from vispy2.mpl_bridge import compile_figure

    def legend_pixels(style):
        figure, ax = plt.subplots(figsize=(3, 2), dpi=100)
        ax.plot([0, 1, 2], [0, 1, 0], drawstyle=style, label="line")
        ax.set_ylim(0, 10)  # keep the data away from the (translucent) legend frame
        legend = ax.legend(loc="upper right")
        canvas = FigureCanvasAgg(figure)
        canvas.draw()
        box = legend.get_window_extent().transformed(figure.dpi_scale_trans.inverted())
        pixels = np.asarray(canvas.buffer_rgba())
        h = pixels.shape[0]
        x0, y0, x1, y1 = (int(v * figure.dpi) for v in (box.x0, box.y0, box.x1, box.y1))
        return figure, pixels[h - y1 : h - y0, x0:x1].copy()

    _, default = legend_pixels("default")
    figure, step = legend_pixels(drawstyle)
    # Matplotlib itself: the handle is pixel-identical to the default line handle.
    assert np.array_equal(default, step)
    compiled = compile_figure(figure)
    assert compiled.scene.legend_guides


def test_proxy_handles_become_unlinked_legend_entries():
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    def build(ax):
        ax.plot([0, 1], color="tab:blue")
        ax.legend(
            handles=[
                Line2D([], [], color="tab:red", lw=4, label="red line"),
                Patch(facecolor="tab:green", edgecolor="black", label="green patch"),
            ]
        )

    (guide,) = _compile(_figure(build)).scene.legend_guides
    assert [entry.label for entry in guide.entries] == ["red line", "green patch"]
    assert [entry.linked_visual_ids for entry in guide.entries] == [(), ()]
    line, patch = (entry.handle for entry in guide.entries)
    assert line.kind.value == "line"
    assert np.allclose(line.rgba[:3], (0.839, 0.153, 0.157), atol=2e-3)
    assert patch.kind.value == "patch"


def _stacked_lines_legend(ax):
    """legend_demo's custom handler: one stacked Line2D per LineCollection segment."""
    from matplotlib.collections import LineCollection
    from matplotlib.legend_handler import HandlerLineCollection
    from matplotlib.lines import Line2D

    class StackedLines(HandlerLineCollection):
        def create_artists(self, legend, orig_handle, xdescent, ydescent, width, height, fs, trans):
            xdata, _ = self.get_xdata(legend, xdescent, ydescent, width, height, fs)
            count = len(orig_handle.get_segments())
            lines = []
            for i in range(count):
                line = Line2D(xdata, np.full_like(xdata, height * (count - i) / (count + 1)))
                self.update_prop(line, orig_handle, legend)
                line.set_color(orig_handle.get_colors()[i])
                line.set_transform(trans)
                lines.append(line)
            return lines

    proxy = LineCollection(5 * [[(0, 0)]], colors=["C0", "C1", "C2", "C3", "C4"])
    ax.legend([proxy], ["multi-line"], handler_map={LineCollection: StackedLines()})


def _tuple_legend(ax):
    from matplotlib.legend_handler import HandlerTuple

    (red,) = ax.plot([0, 1], "r")
    (blue,) = ax.plot([1, 0], "b")
    ax.legend([(red, blue)], ["pair"], handler_map={tuple: HandlerTuple(ndivide=None)})


def _errorbar_handle_legend(ax):
    container = ax.errorbar([0, 1], [0, 1], yerr=0.1)
    ax.legend([container], ["err"])


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (_stacked_lines_legend, "'multi-line': handle drawn as 5 artists"),
        (_tuple_legend, "'pair': handle drawn as 2 artists"),
        (_errorbar_handle_legend, "'err': handle drawn as"),
    ],
)
def test_multi_artist_legend_handles_are_refused_not_reduced_to_the_first(build, match):
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(_figure(build))


def test_default_legend_shadow_uses_two_points():
    figure = _figure(lambda ax: (ax.plot([0, 1], label="a"), ax.legend(shadow=True)))
    (legend,) = _compile(figure).scene.legend_guides
    assert legend.frame.shadow_offset_px == pytest.approx(2 * figure.dpi / 72)


@pytest.mark.parametrize("fmt", ["o-", "o", "none"])
def test_errorbar_samples_preserve_interval_paint_and_links(fmt):
    def build(ax):
        ax.errorbar(
            [0, 1], [0, 1], yerr=0.1, xerr=0.2, fmt=fmt, label="err", ecolor="red", elinewidth=2
        )
        ax.legend()

    scene = _compile(_figure(build)).scene
    (entry,) = scene.legend_guides[0].entries
    assert len(entry.linked_visual_ids) >= 2
    horizontal, vertical = entry.handle.strokes
    assert horizontal.start == pytest.approx((-5 * 100 / 72, 0))
    assert vertical.end == pytest.approx((0, 5 * 100 / 72))
    assert horizontal.rgba == vertical.rgba == (1, 0, 0, 1)
    assert vertical.width_px == pytest.approx(2 * 100 / 72)
    assert (entry.handle.marker is not None) == (fmt != "none")
    assert (entry.handle.width_px > 0) == (fmt == "o-")


def test_errorbar_multi_point_samples_are_not_silently_truncated():
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        ax.errorbar([0, 1], [0, 1], yerr=0.1, fmt="o", label="err")
        ax.legend(numpoints=2)

    with pytest.raises(SemanticImportError, match="error"):
        _compile(_figure(build))


@pytest.mark.parametrize("kind", ["plot", "stairs"])
def test_plain_multiline_legend_keeps_one_linked_entry(kind):
    def build(ax):
        if kind == "stairs":
            ax.stairs([1, 2, 1], fill=True, label="Filled histogram\nw/ automatic edges")
        else:
            ax.plot([0, 1], label="multi\nline")
        ax.legend()

    figure = _figure(build)
    (legend,) = _compile(figure).scene.legend_guides
    (entry,) = legend.entries
    assert entry.label == figure.axes[0].get_legend().get_texts()[0].get_text()
    assert entry.linked_visual_ids


@pytest.mark.parametrize("change", ["spacing", "alignment"])
def test_multiline_legend_refuses_custom_layout(change):
    from vispy2.mpl_bridge import SemanticImportError

    def build(ax):
        ax.plot([0, 1], label="multi\nline")
        label = ax.legend().get_texts()[0]
        if change == "spacing":
            label.set_linespacing(2)
        else:
            label.set_multialignment("center")

    with pytest.raises(SemanticImportError, match="alignment or spacing"):
        _compile(_figure(build))


def test_multiple_legends_keep_distinct_ids_and_source_order():
    def build(ax):
        a, b = ax.plot([0, 1], [[0, 1], [1, 0]])
        ax.add_artist(ax.legend([a], ["up"], loc="upper left"))
        ax.legend([b], ["down"], loc="lower right")

    fig = _figure(build)
    guides = _compile(fig).scene.legend_guides
    assert [g.id for g in guides] == ["mpl:legend:0", "mpl:legend:0:1"]
    assert [g.entries[0].label for g in guides] == ["up", "down"]
    assert [g.location.value for g in guides] == ["upper-left", "lower-right"]
    assert len(_compile(fig).scene.legend_guides) == 2
