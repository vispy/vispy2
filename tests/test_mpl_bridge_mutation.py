"""Contract tests for live source mutation through the Matplotlib bridge.

Surface under test::

    bridge = bridge_figure(fig, ownership="live", updates=True)
    bridge.render(session)
    bridge.refresh_source(force=False)  # SOURCE frame, full rerender, or no-op
    bridge.invalidate_source()          # declare in-place array edits
    bridge.accepted_scene, bridge.accepted_generation

Truth is an independently built Agg figure carrying the same mutations.
``frame_update_stats`` counts submitted adapter operations, not GPU transfers.
Harness and oracles are reused read-only from the sibling bridge tests.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Any, Callable

import numpy as np
import pytest
from test_mpl_bridge import (
    GREEN,
    IMAGE_EXTENT,
    ORANGE,
    RED,
    _hex,
    _images,
    _point_like,
    agg_truth,
    assert_close_color,
    build_scatter,
    pixel,
)
from test_mpl_bridge_controller import (
    OutcomeSession,
    agg_at,
    assert_frame_matches,
    build_shared_x,
    frame,
    make,
    nav_main,
    native_data,
    open_matplotlib_session,
)

DATA_KEYS = ("point_visual_updates", "image_visual_updates")
VALUES = np.arange(12.0).reshape(3, 4)
NEW_VALUES = VALUES[::-1, ::-1].copy()
NEW_CLIM = (2.0, 8.0)


@pytest.fixture
def mpl() -> Any:
    return pytest.importorskip("matplotlib")


@pytest.fixture
def session(mpl: Any) -> Any:
    yield from open_matplotlib_session()


@pytest.fixture
def proxy(session: Any) -> OutcomeSession:
    return OutcomeSession(session)


def build_mutable() -> Any:
    """Opaque scalar image above the scatter's data range, both accelerated."""
    fig = build_scatter()
    ax = fig.axes[0]
    ax.imshow(
        VALUES,
        cmap="viridis",
        vmin=0.0,
        vmax=11.0,
        extent=IMAGE_EXTENT,
        interpolation="nearest",
        aspect="auto",
        zorder=0,
    )
    ax.set_xlim(-0.5, 10.5)
    ax.set_ylim(-0.5, 5.5)
    return fig


def scatter_of(fig: Any) -> Any:
    return fig.axes[0].collections[0]


def image_of(fig: Any) -> Any:
    return fig.axes[0].images[0]


def new_offsets(fig: Any) -> np.ndarray:
    x, y = np.asarray(scatter_of(fig).get_offsets()).T
    return np.column_stack([10.0 - x, 0.8 * y + 0.2])


def mutate_data(fig: Any) -> None:
    points = scatter_of(fig)
    points.set_offsets(new_offsets(fig))
    points.set_facecolor(_hex(ORANGE))
    points.set_sizes(np.full(len(points.get_offsets()), 110.0))
    image_of(fig).set_data(NEW_VALUES.copy())
    image_of(fig).set_clim(*NEW_CLIM)


def built(*mutations: Callable[[Any], None]) -> Callable[[], Any]:
    def build() -> Any:
        fig = build_mutable()
        for mutate in mutations:
            mutate(fig)
        return fig

    return build


def attach(proxy: OutcomeSession, fig: Any) -> tuple[Any, Any]:
    bridge = make(fig, "live", updates=True)
    return bridge, bridge.render(proxy)


def expected_rgba(values: np.ndarray, clim: tuple[float, float]) -> np.ndarray:
    import matplotlib

    unit = np.clip((values - clim[0]) / (clim[1] - clim[0]), 0.0, 1.0)
    return matplotlib.colormaps["viridis"](unit, bytes=True)


def assert_image_pixels(ref_fig: Any, ref: np.ndarray, cand: np.ndarray) -> None:
    left, right, bottom, top = IMAGE_EXTENT
    for row in range(3):
        for col in range(4):
            x = left + (col + 0.5) * (right - left) / 4
            y = top - (row + 0.5) * (top - bottom) / 3
            at = pixel(ref_fig, 0, x, y)
            assert_close_color(cand[at], ref[at], 3, f"image cell {(row, col)}")


