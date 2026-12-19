"""Native pyplot owns sessions, while compilation and input remain separate."""

from dataclasses import replace
from io import BytesIO
import os
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")


class Session:
    backend_name = "datoviz"

    def __init__(self):
        self.capabilities = SimpleNamespace(supports_extension=lambda name: True)
        self.diagnostics = ()
        self.scene = None
        self.revision = 0
        self.events = self.updates = self.shows = 0
        self.closed = False
        self.lifetime = None

    def render(self, scene):
        self.scene = scene

    def set_initial_window_title(self, title, *, scene_id):
        assert self.scene.id == scene_id
        self.title = title

    def show(self, **kw):
        self.shows += 1

    def scene_revision(self, scene_id=None):
        return self.revision

    def view2d_snapshot(self, **kw):
        return self.scene.views2d

    def update_scene_2d(self, scene, *, expected_revision, **kw):
        from gsp.retained import prepare_retained_2d_update

        assert expected_revision == self.revision
        self.scene = prepare_retained_2d_update(self.scene, scene)
        self.updates += 1
        self.revision += 1
        return self.revision

    def process_events(self):
        self.events += 1
        return not self.closed and (self.lifetime is None or self.events < self.lifetime)

    def close(self):
        self.closed = True


@pytest.fixture
def native():
    previous = matplotlib.get_backend()
    matplotlib.use("module://vispy2.mpl_native", force=True)
    import matplotlib.pyplot as plt
    from vispy2 import mpl_native

    plt.ioff()
    sessions = []

    def factory():
        session = Session()
        sessions.append(session)
        return session

    mpl_native.configure(session_factory=factory)
    with matplotlib.rc_context():
        yield SimpleNamespace(plt=plt, backend=mpl_native, sessions=sessions)
    plt.close("all")
    for canvas in list(mpl_native._live):
        canvas.close()
    mpl_native.configure()
    plt.switch_backend(previous)


def author(plt):
    fig, axes = plt.subplots()
    points = axes.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
    axes.set(xlim=(-1, 3), ylim=(-1, 2), title="Points")
    return fig, axes, points


def test_initial_titles_follow_pyplot_manager(native):
    fig, _, _ = author(native.plt)
    fig.show()
    assert native.sessions[-1].title == f"VisPy2 — Figure {fig.number}"
    other, _, _ = author(native.plt)
    other.canvas.draw()
    other.canvas.manager.set_window_title("Δ firing rate")
    other.show()
    assert native.sessions[-1].title == "Δ firing rate"


def test_selection_helper_lazy_import_and_guard():
    code = """
import sys
import vispy2
assert 'matplotlib' not in sys.modules
vispy2.enable_matplotlib()
assert 'gsp_datoviz' not in sys.modules
assert 'gsp_matplotlib' not in sys.modules
import matplotlib.pyplot as plt
assert plt.get_backend() == 'module://vispy2.mpl_native'
try:
    vispy2.enable_matplotlib()
except RuntimeError:
    pass
else:
    raise AssertionError('late selection accepted')
plt.figure()
try:
    vispy2.enable_matplotlib()
except RuntimeError:
    pass
else:
    raise AssertionError('active figure selection accepted')
plt.close('all')
"""
    subprocess.run([sys.executable, "-c", code], env=os.environ.copy(), check=True)


