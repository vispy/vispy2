"""Matplotlib log axes imported as GSP-SCENE-029 View2D scales with GSP-SCENE-030 ticks."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("matplotlib")

DPI = 100.0


def _compile(build, figsize=(6.4, 4.8)):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=figsize, dpi=DPI)
    ax = figure.subplots()
    build(ax)
    return compile_figure(figure), ax


def _refused(build, match):
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)


def _guide(compiled, dimension):
    return next(g for g in compiled.scene.axis_guides if g.dimension.value == dimension)


def _loglog(ax):
    ax.loglog([1.0, 10.0, 1e3, 1e5], [2.0, 30.0, 400.0, 5e4], "o-")


def test_loglog_line_maps_to_log_view_scales_with_data_positions():
    from gsp.protocol import AxisScaleKind, PathVisual, TickSpecKind

    compiled, ax = _compile(_loglog)
    (view,) = compiled.scene.views2d
    assert view.x_scale.kind is AxisScaleKind.LOG and view.x_scale.base == 10.0
    assert view.y_scale.kind is AxisScaleKind.LOG
    assert view.x_scale.nonpositive.value == "clip"
    # Ranges and positions stay in DATA units: the importer never pre-logs data.
    assert view.x_range == pytest.approx(ax.get_xlim())
    (path,) = [v for v in compiled.scene.visuals if isinstance(v, PathVisual)]
    assert np.asarray(path.positions)[:, :2] == pytest.approx(
        np.array([[1.0, 2.0], [10.0, 30.0], [1e3, 400.0], [1e5, 5e4]])
    )
    for dimension in ("x", "y"):
        spec = _guide(compiled, dimension).tick_spec
        assert spec.kind is TickSpecKind.AUTO_LOG_V1
        assert spec.minor_visible
        source_axis = ax.xaxis if dimension == "x" else ax.yaxis
        assert spec.target_count == min(9, max(2, int(source_axis.get_tick_space())))
    assert "native-auto-log-ticks" in {d.code for d in compiled.report}


def test_imported_auto_log_ticks_resolve_to_matplotlibs_ticks():
    from gsp.protocol import resolve_ticks

    compiled, ax = _compile(_loglog)
    view = compiled.scene.views2d[0]
    resolved = resolve_ticks(
        _guide(compiled, "x").tick_spec,
        view.x_range,
        scale=view.x_scale,
        tick_space=ax.xaxis.get_tick_space(),
    )
    lo, hi = ax.get_xlim()
    assert resolved.values == tuple(v for v in ax.xaxis.get_majorticklocs() if lo <= v <= hi)
    assert resolved.labels[0] == "10⁰"


@pytest.mark.parametrize("width", [1.5, 2.4, 6.4])
def test_auto_log_tick_budget_preserves_source_density_across_backend_fonts(width):
    from gsp.protocol import resolve_ticks

    compiled, ax = _compile(
        lambda ax: (ax.semilogx([0.01, 0.1, 1, 10], [0, 1, 2, 3]), ax.grid(which="both")),
        figsize=(width, 2.4),
    )
    spec = _guide(compiled, "x").tick_spec
    assert spec.target_count == min(9, max(2, int(ax.xaxis.get_tick_space())))
    view = compiled.scene.views2d[0]
    # A backend with a different role font can estimate a smaller tick space. The
    # imported budget must still reproduce the source's major and minor grids.
    resolved = resolve_ticks(spec, view.x_range, scale=view.x_scale, tick_space=2)
    lo, hi = ax.get_xlim()
    assert resolved.values == tuple(v for v in ax.xaxis.get_majorticklocs() if lo <= v <= hi)
    if spec.minor_visible:
        assert resolved.minor_values == tuple(
            v for v in ax.xaxis.get_minorticklocs() if lo <= v <= hi
        )


def test_explicit_log_tick_budget_is_preserved():
    from matplotlib.ticker import LogLocator

    def build(ax):
        ax.semilogx([0.01, 10], [0, 1])
        ax.xaxis.set_major_locator(LogLocator(numticks=3))
        ax.xaxis.set_minor_locator(LogLocator(subs="auto", numticks=3))

    compiled, _ = _compile(build)
    assert _guide(compiled, "x").tick_spec.target_count == 3


def test_base_two_log_axis_is_imported():
    compiled, _ = _compile(
        lambda ax: (ax.plot([1, 2, 4, 64], [1, 2, 3, 4]), ax.set_xscale("log", base=2))
    )
    view = compiled.scene.views2d[0]
    assert view.x_scale.base == 2.0
    assert not _guide(compiled, "x").tick_spec.minor_visible  # No 2..base-1 minors for base 2.


def test_log_mask_nonpositive_is_kept():
    compiled, _ = _compile(
        lambda ax: (ax.plot([1, 10, 100], [1, 0, 100]), ax.set_yscale("log", nonpositive="mask"))
    )
    view = compiled.scene.views2d[0]
    assert view.y_scale.nonpositive.value == "mask"


def test_nonpositive_values_stay_in_the_source_positions():
    from gsp.protocol import PathVisual

    compiled, _ = _compile(
        lambda ax: (
            ax.plot([1, 2, 3], [10.0, 0.0, 1000.0]),
            ax.set_yscale("log"),
            ax.set_ylim(1, 1e4),
        )
    )
    (path,) = [v for v in compiled.scene.visuals if isinstance(v, PathVisual)]
    assert np.asarray(path.positions)[1, 1] == 0.0  # Clipped by the engine (-1000 decades).


def test_log_bars_compile_with_a_positive_edge_box():
    compiled, _ = _compile(
        lambda ax: (ax.bar([0, 1], [10.0, 1e4], edgecolor="k"), ax.set_yscale("log"))
    )
    assert compiled.scene.views2d[0].y_scale.kind.value == "log"


def test_edge_box_widens_in_scaled_space():
    import matplotlib.pyplot as plt
    from vispy2.mpl_bridge.extraction import _edge_box

    figure, ax = plt.subplots(figsize=(4, 4), dpi=100)
    ax.set_yscale("log")
    ax.set_ylim(1, 1e4)
    ax.set_xlim(0, 1)
    figure.canvas.draw()
    x0, y0, x1, y1 = _edge_box(ax, np.array([[0.5, 10.0], [0.6, 100.0]]), 2.0, 1.0)
    # Equal pixel margins are equal ratios on a log axis.
    assert 10.0 / y0 == pytest.approx(y1 / 100.0)
    assert 0 < y0 < 10.0 and y1 > 100.0
    plt.close(figure)


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax: (ax.plot([1, 2], [1, 2]), ax.set_xscale("logit")), "nonlinear scales"),
        (
            lambda ax: (ax.fill_between([1, 10, 100], [1, 2, 3]), ax.set_xscale("log")),
            "on a log axis is not imported yet",
        ),
        (
            lambda ax: (ax.imshow(np.zeros((2, 2)), extent=(1, 10, 1, 10)), ax.set_xscale("log")),
            "on a log axis is not imported yet",
        ),
        (
            lambda ax: (
                ax.add_patch(__import__("matplotlib.patches").patches.Circle((10, 10), 1)),
                ax.set_xlim(1, 100),
                ax.set_ylim(1, 100),
                ax.loglog(),
            ),
            "on a log axis is not imported yet",
        ),
        # One decade: Matplotlib labels minor ticks, outside GSP-SCENE-030 v1.
        (
            lambda ax: (ax.plot([100, 1000], [1, 2]), ax.set_xscale("log"), ax.set_xlim(100, 1000)),
            "labelled log minor ticks",
        ),
        (
            lambda ax: (_loglog(ax), ax.xaxis.set_major_formatter("{x:g}")),
            "LogFormatterSciNotation",
        ),
        (
            lambda ax: (_loglog(ax), ax.set_xticks([1, 100, 1e4])),
            "log minor ticks with non-automatic major ticks",
        ),
    ],
)
def test_unsupported_log_axis_content_is_refused(build, match):
    _refused(build, match)


def test_fixed_major_ticks_without_minors_on_a_log_axis():
    from gsp.protocol import TickSpecKind

    compiled, _ = _compile(
        lambda ax: (
            _loglog(ax),
            ax.set_xticks([1, 100, 1e4], ["a", "b", "c"]),
            ax.xaxis.set_minor_locator(__import__("matplotlib.ticker").ticker.NullLocator()),
        )
    )
    spec = _guide(compiled, "x").tick_spec
    assert spec.kind is TickSpecKind.EXPLICIT and spec.explicit_labels == ("a", "b", "c")


@pytest.mark.parametrize("scale", ["linear", "log"])
def test_blanked_automatic_tick_labels_hide_the_labels(scale):
    compiled, _ = _compile(
        lambda ax: (
            ax.plot([1, 10, 1000], [1, 10, 1000]),
            ax.set_yscale(scale),
            ax.set_yticklabels([]),
        )
    )
    guide = _guide(compiled, "y")
    assert guide.tick_marks_visible and not guide.tick_labels_visible
    assert _guide(compiled, "x").tick_labels_visible


def test_scaled_projection_error_is_evaluated_in_log_units():
    from vispy2.mpl_bridge.extraction import (
        AxisScaleSnapshot,
        float32_projection_error_px,
        scaled_projection_error_px,
    )

    log = AxisScaleSnapshot("log")
    # A 1e30..1e32 view is two decades: precise in scaled space, not in linear units.
    assert scaled_projection_error_px(log, (1e30, 1e32), 1000.0, [1e31]) == pytest.approx(
        float32_projection_error_px((30.0, 32.0), 1000.0, 31.0)
    )
    # Nonpositive values map off view (clip) and do not count.
    assert scaled_projection_error_px(log, (1.0, 10.0), 1000.0, [0.0, -5.0, 5.0]) < 0.25
    assert math.isinf(scaled_projection_error_px(log, (0.0, 10.0), 1000.0))


def test_log_scene_renders_through_the_matplotlib_reference():
    import matplotlib.pyplot as plt
    from gsp.backends import SessionRequest

    gsp_matplotlib = pytest.importorskip("gsp_matplotlib.session")
    compiled, _ = _compile(_loglog)
    session = gsp_matplotlib.MatplotlibSession(request=SessionRequest())
    try:
        result = session.render(compiled.scene)
        result.figure.canvas.draw()
        (ax,) = result.figure.axes
        assert ax.get_xscale() == "log" and ax.get_yscale() == "log"
        plt.close(result.figure)
    finally:
        session.close()