def stats(proxy: OutcomeSession, bridge: Any) -> dict[str, int]:
    values = proxy.frame_update_stats(scene_id=bridge.accepted_scene.id)
    assert all(type(v) is int for v in values.values()), values
    return dict(values)


def navigate(proxy: OutcomeSession, bridge: Any, **limits: Any) -> Any:
    from gsp import FrameReason

    scene = bridge.accepted_scene
    views = (replace(scene.views2d[0], **limits), *scene.views2d[1:])
    return proxy.refresh_frame(
        expected_revision=proxy.scene_revision(scene.id),
        source_generation=bridge.accepted_generation,
        scene_id=scene.id,
        views2d=views,
        reason=FrameReason.NAVIGATION,
    )


def assert_retired(result: Any) -> None:
    from matplotlib._pylab_helpers import Gcf

    assert all(m.canvas.figure is not result.figure for m in Gcf.get_all_fig_managers()), (
        "superseded backend figure is still open"
    )


# ---------------------------------------------------------------------------
# Same-shape SOURCE updates
# ---------------------------------------------------------------------------


def test_same_shape_edits_update_retained_resources(proxy: OutcomeSession) -> None:
    fig = build_mutable()
    canvas, points, image = fig.canvas, scatter_of(fig), image_of(fig)
    bridge, result = attach(proxy, fig)
    try:
        initial = bridge.scene
        initial_positions = np.array(_point_like(initial)[0].positions)
        assert bridge.accepted_generation == 0
        assert bridge.accepted_scene.visuals == initial.visuals
        native = [artist for artist, _ in native_data(result, initial)]
        before = stats(proxy, bridge)

        mutate_data(fig)
        offsets = np.array(points.get_offsets())
        receipt = bridge.refresh_source()

        assert receipt is not None and receipt.source_generation == 1
        assert proxy.outcomes[-1].request.reason.value == "source"
        assert proxy.statuses()[-1] == "committed"
        assert bridge.accepted_generation == 1
        assert len(proxy.results) == 1, "same-shape edits must not rerender"
        assert bridge.scene is initial
        np.testing.assert_array_equal(_point_like(initial)[0].positions, initial_positions)

        (accepted_points,) = _point_like(bridge.accepted_scene)
        np.testing.assert_allclose(accepted_points.positions, offsets, rtol=1e-6)
        assert np.all(np.asarray(accepted_points.colors)[:, :3] == ORANGE)
        np.testing.assert_allclose(accepted_points.sizes, np.sqrt(110.0) * 100.0 / 72.0)
        (accepted_image,) = _images(bridge.accepted_scene)
        np.testing.assert_array_equal(accepted_image.image, expected_rgba(NEW_VALUES, NEW_CLIM))

        assert [artist for artist, _ in native_data(result, bridge.accepted_scene)] == native
        after = stats(proxy, bridge)
        for key in DATA_KEYS:
            assert after[key] - before.get(key, 0) >= 1, (key, before, after)

        assert (fig.canvas, scatter_of(fig), image_of(fig)) == (canvas, points, image)
        np.testing.assert_array_equal(points.get_offsets(), offsets)
        np.testing.assert_array_equal(image.get_array(), NEW_VALUES)
        assert image.get_clim() == NEW_CLIM

        ref_fig, ref = agg_truth(built(mutate_data))
        cand = frame(result)
        assert_frame_matches(ref_fig, ref, cand, "source update", (ORANGE,))
        assert_image_pixels(ref_fig, ref, cand)
    finally:
        bridge.close()