def test_native_compile_does_not_import_hybrid_runtime():
    code = """
import sys
from matplotlib.figure import Figure
from vispy2.mpl_bridge import compile_figure
f=Figure();f.subplots().scatter([0,1],[1,0],edgecolors='none')
compile_figure(f)
for name in ('controller','bridge','raster'):
    assert 'vispy2.mpl_bridge.'+name not in sys.modules
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_show_compiles_once_and_polling_never_reenters_matplotlib(native, monkeypatch):
    fig, _, _ = author(native.plt)
    native.plt.show(block=False)
    session = native.sessions[0]
    canvas = fig.canvas
    assert canvas.compile_count == 1 and not session.scene.figure_layers

    def forbidden(*a, **k):
        raise AssertionError("Matplotlib called from native input loop")

    monkeypatch.setattr(canvas, "draw", forbidden)
    monkeypatch.setattr(fig, "findobj", forbidden)
    monkeypatch.setattr(fig, "get_layout_engine", forbidden)
    for _ in range(10):
        canvas.flush_events()
    assert session.events == 10 and session.updates == 0


def test_coalesced_updates_preserve_native_pan_and_unchanged_payloads(native):
    fig, ax, point = author(native.plt)
    native.plt.show(block=False)
    canvas = fig.canvas
    session = native.sessions[0]
    initial = session.scene.visuals[0]
    session.scene = replace(
        session.scene, views2d=(replace(session.scene.views2d[0], x_range=(8, 12)),)
    )
    point.set_offsets([[0, 0], [1, 1], [2, 0]])
    for _ in range(8):
        canvas.draw_idle()
    canvas.flush_events()
    assert session.updates == 1 and canvas.compile_count == 2
    assert canvas.native_views[0].x_range == (8, 12)
    assert ax.get_xlim() == (-1, 3)
    assert session.scene.visuals[0].colors is initial.colors
    ax.set_xlim(-2, 6)
    canvas.draw()
    assert canvas.native_views[0].x_range == (-2, 6)


def test_rejected_update_preserves_last_valid_scene_and_window(native):
    from vispy2.mpl_bridge import SemanticImportError

    fig, ax, point = author(native.plt)
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    line = ax.plot([0, 1], [0, 1], marker="*", fillstyle="left")[0]
    with pytest.raises(SemanticImportError):
        fig.canvas.draw()
    assert session.scene is initial and not session.closed
    line.remove()
    point.set_offsets([[0, 0]])
    with pytest.raises(ValueError, match="point count"):
        fig.canvas.draw()
    assert session.scene is initial and not session.closed


def test_step_grid_retained_update_preserves_other_panels_and_rejects_new_topology(native):
    figure, axes = native.plt.subplots(2, 2)
    lines = [ax.step([0, 1, 2], [1, 2, 1], where="post")[0] for ax in axes.flat]
    figure.canvas.draw()
    session = native.sessions[0]
    before = session.scene
    lines[0].set_ydata([2, 1, 3])
    figure.canvas.draw()
    after = session.scene
    assert session.updates == 1
    assert after.panel_layout == before.panel_layout
    assert [v.id for v in after.visuals] == [v.id for v in before.visuals]
    for left, right in zip(before.visuals[1:], after.visuals[1:], strict=True):
        np.testing.assert_array_equal(left.positions, right.positions)
    lines[0].set_drawstyle("steps-mid")
    with pytest.raises(ValueError):
        figure.canvas.draw()
    assert session.scene is after and not session.closed


def test_multi_window_blocking_pumps_all_and_close_removes_managers(native):
    figures = [author(native.plt)[0] for _ in range(2)]
    native.plt.show(block=False)
    assert len(native.sessions) == 2
    native.sessions[0].lifetime = 2
    native.sessions[1].lifetime = 5
    native.plt.show(block=True)
    assert [s.events for s in native.sessions] == [2, 5]
    assert all(s.closed for s in native.sessions)
    assert not native.plt.get_fignums()
    for figure in figures:
        figure.canvas.close()


def test_close_one_keeps_other_alive_and_repeated_show_reuses_session(native):
    first = author(native.plt)[0]
    second = author(native.plt)[0]
    native.plt.show(block=False)
    native.plt.show(block=False)
    assert len(native.sessions) == 2
    assert [s.shows for s in native.sessions] == [1, 1]
    native.plt.close(first)
    assert native.sessions[0].closed and not native.sessions[1].closed
    second.canvas.flush_events()
    assert native.sessions[1].events == 1


def test_explicit_sync_limits_blocks_callbacks_and_pending_edits(native):
    fig, ax, _ = author(native.plt)
    native.plt.show(block=False)
    session = native.sessions[0]
    session.scene = replace(
        session.scene, views2d=(replace(session.scene.views2d[0], x_range=(8, 12)),)
    )
    fig.canvas.sync_native_limits()
    assert ax.get_xlim() == (8, 12)
    ax.set_xlim(0, 4)
    with pytest.raises(RuntimeError, match="pending authored"):
        fig.canvas.sync_native_limits()


@pytest.mark.parametrize("format", ["png", "svg", "pdf"])
def test_cpu_export_is_independent_of_native_session(native, format):
    fig, _, _ = author(native.plt)
    stream = BytesIO()
    fig.savefig(stream, format=format)
    assert stream.getvalue() and not native.sessions
    native.plt.show(block=False)
    session = native.sessions[0]
    before = session.scene
    fig.savefig(BytesIO(), format=format)
    assert session.scene is before and session.updates == 0


def test_unsupported_callbacks_and_timers_are_explicit(native):
    fig, ax, _ = author(native.plt)
    with pytest.raises(NotImplementedError, match="callbacks"):
        fig.canvas.mpl_connect("motion_notify_event", lambda event: None)
    with pytest.raises(NotImplementedError, match="timers"):
        fig.canvas.new_timer()
    ax.callbacks.connect("xlim_changed", lambda axes: None)
    with pytest.raises(ValueError, match="limit callbacks"):
        native.plt.show(block=False)
    assert not native.sessions


def test_shared_session_factory_is_rejected_without_closing_other_window(native):
    first = author(native.plt)[0]
    native.plt.show(block=False)
    session = native.sessions[0]
    native.backend._session_factory = lambda: session
    author(native.plt)
    with pytest.raises(RuntimeError, match="fresh session"):
        native.plt.show(block=False)
    assert not session.closed
    first.canvas.flush_events()


def test_image_replacement_is_explicit_and_shape_changes_preserve_last_scene(native):
    fig, ax = native.plt.subplots()
    image = ax.imshow(np.zeros((3, 4)), interpolation="nearest", aspect="auto", vmin=0, vmax=1)
    native.plt.show(block=False)
    session = native.sessions[0]
    before = session.scene.visuals[0]
    image.set_data(np.ones((3, 4)))
    fig.canvas.draw_idle()
    fig.canvas.flush_events()
    assert session.updates == 1
    assert not np.array_equal(before.image, session.scene.visuals[0].image)
    last = session.scene
    image.set_data(np.ones((6, 8)))
    with pytest.raises(ValueError, match="image.*shape"):
        fig.canvas.draw()
    assert session.scene is last and not session.closed


def test_explicit_same_value_limit_request_resets_native_pan(native):
    fig, axes, _ = author(native.plt)
    native.plt.show(block=False)
    session = native.sessions[0]
    session.scene = replace(
        session.scene,
        views2d=(replace(session.scene.views2d[0], x_range=(8, 12), y_range=(10, 13)),),
    )
    axes.set_xlim(-1, 3)  # Same authored values, explicit request to reset X.
    fig.canvas.draw()
    assert fig.canvas.native_views[0].x_range == (-1, 3)
    assert fig.canvas.native_views[0].y_range == (10, 13)
    axes.set_ylim(-1, 2)
    fig.canvas.draw()
    assert fig.canvas.native_views[0].y_range == (-1, 2)


def test_source_limit_observers_disconnect_on_close(native):
    fig, axes, _ = author(native.plt)
    native.plt.show(block=False)
    assert axes.callbacks.callbacks
    native.plt.close(fig)
    assert not axes.callbacks.callbacks


def test_resetting_axes_rejects_before_mutation_and_observers_still_cleanup(native):
    fig, axes, _ = author(native.plt)
    native.plt.show(block=False)
    session = native.sessions[0]
    before = session.scene
    registry = axes.callbacks
    axes.clear()
    axes.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
    with pytest.raises(ValueError, match="reset source axes"):
        fig.canvas.draw()
    assert session.scene is before and not session.closed
    native.plt.close(fig)
    assert not registry.callbacks


def test_line_value_updates_preserve_native_pan_and_coalesce(native):
    from gsp.protocol import PathVisual

    fig, ax = native.plt.subplots()
    x = np.arange(10)
    (first,) = ax.plot(x, x, color="red")
    ax.plot(x, 9 - x, color="blue")
    ax.scatter([4], [4], edgecolors="none")
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    pan = replace(initial.views2d[0], x_range=(-5, 15))
    session.scene = replace(initial, views2d=(pan,))
    for value in (1, 2, 3):
        first.set_ydata(x + value)
        fig.canvas.draw_idle()
    fig.canvas.flush_events()
    assert session.updates == 1
    assert session.scene.views2d[0].x_range == (-5, 15)
    paths = [v for v in session.scene.visuals if isinstance(v, PathVisual)]
    np.testing.assert_array_equal(paths[0].positions[:, 1], x + 3)
    assert session.scene.visuals[2] is initial.visuals[2]
    first.set_data(x[:5], x[:5])
    with pytest.raises(ValueError, match="vertex count"):
        fig.canvas.draw()
    assert not session.closed


def _dense_report(visual_id, **changes):
    from gsp import PathRenderingReport

    return replace(
        PathRenderingReport(
            scene_id="mpl:figure",
            visual_id=visual_id,
            panel_id="panel:main",
            policy="stroked",
            requested_mode="stroked",
            effective_mode=None,
            eligible=True,
            reason="policy_stroked",
            sample_count=100_000,
            panel_width_px=800,
            samples_per_pixel=125,
            dense=True,
            supported_modes=("stroked", "auto", "envelope"),
        ),
        **changes,
    )


def test_dense_warning_grouped_labelled_once_and_no_navigation_inspection(native):
    from vispy2 import DenseLinePerformanceWarning

    fig, ax = native.plt.subplots()
    ax.plot([0, 1], [1, 0], label="measured signal")
    ax.plot([0, 1], [0, 1])
    reports = []
    calls = []

    def inspect(**kw):
        calls.append(kw)
        return tuple(reports)

    original = Session.render

    def render(session, scene):
        original(session, scene)
        reports.extend(_dense_report(v.id) for v in scene.visuals if v.id.startswith("mpl:artist"))
        session.path_rendering_reports = inspect

    from unittest.mock import patch

    with patch.object(Session, "render", render):
        with pytest.warns(DenseLinePerformanceWarning) as warnings_seen:
            fig.canvas.draw()
    assert len(warnings_seen) == 1
    message = str(warnings_seen[0].message)
    assert "measured signal" in message and "axes 1, line 2" in message
    assert 'vispy2.enable_matplotlib(line_rendering="envelope")' in message
    assert 'line_rendering="auto"' in message
    fig.canvas._show()
    for _ in range(10):
        fig.canvas.flush_events()
    fig.canvas.draw()
    assert len(calls) == 1


def test_auto_warning_waits_for_effective_mode_and_reports_fallback(native):
    from vispy2 import DenseLinePerformanceWarning

    fig, ax = native.plt.subplots()
    ax.plot([0, 1], [1, 0], label="dense")
    fig.canvas.draw()
    session = native.sessions[-1]
    path_id = next(v.id for v in session.scene.visuals if v.id.startswith("mpl:artist"))
    report = _dense_report(path_id, policy="auto", requested_mode="auto", reason="not_emitted")
    session.path_rendering_reports = lambda **kw: (report,)
    fig.canvas.draw()
    assert fig.canvas._dense_warning_pending
    report = replace(report, effective_mode="stroked", reason="native_uncalibrated")
    fig.canvas._show()
    with pytest.warns(DenseLinePerformanceWarning, match="native_uncalibrated"):
        fig.canvas.flush_events()
    assert not fig.canvas._dense_warning_pending


def test_ineligible_warning_does_not_recommend_unusable_envelope(native):
    from vispy2 import DenseLinePerformanceWarning

    fig, ax = native.plt.subplots()
    ax.plot([0, 1], [1, 0])
    fig.canvas.draw()
    session = native.sessions[-1]
    path_id = next(v.id for v in session.scene.visuals if v.id.startswith("mpl:artist"))
    report = _dense_report(path_id, eligible=False, reason="ineligible_non_monotone_x")
    session.path_rendering_reports = lambda **kw: (report,)
    with pytest.warns(DenseLinePerformanceWarning) as seen:
        fig.canvas.draw()
    assert "ineligible_non_monotone_x" in str(seen[0].message)
    assert "enable_matplotlib(" not in str(seen[0].message)


def test_warning_error_does_not_leave_canvas_busy_and_suppression(native):
    import warnings
    from vispy2 import DenseLinePerformanceWarning

    fig, ax = native.plt.subplots()
    ax.plot([0, 1], [1, 0])
    fig.canvas.draw()
    session = native.sessions[-1]
    path_id = next(v.id for v in session.scene.visuals if v.id.startswith("mpl:artist"))
    session.path_rendering_reports = lambda **kw: (_dense_report(path_id),)
    with warnings.catch_warnings():
        warnings.simplefilter("error", DenseLinePerformanceWarning)
        with pytest.raises(DenseLinePerformanceWarning):
            fig.canvas.draw()
    assert not fig.canvas._drawing and not fig.stale
    fig.canvas.draw()  # No repeated warning after an error filter.
    fig.canvas.close()
    native.backend.configure(session_factory=Session, warn_dense_lines=False)
    fig, ax = native.plt.subplots()
    ax.plot([0, 1], [1, 0])
    fig.canvas.draw()
    fig.canvas._session.path_rendering_reports = lambda **kw: pytest.fail("inspection disabled")
    fig.canvas.draw()


def test_configure_rejects_ambiguous_factory_policy(native):
    from gsp import PathRenderingOptions

    with pytest.raises(ValueError, match="custom session factory"):
        native.backend.configure(
            session_factory=Session, path_rendering=PathRenderingOptions("auto")
        )


def test_selection_helper_policy_and_validation_subprocess():
    code = """
