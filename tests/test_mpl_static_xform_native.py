"""ARCH-XFORM-1 X5 static panels on the native runtime (GPU: run under the lock).

Product path (``FigureCanvasNativeInline``, offscreen, one ``require_session("datoviz")``
session each) on the runtime GSP qualified: GSP ``e92c4c0`` wheels with native checkpoint 2
``f2ecc3d7d``. A static panel is an ordinary linear View2D over Matplotlib's projected plane,
so every expected pixel is the projected value (Matplotlib's ``transform_non_affine`` at
import) in the native plot rectangle. Shots go to ``VISPY2_XFORM_SHOTS_DIR`` when set.
"""

from __future__ import annotations

import ctypes
import io
import math
import os
from types import SimpleNamespace

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
pytest.importorskip("gsp_datoviz")
pytest.importorskip("datoviz")

import gsp.protocol as protocol  # noqa: E402
from gsp.protocol import InverseStatus  # noqa: E402

if not hasattr(protocol, "secondary_guide_tick_piece"):
    pytest.skip("GSP predates the paired AXES-2 qualification (e92c4c0)", allow_module_level=True)

from vispy2.mpl_bridge.semantic import SemanticImportError  # noqa: E402
from vispy2.mpl_bridge.static_xform import STATIC_NAVIGATION  # noqa: E402

SHOTS = os.environ.get("VISPY2_XFORM_SHOTS_DIR")


@pytest.fixture
def native():
    from vispy2 import mpl_native, mpl_native_inline
    from vispy2.session import require_session

    state = SimpleNamespace(sessions=[], renderers=[], canvases=[])

    def factory():
        session = require_session("datoviz", extra="datoviz")
        render = session.render

        def recording(scene, **kwargs):
            renderer = render(scene, **kwargs)
            state.renderers.append(renderer)
            return renderer

        session.render = recording
        state.sessions.append(session)
        return session

    def start(figure, *, shot=None):
        from gsp_datoviz._fixed_aspect import native_plot_rect

        mpl_native_inline.configure(device_scale=1)
        canvas = mpl_native_inline.FigureCanvasNativeInline(figure)
        state.canvases.append(canvas)
        canvas.draw()
        png = canvas.capture_png_bytes()
        _shot(shot, png)
        renderer = state.renderers[-1]
        return SimpleNamespace(
            canvas=canvas,
            session=state.sessions[-1],
            renderer=renderer,
            image=_image(png),
            plot=native_plot_rect(renderer.dvz, renderer.panel),
            scene=canvas._compiled.scene,  # noqa: SLF001
        )

    mpl_native.configure(session_factory=factory, warn_dense_lines=False)
    state.start = start
    yield state
    for canvas in state.canvases:
        canvas.close()
    mpl_native.configure()
    mpl_native_inline.configure()


def _shot(name, png):
    if SHOTS and name:
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, f"{name}.png"), "wb") as handle:
            handle.write(png)


def _image(png):
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))


def _px(plot, view, xy):
    """Logical px of a projected-plane point in the native plot rectangle (top-left origin)."""
    (x0, x1), (y0, y1) = view.x_range, view.y_range
    return (
        plot.x + plot.width * (xy[0] - x0) / (x1 - x0),
        plot.y + plot.height * (1.0 - (xy[1] - y0) / (y1 - y0)),
    )


def _centroid(image, centre, channel=0, radius=12):
    x0, y0 = int(centre[0]) - radius, int(centre[1]) - radius
    win = image[y0 : y0 + 2 * radius + 1, x0 : x0 + 2 * radius + 1, :3].astype(float)
    other = np.max(np.delete(win, channel, axis=2), axis=2)
    mask = (win[:, :, channel] - other) > 100
    if not mask.any():
        return None
    ys, xs = np.nonzero(mask)
    return (x0 + float(xs.mean()) + 0.5, y0 + float(ys.mean()) + 0.5)


def _tick_labels(renderer, side):
    """(data value, label centre px) of the native tick labels on ``side``."""
    dvz = renderer.dvz
    snapshot = dvz.dvz_panel_resolve_frame(renderer.panel)
    out = []
    try:
        for index in range(dvz.dvz_panel_frame_guide_count(snapshot)):
            record = dvz.DvzGuideLayout()
            if not dvz.dvz_panel_frame_guide_layout(snapshot, index, ctypes.byref(record)):
                continue
            if int(record.part) != int(dvz.DVZ_GUIDE_PART_TEXT) or not record.has_data_value:
                continue
            if not (record.has_axis and int(record.axis_side) == int(side)):
                continue
            box = record.box_px
            out.append(
                (
                    float(record.data_value),
                    (float(box.x) + float(box.width) / 2.0, float(box.y) + float(box.height) / 2),
                )
            )
    finally:
        dvz.dvz_panel_frame_unref(snapshot)
    return sorted(out)