def test_view_changes_after_source_submit_no_data_and_keep_new_styles(
    proxy: OutcomeSession,
) -> None:
    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:
        mutate_data(fig)
        assert bridge.refresh_source() is not None
        accepted = bridge.accepted_scene.visuals
        native = [artist for artist, _ in native_data(result, bridge.accepted_scene)]
        before = stats(proxy, bridge)

        assert navigate(proxy, bridge, x_range=(1.0, 9.0)) is not None
        assert bridge.resize(proxy, 480, 360) is not None

        after = stats(proxy, bridge)
        for key in DATA_KEYS:
            assert after.get(key, 0) - before.get(key, 0) == 0, (key, before, after)
        assert after["frames_committed"] > before["frames_committed"]
        assert [r.source_generation for r in (o.receipt for o in proxy.committed())] == [1, 1, 1]
        assert bridge.accepted_scene.visuals == accepted
        assert [artist for artist, _ in native_data(result, bridge.accepted_scene)] == native
        # Publication adopts view and size only; construction-time styles stay gone.
        assert image_of(fig).get_clim() == NEW_CLIM
        np.testing.assert_array_equal(image_of(fig).get_array(), NEW_VALUES)
        assert np.allclose(scatter_of(fig).get_facecolor()[:, :3] * 255, ORANGE)
        assert np.all(scatter_of(fig).get_sizes() == 110.0)

        ref_fig, ref = agg_at(built(mutate_data), 480, 360, limits={0: ((1.0, 9.0), (-0.5, 5.5))})
        cand = frame(result)
        assert_frame_matches(ref_fig, ref, cand, "view after source", (ORANGE,))
        assert_image_pixels(ref_fig, ref, cand)
    finally:
        bridge.close()


def test_shared_and_inverted_source_limits_stay_current(proxy: OutcomeSession) -> None:
    def mutate(fig: Any) -> None:
        left, right = fig.axes
        left.set_xlim(9.0, 1.0)  # shared with right
        right.set_ylim(4.5, 0.0)
        left.collections[0].set_facecolor(_hex(ORANGE))

    fig = build_shared_x()
    bridge, result = attach(proxy, fig)
    try:
        mutate(fig)
        assert bridge.refresh_source() is not None

        def check(what: str, size: tuple[int, int] = (400, 300)) -> None:
            views = bridge.accepted_scene.views2d
            assert [tuple(v.x_range) for v in views] == [(9.0, 1.0)] * 2, what
            assert tuple(views[1].y_range) == (4.5, 0.0), what
            assert fig.axes[0].get_xlim() == fig.axes[1].get_xlim() == (9.0, 1.0), what
            assert fig.axes[1].get_ylim() == (4.5, 0.0), what

            def build() -> Any:
                ref = build_shared_x()
                mutate(ref)
                return ref

            ref_fig, ref = agg_at(build, *size)
            assert_frame_matches(ref_fig, ref, frame(result), what, (ORANGE, GREEN))

        check("source")
        views = bridge.accepted_scene.views2d
        assert navigate(proxy, bridge, x_range=views[0].x_range) is not None
        check("navigation")
        assert bridge.resize(proxy, 500, 350) is not None
        check("resize", (500, 350))
    finally:
        bridge.close()


def test_in_place_edit_needs_invalidate_and_clean_refresh_is_noop(
    proxy: OutcomeSession,
) -> None:
    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:

        def assert_noop() -> None:
            outcomes, renders = len(proxy.outcomes), len(proxy.results)
            revision = proxy.scene_revision(bridge.accepted_scene.id)
            scene = bridge.accepted_scene
            bridge.refresh_source()
            assert (len(proxy.outcomes), len(proxy.results)) == (outcomes, renders)
            assert proxy.scene_revision(scene.id) == revision
            assert bridge.accepted_scene is scene

        assert_noop()
        image_of(fig).get_array()[...] = NEW_VALUES
        assert_noop()
        bridge.invalidate_source()
        receipt = bridge.refresh_source()
        assert receipt is not None and bridge.accepted_generation == 1
        np.testing.assert_array_equal(
            _images(bridge.accepted_scene)[0].image, expected_rgba(NEW_VALUES, (0.0, 11.0))
        )
        assert_noop()
        forced = bridge.refresh_source(force=True)
        assert forced is not None and forced.source_generation == 2
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Failure, cancellation and callbacks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stage", ["prepare", "preflight"])
def test_failed_source_keeps_accepted_state_and_retries(
    proxy: OutcomeSession, session: Any, stage: str
) -> None:
    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:
        scene = bridge.accepted_scene
        revision = proxy.scene_revision(scene.id)
        shown = frame(result)

        def boom(*args: Any) -> None:
            raise RuntimeError("injected failure")

        if stage == "prepare":
            proxy.after_prepare = boom
        else:
            coordinator = session._frame_coordinators[scene.id]
            preflight, coordinator._preflight = coordinator._preflight, boom

        mutate_data(fig)
        with pytest.raises(RuntimeError, match="injected failure"):
            bridge.refresh_source()
        assert proxy.statuses()[-1] == "failed"
        assert bridge.accepted_generation == 0
        assert bridge.accepted_scene is scene
        assert proxy.scene_revision(scene.id) == revision
        np.testing.assert_array_equal(frame(result), shown)
        assert image_of(fig).get_clim() == NEW_CLIM, "user edits must survive failure"

        if stage == "prepare":
            proxy.after_prepare = None
        else:
            coordinator._preflight = preflight
        receipt = bridge.refresh_source()
        assert receipt is not None and receipt.source_generation == 1
        assert bridge.accepted_generation == 1
    finally:
        bridge.close()


