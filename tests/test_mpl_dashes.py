"""Matplotlib dash patterns imported as GSP-VIS-022 / GSP-SCENE-028 dashes."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("matplotlib")

DPI = 100.0
PX = DPI / 72.0  # Points to GSP logical pixels, as for widths.


def _compile(build, **rc):
    import matplotlib
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    with matplotlib.rc_context(rc):
        figure = Figure(figsize=(6.4, 4.8), dpi=DPI)
        ax = figure.subplots()
        build(ax)
        return compile_figure(figure), ax


def _paths(compiled):
    from gsp.protocol import PathVisual

    return [v for v in compiled.scene.visuals if isinstance(v, PathVisual)]


def _on(dash, s):
    """GSP-VIS-022 / Agg rule: is arc length ``s`` painted by ``(offset, pattern)``?"""
    offset, pattern = dash
    edges = np.concatenate([[0.0], np.cumsum(pattern)])
    phase = (s + offset) % edges[-1]
    return any(
        edges[k] <= phase < edges[k + 1] and pattern[k] > 0 for k in range(0, len(pattern), 2)
    )


# -- pattern normalization -------------------------------------------------------------


def test_solid_and_standard_patterns():
    from vispy2.mpl_bridge.dashes import resolve

    assert resolve(0, None) == ([], None)
    assert resolve(0, (3.7, 1.6)) == ([], (0.0, (3.7, 1.6)))
    assert resolve(-1.0, (3.0, 1.0)) == ([], (3.0, (3.0, 1.0)))


def test_odd_patterns_repeat_once():
    from vispy2.mpl_bridge.dashes import resolve

    assert resolve(0, (5, 2, 1)) == ([], (0.0, (5.0, 2.0, 1.0, 5.0, 2.0, 1.0)))


@pytest.mark.parametrize(
    ("offset", "pattern"),
    [
        (0.0, (0.0, 4.0)),
        (1.5, (0.0, 2.0, 3.0, 1.0)),
        (2.0, (3.0, 1.0, 0.0, 2.0)),
        (0.0, (0.0, 1.0, 2.0)),
    ],
)
def test_zero_length_dashes_are_dropped_without_moving_the_others(offset, pattern):
    """Antialiased Agg paints nothing for zero-length dashes (any cap)."""
    from vispy2.mpl_bridge.dashes import INVISIBLE, resolve

    reasons, dash = resolve(offset, pattern)
    assert not reasons
    values = list(pattern) * (2 if len(pattern) % 2 else 1)
    if not any(values[k] > 0 for k in range(0, len(values), 2)):
        assert dash == INVISIBLE
        return
    assert all(length > 0 for length in dash[1][::2])
    samples = np.linspace(0, 40, 4001) + 1e-6
    assert [_on(dash, s) for s in samples] == [_on((offset, values), s) for s in samples]


@pytest.mark.parametrize(
    ("pattern", "reason"),
    [
        ((1.0, -1.0), "non-negative"),
        ((0.0, 0.0), "positive length"),
        ((), "non-empty"),
        ((1.0, math.nan), "finite"),
        ((1.0,) * 18, "longer than 16"),
    ],
)
def test_invalid_or_unbounded_patterns_are_refused(pattern, reason):
    from vispy2.mpl_bridge.dashes import resolve

    reasons, _ = resolve(0, pattern)
    assert reasons and reason in reasons[0]


def test_gap_pattern_paints_exactly_the_gaps():
    from vispy2.mpl_bridge.dashes import resolve, resolve_gaps

    for offset, pattern in ((0.0, (6.0, 2.0)), (3.0, (5.0, 2.0, 1.0)), (1.0, (4.0, 0.0, 2.0, 3.0))):
        _, dash = resolve(offset, pattern)
        _, gaps = resolve_gaps(offset, pattern)
        samples = np.linspace(0, 50, 5001) + 1e-6
        painted = [_on(dash, s) for s in samples]
        gap = [_on(gaps, s) for s in samples]
        assert all(p != g for p, g in zip(painted, gap))


# -- Line2D ---------------------------------------------------------------------------


def test_dashed_line_carries_scaled_pattern_caps_and_joins():
    from gsp.protocol import StrokeCap, StrokeDash, StrokeJoin

    compiled, ax = _compile(lambda ax: ax.plot([0, 1, 2], [0, 1, 0], "--", lw=2))
    (path,) = _paths(compiled)
    # Matplotlib default dashed 3.7/1.6 times the width (lines.scale_dashes), in px.
    assert path.dash == StrokeDash((3.7 * 2 * PX, 1.6 * 2 * PX), 0.0)
    assert path.cap is StrokeCap.BUTT and path.join is StrokeJoin.ROUND  # dash_* defaults.
    assert len(path.positions) == 3  # One stroke, never split into dashes on the CPU.
    assert ax.lines[0].get_linestyle() == "--"  # The source artist is unchanged.


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        (":", (1.0, 1.65)),
        ("-.", (6.4, 1.6, 1.0, 1.6)),
        ((2.0, (4.0, 1.0)), (4.0, 1.0)),
        ((0, (3.0, 1.0, 1.0)), (3.0, 1.0, 1.0, 3.0, 1.0, 1.0)),
    ],
)
def test_standard_strings_and_custom_tuples(style, expected):
    compiled, _ = _compile(lambda ax: ax.plot([0, 1], ls=style, lw=1.0))
    (path,) = _paths(compiled)
    assert path.dash.pattern == pytest.approx([v * PX for v in expected])


def test_unscaled_dashes_and_custom_offset():
    compiled, _ = _compile(
        lambda ax: ax.plot([0, 1], ls=(7.0, (4.0, 2.0)), lw=3.0), **{"lines.scale_dashes": False}
    )
    (path,) = _paths(compiled)
    assert path.dash.pattern == pytest.approx([4.0 * PX, 2.0 * PX])
    assert path.dash.offset == pytest.approx(1.0 * PX)  # 7 mod 6.


def test_masked_gaps_restart_the_pattern_per_subpath():
    y = np.array([0, 1, np.nan, 2, 3, 4.0])
    compiled, _ = _compile(lambda ax: ax.plot(y, "--"))
    (path,) = _paths(compiled)
    assert path.path_lengths == (2, 3) and path.dash is not None


def test_dash_caps_and_joins_follow_the_dash_styles():
    from gsp.protocol import StrokeCap, StrokeJoin

    compiled, _ = _compile(
        lambda ax: ax.plot(
            [0, 1, 0],
            "--",
            dash_capstyle="round",
            dash_joinstyle="miter",
            solid_capstyle="projecting",
        )
    )
    (path,) = _paths(compiled)
    assert path.cap is StrokeCap.ROUND and path.join is StrokeJoin.MITER


def test_gapcolor_paints_the_inverse_pattern_first():
    compiled, _ = _compile(lambda ax: ax.plot([0, 1], "--", gapcolor="red"))
    gaps, line = _paths(compiled)
    assert gaps.id.endswith(":gaps") and tuple(gaps.colors[0]) == (255, 0, 0, 255)
    assert line.dash.pattern == pytest.approx([3.7 * 1.5 * PX, 1.6 * 1.5 * PX])
    assert gaps.dash.pattern == pytest.approx([1.6 * 1.5 * PX, 3.7 * 1.5 * PX])
    assert gaps.dash.offset == pytest.approx(1.6 * 1.5 * PX)


def test_zero_length_dashes_paint_nothing_but_markers_stay():
    compiled, _ = _compile(lambda ax: ax.plot([0, 1], ls=(0, (0.0, 3.0)), marker="o"))
    assert not _paths(compiled)
    assert compiled.scene.visuals  # The markers.


def test_transparent_gap_colours_are_refused():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match="gap colours"):
        _compile(lambda ax: ax.plot([0, 1], "--", gapcolor=(1, 0, 0, 0.5)))


def test_solid_lines_are_unchanged():
    compiled, _ = _compile(lambda ax: ax.plot([0, 1, 2], [0, 1, 0]))
    (path,) = _paths(compiled)
    assert path.dash is None


# -- collections, contours and patches -------------------------------------------------


def test_hlines_linestyles_group_consecutive_segments():
    compiled, _ = _compile(
        lambda ax: ax.hlines([1, 2, 3, 4], 0, 1, linestyles=["--", "--", "-", ":"])
    )
    first, second, third = _paths(compiled)
    assert [p.path_lengths for p in (first, second, third)] == [(2, 2), (2,), (2,)]
    assert first.dash is not None and second.dash is None and third.dash is not None
    assert [p.id[-2:] for p in (first, second, third)] == [":0", ":1", ":2"]
    y = [p.positions[0][1] for p in (first, second, third)]
    assert y == [1.0, 3.0, 4.0]  # Painter order kept.


def test_monochrome_contours_dash_negative_levels():
    x, y = np.meshgrid(np.linspace(-2, 2, 30), np.linspace(-2, 2, 30))
    z = np.sin(x) * np.cos(y)
    compiled, _ = _compile(lambda ax: ax.contour(x, y, z, levels=[-0.5, 0.5], colors="k"))
    dashed = [p for p in _paths(compiled) if p.dash is not None]
    solid = [p for p in _paths(compiled) if p.dash is None]
    assert dashed and solid
    # contour.negative_linestyle "dashed": 3.7/1.6 times the 1.5 pt contour width.
    assert dashed[0].dash.pattern == pytest.approx([3.7 * 1.5 * PX, 1.6 * 1.5 * PX])


def test_dashed_bar_edges_start_at_the_first_corner_with_the_patch_cap():
    from gsp.protocol import StrokeCap

    compiled, _ = _compile(lambda ax: ax.bar([0], [2], width=1, ls="--", ec="k", lw=2))
    (outline,) = [p for p in _paths(compiled) if p.dash is not None]
    np.testing.assert_allclose(
        outline.positions, [[-0.5, 0], [0.5, 0], [0.5, 2], [-0.5, 2], [-0.5, 0]]
    )
    assert outline.cap is StrokeCap.BUTT


def test_dashed_patch_rings_and_step_outlines():
    from matplotlib.patches import Circle

    compiled, _ = _compile(
        lambda ax: (
            ax.add_patch(Circle((0.5, 0.5), 0.3, fill=False, ls=":")),
            ax.hist([1, 2, 2, 3], histtype="step", ls="--"),
        )
    )
    dashed = [p for p in _paths(compiled) if p.dash is not None]
    assert len(dashed) == 2
    ring = np.asarray(dashed[0].positions)
    np.testing.assert_allclose(ring[0], ring[-1])  # Opened at its first vertex.


def test_unsupported_dashed_edges_stay_refused():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match="dashed"):
        _compile(lambda ax: ax.pcolor(np.ones((2, 2)), edgecolors="k", linestyle="--"))


# -- guides and legends -----------------------------------------------------------------


def test_grid_and_spine_dashes_become_guide_styles():
    from gsp.protocol import StrokeDash

    compiled, _ = _compile(
        lambda ax: (ax.plot([0, 1]), ax.grid(ls="--"), ax.spines["left"].set_linestyle(":"))
    )
    x, y = compiled.scene.axis_guides
    grid = StrokeDash((3.7 * 0.8 * PX, 1.6 * 0.8 * PX))  # grid.linewidth 0.8.
    assert x.style.grid_dash == grid and y.style.grid_dash == grid
    assert x.style.spine_dash is None
    # Spines have projecting ends, folded into butt dashes: +w dash, -w gap, w/2 earlier.
    w = 0.8
    assert y.style.spine_dash == StrokeDash(((1.0 * w + w) * PX, (1.65 * w - w) * PX), (w / 2) * PX)
    assert x.style.tick_dash is None and y.style.tick_dash is None  # Markers never dash.


def test_projecting_guide_dashes_fold_exactly_and_overlaps_are_refused():
    from vispy2.mpl_bridge.dashes import project

    assert project((0.0, (3.0, 2.0)), 1.0) == ([], (0.5, (4.0, 1.0)))
    reasons, dash = project((0.0, (3.0, 0.5)), 1.0)
    assert dash is None and "overlap" in reasons[0]
    for offset, pattern, width in ((0.0, (3.0, 2.0), 1.0), (1.5, (2.0, 3.0, 1.0, 2.0), 0.8)):
        _, folded = project((offset, pattern), width)
        samples = np.linspace(0, 30, 3001) + 1e-6
        extended = [
            any(_on((offset, pattern), s + d) for d in np.linspace(-width / 2, width / 2, 41))
            for s in samples
        ]
        assert [_on(folded, s) for s in samples] == extended


def test_solid_guides_keep_the_default_style():
    from gsp.protocol import AxisGuideStyle

    compiled, _ = _compile(lambda ax: (ax.plot([0, 1]), ax.grid(True)))
    assert all(g.style == AxisGuideStyle() for g in compiled.scene.axis_guides)


def test_legend_line_handles_repeat_the_dash():
    compiled, _ = _compile(lambda ax: (ax.plot([0, 1], "-.", label="a"), ax.legend()))
    (legend,) = compiled.scene.legend_guides
    handle = legend.entries[0].handle
    assert handle.dash is not None
    assert handle.dash.pattern == pytest.approx([v * 1.5 * PX for v in (6.4, 1.6, 1.0, 1.6)])


# -- rendering through the Matplotlib reference ------------------------------------------


def test_matplotlib_reference_renders_the_imported_dashes():
    import matplotlib.pyplot as plt
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession

    compiled, _ = _compile(lambda ax: (ax.plot([0, 1], "--", gapcolor="r"), ax.grid(ls=":")))
    session = MatplotlibSession(request=SessionRequest())
    try:
        result = session.render(compiled.scene)
        result.figure.canvas.draw()
        plt.close(result.figure)
    finally:
        session.close()
