"""PLAN-POLAR-1 P7 polar axes on the native runtime (GPU: run under the lock).

Product path (``FigureCanvasNativeInline``, offscreen, one ``require_session("datoviz")``
session each) on the GSP ``afeffac`` wheels with the native ``d0bfc8f59`` wheel. Expected
pixels come from the GSP core math (``view_project`` then ``plane_to_plot_px`` in the native
plot rectangle), which the CPU tests tie to Matplotlib's ``transData``. Shots go to
``VISPY2_POLAR_SHOTS_DIR`` when set.
"""

from __future__ import annotations

import io
import math
import os
from types import SimpleNamespace

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
pytest.importorskip("gsp_datoviz")
pytest.importorskip("datoviz")

from gsp.protocol import (  # noqa: E402
    LogicalPixelRect,
    QueryCoordinateSpace,
    QueryPayload,
    QueryRequest,
    QueryScope,
    QueryStatus,
    ViewKind,
    plane_to_plot_px,
    view_project,
)

SHOTS = os.environ.get("VISPY2_POLAR_SHOTS_DIR")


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
        plot = native_plot_rect(renderer.dvz, renderer.panel)
        scene = canvas._compiled.scene  # noqa: SLF001
        (view,) = scene.views2d
        return SimpleNamespace(
            canvas=canvas,
            session=state.sessions[-1],
            renderer=renderer,
            image=_image(png),
            plot=LogicalPixelRect(plot.x, plot.y, plot.width, plot.height),
            scene=scene,
            view=view,
        )

    mpl_native.configure(session_factory=factory, warn_dense_lines=False)
    state.start = start
    yield state
    for canvas in state.canvases:
        canvas.close()
    mpl_native.configure()


def _shot(name, png):
    if SHOTS and name:
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, f"{name}.png"), "wb") as handle:
            handle.write(png)


def _image(png):
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))


def _px(run, points):
    """Logical px (top-left origin) of DATA (theta, r) points in the native plot rectangle."""
    return plane_to_plot_px(run.view, run.plot, view_project(run.view, np.asarray(points, float)))


def _red(image, centre, radius=10):
    x0, y0 = int(centre[0]) - radius, int(centre[1]) - radius
    win = image[y0 : y0 + 2 * radius + 1, x0 : x0 + 2 * radius + 1, :3].astype(float)
    mask = (win[:, :, 0] - np.max(win[:, :, 1:], axis=2)) > 100
    if not mask.any():
        return None
    ys, xs = np.nonzero(mask)
    return (x0 + float(xs.mean()) + 0.5, y0 + float(ys.mean()) + 0.5)


def _dark(image, centre, radius=1):
    x, y = int(centre[0]), int(centre[1])
    win = image[y - radius : y + radius + 1, x - radius : x + radius + 1, :3].astype(float)
    return bool((win.max(axis=2) < 110).any())


def _polar_figure(**kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(4.8, 4.8), dpi=100)
    return figure, figure.add_subplot(projection="polar", **kwargs)


INSIDE = np.array([[0.3, 0.6], [1.2, 1.4], [2.4, 0.9], [4.0, 1.7], [5.5, 1.1]])


def _marker_figure(*, offset=0.0, direction=1, origin=None, sector=None):
    figure, ax = _polar_figure()
    ax.scatter(*INSIDE.T, s=60, color="r", edgecolors="none")
    ax.set_theta_offset(offset)
    ax.set_theta_direction(direction)
    ax.set_rlim(0.0, 2.0)
    if origin is not None:
        ax.set_rorigin(origin)
    if sector is not None:
        ax.set_thetalim(*sector)
    return figure, ax


@pytest.mark.parametrize(
    "setup",
    [{}, {"offset": math.pi / 2, "direction": -1}, {"origin": -1.0}],
    ids=["default", "compass", "hole"],
)
def test_native_polar_markers_sit_where_the_projection_puts_them(native, setup):
    figure, _ = _marker_figure(**setup)
    run = native.start(figure, shot=f"markers_{'_'.join(setup) or 'default'}")
    assert run.view.kind is ViewKind.VIEW2D_PROJECTED and run.scene.polar_axis_guides
    for expected in _px(run, INSIDE):
        found = _red(run.image, expected)
        assert found is not None, f"no marker near {expected}"
        assert math.dist(found, expected) < 0.75, (found, expected)