def test_dirty_navigation_cancels_without_losing_edits(proxy: OutcomeSession) -> None:
    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:
        scene = bridge.accepted_scene
        shown = frame(result)
        limits = fig.axes[0].get_xlim()
        mutate_data(fig)
        assert navigate(proxy, bridge, x_range=(2.0, 7.0)) is None
        assert proxy.statuses()[-1] == "cancelled"
        assert bridge.accepted_scene is scene
        assert fig.axes[0].get_xlim() == limits
        assert image_of(fig).get_clim() == NEW_CLIM
        np.testing.assert_array_equal(frame(result), shown)
        receipt = bridge.refresh_source()
        assert receipt is not None and receipt.source_generation == 1
        assert navigate(proxy, bridge, x_range=(2.0, 7.0)) is not None
    finally:
        bridge.close()


def test_dirty_resize_is_rejected_then_refresh_rerenders(proxy: OutcomeSession) -> None:
    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:
        mutate_data(fig)
        try:
            receipt = bridge.resize(proxy, 480, 360)
        except (ValueError, RuntimeError):
            receipt = None
        assert receipt is None
        assert image_of(fig).get_clim() == NEW_CLIM
        bridge.refresh_source()
        assert len(proxy.results) == 2, "recovery after a dirty resize is a full render"
        assert_retired(result)
        # Recovery commits the queued logical resize together with current data.
        assert tuple(fig.get_size_inches() * fig.dpi) == pytest.approx((480, 360))
        ref_fig, ref = agg_at(built(mutate_data), 480, 360)
        assert_frame_matches(ref_fig, ref, frame(proxy.results[-1]), "recovery", (ORANGE,))
    finally:
        bridge.close()


def test_edit_made_by_limit_callback_stays_dirty(proxy: OutcomeSession) -> None:
    fig = build_mutable()
    bridge, _ = attach(proxy, fig)
    try:
        fig.axes[0].callbacks.connect("xlim_changed", lambda ax: image_of(fig).set_clim(*NEW_CLIM))
        assert navigate(proxy, bridge, x_range=(1.0, 9.0)) is not None
        assert image_of(fig).get_clim() == NEW_CLIM
        receipt = bridge.refresh_source()
        assert receipt is not None and receipt.source_generation == 1
        np.testing.assert_array_equal(
            _images(bridge.accepted_scene)[0].image, expected_rgba(VALUES, NEW_CLIM)
        )
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Structural changes: explicit full rerender
# ---------------------------------------------------------------------------


def _fewer_points(fig: Any) -> None:
    scatter_of(fig).set_offsets(new_offsets(fig)[:25])


def _new_image_shape(fig: Any) -> None:
    image_of(fig).set_data(VALUES[:2, :3].copy())


def _stroked(fig: Any) -> None:
    scatter_of(fig).set_edgecolor("black")
    scatter_of(fig).set_linewidth(1.5)


def _hidden(fig: Any) -> None:
    image_of(fig).set_visible(False)


def _new_axes(fig: Any) -> None:
    fig.add_axes((0.65, 0.15, 0.2, 0.2))


