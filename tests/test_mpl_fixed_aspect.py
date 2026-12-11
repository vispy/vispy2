"""Matplotlib fixed data aspect imported as GSP-SCENE-019 View2D constraints."""

from __future__ import annotations

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

from gsp.protocol import AspectAdjustable, AspectPolicy  # noqa: E402

from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_rcparams():
    with matplotlib.rc_context():
        yield


def _circle(ax):
    t = np.linspace(0, 2 * np.pi, 64)
    ax.plot(3 * np.cos(t), 3 * np.sin(t))


def _figure(ncols=1):
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(1, ncols, squeeze=False)
    for ax in axes.flat:
        _circle(ax)
    return figure, list(axes.flat)


def _views(compiled):
    return {view.panel_id: view for view in compiled.scene.views2d}


def test_auto_aspect_views_stay_auto() -> None:
    figure, _ = _figure()
    (view,) = _views(compile_figure(figure)).values()
    assert view.aspect_policy is AspectPolicy.AUTO and not view.fixed_aspect


@pytest.mark.parametrize(
    ("configure", "adjustable", "ratio", "anchor"),
    [
        (lambda ax: ax.set_aspect("equal"), AspectAdjustable.BOX, 1.0, (0.5, 0.5)),
        (lambda ax: ax.axis("equal"), AspectAdjustable.DATALIM, 1.0, (0.5, 0.5)),
        (lambda ax: ax.axis("scaled"), AspectAdjustable.BOX, 1.0, (0.5, 0.5)),
        (lambda ax: ax.set_aspect(2.0, anchor="W"), AspectAdjustable.BOX, 2.0, (0.0, 0.5)),
        (lambda ax: ax.set_aspect(0.5, anchor="N"), AspectAdjustable.BOX, 0.5, (0.5, 0.0)),
        (lambda ax: ax.set_aspect(1.0, anchor=(0.25, 0.0)), AspectAdjustable.BOX, 1.0, (0.25, 1.0)),
    ],
)
def test_fixed_aspect_becomes_a_view_constraint(configure, adjustable, ratio, anchor) -> None:
    figure, (ax,) = _figure()
    configure(ax)
    figure.canvas.draw()
    resolved = (*ax.get_xlim(), *ax.get_ylim())
    compiled = compile_figure(figure)
    (view,) = _views(compiled).values()
    assert view.aspect_policy is AspectPolicy.EQUAL
    assert view.aspect_adjustable is adjustable
    assert view.data_aspect == ratio and view.aspect_anchor == anchor
    # Limits are Matplotlib's resolved limits, so datalim expansion is already applied.
    assert (*view.x_range, *view.y_range) == pytest.approx(resolved)
    assert any(d.code == "native-fixed-aspect" for d in compiled.report)


def test_box_aspect_keeps_the_grid_slot_as_panel_allocation() -> None:
    figure, (left, right) = _figure(ncols=2)
    right.set_aspect("equal")
    compiled = compile_figure(figure)
    reference, _ = _figure(ncols=2)
    expected = compile_figure(reference)
    slots = {p.panel_id: p.allocation_rect for p in compiled.scene.panel_layout.placements}
    assert slots == {p.panel_id: p.allocation_rect for p in expected.scene.panel_layout.placements}
    assert _views(compiled)["mpl:axes:1"].fixed_aspect


def test_nearest_image_default_aspect_is_equal_box() -> None:
    import matplotlib.pyplot as plt

    figure, ax = plt.subplots()
    ax.imshow(np.arange(12.0).reshape(3, 4), interpolation="nearest")
    (view,) = _views(compile_figure(figure)).values()
    assert view.aspect_policy is AspectPolicy.EQUAL
    assert view.aspect_adjustable is AspectAdjustable.BOX


def test_box_aspect_with_a_box_adjustable_data_aspect_is_refused() -> None:
    figure, (ax,) = _figure()
    ax.set_box_aspect(1.0)  # Matplotlib switches adjustable to 'datalim' here ...
    ax.set_aspect("equal", adjustable="box")  # ... and this switches it back.
    with pytest.raises(SemanticImportError, match="box-adjustable data aspect"):
        compile_figure(figure)


def test_fixed_aspect_with_logit_scale_is_refused() -> None:
    # Log and symlog scales are imported (test_mpl_log_scale.py, test_mpl_minor_ticks.py);
    # other nonlinear scales are not.
    figure, (ax,) = _figure()
    ax.set_aspect("equal")
    ax.set_xscale("logit")
    with pytest.raises(SemanticImportError, match="nonlinear scales"):
        compile_figure(figure)


def test_fixed_aspect_with_symlog_scale_keeps_the_scale() -> None:
    # GSP-SCENE-029: fixed data aspects work in scaled space, as in Matplotlib.
    figure, (ax,) = _figure()
    ax.set_aspect("equal")
    ax.set_xscale("symlog")
    (view,) = compile_figure(figure).scene.views2d
    assert view.x_scale.kind.value == "symlog" and view.fixed_aspect
