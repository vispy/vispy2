"""Matplotlib text boxes and annotation arrows become live TextVisual decorations."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

ARROW: dict[str, Any] = {"arrowstyle": "->"}
OFFSET: dict[str, Any] = {"xytext": (20, 30), "textcoords": "offset points"}
PX = 100 / 72


def _axes() -> tuple[Any, Any]:
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot([0.0, 10.0], [0.0, 10.0])
    ax.set(xlim=(0, 10), ylim=(0, 10))
    return figure, ax


def _text(figure: Any) -> Any:
    from gsp.protocol import TextVisual
    from vispy2.mpl_bridge import compile_figure

    (text,) = [v for v in compile_figure(figure).scene.visuals if isinstance(v, TextVisual)]
    return text


def test_annotation_keeps_its_anchor_box_and_arrow() -> None:
    figure, ax = _axes()
    ax.annotate(
        "peak", xy=(5, 5), arrowprops=ARROW, bbox=dict(boxstyle="round", fc="yellow"), **OFFSET
    )
    text = _text(figure)
    np.testing.assert_array_equal(text.positions, [[5.0, 5.0]])
    np.testing.assert_allclose(text.offset_values(), [[20 * PX, 30 * PX]], rtol=1e-6)
    assert text.box.face_rgba == (255, 255, 0, 255) and text.box.edge_rgba == (0, 0, 0, 255)
    assert text.box.pad_px == pytest.approx(3 * PX) == text.box.radius_px
    assert text.arrow.head_length_px == pytest.approx(4 * PX)
    assert text.arrow.head_width_px == pytest.approx(2 * PX)
    assert text.arrow.tip_gap_px == pytest.approx(2 * PX)


def test_arrow_geometry_matches_matplotlib() -> None:
    from gsp.protocol.text_box import decoration_strokes
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    figure, ax = _axes()
    artist = ax.annotate("peak", xy=(5, 5), arrowprops=ARROW, **OFFSET)
    text = _text(figure)
    canvas = FigureCanvasAgg(figure)
    canvas.draw()
    renderer = canvas.get_renderer()
    artist.update_positions(renderer)
    (shaft, _head), _ = artist.arrow_patch._get_path_in_displaycoord()
    width = type(artist).__mro__[1].get_window_extent(artist, renderer).width
    ours = decoration_strokes(text, [width]).offsets_px[0] + ax.transData.transform((5, 5))
    np.testing.assert_allclose(ours, shaft.vertices[[0, -1]], atol=1.5)


def test_axes_fraction_text_keeps_a_translucent_box() -> None:
    from gsp.protocol import CoordinateSpace

    figure, ax = _axes()
    ax.text(
        0.05,
        0.95,
        "mu = 1\nsigma = 2",
        transform=ax.transAxes,
        va="top",
        bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.5),
    )
    text = _text(figure)
    assert text.coordinate_space is CoordinateSpace.AXES and len(text.texts) == 2
    assert text.box.face_rgba == (245, 222, 179, 128)


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (lambda ax: ax.text(5, 5, "a", bbox=dict(boxstyle="sawtooth")), "box style Sawtooth"),
        (lambda ax: ax.text(5, 5, "a", bbox=dict(ls="--")), "dashed edge"),
        (lambda ax: ax.text(5, 5, "a", bbox=dict(boxstyle="round", fc="none")), "rounded edge"),
        (lambda ax: ax.text(5, 5, "$x$", bbox=dict(fc="w")), "mathtext"),
        (lambda ax: ax.text(0.01, 5, "a", bbox=dict(fc="w")), "outside the axes"),
        (lambda ax: ax.annotate("a", (5, 5), (6, 6), arrowprops={}), "without an arrowstyle"),
        (lambda ax: ax.annotate("a", (5, 5), (6, 6), arrowprops=ARROW), "not offset"),
        (
            lambda ax: ax.annotate("a", (5, 5), arrowprops={"arrowstyle": "fancy"}, **OFFSET),
            "arrow style Fancy",
        ),
        (
            lambda ax: ax.annotate(
                "a", (5, 5), arrowprops={**ARROW, "connectionstyle": "arc3,rad=0.2"}, **OFFSET
            ),
            "curved connection",
        ),
    ],
)
def test_unrepresented_decorations_are_refused(build: Any, reason: str) -> None:
    from vispy2.mpl_bridge import SemanticImportError

    figure, ax = _axes()
    build(ax)
    with pytest.raises(SemanticImportError, match=reason):
        _text(figure)
