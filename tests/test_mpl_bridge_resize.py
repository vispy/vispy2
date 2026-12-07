"""Resize, device-scale and hosted-display qualification for the Matplotlib controller.

Every committed resize is compared with an independent Agg rendering of a
freshly built source at the same logical size and device scale (raster DPI =
reference DPI * scale): plot extents, colour centroids per axes and all ink
outside the plot boxes (ticks, labels, titles). Live ownership must also leave
the source at the Agg-resolved limits, positions and ticks at the new logical
size while keeping its reference DPI. A layout the controller cannot follow
must fail explicitly without touching the frame or the source; such cases are
reported as xfail so the gap stays visible.

Harness and oracles come from ``test_mpl_bridge_controller.py``.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np
import pytest
from test_mpl_bridge import (
    BLUE,
    DPI,
    GREEN,
    QUADRANT_RGBA,
    RED,
    _figure,
    _hex,
    _scatter_xy,
    build_scatter_image,
    ink_difference,
    source_state,
)
from test_mpl_bridge_controller import (
    LOGICAL,
    NAV_XLIM,
    NAV_YLIM,
    OWNERSHIPS,
    OutcomeSession,
    agg_at,
    assert_frame_matches,
    assert_live_adopted,
    data_arrays,
    assert_matches_one,
    frame,
    identity_state,
    make,
    nav_main,
    native_data,
    oracles,
    open_hosted_session,
    open_matplotlib_session,
)
from test_mpl_bridge_startup import build_constrained, build_shared_inverted, build_tight


@pytest.fixture
def mpl() -> Any:
    return pytest.importorskip("matplotlib")


@pytest.fixture
def session(mpl: Any) -> Any:
    yield from open_matplotlib_session()


@pytest.fixture
def hosted(mpl: Any) -> Any:
    yield from open_hosted_session(mpl)


IMAGE_BLUE = tuple(int(v) for v in QUADRANT_RGBA[0, 2, :3])
IMAGE_RED = tuple(int(v) for v in QUADRANT_RGBA[0, 0, :3])
IMAGE_GREEN = tuple(int(v) for v in QUADRANT_RGBA[0, 1, :3])


def build_equal_image() -> Any:
    """Equal-aspect image with adjustable='box': resizing moves the plot box."""
    fig = _figure()
    ax = fig.add_subplot()
    ax.imshow(QUADRANT_RGBA, interpolation="nearest", origin="upper", aspect="equal")
    x, y = _scatter_xy()
    ax.scatter(x * 0.2, y * 0.4, s=30, color=_hex(RED), edgecolors="none")
    ax.set_title("equal aspect")
    return fig


# name: (builder, probed colours, must the controller commit?)
CASES: dict[str, tuple[Callable[[], Any], tuple[tuple[int, ...], ...], bool]] = {
    "single_image": (build_scatter_image, (RED, IMAGE_BLUE), True),
    "shared_inverted": (build_shared_inverted, (RED, GREEN), True),
    "tight_subplots": (build_tight, (RED, BLUE), False),
    "constrained": (build_constrained, (RED, IMAGE_BLUE), False),
    "equal_aspect": (build_equal_image, (IMAGE_RED, IMAGE_GREEN, IMAGE_BLUE), False),
}
SIZES = {
    "odd_unit_scale": (401, 299, 1.0),
    "wide_scale_1_25": (520, 260, 1.25),
    "odd_scale_1_25": (331, 247, 1.25),
}


def views_by_index(fig: Any, views: tuple[Any, ...]) -> dict[int, tuple[Any, Any]]:
    """Map scene views to source axes indices (panel order follows axes order).

    Every qualified case routes data on every axes, so each axes has a view.
    """
    assert len(views) == len(fig.axes), "case must route data on every axes"
    return {i: (tuple(v.x_range), tuple(v.y_range)) for i, v in enumerate(views)}


def last_request(proxy: OutcomeSession) -> Any:
    return proxy.prepared[proxy.outcomes[-1].request.request_id][0]


def resize_or_explicit_failure(
    bridge: Any,
    proxy: OutcomeSession,
    fig: Any,
    result: Any,
    size: tuple[int, int, float],
    *,
    must_commit: bool,
    what: str,
) -> Any:
    """Resize; on an explicit failure, prove nothing moved and xfail the gap."""
    width, height, scale = size
    scene = bridge.scene
    revision = proxy.scene_revision(scene.id)
    outcomes = len(proxy.outcomes)
    state = source_state(fig)
    shape = frame(result).shape
    try:
        receipt = bridge.resize(proxy, width, height, device_scale=scale)
        error = None
    except (ValueError, RuntimeError) as exc:
        receipt, error = None, exc
    if receipt is not None:
        assert proxy.statuses()[-1] == "committed", what
        assert receipt.revision == revision + 1, what
        return receipt
    assert not must_commit, (what, "ordinary layout must resize coherently", error)
    assert proxy.statuses()[outcomes:] in ([], ["failed"], ["cancelled"]), what
    assert proxy.scene_revision(scene.id) == revision, what
    assert source_state(fig) == state, (what, "a rejected resize must not touch the source")
    assert frame(result).shape == shape, what
    # The controller and session stay usable at the previous size.
    view = proxy.current_views(scene)[0]
    assert nav_main(proxy, scene, view.x_range, view.y_range) is not None
    pytest.xfail(f"{what}: explicit resize failure ({error!r})")


def check_request(proxy: OutcomeSession, bridge: Any, size: tuple[int, int, float]) -> None:
    width, height, scale = size
    request = last_request(proxy)
    reference = bridge.scene.canvas_size.reference_dpi
    assert reference == pytest.approx(DPI)
    assert request.canvas_size.reference_dpi == reference, "reference DPI is stable"
    canvas = request.resolved_canvas
    assert (canvas.host_logical_width, canvas.host_logical_height) == (width, height)
    assert (canvas.framebuffer_width, canvas.framebuffer_height) == (
        int(round(width * scale)),
        int(round(height * scale)),
    )
    assert canvas.output_dpi == pytest.approx(reference * scale)


# ---------------------------------------------------------------------------
# One resize against independent Agg
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("size_name", sorted(SIZES))
@pytest.mark.parametrize("case", sorted(CASES))
@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_resize_matches_independent_agg(
    mpl: Any, session: Any, ownership: str, case: str, size_name: str
) -> None:
    build, colors, must_commit = CASES[case]
    size = SIZES[size_name]
    what = f"{ownership}/{case}/{size_name}"
    fig = build()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        result = bridge.render(proxy)
        scene = bridge.scene
        arrays = data_arrays(scene)
        native = native_data(result, scene)
        rendered = source_state(fig)
        identity = identity_state(fig)

        resize_or_explicit_failure(
            bridge, proxy, fig, result, size, must_commit=must_commit, what=what
        )
        check_request(proxy, bridge, size)
        assert bridge.scene is scene and scene.canvas_size.width == LOGICAL[0]
        assert all(a is b for a, b in zip(data_arrays(scene), arrays, strict=True))
        assert native_data(result, scene) == native, (what, "resize must not re-upload data")

        limits = views_by_index(fig, proxy.current_views(scene))
        refs = oracles(ownership, build, *size, limits)
        ref_fig = assert_matches_one(refs, frame(result), what, colors)
        if ownership == "snapshot":
            assert source_state(fig) == rendered, (what, "snapshot source must be preserved")
        else:
            assert_live_adopted(fig, ref_fig, size[:2], what)
            assert identity_state(fig) == identity, what
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Sequences: resize chains, navigation across resizes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_sequential_resizes_stay_coherent_and_return_to_the_initial_frame(
    mpl: Any, session: Any, ownership: str
) -> None:
    fig = build_scatter_image()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        result = bridge.render(proxy)
        initial = frame(result)
        rendered = source_state(fig)
        steps = [(520, 260, 1.0), (331, 247, 1.25), (452, 333, 1.25), (*LOGICAL, 1.0)]
        for step in steps:
            what = f"{ownership} step {step}"
            assert bridge.resize(proxy, step[0], step[1], device_scale=step[2]) is not None
            check_request(proxy, bridge, step)
            ref_fig, ref = agg_at(build_scatter_image, *step)
            assert_frame_matches(ref_fig, ref, frame(result), what, (RED, IMAGE_BLUE))
            if ownership == "snapshot":
                assert source_state(fig) == rendered, what
            else:
                assert_live_adopted(fig, ref_fig, step[:2], what)
        assert proxy.statuses() == ["committed"] * len(steps)
        final = frame(result)
        assert final.shape == initial.shape
        assert ink_difference(initial, final) <= 0.002, "a resize round trip is lossless"
        if ownership == "live":
            assert source_state(fig) == rendered, "returning to the initial size restores it"
    finally:
        bridge.close()


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_navigation_survives_scaled_resize_and_keeps_reference_dpi(
    mpl: Any, session: Any, ownership: str
) -> None:
    fig = build_scatter_image()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        result = bridge.render(proxy)
        scene = bridge.scene
        rendered = source_state(fig)
        assert nav_main(proxy, scene) is not None
        size = (333, 251, 1.25)
        assert bridge.resize(proxy, 333, 251, device_scale=1.25) is not None
        check_request(proxy, bridge, size)
        (view,) = proxy.current_views(scene)
        assert view.x_range == pytest.approx(NAV_XLIM), "resize keeps the confirmed view"
        assert view.y_range == pytest.approx(NAV_YLIM)
        limits = {0: (NAV_XLIM, NAV_YLIM)}
        ref_fig, ref = agg_at(build_scatter_image, *size, limits=limits)
        assert_frame_matches(ref_fig, ref, frame(result), "nav+resize", (RED, IMAGE_BLUE))

        # Navigation at the scaled size keeps the physical target and DPI.
        zoom = ((3.0, 5.5), (2.0, 4.6))
        assert nav_main(proxy, scene, *zoom) is not None
        request = last_request(proxy)
        assert request.canvas_size.reference_dpi == pytest.approx(DPI)
        assert request.resolved_canvas.output_dpi == pytest.approx(DPI * 1.25)
        assert (
            request.resolved_canvas.framebuffer_width,
            request.resolved_canvas.framebuffer_height,
        ) == (416, 314)
        ref_fig, ref = agg_at(build_scatter_image, *size, limits={0: zoom})
        assert_frame_matches(ref_fig, ref, frame(result), "resize+nav", (RED, IMAGE_BLUE))
        if ownership == "snapshot":
            assert source_state(fig) == rendered
        else:
            assert_live_adopted(fig, ref_fig, size[:2], "resize+nav")
    finally:
        bridge.close()


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_failed_resize_keeps_frame_source_and_session(
    mpl: Any, session: Any, ownership: str
) -> None:
    from test_mpl_bridge import _raised_injected, failing_artist

    fig = build_scatter_image()
    failing = failing_artist(None)
    fig.axes[0].add_artist(failing)
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        result = bridge.render(proxy)
        scene = bridge.scene
        before_frame = frame(result)
        state = source_state(fig)
        revision = proxy.scene_revision(scene.id)
        failing.fail_at = failing.draws + 1
        try:
            receipt = bridge.resize(proxy, 360, 280, device_scale=1.25)
        except Exception as exc:  # noqa: BLE001 - explicit failure is the contract
            assert _raised_injected(exc)
        else:
            assert receipt is None
        assert proxy.statuses()[-1] in ("failed", "cancelled")
        assert proxy.scene_revision(scene.id) == revision
        assert source_state(fig) == state
        assert np.array_equal(frame(result), before_frame)
        failing.fail_at = None
        assert bridge.resize(proxy, 360, 280, device_scale=1.25) is not None
        assert frame(result).shape == (350, 450, 3)
    finally:
        bridge.close()


def test_resize_rejects_invalid_sizes_without_side_effects(mpl: Any, session: Any) -> None:
    fig = build_scatter_image()
    bridge = make(fig, "live")
    proxy = OutcomeSession(session)
    try:
        result = bridge.render(proxy)
        state = source_state(fig)
        shape = frame(result).shape
        for args in ((0, 300, 1.0), (400, -1, 1.0), (400, 300, 0.0), (400, 300, float("nan"))):
            with pytest.raises((TypeError, ValueError)):
                bridge.resize(proxy, args[0], args[1], device_scale=args[2])
        assert source_state(fig) == state and frame(result).shape == shape
        assert proxy.statuses() in ([], ["failed"] * len(proxy.outcomes))
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Hosted display: early resize callbacks and detaching
# ---------------------------------------------------------------------------


def _host_resize(result: Any, width: int, height: int, scale: float) -> None:
    """Emulate a GUI host: new logical size and monitor scale, then a resize event."""
    from matplotlib.backend_bases import ResizeEvent

    fig = result.figure
    canvas = fig.canvas
    base = fig.dpi / getattr(canvas, "device_pixel_ratio", 1.0)
    fig.set_size_inches(width / base, height / base, forward=False)
    canvas._set_device_pixel_ratio(scale)
    assert canvas.get_width_height() == (width, height)
    ResizeEvent("resize_event", canvas)._process()


@pytest.mark.parametrize("scale", [1.0, 1.25])
@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_hosted_resize_before_display_returns(
    mpl: Any, hosted: Any, ownership: str, scale: float
) -> None:
    fig = build_scatter_image()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(hosted)
    early: list[list[str]] = []
    size = (480, 320, scale)

    def resize_now(result: Any) -> None:
        _host_resize(result, 480, 320, scale)
        early.append(proxy.statuses())

    proxy.on_displayed = resize_now
    before = source_state(fig)
    try:
        result = bridge.display(proxy, block=False)
        assert early == [["committed"]], "hosted resize committed before display returned"
        assert result is proxy.results[-1]
        assert result.frame_subscription is not None
        check_request(proxy, bridge, size)
        ref_fig, ref = agg_at(build_scatter_image, *size)
        assert_frame_matches(ref_fig, ref, frame(result), "hosted early resize", (RED, IMAGE_BLUE))
        if ownership == "snapshot":
            assert source_state(fig) == before
        else:
            # The baseline applied before display must not overwrite the early commit.
            assert_live_adopted(fig, ref_fig, size[:2], "hosted early resize")

        # Navigation still goes through the same coordinated frame.
        assert nav_main(proxy, bridge.scene) is not None
        ref_fig, ref = agg_at(build_scatter_image, *size, limits={0: (NAV_XLIM, NAV_YLIM)})
        assert_frame_matches(ref_fig, ref, frame(result), "hosted nav", (RED, IMAGE_BLUE))
    finally:
        bridge.close()
    # Closing detaches the producer through the public token; the host keeps running.
    count, state = len(proxy.outcomes), source_state(fig)
    _host_resize(result, 360, 240, scale)
    assert len(proxy.outcomes) == count
    assert source_state(fig) == state


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_hosted_display_failure_restores_live_baseline(
    mpl: Any, hosted: Any, ownership: str
) -> None:
    from test_mpl_bridge_startup import build_unresolved_scalar, full_state

    fig = build_unresolved_scalar()
    before = full_state(fig, hooks=False)
    bridge = make(fig, ownership)
    proxy = OutcomeSession(hosted)

    proxy.fail_render = RuntimeError("injected host failure")
    try:
        with pytest.raises(RuntimeError, match="injected host"):
            bridge.display(proxy, block=False)
        assert full_state(fig, hooks=False) == before
    finally:
        bridge.close()