def _figure_size(fig: Any) -> None:
    fig.set_size_inches(5.0, 3.5)


def _figure_dpi(fig: Any) -> None:
    fig.set_dpi(120.0)


@pytest.mark.parametrize(
    "mutate",
    [_fewer_points, _new_image_shape, _stroked, _hidden, _new_axes, _figure_size, _figure_dpi],
)
def test_structural_change_rerenders_and_retires_old_result(
    proxy: OutcomeSession, mutate: Callable[[Any], None]
) -> None:
    fig = build_mutable()
    canvas, points, image = fig.canvas, scatter_of(fig), image_of(fig)
    bridge, result = attach(proxy, fig)
    try:
        initial = bridge.scene
        mutate(fig)
        size, dpi = tuple(fig.get_size_inches()), fig.dpi
        bridge.refresh_source()

        assert len(proxy.results) == 2
        assert proxy.results[-1] is not result
        assert_retired(result)
        assert bridge.scene is initial
        assert (fig.canvas, scatter_of(fig), image_of(fig)) == (canvas, points, image)
        assert (tuple(fig.get_size_inches()), fig.dpi) == (size, dpi)

        # Aspect-free axes limits are unchanged, so Agg is a direct oracle.
        ref_fig, ref = agg_truth(built(mutate))
        cand = frame(proxy.results[-1])
        colors = () if mutate is _stroked else (RED,)
        assert_frame_matches(ref_fig, ref, cand, mutate.__name__, colors)

        renders = len(proxy.results)
        bridge.refresh_source()
        assert len(proxy.results) == renders, "a completed rerender leaves the source clean"
        # The replacement attachment accepts further view changes.
        width, height = (int(round(v * dpi)) for v in size)
        assert bridge.resize(proxy, width + 40, height + 30) is not None
        assert proxy.subscriptions - proxy.closed_subscriptions == 1
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Compatibility and guards
# ---------------------------------------------------------------------------


def test_default_fixed_source_rejects_source_and_preserves_user_styles(
    proxy: OutcomeSession,
) -> None:
    from gsp import FrameReason

    fig = build_mutable()
    bridge = make(fig, "live")
    try:
        bridge.render(proxy)
        with pytest.raises(ValueError):
            proxy.refresh_frame(
                expected_revision=proxy.scene_revision(bridge.scene.id),
                source_generation=1,
                scene_id=bridge.scene.id,
                reason=FrameReason.SOURCE,
            )
        mutate_data(fig)
        nav_main(proxy, bridge.scene, (1.0, 9.0), (-0.5, 5.5))
        bridge.resize(proxy, 480, 360)
        assert image_of(fig).get_clim() == NEW_CLIM
        np.testing.assert_array_equal(image_of(fig).get_array(), NEW_VALUES)
        assert np.allclose(scatter_of(fig).get_facecolor()[:, :3] * 255, ORANGE)
        assert np.all(scatter_of(fig).get_sizes() == 110.0)
        assert image_of(fig).get_visible()
    finally:
        bridge.close()


def test_updates_require_live_ownership_and_session_capability(
    proxy: OutcomeSession, session: Any
) -> None:
    from gsp import FRAME_DATA_UPDATES_CAPABILITY

    with pytest.raises(ValueError):
        make(build_mutable(), "snapshot", updates=True)

    capabilities = session.capabilities
    proxy.capabilities = replace(
        capabilities,
        extensions=tuple(x for x in capabilities.extensions if x != FRAME_DATA_UPDATES_CAPABILITY),
    )
    bridge = make(build_mutable(), "live", updates=True)
    try:
        with pytest.raises((TypeError, ValueError)):
            bridge.render(proxy)
        assert not proxy.results
    finally:
        bridge.close()


