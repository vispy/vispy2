"""Filled stairs and stepfilled histograms as exact per-bin rectangles."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    build(ax)
    return compile_figure(figure)


def _area(positions):
    t = np.asarray(positions, dtype=np.float64).reshape(-1, 3, 2)
    u, v = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    return np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) / 2


def _covered(positions, point):
    """Whether ``point`` lies inside any triangle (strict interior)."""
    t = np.asarray(positions, dtype=np.float64).reshape(-1, 3, 2)
    p = np.asarray(point, dtype=np.float64)

    def cross(a, b):
        return (b[:, 0] - a[:, 0]) * (p[1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (p[0] - a[:, 0])

    c = np.stack([cross(t[:, 0], t[:, 1]), cross(t[:, 1], t[:, 2]), cross(t[:, 2], t[:, 0])], 1)
    return int(np.sum(np.all(c > 0, axis=1) | np.all(c < 0, axis=1)))


@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
@pytest.mark.parametrize("baseline", [0.0, 0.5, [0.0, -1.0, 1.0, 0.0]])
def test_filled_stairs_are_exact_bins(orientation, baseline):
    values = np.array([1.0, 2.0, -0.5, 3.0])
    edges = np.array([0.0, 1.0, 2.5, 3.0, 5.0])
    compiled = _compile(
        lambda ax: ax.stairs(
            values, edges, baseline=baseline, fill=True, color="#2878c8", orientation=orientation
        )
    )
    (visual,) = compiled.scene.visuals
    assert type(visual).__name__ == "PrimitiveVisual"
    base = np.broadcast_to(np.asarray(baseline, dtype=np.float64), values.shape)
    expected = np.diff(edges) * np.abs(values - base)
    np.testing.assert_allclose(_area(visual.positions).reshape(-1, 2).sum(1), expected)
    assert np.all(np.asarray(visual.colors) == [40, 120, 200, 255])
    assert any(d.code == "native-filled-steps" for d in compiled.report)
    # Every bin centre is covered exactly once (no gap, no overlap); outside is empty.
    for x0, x1, b, v in zip(edges[:-1], edges[1:], base, values):
        point = (x0 + 0.31831 * (x1 - x0), b + 0.61803 * (v - b))
        if orientation == "horizontal":
            point = point[::-1]
        assert _covered(visual.positions, point) == 1


def test_filled_stairs_skip_nan_bins():
    compiled = _compile(lambda ax: ax.stairs([1, np.nan, 3], [0, 1, 2, 3], fill=True))
    assert len(compiled.scene.visuals[0].positions) == 12


@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_stepfilled_histograms_equal_bar_areas(orientation):
    rng = np.random.default_rng(3)
    data = [rng.normal(0, 1, 200), rng.normal(1, 0.5, 120)]
    keep = {}

    def build(ax):
        keep["n"], keep["bins"], _ = ax.hist(
            data, bins=12, histtype="stepfilled", stacked=True, orientation=orientation
        )

    compiled = _compile(build)
    visuals = compiled.scene.visuals
    assert len(visuals) == 2
    widths = np.diff(keep["bins"])
    tops = np.asarray(keep["n"])
    expected = sorted(np.sum(widths * (u - lo)) for u, lo in zip(tops, [0 * tops[0], tops[0]]))
    np.testing.assert_allclose(sorted(_area(v.positions).sum() for v in visuals), expected)
    for lower, upper in zip([np.zeros_like(tops[0]), tops[0]], tops):
        visual = next(
            v
            for v in visuals
            if np.isclose(_area(v.positions).sum(), np.sum(widths * (upper - lower)))
        )
        centres = keep["bins"][:-1] + 0.31831 * widths
        for c, lo, hi in zip(centres, lower, upper):
            if hi > lo:
                point = (c, lo + 0.61803 * (hi - lo))
                if orientation == "horizontal":
                    point = point[::-1]
                assert _covered(visual.positions, point) == 1


def test_stepfilled_vertex_count_is_fixed_by_bins():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    counts = set()
    for seed in range(3):
        figure = Figure()
        figure.subplots().hist(
            np.random.default_rng(seed).normal(0, 1, 50),
            bins=np.linspace(-3, 3, 9),
            histtype="stepfilled",
        )
        counts.add(len(compile_figure(figure).scene.visuals[0].positions))
    assert len(counts) == 1


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax: ax.stairs([1, 2], fill=True, alpha=0.5), "transparent"),
        (lambda ax: ax.stairs([1, 2], fill=True, edgecolor="black", linewidth=2), "edge strokes"),
        (lambda ax: ax.stairs([1, 2], fill=True, hatch="//"), "hatch"),
        (lambda ax: ax.hist([1, 2, 2], histtype="stepfilled", edgecolor="k"), "edge strokes"),
        (
            lambda ax: ax.fill(
                [0, 4, 4, 2, 2, 4, 4, 1, 1, 0.5, 0.5, 0],
                [0, 0, 1.5, 1.5, 2.5, 2.5, 4, 4, 3, 3, 4, 4],
            ),
            "monotone staircase",
        ),
        (lambda ax: ax.fill([0, 1, 0.3], [0, 0, 1]), "axis-aligned"),
    ],
)
def test_filled_step_refusals(build, match):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)