import vispy2
from gsp import PathRenderingOptions
vispy2.enable_matplotlib(line_rendering="envelope", warn_dense_lines=False,
                             dense_line_min_samples=500, dense_line_samples_per_pixel=2)
from vispy2 import mpl_native
assert mpl_native._path_rendering == PathRenderingOptions("envelope", 500, 2)
assert not mpl_native._warn_dense_lines
for options, error in [({"line_rendering":"bad"}, ValueError),
                       ({"warn_dense_lines":1}, TypeError),
                       ({"dense_line_min_samples":True}, TypeError),
                       ({"dense_line_samples_per_pixel":float("nan")}, ValueError)]:
    try:
        vispy2.enable_matplotlib(**options)
    except error:
        pass
    else:
        raise AssertionError(options)
"""
    subprocess.run([sys.executable, "-c", code], check=True, env=os.environ.copy())


def test_bar_value_updates_retain_visual_ids_and_native_pan(native):
    from gsp.protocol import PrimitiveVisual

    fig, ax = native.plt.subplots()
    bars = ax.bar([0, 1, 2], [1, 3, 2], edgecolor="none")
    ax.plot([0, 2], [0, 2], color="black")
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    pan = replace(initial.views2d[0], x_range=(-3, 5))
    session.scene = replace(initial, views2d=(pan,))
    fig.canvas.draw()  # Unchanged redraw keeps every payload.
    assert all(a is b for a, b in zip(session.scene.visuals, initial.visuals))
    bars[1].set_height(4)
    bars[2].set_facecolor("red")
    fig.canvas.draw()
    assert session.updates == 2 and not session.closed
    assert session.scene.views2d[0].x_range == (-3, 5)
    updated = session.scene.visuals[0]
    assert isinstance(updated, PrimitiveVisual) and updated.id == initial.visuals[0].id
    np.testing.assert_allclose(updated.positions.reshape(3, 6, 2)[1, :, 1].max(), 4)
    assert tuple(updated.colors[-1]) == (255, 0, 0, 255)
    assert session.scene.visuals[1] is initial.visuals[1]
    ax.bar([3], [1], edgecolor="none")
    with pytest.raises(ValueError, match="vertex count|topology"):
        fig.canvas.draw()
    assert session.scene.visuals[0] is updated and not session.closed


def test_segment_value_updates_retain_paths_and_reject_new_segments(native):
    from gsp.protocol import PathVisual

    fig, ax = native.plt.subplots()
    container = ax.errorbar(
        [0, 1, 2], [1, 2, 1], yerr=[[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]], fmt="none"
    )
    lines = container.lines[2][0]
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    segments = [np.asarray(s) * [1, 0.5] for s in lines.get_segments()]
    lines.set_segments(segments)
    lines.set_linewidths([1, 4, 1])
    lines.set_color(["red", "blue", "red"])
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert isinstance(updated, PathVisual) and updated.id == initial.visuals[0].id
    assert updated.path_lengths == initial.visuals[0].path_lengths == (2, 2, 2)
    np.testing.assert_allclose(updated.positions, np.concatenate(segments))
    assert updated.widths[1] > updated.widths[0]
    lines.set_segments([*segments, [[3, 0], [3, 1]]])
    with pytest.raises(ValueError, match="vertex count"):
        fig.canvas.draw()
    assert session.scene.visuals[0] is updated and not session.closed


def test_marker_value_updates_retain_ids_and_reject_new_markers(native):
    from gsp.protocol import MarkerVisual, PathVisual

    fig, ax = native.plt.subplots()
    (line,) = ax.plot([0, 1, 2], [1, 2, 1], "s-")
    points = ax.scatter([0, 1], [0, 1], marker="^", linewidths=0)
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    line.set_ydata([2, 0, 2])
    points.set_offsets([[0, 0.5], [1, 1.5]])
    points.set_sizes([400])
    fig.canvas.draw()
    triangles, path, markers = session.scene.visuals  # Scatter zorder 1 < line zorder 2.
    assert isinstance(path, PathVisual) and isinstance(markers, MarkerVisual)
    assert [v.id for v in session.scene.visuals] == [v.id for v in initial.visuals]
    np.testing.assert_array_equal(markers.positions[:, 1], [2, 0, 2])
    assert markers.sizes is initial.visuals[2].sizes  # Unchanged payloads are reused.
    np.testing.assert_array_equal(triangles.positions[:, 1], [0.5, 1.5])
    assert triangles.sizes[0] > initial.visuals[0].sizes[0]
    line.set_ydata([2, 0, np.nan])  # One fewer finite marker and line vertex.
    with pytest.raises(ValueError, match="count"):
        fig.canvas.draw()
    assert session.scene.visuals[2] is markers and not session.closed


def test_outline_value_updates_retain_ids_and_reject_new_groups(native):
    from gsp.protocol import PathVisual

    fig, ax = native.plt.subplots()
    bars = ax.bar([0, 1], [1, 2], edgecolor="black")
    step = ax.stairs([1, 2, 1], [0, 1, 2, 3])
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    bars[0].set_height(3)
    bars[1].set_edgecolor("red")
    step.set_data([2, 1, 2])
    fig.canvas.draw()
    assert [v.id for v in session.scene.visuals] == [v.id for v in initial.visuals]
    # The separated bars share one fill list and one edge path (two subpaths).
    outline = session.scene.visuals[1]
    assert isinstance(outline, PathVisual) and outline.positions[2, 1] == 3
    assert tuple(outline.colors[1]) == (255, 0, 0, 255)
    bars[0].set_edgecolor("none")  # Removing an outline changes topology.
    with pytest.raises(ValueError, match="topology|attachments"):
        fig.canvas.draw()
    assert not session.closed


def test_mesh_value_updates_retain_cells_and_reject_new_masks(native):
    fig, ax = native.plt.subplots()
    mesh = ax.pcolormesh(np.arange(6.0).reshape(2, 3), vmin=0, vmax=5)
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene.visuals[0]
    mesh.set_array(np.arange(6.0)[::-1].reshape(2, 3))
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert updated.id == initial.id and updated.positions is initial.positions
    assert not np.array_equal(updated.colors, initial.colors)
    mesh.set_array(np.ma.masked_invalid([[np.nan, 1, 2], [3, 4, 5]]))
    with pytest.raises(ValueError, match="vertex count"):
        fig.canvas.draw()
    assert session.scene.visuals[0] is updated and not session.closed


def test_band_value_updates_retain_ids(native):
    fig, ax = native.plt.subplots()
    x = np.linspace(0, 1, 5)
    band = ax.fill_between(x, x, 0)
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene.visuals[0]
    band.set_data(x, x * 0.5, 0)
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert updated.id == initial.id and updated.colors is initial.colors
    assert np.max(updated.positions[:, 1]) == pytest.approx(0.5)
    assert not session.closed


def test_contour_value_updates_retain_ids(native):
    x = np.linspace(-2, 2, 30)
    X, Y = np.meshgrid(x, x)
    contours = native.plt.subplots()[1].contour(X, Y, np.exp(-(X**2) - Y**2) + 0.2 * X)
    fig = contours.axes.figure
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene.visuals
    contours.set_cmap("magma")
    contours.set_linewidth(3)
    fig.canvas.draw()
    updated = session.scene.visuals
    assert [v.id for v in updated] == [v.id for v in initial]
    assert all(np.array_equal(a.positions, b.positions) for a, b in zip(initial, updated))
    assert any(not np.array_equal(a.colors, b.colors) for a, b in zip(initial, updated))
    assert not session.closed


def test_colorbar_scatter_values_update_and_scalar_image_updates_are_refused(native):
    fig, axes = native.plt.subplots(1, 2)
    points = axes[0].scatter([0, 1, 2], [0, 1, 0], c=[0.0, 1.0, 2.0], vmin=0, vmax=2)
    fig.colorbar(points, ax=axes[0])
    image = axes[1].imshow(
        np.arange(6.0).reshape(2, 3), aspect="auto", interpolation="nearest", vmin=0, vmax=5
    )
    fig.colorbar(image, ax=axes[1])
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene
    assert len(initial.views2d) == 2 and len(initial.colorbar_guides) == 2
    points.set_array(np.array([2.0, 1.0, 0.0]))
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert [v.id for v in session.scene.visuals] == [v.id for v in initial.visuals]
    np.testing.assert_array_equal(updated.color_encoding.values, [2, 1, 0])
    fig.canvas.sync_native_limits()  # Views map to panels, not colorbar axes.
    image.set_data(np.arange(6.0)[::-1].reshape(2, 3))
    with pytest.raises(ValueError, match="uint8 RGBA"):
        fig.canvas.draw()
    assert session.scene.visuals[0] is updated and not session.closed


def test_colour_mapped_segment_values_update_in_place(native):
    from matplotlib.collections import LineCollection

    fig, ax = native.plt.subplots()
    collection = LineCollection(
        [[(0, 0), (1, 1)], [(1, 1), (2, 0)]], array=np.array([0.0, 1.0]), cmap="viridis"
    )
    collection.set_clim(0, 1)
    ax.add_collection(collection)
    ax.set(xlim=(0, 2), ylim=(0, 1))
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene.visuals[0]
    collection.set_array(np.array([1.0, 0.0]))
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert updated.id == initial.id
    np.testing.assert_array_equal(updated.colors[0], initial.colors[1])
    assert not session.closed


def test_filled_stairs_values_update_in_place(native):
    fig, ax = native.plt.subplots()
    stairs = ax.stairs([1.0, 3.0, 2.0], [0, 1, 2, 3], fill=True, color="#2878c8")
    ax.set(xlim=(0, 3), ylim=(0, 4))
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene.visuals[0]
    stairs.set_data([2.0, 1.0, 3.0])
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert updated.id == initial.id
    assert len(updated.positions) == len(initial.positions) == 18
    np.testing.assert_array_equal(np.asarray(updated.positions)[2], [1.0, 2.0])
    assert not session.closed


def test_axis_off_and_single_axis_grid_render_natively(native):
    fig, (left, right) = native.plt.subplots(1, 2)
    left.plot([0, 1], [0, 1])
    left.axis("off")
    right.bar([0, 1, 2], [1, 3, 2])
    right.grid(True, axis="y")
    right.set_xticks([])
    native.plt.show(block=False)
    session = native.sessions[0]
    guides = {g.id: g for g in session.scene.axis_guides}
    assert not guides["mpl:guide:0:x"].visible and guides["mpl:guide:1:y"].grid_visible
    assert not session.closed


def test_tripcolor_values_update_in_place(native):
    import matplotlib.tri as mtri

    fig, ax = native.plt.subplots()
    tri = mtri.Triangulation([0, 1, 0, 1], [0, 0, 1, 1])
    mesh = ax.tripcolor(tri, np.array([0.0, 1.0]), cmap="viridis", vmin=0, vmax=1)
    native.plt.show(block=False)
    session = native.sessions[0]
    initial = session.scene.visuals[0]
    mesh.set_array(np.array([1.0, 0.0]))
    fig.canvas.draw()
    updated = session.scene.visuals[0]
    assert updated.id == initial.id
    np.testing.assert_array_equal(updated.colors[0], initial.colors[3])
    assert not session.closed


@pytest.mark.parametrize("kind", ["scatter", "legend", "line", "plain"])
@pytest.mark.parametrize("qualified", [False, True])
def test_opaque_inset_scatter_qualification_precedes_render(native, kind, qualified):
    from vispy2.mpl_bridge import SemanticImportError

    feature = "markervisual.disc.opaque_inset.v1"
    host = Session()
    checked = []

    def supports(name):
        checked.append(name)
        return name != feature or qualified

    host.capabilities.supports_extension = supports
    native.backend.configure(session_factory=lambda: host)
    fig, ax = native.plt.subplots()
    if kind == "line":
        ax.plot([0, 1], [1, 0], "o", color="red", markeredgecolor="k", label="line")
        ax.legend(loc="upper left")
    else:
        edge = "black" if kind == "scatter" else "face"
        ax.scatter([0, 1], [1, 0], c="red", edgecolors=edge, label="points")
        if kind == "legend":
            # Only the legend copy has a distinct edge.
            ax.legend(loc="upper left").legend_handles[0].set_edgecolor("black")

    needs_feature = kind in ("scatter", "legend")
    if needs_feature and not qualified:
        with pytest.raises(SemanticImportError, match=r"markervisual\.disc\.opaque_inset\.v1"):
            fig.canvas.draw()
        assert host.closed and host.scene is None
    else:
        fig.canvas.draw()
        assert host.scene is not None
    assert (feature in checked) == needs_feature


def test_new_scatter_outline_cannot_reach_unqualified_retained_host(native):
    from vispy2.mpl_bridge import SemanticImportError

    fig, ax = native.plt.subplots()
    scatter = ax.scatter([0, 1], [1, 0], c="red")
    fig.canvas.draw()
    host = native.sessions[0]
    original = host.scene
    host.capabilities.supports_extension = lambda name: name != "markervisual.disc.opaque_inset.v1"
    scatter.set_edgecolor("black")
    with pytest.raises(SemanticImportError, match=r"markervisual\.disc\.opaque_inset\.v1"):
        fig.canvas.draw()
    assert host.scene is original and host.updates == 0


def test_host_must_have_requested_text_family(native):
    from vispy2.mpl_bridge import SemanticImportError

    fig, ax = native.plt.subplots()
    ax.text(0.5, 0.5, "code", family="monospace")
    fig.canvas.draw()
    host = native.sessions[0]
    host.capabilities.supports_extension = lambda name: name != "textvisual.font.monospace.v1"
    with pytest.raises(SemanticImportError, match="monospace"):
        native.backend._layout_for_host(host, fig.canvas._compiled)


def test_scatter_zoom_is_opt_in_linear_and_independent_of_line_markers(native):
    from gsp.protocol import MarkerVisual, PointVisual

    native.backend.configure(session_factory=Session, zoom_scale=0.5)
    fig, axes, points = author(native.plt)
    axes.plot([0, 1], [1, 0], marker="o")
    fig.canvas.draw()
    scene = fig.canvas._session.scene
    rules = [v.zoom_scale for v in scene.visuals if isinstance(v, (PointVisual, MarkerVisual))]
    assert sorted(rule.zoom_scale for rule in rules) == [0, 0.5]
    rule = next(rule for rule in rules if rule.zoom_scale)
    assert rule.home_spans == (4, 3)
    assert rule.evaluate((1, 0.75)) == 2
    assert rule.evaluate((0.001, 0.001)) == 4
    fig.canvas.close()
    native.backend.configure(session_factory=Session)
    fig, axes, points = author(native.plt)
    fig.canvas.draw()
    assert all(
        v.zoom_scale.zoom_scale == 0
        for v in fig.canvas._session.scene.visuals
        if isinstance(v, (PointVisual, MarkerVisual))
    )


def test_scatter_zoom_does_not_change_log_axes(native):
    from gsp.protocol import PointVisual

    native.backend.configure(session_factory=Session, zoom_scale=0.5)
    fig, ax = native.plt.subplots()
    ax.set_xscale("log")
    ax.scatter([1, 10], [0, 1], linewidths=0)
    fig.canvas.draw()
    points = [v for v in fig.canvas._session.scene.visuals if isinstance(v, PointVisual)]
    assert points and all(v.zoom_scale.zoom_scale == 0 for v in points)


def test_scatter_zoom_host_activation_resets(native):
    import vispy2
    from vispy2._matplotlib import _host_setup

    calls = []
    token = _host_setup.set(lambda scale, warn: calls.append((scale, warn)))
    try:
        for value in (True, "1", None, float("nan"), float("inf")):
            with pytest.raises((TypeError, ValueError)):
                vispy2.enable_matplotlib(zoom_scale=value)
        vispy2.enable_matplotlib(zoom_scale=0.5)
        vispy2.enable_matplotlib()
        assert calls == [(0.5, True), (0, True)]
    finally:
        _host_setup.reset(token)
    with pytest.raises(RuntimeError, match="pyplot"):
        vispy2.enable_matplotlib()


@pytest.mark.parametrize("adjustable,expected", [("box", 0), ("datalim", 0.5)])
def test_scatter_zoom_aspect_selection(native, adjustable, expected):
    from gsp.protocol import PointVisual

    native.backend.configure(session_factory=Session, zoom_scale=0.5)
    fig, axes, points = author(native.plt)
    axes.set_aspect("equal", adjustable=adjustable)
    fig.canvas.draw()
    scene = fig.canvas._session.scene
    (rule,) = (v.zoom_scale for v in scene.visuals if isinstance(v, PointVisual))
    assert rule.zoom_scale == expected
