"""Rotated x tick labels imported as GSP-SCENE-025 rotations (Matplotlib xtick rule)."""

import math

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot(np.arange(5.0), np.arange(5.0))
    ax.set_xticks(range(5), labels=["alpha", "beta", "gamma", "delta", "epsilon"])
    return figure, ax


def _x_guide(figure):
    from vispy2.mpl_bridge import compile_figure

    scene = compile_figure(figure).scene
    return next(g for g in scene.axis_guides if g.dimension.value == "x")


def test_xtick_mode_rotation_is_imported():
    figure, ax = _figure()
    ax.tick_params("x", rotation=45, rotation_mode="xtick")
    assert _x_guide(figure).tick_label_rotation_rad == pytest.approx(math.radians(45))


def test_default_mode_with_the_xtick_anchor_is_imported():
    from matplotlib.pyplot import setp

    figure, ax = _figure()
    setp(ax.get_xticklabels(), rotation=-30, ha="left")
    assert _x_guide(figure).tick_label_rotation_rad == pytest.approx(math.radians(-30))
    figure, ax = _figure()
    ax.tick_params("x", rotation=90)
    assert _x_guide(figure).tick_label_rotation_rad == pytest.approx(math.radians(90))


def test_other_rotated_alignments_are_refused():
    from matplotlib.pyplot import setp
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _figure()
    setp(ax.get_xticklabels(), rotation=45, ha="center")
    with pytest.raises(SemanticImportError, match="xtick alignment"):
        compile_figure(figure)
    figure, ax = _figure()
    ax.tick_params("y", rotation=45)
    with pytest.raises(SemanticImportError, match="rotated tick labels are unsupported"):
        compile_figure(figure)


def test_unrotated_labels_keep_zero_rotation():
    figure, _ = _figure()
    assert _x_guide(figure).tick_label_rotation_rad == 0.0


@pytest.mark.parametrize(("angle", "anchor"), [(-30, "right"), (45, "left"), (90, "center")])
def test_top_tick_rotation_preserves_angle_and_mirrors_anchor(angle, anchor):
    from matplotlib.pyplot import setp
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, ax = _figure()
    ax.xaxis.tick_top()
    ax.tick_params("x", rotation=angle, rotation_mode="xtick")
    assert _x_guide(figure).tick_label_rotation_rad == pytest.approx(math.radians(angle))
    setp(ax.get_xticklabels(), rotation_mode="default", ha=anchor)
    assert _x_guide(figure).tick_label_rotation_rad == pytest.approx(math.radians(angle))
    setp(ax.get_xticklabels(), va="top")
    with pytest.raises(SemanticImportError, match="bottom edge"):
        compile_figure(figure)
    setp(ax.get_xticklabels(), va="bottom", ha="left" if anchor != "left" else "right")
    with pytest.raises(SemanticImportError, match="xtick alignment"):
        compile_figure(figure)
