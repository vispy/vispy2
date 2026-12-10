"""Axes-fraction text imported as GSP-SCENE-023 AXES TextVisuals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    x = np.linspace(0.0, 10.0, 50)
    ax.plot(x, np.sin(x))
    return figure, ax


def _texts(scene):
    from gsp.protocol import TextVisual

    return [v for v in scene.visuals if isinstance(v, TextVisual)]


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def test_transaxes_text_becomes_axes_text():
    from gsp.protocol import CoordinateSpace

    figure, ax = _figure()
    ax.text(0.05, 0.9, "(a)", transform=ax.transAxes)
    (text,) = _texts(_compile(figure).scene)
    assert text.coordinate_space is CoordinateSpace.AXES
    assert np.allclose(text.positions, [[0.05, 0.9]])


def test_axes_fraction_annotation_with_point_offset_becomes_axes_text():
    from gsp.protocol import CoordinateSpace

    figure, ax = _figure()
    ax.annotate(
        "note", (0.5, 0.5), xycoords="axes fraction", xytext=(4, -4), textcoords="offset points"
    )
    (text,) = _texts(_compile(figure).scene)
    assert text.coordinate_space is CoordinateSpace.AXES
    assert np.allclose(text.positions, [[0.5, 0.5]])
    assert text.offset_px is not None


def test_data_text_stays_data_and_mixed_annotation_is_refused():
    from gsp.protocol import CoordinateSpace
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure, ax = _figure()
    ax.text(2.0, 0.5, "data")
    (text,) = _texts(_compile(figure).scene)
    assert text.coordinate_space is CoordinateSpace.DATA

    figure, ax = _figure()
    ax.annotate("mixed", (0.5, 0.5), xycoords="axes fraction", xytext=(2.0, 0.5), textcoords="data")
    with pytest.raises(SemanticImportError):
        _compile(figure)


def test_figure_transform_text_is_still_refused():
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure, ax = _figure()
    ax.text(0.5, 0.5, "fig", transform=figure.transFigure)
    with pytest.raises(SemanticImportError):
        _compile(figure)
