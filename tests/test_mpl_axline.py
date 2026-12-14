"""Infinite-line slice: Matplotlib AxLine imported as a GSP infinite line, or refused by name."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import InfiniteLineSpace, PathVisual  # noqa: E402
from gsp.protocol.infinite_lines import segment_matches  # noqa: E402

from vispy2.mpl_bridge.extraction import _axline_witness, extract_figure  # noqa: E402
from vispy2.mpl_bridge.semantic import compile_figure  # noqa: E402


def _figure(build, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6, 4), dpi=100)
    ax = figure.subplots(**kwargs)
    build(ax)
    figure.canvas.draw()
    return figure, ax


def _axlines(figure):
    return [a for a in extract_figure(figure).axes[0].artists if a.infinite_line is not None]


def _refusals(figure):
    return [r for a in extract_figure(figure).axes[0].artists for r in a.reasons]


def _sigmoid(ax):
    """The gallery axline figure 0 shape: horizontal, vertical, and a tangent with a slope."""
    t = np.linspace(-10, 10, 100)
    ax.axhline(y=0, color="black", linestyle="--")
    ax.axvline(color="grey")
    ax.axline((0, 0.5), slope=0.25, color="black", linestyle=(0, (5, 5)))
    ax.plot(t, 1 / (1 + np.exp(-t)), linewidth=2)
    ax.set_xlim(-10, 10)


def _fractions(ax):
    """The gallery axline figure 1 shape: transAxes anchors with a data slope."""
    for pos in np.linspace(-2, 1, 10):
        ax.axline((pos, 0), slope=0.5, color="k", transform=ax.transAxes)
    ax.set(xlim=(0, 1), ylim=(0, 1))


@pytest.mark.parametrize("build", [_sigmoid, _fractions])
def test_import_matches_matplotlib_witness(build):
    from matplotlib.lines import AxLine

    figure, ax = _figure(build)
    lines = [c for c in ax.get_children() if type(c) is AxLine]
    imported = _axlines(figure)
    assert len(imported) == len(lines) > 0
    view = (tuple(ax.get_xlim()), tuple(ax.get_ylim()))
    for artist, line in zip(imported, lines):
        witness = _axline_witness(line)
        assert np.array_equal(artist.positions, witness)
        assert artist.path_lengths == (2,)
        spec = artist.infinite_line
        expected = (
            InfiniteLineSpace.PLOT_FRACTION if build is _fractions else InfiniteLineSpace.DATA
        )
        assert spec.space is expected
        assert spec.anchor == tuple(map(float, line.get_xy1()))
        from gsp.protocol import infinite_line_segment

        _, start, stop = infinite_line_segment(spec, *view)
        assert segment_matches(spec, *view, tuple(map(tuple, witness)), (start, stop))[0]


def test_compiled_scene_carries_infinite_lines_with_dash():
    figure, _ = _figure(_sigmoid)
    result = compile_figure(figure)
    scene = getattr(result, "scene", result)
    lines = [v for v in scene.visuals if isinstance(v, PathVisual) and v.infinite_line is not None]
    assert len(lines) == 1
    (line,) = lines
    assert line.infinite_line.slope == 0.25 and line.dash is not None
    # Dash phase: Matplotlib's vertex order (start first) is kept.
    from matplotlib.lines import AxLine

    (source,) = [c for c in figure.axes[0].get_children() if type(c) is AxLine]
    assert np.array_equal(line.positions, _axline_witness(source))


@pytest.mark.parametrize(
    "build, reason",
    [
        (lambda ax: ax.axline((0, 0), slope=1, label="named"), "labelled"),
        (lambda ax: ax.axline((0, 0), slope=1, marker="o"), "markers"),
        (
            lambda ax: ax.axline((0, 0), slope=1, transform=ax.get_xaxis_transform()),
            "neither transData nor transAxes",
        ),
        (lambda ax: (ax.set_xscale("log"), ax.axline((1, 1), (10, 10))), "non-linear scales"),
        (lambda ax: ax.axline((0, 0), (1, 1), alpha=0.5), "transparent"),
    ],
)
def test_named_refusals(build, reason):
    figure, _ = _figure(build)
    assert any(reason in r for r in _refusals(figure)), _refusals(figure)


def test_polar_axes_refuse():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure, _ = _figure(lambda ax: ax.axline((0, 0), slope=1), subplot_kw={"projection": "polar"})
    with pytest.raises(SemanticImportError, match="AxLine"):
        compile_figure(figure)


def test_overridden_transform_refuses():
    from matplotlib.lines import AxLine

    def build(ax):
        line = ax.axline((0, 0), slope=1)
        line.get_transform = lambda: AxLine.get_transform(line)

    figure, _ = _figure(build)
    assert any("overridden" in r for r in _refusals(figure))


def test_witness_requires_matplotlib_transform_chain():
    class Fake:
        def get_transform(self):
            from matplotlib.transforms import IdentityTransform

            return IdentityTransform()

    assert _axline_witness(Fake()) is None


def test_slope_is_finite_or_infinite_never_nan():
    figure, _ = _figure(lambda ax: ax.axline((0, 0), slope=math.inf))
    (line,) = _axlines(figure)
    assert math.isinf(line.infinite_line.slope)
