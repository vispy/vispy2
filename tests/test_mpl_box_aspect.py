"""Matplotlib set_box_aspect imported as GSP-SCENE-024 View2D.box_aspect."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(figure):
    from vispy2.mpl_bridge import compile_figure

    return compile_figure(figure)


def _figure(ncols=1, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    axes = np.atleast_1d(figure.subplots(ncols=ncols, **kwargs))
    for index, ax in enumerate(axes):
        ax.plot([0.0, 5.0 + index], [0.0, 10.0])
    return figure, axes


def test_box_aspect_becomes_view_box_aspect_with_its_anchor():
    figure, (ax,) = _figure()
    ax.set_box_aspect(0.5)
    ax.set_anchor("W")
    compiled = _compile(figure)
    (view,) = compiled.scene.views2d
    assert view.box_aspect == 0.5 and not view.fixed_aspect
    assert view.aspect_anchor == (0.0, 0.5)
    assert any(d.code == "native-box-aspect" for d in compiled.report)


def test_shared_axes_with_box_aspects_are_refused():
    from vispy2.mpl_bridge import SemanticImportError

    figure, axes = _figure(ncols=2, sharey=True)
    for ax in axes:
        ax.set_box_aspect(1)
    with pytest.raises(SemanticImportError, match="box aspect on shared axes"):
        _compile(figure)


def test_box_aspect_with_a_datalim_data_aspect():
    figure, (ax,) = _figure()
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_box_aspect(0.5)
    (view,) = _compile(figure).scene.views2d
    assert view.fixed_aspect and view.box_aspect == 0.5
    assert view.aspect_adjustable.value == "datalim"