def _matplotlib_box(figure, ax):
    """Matplotlib's plot box as a top-left logical-px rectangle."""
    figure.draw_without_rendering()
    box = ax.bbox
    return (box.x0, figure.bbox.height - box.y1, box.width, box.height)


POINTS = np.array([[60.0, 0.04], [200.0, 0.36], [340.0, 0.81]])


def _function_figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    x = np.arange(400.0)
    ax.plot(x, np.linspace(0.002, 1, 400), color="k", linewidth=1)
    ax.scatter(*POINTS.T, s=150, color="r", edgecolors="none")
    ax.set_yscale("function", functions=(np.sqrt, np.square))
    ax.set_yticks(np.arange(0, 1.2, 0.2))
    ax.grid(True)
    return figure, ax


def test_native_function_panel_draws_matplotlibs_projected_plane(native):
    figure, ax = _function_figure()
    projected = ax.transData.transform_non_affine(POINTS)
    run = native.start(figure, shot="function_panel")
    (adaptation,) = run.canvas.adaptations
    assert adaptation.transform == "y:scale:function" and not adaptation.live_native
    (view,) = run.scene.views2d
    for point in projected:
        expected = _px(run.plot, view, point)
        found = _centroid(run.image, expected)
        assert found is not None, f"no marker near {expected}"
        assert math.dist(found, expected) < 0.75, (found, expected)


def test_native_pick_reports_the_source_row_and_readout_stays_unsupported(native):
    from gsp.protocol import QueryCoordinateSpace, QueryPayload, QueryRequest, QueryScope

    figure, ax = _function_figure()
    projected = ax.transData.transform_non_affine(POINTS)
    run = native.start(figure)
    (view,) = run.scene.views2d
    for row, point in enumerate(projected):
        px = _px(run.plot, view, point)
        result = run.session.query(
            QueryRequest(
                id=f"query:static:{row}",
                panel_id=run.scene.panels[0].id,
                coordinate=(float(px[0]), float(px[1])),
                coordinate_space=QueryCoordinateSpace.PANEL,
                scope=QueryScope.DATA,
                requested_payload=(QueryPayload.IDENTITY,),
            )
        )
        assert result.hit and result.visual_id == "mpl:artist:0:1"
        assert result.item_id == row  # exact source row
        # The session reads the View2D plane; the source value needs Matplotlib's inverse.
        assert result.data_coordinate[1] == pytest.approx(point[1], abs=2 / run.plot.height)
        readout = run.canvas.source_readout(0, result.data_coordinate)
        assert readout.status == InverseStatus.UNSUPPORTED.value and readout.source is None


def test_native_pan_moves_the_projected_plane_and_ticks_stay_frozen(native):
    from gsp.protocol import LogicalPixelRect, pan_view2d

    figure, ax = _function_figure()
    projected = ax.transData.transform_non_affine(POINTS)
    run = native.start(figure)
    (view,) = run.scene.views2d
    spec = next(g for g in run.scene.axis_guides if g.id.endswith(":y")).tick_spec
    side = run.renderer.dvz.DVZ_AXIS_SIDE_LEFT
    before = _tick_labels(run.renderer, side)
    assert [v for v, _ in before] == pytest.approx(
        [v for v in spec.explicit_values if view.y_range[0] <= v <= view.y_range[1]]
    )
    rect = LogicalPixelRect(run.plot.x, run.plot.y, run.plot.width, run.plot.height)
    after = pan_view2d(view, rect, 40.0, 30.0)
    run.renderer.apply_retained_view2d_navigation(after)
    png = bytes(run.renderer.capture_png_bytes())
    _shot("function_panel_panned", png)
    image = _image(png)
    for point in projected:
        expected = _px(run.plot, after, point)
        found = _centroid(image, expected)
        assert found is not None and math.dist(found, expected) < 0.75, (found, expected)
    moved = _tick_labels(run.renderer, side)
    lo, hi = sorted(after.y_range)
    # Frozen: only the explicit import-time ticks, at their projected values (no new ones).
    assert [v for v, _ in moved] == pytest.approx(
        [v for v in spec.explicit_values if lo <= v <= hi]
    )
    # Each surviving label moved with the plane, exactly by the pan (no relayout).
    old = dict(before)
    shift = _px(run.plot, after, (0.0, 0.0))[1] - _px(run.plot, view, (0.0, 0.0))[1]
    kept = [(v, centre) for v, centre in moved if v in old]
    assert len(kept) >= 3
    for value, (_, y) in kept:
        assert y - old[value][1] == pytest.approx(shift, abs=1.0)


