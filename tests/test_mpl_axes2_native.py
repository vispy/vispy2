"""ARCH-AXES-2 paired native qualification of the VisPy2 importer (GPU: run under the lock).

Real Matplotlib figures go through the product path (``FigureCanvasNativeInline``, offscreen,
one ``require_session("datoviz")`` session each) on the runtime GSP qualified: GSP
``e92c4c0`` wheels with native checkpoint 2 ``f2ecc3d7d``. Every expected pixel comes from
Matplotlib's own limits (analytic oracle in the native plot rectangle), never from a fixture
hash. Shots go to ``VISPY2_AXES2_SHOTS_DIR`` when it is set.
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

if not hasattr(protocol, "secondary_guide_tick_piece"):
    pytest.skip("GSP predates the paired AXES-2 qualification (e92c4c0)", allow_module_level=True)

SHOTS = os.environ.get("VISPY2_AXES2_SHOTS_DIR")
RED, GREEN, BLUE = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)


@pytest.fixture
def native():
    from vispy2 import mpl_native, mpl_native_inline
    from vispy2.session import require_session

    state = SimpleNamespace(sessions=[], renderers=[], canvases=[])

    def factory():
        session = require_session("datoviz", extra="datoviz")
        if session.capabilities.layout_capability.view2d_axes != protocol.AXES2_CAPABILITIES:
            session.close()
            pytest.skip("runtime is not qualified for AXES-2")
        render = session.render

        def recording(scene, **kwargs):
            renderer = render(scene, **kwargs)
            state.renderers.append(renderer)
            return renderer

        session.render = recording
        state.sessions.append(session)
        return session

    def start(figure, *, device_scale=1, shot=None):
        from gsp_datoviz._fixed_aspect import native_plot_rect

        mpl_native_inline.configure(device_scale=device_scale)
        canvas = mpl_native_inline.FigureCanvasNativeInline(figure)
        state.canvases.append(canvas)
        canvas.draw()
        png = canvas.capture_png_bytes()
        if SHOTS and shot:
            os.makedirs(SHOTS, exist_ok=True)
            with open(os.path.join(SHOTS, f"{shot}.png"), "wb") as handle:
                handle.write(png)
        renderer = state.renderers[-1]
        return SimpleNamespace(
            canvas=canvas,
            session=state.sessions[-1],
            renderer=renderer,
            png=png,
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


def _figure():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    return figure, figure.subplots()


def _image(png):
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))


def _px(plot, x, y, xlim, ylim, *, xlog=False, ylog=False, scale=1.0):
    """Analytic logical-px centre of a data point in the native plot rectangle."""

    def fraction(v, lim, log):
        if log:
            v, lim = math.log10(v), tuple(math.log10(t) for t in lim)
        return (v - lim[0]) / (lim[1] - lim[0])

    return (
        (plot.x + plot.width * fraction(x, xlim, xlog)) * scale,
        (plot.y + plot.height * (1.0 - fraction(y, ylim, ylog))) * scale,
    )


def _centroid(image, centre, channel, radius=14, *, coverage_weighted=False):
    x0, y0 = int(centre[0]) - radius, int(centre[1]) - radius
    win = image[y0 : y0 + 2 * radius + 1, x0 : x0 + 2 * radius + 1, :3].astype(float)
    other = np.max(np.delete(win, channel, axis=2), axis=2)
    mask = (win[:, :, channel] - other) > 100
    if not mask.any():
        return None
    if coverage_weighted:
        # For a coloured glyph on white, chroma is its coverage. A hard threshold
        # discards fractional edge pixels and moves the centroid with subpixel phase.
        weights = np.maximum(win[:, :, channel] - other, 0.0)
        ys, xs = np.indices(weights.shape)
        total = weights.sum()
        return (
            x0 + float((weights * xs).sum() / total) + 0.5,
            y0 + float((weights * ys).sum() / total) + 0.5,
        )
    ys, xs = np.nonzero(mask)
    return (x0 + float(xs.mean()) + 0.5, y0 + float(ys.mean()) + 0.5)


def _ink(image, plot, side, scale=1.0):
    x0, y0 = int(plot.x * scale), int(plot.y * scale)
    x1, y1 = int((plot.x + plot.width) * scale), int((plot.y + plot.height) * scale)
    band = {
        "top": image[: y0 - 2, x0:x1],
        "bottom": image[y1 + 2 :, x0:x1],
        "left": image[y0:y1, : x0 - 2],
        "right": image[y0:y1, x1 + 2 :],
    }[side][..., :3]
    return int((band.max(axis=2) < 128).sum())


def _twin_figure(*, ylim=(0.0, 1000.0)):
    figure, ax = _figure()
    ax.set(xlim=(0.0, 10.0), ylim=(0.0, 10.0))
    ax.plot([0.0, 10.0], [1.0, 9.0], color="k", linewidth=1)
    twin = ax.twinx()
    twin.set_ylim(*ylim)
    return figure, ax, twin


TWIN_POINTS = np.array([[2.0, 200.0], [5.0, 700.0], [8.0, 400.0]])


def _assert_twin_markers(run, ax, twin, *, scale=1.0, tol=0.75, points=TWIN_POINTS):
    for x, y in points:
        expected = _px(run.plot, x, y, ax.get_xlim(), twin.get_ylim(), scale=scale)
        found = _centroid(run.image, expected, 0, radius=round(14 * scale))
        assert found is not None, f"no twin marker near {expected}"
        assert math.dist(found, expected) < tol * scale, (found, expected)


# ---------------------------------------------------------------------------------------------
# Twin DATA visuals and text, clipping, source ordering
# ---------------------------------------------------------------------------------------------


def test_native_twin_markers_and_data_text_sit_in_twin_units(native):
    figure, ax, twin = _twin_figure()
    # Twin data above host text is refused (painter rule), so markers are checked elsewhere.
    ax.text(3.0, 2.0, "T", color=GREEN, fontsize=14)  # primary control label
    twin.text(6.0, 600.0, "T", color=BLUE, fontsize=14)  # same glyph, twin units
    run = native.start(figure, shot="twin_text_markers")
    (domain,) = run.scene.axis_domains
    assert domain.range == twin.get_ylim()
    primary = _px(run.plot, 3.0, 2.0, ax.get_xlim(), ax.get_ylim())
    secondary = _px(run.plot, 6.0, 600.0, ax.get_xlim(), twin.get_ylim())
    ink_primary = _centroid(
        run.image, (primary[0] + 4, primary[1] - 7), 1, radius=16, coverage_weighted=True
    )
    ink_twin = _centroid(
        run.image, (secondary[0] + 4, secondary[1] - 7), 2, radius=16, coverage_weighted=True
    )
    assert ink_primary is not None and ink_twin is not None
    # Same glyph and size: the ink offset is the anchor offset (twin y in twin units).
    offset = (ink_twin[0] - ink_primary[0], ink_twin[1] - ink_primary[1])
    expected = (secondary[0] - primary[0], secondary[1] - primary[1])
    assert math.dist(offset, expected) < 0.75, (offset, expected)


def test_native_unclipped_twin_text_keeps_ink_outside_the_plot(native):
    figure, ax, twin = _twin_figure()
    # Matplotlib does not clip axes text: the twin text crosses the plot top (NO_PLOT_CLIP).
    twin.text(5.0, 985.0, "TOP", color=BLUE, fontsize=14)
    run = native.start(figure, shot="twin_text_no_plot_clip")
    top = int(run.plot.y)
    above = run.image[: top - 1, :, :3].astype(int)
    below = run.image[top + 1 : int(run.plot.y + run.plot.height), :, :3].astype(int)

    def blue(region):
        return int(((region[..., 2] - np.maximum(region[..., 0], region[..., 1])) > 100).sum())

    assert blue(above) > 10 and blue(below) > 10


@pytest.mark.parametrize("host_on_top", [False, True])
def test_native_twin_group_paints_in_matplotlib_source_order(native, host_on_top):
    figure, ax, twin = _twin_figure()
    ax.plot([0.0, 10.0], [5.0, 5.0], color=BLUE, linewidth=8)
    twin.scatter([5.0], [500.0], s=200, color=RED, edgecolors="none")
    if host_on_top:
        ax.set_zorder(twin.get_zorder() + 1)
        ax.patch.set_visible(False)
        twin.patch.set_visible(True)
    run = native.start(figure, shot=f"twin_order_host_on_top_{host_on_top}")
    x, y = _px(run.plot, 5.0, 5.0, ax.get_xlim(), ax.get_ylim())
    pixel = run.image[int(y), int(x), :3].astype(int)
    on_top = 2 if host_on_top else 0  # blue host line or red twin marker
    assert pixel[on_top] > 200 and max(np.delete(pixel, on_top)) < 80, pixel


# ---------------------------------------------------------------------------------------------
# Pick, navigation, device scale, reserves
# ---------------------------------------------------------------------------------------------


def test_native_pick_reports_twin_units_for_twin_markers(native):
    from gsp.protocol import QueryCoordinateSpace, QueryPayload, QueryRequest, QueryScope

    figure, ax, twin = _twin_figure()
    twin.scatter(*TWIN_POINTS.T, s=200, color=RED, edgecolors="none")
    run = native.start(figure)
    panel_id = run.scene.panels[0].id
    x, y = TWIN_POINTS[1]
    px = _px(run.plot, x, y, ax.get_xlim(), twin.get_ylim())
    result = run.session.query(
        QueryRequest(
            id="query:twin",
            panel_id=panel_id,
            coordinate=(float(px[0]), float(px[1])),
            coordinate_space=QueryCoordinateSpace.PANEL,
            scope=QueryScope.DATA,
            requested_payload=(QueryPayload.IDENTITY,),
        )
    )
    assert result.hit and result.visual_id == "mpl:artist:1:0"
    step = (ax.get_xlim()[1] - ax.get_xlim()[0]) / run.plot.width
    assert result.data_coordinate[0] == pytest.approx(x, abs=step)
    assert result.data_coordinate[1] == pytest.approx(y, abs=2.0 * 1000.0 / run.plot.height)


def test_native_navigation_moves_the_twin_domain_of_an_imported_figure(native):
    """Native pan of a VisPy2-compiled twin scene: the twin domain follows the shared rule.

    Live gestures reach VisPy2 through ``view2d_snapshot`` (real input only; no attended GUI
    here); their reconciliation on authored updates is covered GPU-free by
    ``test_authored_twin_changes_after_show_are_refused_and_navigation_moves_domains``.
    """
    from gsp.protocol import LogicalPixelRect, navigate_axis_domains, pan_view2d
    from gsp_datoviz import _axes2

    figure, ax, twin = _twin_figure()
    twin.scatter(*TWIN_POINTS.T, s=100, color=RED, edgecolors="none")
    run = native.start(figure)
    (view,) = run.scene.views2d
    (domain,) = run.scene.axis_domains
    rect = LogicalPixelRect(run.plot.x, run.plot.y, run.plot.width, run.plot.height)
    after = pan_view2d(view, rect, 60.0, -40.0)
    run.renderer.apply_retained_view2d_navigation(after)
    (expected,) = navigate_axis_domains(view, after, (domain,))
    native_range = _axes2.native_visible_domain(run.renderer, protocol.AxisDimension.Y, 1)
    assert native_range == pytest.approx(expected.range, rel=1e-9)
    image = _image(bytes(run.renderer.capture_png_bytes()))
    if SHOTS:
        with open(os.path.join(SHOTS, "twin_navigated.png"), "wb") as handle:
            handle.write(bytes(run.renderer.capture_png_bytes()))
    checked = 0
    for x, y in TWIN_POINTS:
        centre = _px(run.plot, x, y, after.x_range, expected.range)
        if run.plot.x + 8 < centre[0] < run.plot.x + run.plot.width - 8:
            found = _centroid(image, centre, 0)
            assert found is not None and math.dist(found, centre) < 0.75
            checked += 1
    assert checked >= 2
    assert twin.get_ylim() == domain.range  # the source keeps its authored limits


def test_native_authored_update_keeps_the_twin_domain(native):
    figure, ax, twin = _twin_figure()
    twin.scatter(*TWIN_POINTS.T, s=100, color=RED, edgecolors="none")
    line = ax.plot([1.0, 9.0], [2.0, 2.0], color="k")[0]
    run = native.start(figure)
    revision = run.session.scene_revision(run.scene.id)
    line.set_ydata([3.0, 3.0])
    run.canvas.draw()
    assert run.session.scene_revision(run.scene.id) == revision + 1  # retained, not re-rendered
    run.image = _image(run.canvas.capture_png_bytes())
    _assert_twin_markers(run, ax, twin)


@pytest.mark.parametrize("device_scale", [1, 2])
def test_native_twin_and_secondary_scale_with_the_device(native, device_scale):
    figure, ax, twin = _twin_figure()
    twin.scatter(*TWIN_POINTS.T, s=100, color=RED, edgecolors="none")
    run = native.start(figure, device_scale=device_scale, shot=f"twin_dpr{device_scale}")
    assert run.image.shape[:2] == (480 * device_scale, 640 * device_scale)
    _assert_twin_markers(run, ax, twin, scale=device_scale)
    assert _ink(run.image, run.plot, "right", device_scale) > 50 * device_scale


def test_native_reserves_follow_the_twin_and_secondary_sides(native):
    plain, ax = _figure()
    ax.plot([0, 10], [0, 10])
    full, ax2, _ = _twin_figure()
    ax2.secondary_xaxis("top", functions=(lambda v: 2.0 * v, lambda v: v / 2.0))
    a = native.start(plain, shot="reserve_plain").plot
    b = native.start(full, shot="reserve_twin_secondary").plot
    assert b.y > a.y + 10  # the top secondary guide takes a band
    assert b.x + b.width < a.x + a.width - 10  # the right twin guide takes a band
    assert b.y + b.height == pytest.approx(a.y + a.height, abs=1.0)


# ---------------------------------------------------------------------------------------------
# Secondary axes
# ---------------------------------------------------------------------------------------------


def _guide_texts(renderer, role):
    dvz = renderer.dvz
    snapshot = dvz.dvz_panel_resolve_frame(renderer.panel)
    out = []
    try:
        for index in range(dvz.dvz_panel_frame_guide_count(snapshot)):
            record = dvz.DvzGuideLayout()
            if not dvz.dvz_panel_frame_guide_layout(snapshot, index, ctypes.byref(record)):
                continue
            if not (record.has_axis and int(record.axis_role) == int(role)):
                continue
            if int(record.part) != int(dvz.DVZ_GUIDE_PART_TEXT) or not record.has_data_value:
                continue
            box = record.box_px
            out.append((float(record.data_value), float(box.x) + float(box.width) / 2.0))
    finally:
        dvz.dvz_panel_frame_unref(snapshot)
    return sorted(out)


def test_native_secondary_over_a_log_parent_ticks_matplotlibs_decades(native):
    """secondary_axis#fig02 (loglog, period = 1/f) with minorticks_off()."""
    figure, ax = _figure()
    f = np.arange(0.02, 1, 0.02)
    ax.loglog(f, f**2)
    ax.set_xlabel("f [Hz]")
    sec = ax.secondary_xaxis("top", functions=(lambda x: 1 / x, lambda x: 1 / x))
    sec.minorticks_off()
    sec.set_xlabel("period [s]")
    run = native.start(figure, shot="secondary_axis_fig02_minorticks_off")
    figure.draw_without_rendering()
    lo, hi = sorted(sec.get_xlim())
    expected = [float(t) for t in sec.get_xticks() if lo <= t <= hi]
    ticks = _guide_texts(run.renderer, run.renderer.dvz.DVZ_AXIS_ROLE_SECONDARY)
    assert [v for v, _ in ticks] == pytest.approx(expected) and len(expected) >= 2
    for value, centre in ticks:  # each decade sits at its parent pixel, 1/value
        x = _px(run.plot, 1.0 / value, 1.0, ax.get_xlim(), (0.1, 10.0), xlog=True)[0]
        assert centre == pytest.approx(x, abs=1.5)
    assert _ink(run.image, run.plot, "top") > 50