def test_native_sector_and_hole_clip_points_outside_the_drawn_region(native):
    figure, ax = _polar_figure()
    keep = np.array([[0.4, 1.2], [1.0, 1.6]])
    # Outside the 0..90 degree sector, and inside the hole (r below rmin).
    drop = np.array([[2.5, 1.2], [0.8, 0.2]])
    ax.scatter(*np.vstack([keep, drop]).T, s=60, color="r", edgecolors="none")
    ax.set_thetalim(0.0, math.pi / 2)
    ax.set_rlim(0.5, 2.0)
    ax.set_rorigin(-0.5)
    run = native.start(figure, shot="sector_hole_clip")
    for expected in _px(run, keep):
        assert _red(run.image, expected) is not None
    for expected in _px(run, drop):
        height, width = run.image.shape[:2]
        if 10 <= expected[0] < width - 10 and 10 <= expected[1] < height - 10:
            assert _red(run.image, expected) is None, expected


def test_native_query_reports_the_source_row_and_exact_theta_r(native):
    figure, _ = _marker_figure(offset=0.4, direction=-1, origin=-0.5)
    run = native.start(figure)
    panel = run.scene.panels[0].id
    for row, point in enumerate(INSIDE):
        result = run.session.query(
            QueryRequest(
                id=f"query:polar:{row}",
                panel_id=panel,
                coordinate=(float(point[0]), float(point[1])),
                coordinate_space=QueryCoordinateSpace.DATA,
                scope=QueryScope.DATA,
                requested_payload=(QueryPayload.IDENTITY, QueryPayload.COORDINATE),
            )
        )
        assert result.status is QueryStatus.HIT and result.item_id == row
        # Exact float64 (theta, r) round trip through the native panel transform.
        assert result.data_coordinate == pytest.approx(tuple(point), rel=1e-9, abs=1e-9)
    for name, point in {"hole": (1.0, -0.2), "outside": (1.0, 2.5), "empty": (3.0, 0.3)}.items():
        result = run.session.query(
            QueryRequest(
                id=f"query:polar:{name}",
                panel_id=panel,
                coordinate=point,
                coordinate_space=QueryCoordinateSpace.DATA,
                scope=QueryScope.DATA,
                requested_payload=(QueryPayload.IDENTITY,),
            )
        )
        assert result.status is QueryStatus.MISS, (name, result.status)


@pytest.mark.parametrize("steps", [1, 50], ids=["chord", "data"])
def test_native_line_follows_chords_or_arcs_like_matplotlib(native, steps):
    figure, ax = _polar_figure()
    (line,) = ax.plot([0.0, math.pi / 2], [1.5, 1.5], color="k", linewidth=2)
    line.get_path()._interpolation_steps = steps  # noqa: SLF001 - Matplotlib's own switch
    ax.set_rlim(0.0, 2.0)
    ax.grid(False)
    run = native.start(figure, shot=f"line_{'chord' if steps == 1 else 'data'}")
    a, b = view_project(run.view, [[0.0, 1.5], [math.pi / 2, 1.5]])
    chord_mid = plane_to_plot_px(run.view, run.plot, [(a + b) / 2])[0]
    arc_mid = _px(run, [[math.pi / 4, 1.5]])[0]
    assert _dark(run.image, chord_mid) is (steps == 1)
    assert _dark(run.image, arc_mid) is (steps > 1)


def test_native_bar_fills_out_to_its_outer_arc(native):
    figure, ax = _polar_figure()
    ax.bar([math.pi / 4], [1.6], width=math.pi / 2, bottom=0.0, color="r", edgecolor="none")
    ax.set_rlim(0.0, 2.0)
    ax.grid(False)
    run = native.start(figure, shot="bar_arc")
    # A chord-filled 90 degree wedge would stop at r = 1.6 cos 45 = 1.13 on the bisector.
    for r in (0.8, 1.4, 1.55):
        assert _red(run.image, _px(run, [[math.pi / 4, r]])[0], radius=1) is not None, r
    assert _red(run.image, _px(run, [[math.pi / 4, 1.7]])[0], radius=1) is None
    assert _red(run.image, _px(run, [[math.pi * 0.75, 1.0]])[0], radius=1) is None