def test_refresh_source_guards(proxy: OutcomeSession) -> None:
    fig = build_mutable()
    bridge = make(fig, "live", updates=True)
    try:
        with pytest.raises(RuntimeError):
            bridge.refresh_source()
        bridge.render(proxy)

        errors: list[BaseException] = []

        def off_thread() -> None:
            for call in (bridge.refresh_source, bridge.invalidate_source):
                try:
                    call()
                except BaseException as error:  # noqa: BLE001
                    errors.append(error)

        thread = threading.Thread(target=off_thread)
        thread.start()
        thread.join()
        assert [type(e) for e in errors] == [RuntimeError, RuntimeError]

        busy: list[BaseException] = []

        def reenter(*args: Any) -> None:
            try:
                bridge.refresh_source(force=True)
            except RuntimeError as error:
                busy.append(error)

        proxy.after_prepare = reenter
        mutate_data(fig)
        assert bridge.refresh_source() is not None
        assert len(busy) == 1 and bridge.accepted_generation == 1
    finally:
        bridge.close()
    for call in (bridge.refresh_source, bridge.invalidate_source):
        with pytest.raises(RuntimeError):
            call()


@pytest.mark.parametrize("dirty", [False, True])
def test_held_scene_rebuilds_even_when_source_is_clean(
    proxy: OutcomeSession, session: Any, dirty: bool
) -> None:
    from gsp import FrameHeldError

    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:
        if dirty:
            mutate_data(fig)
        coordinator = session._frame_coordinators[bridge.accepted_scene.id]
        coordinator.invalidate()
        with pytest.raises(FrameHeldError):
            proxy.scene_revision(bridge.accepted_scene.id)
        bridge.refresh_source()
        assert len(proxy.results) == 2
        assert bridge.render_epoch == 2
        assert_retired(result)
        assert navigate(proxy, bridge, x_range=(1.0, 9.0)) is not None
    finally:
        bridge.close()


def test_user_limit_callback_exception_keeps_committed_source(
    proxy: OutcomeSession, session: Any
) -> None:
    fig = build_mutable()
    bridge, _ = attach(proxy, fig)
    try:

        def fail(ax: Any) -> None:
            image_of(fig).set_clim(*NEW_CLIM)
            raise LookupError("user callback failed")

        fig.axes[0].callbacks.connect("xlim_changed", fail)
        assert navigate(proxy, bridge, x_range=(1.0, 9.0)) is not None
        assert tuple(fig.axes[0].get_xlim()) == (1.0, 9.0)
        assert bridge.accepted_scene.views2d[0].x_range == (1.0, 9.0)
        assert session._frame_coordinators[bridge.accepted_scene.id].state == "ready"
        assert any("source_limit_callback_failed" in item for item in bridge.diagnostics)
        assert bridge.source_dirty
        bridge.refresh_source()
        np.testing.assert_array_equal(
            _images(bridge.accepted_scene)[0].image, expected_rgba(VALUES, NEW_CLIM)
        )
    finally:
        bridge.close()


def test_source_precision_change_rebuilds_with_cpu_fallback(proxy: OutcomeSession) -> None:
    fig = build_mutable()
    bridge, result = attach(proxy, fig)
    try:
        fig.axes[0].set_xlim(1e12, 1e12 + 10)
        bridge.refresh_source()
        assert len(proxy.results) == 2
        assert bridge.render_epoch == 2
        assert tuple(fig.axes[0].get_xlim()) == (1e12, 1e12 + 10)
        assert any(row["route"] == "cpu" for row in bridge.route_report)
        assert_retired(result)
    finally:
        bridge.close()


@pytest.mark.parametrize("stage", ["render", "subscribe"])
def test_failed_rebuild_can_retry_without_losing_source(proxy: OutcomeSession, stage: str) -> None:
    fig = build_mutable()
    bridge, _ = attach(proxy, fig)
    try:
        fig.set_dpi(120)
        attr = "fail_render" if stage == "render" else "fail_subscribe"
        setattr(proxy, attr, RuntimeError("rebuild unavailable"))
        with pytest.raises(RuntimeError, match="rebuild unavailable"):
            bridge.refresh_source()
        assert fig.dpi == 120
        setattr(proxy, attr, None)
        bridge.refresh_source()
        assert fig.dpi == 120
        assert bridge.render_epoch == 2
        assert navigate(proxy, bridge, x_range=(1.0, 9.0)) is not None
    finally:
        bridge.close()