def _hammer_figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(5.0, 3.0), dpi=100)
    ax = figure.add_subplot(projection="hammer")
    points = np.array([[-2.0, 0.5], [0.3, -0.7], [1.9, 1.1]])
    # Above the grid (zorder 1.5), whose lines would bite into the measured red discs.
    ax.scatter(*points.T, s=80, color="r", edgecolors="none", zorder=3)
    ax.grid(True)
    return figure, ax, points


def test_native_hammer_keeps_matplotlibs_plot_box_and_refuses_a_window(native):
    figure, ax, points = _hammer_figure()
    box = _matplotlib_box(figure, ax)
    projected = ax.transData.transform_non_affine(points)
    run = native.start(figure, shot="hammer")
    plot = (run.plot.x, run.plot.y, run.plot.width, run.plot.height)
    assert plot == pytest.approx(box, abs=1.0)
    (view,) = run.scene.views2d
    for point in projected:
        expected = _px(run.plot, view, point)
        found = _centroid(run.image, expected)
        assert found is not None and math.dist(found, expected) < 0.75, (found, expected)
    # Latitude labels sit left of the ellipse, outside the plot box: drawn, not clipped.
    left = run.image[int(run.plot.y) : int(run.plot.y + run.plot.height), : int(run.plot.x) - 2]
    assert int((left[..., :3].max(axis=2) < 128).sum()) > 50
    from vispy2.mpl_native import _require_static_navigation

    # The window path (FigureCanvasNative._show) checks this before session.show().
    with pytest.raises(SemanticImportError, match=STATIC_NAVIGATION):
        _require_static_navigation(run.canvas._compiled)  # noqa: SLF001


def test_native_static_secondary_ticks_sit_where_matplotlib_drew_them(native):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    x1 = np.arange(2, 11, 0.4)
    ax.plot(x1, x1**2, color="k")
    x1n = np.linspace(0, 20, 201)
    secax = ax.secondary_xaxis(
        "top", functions=(lambda x: np.interp(x, x1n, x1n**2), lambda x: np.interp(x, x1n**2, x1n))
    )
    secax.set_xticks([10, 20, 40, 60, 80, 100])
    figure.draw_without_rendering()
    lo, hi = sorted(secax.get_xlim())
    drawn = [t for t in secax.get_xticks() if lo <= t <= hi]
    parents = [float(np.interp(t, x1n**2, x1n)) for t in drawn]
    run = native.start(figure, shot="secondary_interp")
    ticks = _tick_labels(run.renderer, run.renderer.dvz.DVZ_AXIS_SIDE_TOP)
    assert [v for v, _ in ticks] == pytest.approx(parents, abs=1e-9)
    (view,) = run.scene.views2d
    for value, (centre, _) in ticks:
        assert centre == pytest.approx(_px(run.plot, view, (value, 0.0))[0], abs=1.5)


def test_native_curvilinear_axisartist_keeps_matplotlibs_box_and_line(native):
    from matplotlib.figure import Figure
    from mpl_toolkits.axisartist import Axes
    from mpl_toolkits.axisartist.grid_helper_curvelinear import GridHelperCurveLinear

    figure = Figure(figsize=(4.0, 4.0), dpi=100)
    grid = GridHelperCurveLinear((lambda x, y: (x, y - x), lambda x, y: (x, y + x)))
    ax = figure.add_subplot(axes_class=Axes, grid_helper=grid)
    for name in ax.axis:
        ax.axis[name].major_ticks.set_tick_out(False)
    ax.scatter([3.0, 6.0], [5.0, 7.0], s=80, color="r", edgecolors="none", zorder=3)
    ax.set_xlim(0.3, 9.7)
    ax.set_ylim(0.1, 9.9)
    ax.grid(True, zorder=0)
    box = _matplotlib_box(figure, ax)
    run = native.start(figure, shot="curvilinear")
    assert (run.plot.x, run.plot.y, run.plot.width, run.plot.height) == pytest.approx(box, abs=1.0)
    (view,) = run.scene.views2d
    for point in ((3.0, 5.0), (6.0, 7.0)):
        expected = _px(run.plot, view, point)
        found = _centroid(run.image, expected)
        assert found is not None and math.dist(found, expected) < 0.75, (found, expected)
    below = run.image[
        int(run.plot.y + run.plot.height) + 2 :, int(run.plot.x) : int(run.plot.x + run.plot.width)
    ]
    assert int((below[..., :3].max(axis=2) < 128).sum()) > 50  # bottom tick labels drawn
