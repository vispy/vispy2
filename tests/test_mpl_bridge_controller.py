"""Contract tests for the shared snapshot/live Matplotlib controller.

Public surface under test::

    from vispy2.mpl_bridge import MatplotlibController, bridge_figure

    bridge = bridge_figure(fig, ownership="snapshot" | "live")  # default "snapshot"
    bridge.scene                       # initial immutable gsp.Scene
    bridge.render(session)             # offscreen, caller-owned session
    bridge.display(session, block=False)
    bridge.resize(session, width, height, device_scale=1.0)
    bridge.prepare_frame(request) / bridge.on_frame_outcome(outcome)
    bridge.close()                     # idempotent, owner thread only

Snapshot ownership restores every source attribute after each frame. Live
ownership adopts limits, layout, scalar norms and logical size into the source
only after a COMMITTED outcome, keeping the source reference DPI.

``OutcomeSession`` is a delegating capable session used by this file and by
``test_mpl_bridge_resize.py``. It records prepared updates and outcomes and has
fault hooks; it never changes what the real Matplotlib session commits.
Oracles (``source_state``, ``extent_mismatch``, Agg builders) are reused
read-only from ``test_mpl_bridge.py`` and ``test_mpl_bridge_startup.py``.
"""

from __future__ import annotations

import inspect
import threading
from dataclasses import fields, replace
from typing import Any, Callable

import numpy as np
import pytest
from test_mpl_bridge import (
    DPI,
    GREEN,
    RED,
    _figure,
    _freeze,
    _hex,
    _raised_injected,
    _scatter_xy,
    axes_box,
    build_scatter,
    build_scatter_image,
    extent_mismatch,
    failing_artist,
    ink_difference,
    source_state,
)
from test_mpl_bridge_startup import (
    build_constrained,
    build_unresolved_scalar,
    full_state,
    outside_axes_mask,
    scalar_state,
)

OWNERSHIPS = ("snapshot", "live")
LOGICAL = (400, 300)  # FIGSIZE * DPI
NAV_XLIM, NAV_YLIM = (2.0, 7.0), (1.0, 4.8)


# ---------------------------------------------------------------------------
# Fixtures and shared harness
# ---------------------------------------------------------------------------


def open_matplotlib_session() -> Any:
    pytest.importorskip("gsp_matplotlib")
    import gsp

    with gsp.open_session("matplotlib") as opened:
        yield opened


def open_hosted_session(mpl: Any) -> Any:
    """A real Matplotlib session whose hosted figures use a headless Agg manager."""
    import matplotlib.pyplot as plt

    previous = dict.__getitem__(mpl.rcParams, "backend")
    plt.switch_backend("agg")
    try:
        yield from open_matplotlib_session()
    finally:
        plt.close("all")
        try:
            plt.switch_backend(previous)
        except Exception:  # noqa: BLE001 - leave the headless backend in place
            pass


@pytest.fixture
def mpl() -> Any:
    return pytest.importorskip("matplotlib")


@pytest.fixture
def session(mpl: Any) -> Any:
    yield from open_matplotlib_session()


def make(fig: Any, ownership: str | None = None, **kwargs: Any) -> Any:
    # Deliberately not skipped: a missing production API is a contract failure.
    from vispy2.mpl_bridge import bridge_figure

    if ownership is not None:
        kwargs["ownership"] = ownership
    return bridge_figure(fig, **kwargs)


class OutcomeSession:
    """Delegating frame-outcome session with recording and fault hooks."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.prepared: dict[int, tuple[Any, Any]] = {}
        self.outcomes: list[Any] = []
        self.results: list[Any] = []
        self.subscriptions = 0
        self.closed_subscriptions = 0
        self.fail_render: BaseException | None = None
        self.fail_subscribe: BaseException | None = None
        self.after_prepare: Callable[[Any, Any], None] | None = None
        self.before_outcome: Callable[[Any], None] | None = None
        self.after_outcome: Callable[[Any], None] | None = None
        self.on_displayed: Callable[[Any], None] | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _wrap(self, handler: Any, on_outcome: Any) -> tuple[Any, Any]:
        def prepare(request: Any) -> Any:
            update = handler(request)
            self.prepared[request.request_id] = (request, update)
            if self.after_prepare is not None:
                self.after_prepare(request, update)
            return update

        def outcome(value: Any) -> None:
            self.outcomes.append(value)
            if self.before_outcome is not None:
                self.before_outcome(value)
            if on_outcome is not None:
                on_outcome(value)
            if self.after_outcome is not None:
                self.after_outcome(value)

        return prepare, outcome

    def render(self, scene: Any, **kwargs: Any) -> Any:
        if self.fail_render is not None:
            raise self.fail_render
        result = self._inner.render(scene, **kwargs)
        self.results.append(result)
        return result

    def on_prepare_frame(
        self, handler: Any, *, on_outcome: Any = None, scene_id: str | None = None
    ) -> Any:
        from gsp import FrameSubscription

        if self.fail_subscribe is not None:
            raise self.fail_subscribe
        prepare, outcome = self._wrap(handler, on_outcome)
        self.subscriptions += 1
        inner = self._inner.on_prepare_frame(prepare, on_outcome=outcome, scene_id=scene_id)

        def close() -> None:
            inner.close()
            self.closed_subscriptions += 1  # counted only once really detached

        return FrameSubscription(close)

    def display(
        self, scene: Any, *, frame_preparer: Any = None, frame_outcome: Any = None, **kwargs: Any
    ) -> Any:
        if self.fail_render is not None:
            raise self.fail_render
        prepare, outcome = self._wrap(frame_preparer, frame_outcome)
        result = self._inner.display(scene, frame_preparer=prepare, frame_outcome=outcome, **kwargs)
        self.results.append(result)
        if self.on_displayed is not None:
            self.on_displayed(result)
        return result

    # -- observations -------------------------------------------------------

    def committed(self) -> list[Any]:
        from gsp import FrameOutcomeStatus

        return [o for o in self.outcomes if o.status is FrameOutcomeStatus.COMMITTED]

    def statuses(self) -> list[str]:
        return [o.status.value for o in self.outcomes]

    def current_views(self, scene: Any) -> tuple[Any, ...]:
        committed = self.committed()
        if not committed:
            return scene.views2d
        return self.prepared[committed[-1].request.request_id][1].views2d

    def generation(self) -> int:
        return max((o.request.source_generation for o in self.committed()), default=0)


def navigate(proxy: Any, scene: Any, changes: dict[int, dict[str, Any]]) -> Any:
    """Propose per-panel limits through the public refresh boundary."""
    from gsp import FrameReason

    views = list(proxy.current_views(scene))
    for index, change in changes.items():
        views[index] = replace(views[index], **change)
    return proxy.refresh_frame(
        expected_revision=proxy.scene_revision(scene.id),
        source_generation=proxy.generation(),
        scene_id=scene.id,
        views2d=tuple(views),
        reason=FrameReason.NAVIGATION,
    )


def nav_main(proxy: Any, scene: Any, xlim: Any = NAV_XLIM, ylim: Any = NAV_YLIM) -> Any:
    return navigate(proxy, scene, {0: {"x_range": tuple(xlim), "y_range": tuple(ylim)}})


def frame(result: Any) -> np.ndarray:
    """What the session presents: draw the session-owned figure."""
    canvas = result.figure.canvas
    canvas.draw()
    return np.asarray(canvas.buffer_rgba())[..., :3].astype(np.int16).copy()


Draw = tuple[int, int, float, "dict[int, tuple[Any, Any]] | None"]


def agg_at(
    build: Callable[[], Any],
    width: int,
    height: int,
    scale: float = 1.0,
    limits: dict[int, tuple[Any, Any]] | None = None,
    *,
    history: tuple[Draw, ...] = (),
) -> tuple[Any, np.ndarray]:
    """Independent Agg truth at a logical size and device scale.

    Optional history permits explicit repeated-draw comparisons. The controller
    contract below uses a fresh source for both ownership modes, avoiding
    accumulated tight-layout drift.
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = build()
    FigureCanvasAgg(fig)
    for w, h, s, lim in (*history, (width, height, scale, limits)):
        dpi = DPI * s
        physical = (int(round(w * s)), int(round(h * s)))
        fig.set_dpi(dpi)
        fig.set_size_inches(physical[0] / dpi, physical[1] / dpi)
        for index, (xlim, ylim) in (lim or {}).items():
            fig.axes[index].set_xlim(*xlim)
            fig.axes[index].set_ylim(*ylim)
        fig.canvas.draw()
    image = np.asarray(fig.canvas.buffer_rgba())[..., :3].astype(np.int16).copy()
    assert image.shape[:2] == physical[::-1], "Agg oracle must match the physical target"
    return fig, image


def oracles(
    ownership: str,
    build: Callable[[], Any],
    width: int,
    height: int,
    scale: float = 1.0,
    limits: dict[int, tuple[Any, Any]] | None = None,
    draws: tuple[Draw, ...] = (),
) -> list[tuple[Any, np.ndarray]]:
    """Both modes reflow from the same stable seed, independent of prior frames."""
    return [agg_at(build, width, height, scale, limits)]


def assert_matches_one(
    refs: list[tuple[Any, np.ndarray]],
    cand: np.ndarray,
    what: str,
    colors: tuple[tuple[int, ...], ...] = (RED,),
) -> Any:
    """Return the Agg figure whose rendering the candidate frame matches."""
    failures = []
    for ref_fig, ref in refs:
        try:
            assert_frame_matches(ref_fig, ref, cand, what, colors)
        except AssertionError as error:
            failures.append(error)
        else:
            return ref_fig
    raise AssertionError(failures)


def color_centroid(
    img: np.ndarray, rgb: tuple[int, ...], box: tuple[int, int, int, int], tol: int = 40
) -> tuple[float, float, int]:
    r0, r1, c0, c1 = box
    mask = np.abs(img[r0:r1, c0:c1] - np.asarray(rgb[:3])).max(-1) <= tol
    rows, cols = np.nonzero(mask)
    if not len(rows):
        return float("nan"), float("nan"), 0
    return float(rows.mean() + r0), float(cols.mean() + c0), int(mask.sum())


def assert_frame_matches(
    ref_fig: Any,
    ref: np.ndarray,
    cand: np.ndarray,
    what: str,
    colors: tuple[tuple[int, ...], ...] = (RED,),
) -> None:
    assert cand.shape == ref.shape, (what, cand.shape, ref.shape)
    for index in range(len(ref_fig.axes)):
        box = axes_box(ref_fig, index)
        worst, bad, _ = extent_mismatch(ref, cand, box)
        assert (worst, bad) <= (2, 0), (what, index, worst, bad)
        for rgb in colors:
            ry, rx, rn = color_centroid(ref, rgb, box)
            cy, cx, cn = color_centroid(cand, rgb, box)
            if rn < 20:
                continue
            assert cn > 0.7 * rn and cn < 1.4 * rn, (what, index, rgb, cn, rn)
            assert np.hypot(ry - cy, rx - cx) <= 1.0, (what, index, rgb, (ry, rx), (cy, cx))
    # Ticks, labels, titles and spines all live outside the inset plot boxes.
    outside = ink_difference(ref, cand, outside_axes_mask(ref_fig, ref.shape))
    assert outside <= 0.01, (what, "decorations differ from Agg", outside)


def identity_state(fig: Any) -> dict[str, Any]:
    """Source facts live ownership must keep: canvas/engine identity, DPI, artists, data."""
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage

    engine = fig.get_layout_engine()
    axes = []
    for ax in fig.axes:
        children = []
        for child in ax.get_children():
            item: tuple[Any, ...] = (type(child).__name__, id(child), child.get_visible())
            if isinstance(child, Collection):
                item += (_freeze(child.get_offsets()), id(child.get_offsets()))
            if isinstance(child, AxesImage):
                item += (_freeze(child.get_array()), id(child.norm), id(child.cmap))
            children.append(item)
        axes.append((id(ax), ax.get_navigate(), children))
    return {
        "canvas": (id(fig.canvas), type(fig.canvas), fig.canvas.figure is fig),
        "dpi": fig.dpi,
        "layout_engine": None if engine is None else (id(engine), type(engine)),
        "axes": axes,
    }


def assert_live_adopted(
    fig: Any, ref_fig: Any, logical: tuple[int, int], what: str, *, ticks: bool = True
) -> None:
    assert fig.dpi == pytest.approx(DPI), (what, "live source keeps its reference DPI")
    size = tuple(float(v) for v in fig.get_size_inches() * fig.dpi)
    assert size == pytest.approx(logical, abs=1e-6), (what, size, logical)
    tolerance = 1.0 / min(logical)
    for index, (ax, ref_ax) in enumerate(zip(fig.axes, ref_fig.axes, strict=True)):
        assert ax.get_xlim() == pytest.approx(ref_ax.get_xlim(), rel=1e-9, abs=1e-12)
        assert ax.get_ylim() == pytest.approx(ref_ax.get_ylim(), rel=1e-9, abs=1e-12)
        bounds = ax.get_position().bounds
        assert bounds == pytest.approx(ref_ax.get_position().bounds, abs=tolerance), (
            what,
            index,
            bounds,
            ref_ax.get_position().bounds,
        )
        if ticks:
            for axis, ref_axis in ((ax.xaxis, ref_ax.xaxis), (ax.yaxis, ref_ax.yaxis)):
                np.testing.assert_allclose(
                    axis.get_majorticklocs(), ref_axis.get_majorticklocs(), err_msg=what
                )


def data_arrays(scene: Any) -> list[np.ndarray]:
    return [
        getattr(v, f.name)
        for v in scene.visuals
        for f in fields(v)
        if isinstance(getattr(v, f.name), np.ndarray)
    ]


def native_data(result: Any, scene: Any) -> list[tuple[int, int]]:
    """Identity of the session's native data artists and their uploaded offsets."""
    out = []
    for panel in scene.panels:
        if not scene.visuals_for_panel(panel.id):
            continue
        ax = result.axes_for_panel(panel.id)
        for artist in (*ax.collections, *ax.images):
            payload = artist.get_offsets() if hasattr(artist, "get_offsets") else artist.get_array()
            out.append((id(artist), id(payload)))
    return out


def build_shared_x() -> Any:
    fig = _figure()
    left, right = fig.subplots(1, 2, sharex=True)
    x, y = _scatter_xy()
    left.scatter(x, y, s=50, color=_hex(RED), edgecolors="none")
    right.scatter(x, y * 1.5, s=50, color=_hex(GREEN), edgecolors="none")
    left.set_xlim(-0.5, 10.5)
    left.set_ylim(-0.5, 3.5)
    right.set_ylim(-0.5, 5.0)
    return fig


# ---------------------------------------------------------------------------
# Public surface and compatibility
# ---------------------------------------------------------------------------


def test_ownership_is_keyword_only_validated_and_defaults_to_snapshot(mpl: Any) -> None:
    from vispy2.mpl_bridge import MatplotlibBridge, MatplotlibController, bridge_figure

    parameter = inspect.signature(bridge_figure).parameters["ownership"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default == "snapshot"
    assert inspect.signature(bridge_figure).parameters["fast_layout"].default is True
    fig = build_scatter()
    before = source_state(fig)
    for bad in ("shared", "LIVE", None, 1):
        with pytest.raises((TypeError, ValueError)):
            bridge_figure(fig, ownership=bad)
    with pytest.raises(TypeError):
        bridge_figure(fig, True, "live")  # type: ignore[misc]
    assert source_state(fig) == before
    for ownership in OWNERSHIPS:
        bridge = make(fig, ownership)
        assert isinstance(bridge, MatplotlibController)
        assert isinstance(bridge, MatplotlibBridge)
        for name in ("render", "display", "resize", "prepare_frame", "on_frame_outcome", "close"):
            assert callable(getattr(bridge, name)), name
        resize = inspect.signature(bridge.resize).parameters
        assert list(resize)[:3] == ["session", "width", "height"]
        assert resize["device_scale"].default == 1.0
        assert inspect.signature(bridge.display).parameters["block"].default is False
        bridge.close()
    assert source_state(fig) == before


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_construction_alone_never_changes_the_source(mpl: Any, ownership: str) -> None:
    fig = build_unresolved_scalar()
    before = full_state(fig, hooks=True)
    bridge = make(fig, ownership)
    try:
        after = full_state(fig, hooks=True)
        assert after == before
        # The scene carries the resolved (Agg-equivalent) limits regardless of ownership.
        assert bridge.scene.views2d[0].x_range == pytest.approx((-0.5, 4.5))
    finally:
        bridge.close()
    assert full_state(fig, hooks=True) == before


def test_live_rejects_source_canvas_device_pixel_ratio(mpl: Any, session: Any) -> None:
    fig = build_scatter()
    fig.canvas._set_device_pixel_ratio(2.0)  # emulate a HiDPI GUI canvas
    before = source_state(fig)
    with pytest.raises(ValueError, match="(?i)device.?pixel|ratio|scale"):
        bridge = make(fig, "live")
        try:
            bridge.render(OutcomeSession(session))
        finally:
            bridge.close()
    assert source_state(fig) == before


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_legacy_session_without_outcomes(mpl: Any, session: Any, ownership: str) -> None:
    """Both ownership modes require confirmed outcomes before touching a backend."""
    from gsp.frames import FRAME_OUTCOMES_CAPABILITY

    class Legacy:
        def __init__(self, inner: Any) -> None:
            self._inner = inner
            self.capabilities = replace(
                inner.capabilities,
                extensions=tuple(
                    e for e in inner.capabilities.extensions if e != FRAME_OUTCOMES_CAPABILITY
                ),
            )
            self.receipts: list[Any] = []
            self.calls: list[str] = []

        def render(self, scene: Any, **kwargs: Any) -> Any:
            self.calls.append("render")
            return self._inner.render(scene, **kwargs)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

        def on_prepare_frame(self, handler: Any, *, scene_id: str | None = None) -> Any:
            self.calls.append("subscribe")
            return self._inner.on_prepare_frame(handler, scene_id=scene_id)

        def refresh_frame(self, **kwargs: Any) -> Any:
            receipt = self._inner.refresh_frame(**kwargs)
            self.receipts.append(receipt)
            return receipt

    fig = build_scatter_image()
    before = source_state(fig)
    bridge = make(fig, ownership)
    legacy = Legacy(session)
    try:
        with pytest.raises(TypeError, match="frame_outcomes"):
            bridge.render(legacy)
        assert legacy.calls == [], "rejection must precede any backend call"
        assert source_state(fig) == before
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Render/display baselines and attach failures
# ---------------------------------------------------------------------------


BASELINE_CASES = {
    "unresolved_scalar": build_unresolved_scalar,
    "constrained": build_constrained,
}


@pytest.mark.parametrize("case", sorted(BASELINE_CASES))
@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_render_baseline_snapshot_preserves_live_adopts(
    mpl: Any, session: Any, ownership: str, case: str
) -> None:
    build = BASELINE_CASES[case]
    fig = build()
    before = full_state(fig, hooks=False)
    identity = identity_state(fig)
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        bridge.render(proxy)
        assert proxy.subscriptions == 1
        if ownership == "snapshot":
            assert full_state(fig, hooks=False) == before
            return
        ref_fig, _ = agg_at(build, *LOGICAL)
        assert_live_adopted(fig, ref_fig, LOGICAL, case)
        assert identity_state(fig) == identity, "canvas, engine, data and DPI stay the source's"
        ref_norms, _ = scalar_state(ref_fig)
        norms, _ = scalar_state(fig)
        for actual, expected in zip(norms, ref_norms, strict=True):
            for a, e in zip(actual[2:4], expected[2:4], strict=True):
                assert a is None if e is None else a == pytest.approx(e)
    finally:
        bridge.close()


@pytest.mark.parametrize("stage", ["render", "subscribe"])
@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_attach_failure_restores_source_and_allows_retry(
    mpl: Any, session: Any, ownership: str, stage: str
) -> None:
    fig = build_unresolved_scalar()
    before = full_state(fig, hooks=False)
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    setattr(proxy, f"fail_{stage}", RuntimeError(f"injected {stage} failure"))
    try:
        with pytest.raises(RuntimeError, match=f"injected {stage}"):
            bridge.render(proxy)
        assert full_state(fig, hooks=False) == before, "live baseline must be rolled back"
        assert proxy.subscriptions == 0
        setattr(proxy, f"fail_{stage}", None)
        bridge.render(proxy)
        assert nav_main(proxy, bridge.scene, (0.5, 3.5), (0.0, 3.0)) is not None
    finally:
        bridge.close()
    if ownership == "snapshot":
        assert full_state(fig, hooks=False) == before


def test_attached_bridge_rejects_a_second_attach(mpl: Any, session: Any) -> None:
    bridge = make(build_scatter(), "live")
    try:
        bridge.render(OutcomeSession(session))
        with pytest.raises(RuntimeError):
            bridge.render(OutcomeSession(session))
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Navigation: outcome-confirmed views, ownership and retained data
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_navigation_commits_and_applies_ownership_policy(
    mpl: Any, session: Any, ownership: str
) -> None:
    fig = build_scatter_image()
    identity = identity_state(fig)
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        result = bridge.render(proxy)
        scene = bridge.scene
        arrays = data_arrays(scene)
        native = native_data(result, scene)
        after_render = source_state(fig)
        revision = session.scene_revision(scene.id)

        receipt = nav_main(proxy, scene)
        assert receipt is not None and receipt.revision == revision + 1
        assert proxy.statuses() == ["committed"]
        assert bridge.scene is scene, "scene is the initial immutable snapshot"
        assert all(a is b for a, b in zip(data_arrays(bridge.scene), arrays, strict=True))
        assert native_data(result, scene) == native, "navigation must not re-upload data"

        assert_matches_one(
            oracles(ownership, build_scatter_image, *LOGICAL, 1.0, {0: (NAV_XLIM, NAV_YLIM)}),
            frame(result),
            "navigated frame",
        )
        if ownership == "snapshot":
            assert source_state(fig) == after_render
        else:
            assert fig.axes[0].get_xlim() == pytest.approx(NAV_XLIM)
            assert fig.axes[0].get_ylim() == pytest.approx(NAV_YLIM)
            assert identity_state(fig) == identity
    finally:
        bridge.close()


def test_live_failed_navigation_keeps_last_committed_source(mpl: Any, session: Any) -> None:
    fig = build_scatter_image()
    failing = failing_artist(None)
    fig.axes[0].add_artist(failing)
    bridge = make(fig, "live")
    proxy = OutcomeSession(session)
    try:
        bridge.render(proxy)
        scene = bridge.scene
        assert nav_main(proxy, scene) is not None
        committed = source_state(fig)
        revision = session.scene_revision(scene.id)
        failing.fail_at = failing.draws + 1
        try:
            receipt = nav_main(proxy, scene, (3.0, 6.0), (2.0, 4.0))
        except Exception as exc:  # noqa: BLE001 - explicit failure is the contract
            assert _raised_injected(exc)
        else:
            assert receipt is None
        assert proxy.statuses()[-1] in ("failed", "cancelled")
        assert session.scene_revision(scene.id) == revision
        assert source_state(fig) == committed, "uncommitted views never reach a live source"
        failing.fail_at = None
        assert nav_main(proxy, scene, (3.0, 6.0), (2.0, 4.0)) is not None
        assert fig.axes[0].get_xlim() == pytest.approx((3.0, 6.0))
    finally:
        bridge.close()


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_views_are_confirmed_by_outcomes_not_inferred_from_revisions(
    mpl: Any, session: Any, ownership: str
) -> None:
    """A failed commit and a foreign revision bump must not promote unconfirmed views."""
    fig = build_shared_x()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        bridge.render(proxy)
        scene = bridge.scene
        initial = source_state(fig)

        def reject(request: Any, update: Any) -> None:
            raise RuntimeError("injected post-preparation rejection")

        proxy.after_prepare = reject
        with pytest.raises(RuntimeError, match="post-preparation"):
            navigate(proxy, scene, {0: {"x_range": (1.0, 4.0)}})
        proxy.after_prepare = None
        assert proxy.statuses() == ["failed"]
        assert source_state(fig) == initial
        # A same-size layer update advances the revision without a bridge frame.
        session.update_figure_layers(
            scene.figure_layers,
            expected_revision=session.scene_revision(scene.id),
            scene_id=scene.id,
        )
        receipt = navigate(proxy, scene, {0: {"x_range": (2.0, 8.0)}})
        assert receipt is not None
        request, update = proxy.prepared[proxy.committed()[-1].request.request_id]
        assert [v.x_range for v in update.views2d] == [pytest.approx((2.0, 8.0))] * 2
        if ownership == "live":
            assert [ax.get_xlim() for ax in fig.axes] == [pytest.approx((2.0, 8.0))] * 2
        else:
            assert source_state(fig) == initial
    finally:
        bridge.close()


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_source_reason_requests_are_rejected(mpl: Any, session: Any, ownership: str) -> None:
    from gsp import FrameReason

    fig = build_scatter()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    try:
        bridge.render(proxy)
        scene = bridge.scene
        state = source_state(fig)
        revision = session.scene_revision(scene.id)
        with pytest.raises(ValueError):
            proxy.refresh_frame(
                expected_revision=revision,
                source_generation=1,
                scene_id=scene.id,
                reason=FrameReason.SOURCE,
            )
        assert proxy.statuses() == ["failed"]
        assert session.scene_revision(scene.id) == revision
        assert source_state(fig) == state
        # The scene stays usable after the explicit rejection.
        assert nav_main(proxy, scene) is not None
    finally:
        bridge.close()


def test_prepare_frame_rejects_requests_for_other_scenes(mpl: Any, session: Any) -> None:
    fig = build_scatter()
    bridge = make(fig, "live")
    proxy = OutcomeSession(session)
    try:
        bridge.render(proxy)
        nav_main(proxy, bridge.scene)
        request, _ = proxy.prepared[proxy.committed()[-1].request.request_id]
        state = source_state(fig)
        with pytest.raises(ValueError):
            bridge.prepare_frame(replace(request, scene_id="scene:other"))
        assert source_state(fig) == state
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Lifecycle, reentrancy and outcome failures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_close_is_idempotent_owner_only_and_leaves_session_open(
    mpl: Any, session: Any, ownership: str
) -> None:
    fig = build_scatter()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    bridge.render(proxy)
    scene = bridge.scene
    errors: list[BaseException] = []

    def other_thread() -> None:
        try:
            bridge.close()
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    thread = threading.Thread(target=other_thread)
    thread.start()
    thread.join()
    assert errors and isinstance(errors[0], RuntimeError)
    assert proxy.closed_subscriptions == 0
    assert nav_main(proxy, scene) is not None, "a foreign close attempt changes nothing"
    state = source_state(fig)
    bridge.close()
    bridge.close()
    assert proxy.closed_subscriptions == 1
    assert source_state(fig) == state, "close neither restores nor mutates the source"
    with pytest.raises(RuntimeError, match="preparer"):
        nav_main(proxy, scene, (1.0, 3.0), (1.0, 2.0))
    for call in (lambda: bridge.render(proxy), lambda: bridge.resize(proxy, 300, 200)):
        with pytest.raises(RuntimeError):
            call()
    # The caller still owns an open session.
    other = make(build_scatter(), ownership)
    try:
        other.render(OutcomeSession(session))
    finally:
        other.close()


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_callbacks_cannot_reenter_resize_or_close(mpl: Any, session: Any, ownership: str) -> None:
    fig = build_scatter()
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    seen: list[str] = []

    def reenter(outcome: Any) -> None:
        for name, call in (
            ("resize", lambda: bridge.resize(proxy, 320, 240)),
            ("close", bridge.close),
        ):
            with pytest.raises(RuntimeError):
                call()
            seen.append(name)

    try:
        bridge.render(proxy)
        proxy.before_outcome = reenter
        assert nav_main(proxy, bridge.scene) is not None
        proxy.before_outcome = None
        assert seen == ["resize", "close"]
        # Neither rejected call detached or closed the controller.
        assert proxy.closed_subscriptions == 0
        assert bridge.resize(proxy, 320, 240) is not None
    finally:
        bridge.close()
    assert proxy.closed_subscriptions == 1


@pytest.mark.parametrize("ownership", OWNERSHIPS)
def test_outcome_observer_failure_holds_then_close_and_new_render_recover(
    mpl: Any, session: Any, ownership: str
) -> None:
    fig = build_scatter_image()
    original = source_state(fig)
    bridge = make(fig, ownership)
    proxy = OutcomeSession(session)
    bridge.render(proxy)
    scene = bridge.scene

    def explode(outcome: Any) -> None:
        raise RuntimeError("injected observer failure")

    proxy.after_outcome = explode
    with pytest.raises(RuntimeError, match="injected observer"):
        nav_main(proxy, scene)
    proxy.after_outcome = None
    with pytest.raises(RuntimeError):
        nav_main(proxy, scene, (1.0, 3.0), (1.0, 2.0))  # held, not silently resumed
    bridge.close()
    bridge.close()
    if ownership == "snapshot":
        assert source_state(fig) == original
    recovered = make(fig, ownership)
    again = OutcomeSession(session)
    try:
        result = recovered.render(again)
        assert nav_main(again, recovered.scene) is not None
        assert again.statuses() == ["committed"]
        assert frame(result).shape == (LOGICAL[1], LOGICAL[0], 3)
    finally:
        recovered.close()


def test_live_source_apply_failure_propagates_and_holds(mpl: Any, session: Any) -> None:
    fig = build_scatter()
    bridge = make(fig, "live")
    proxy = OutcomeSession(session)
    bridge.render(proxy)
    scene = bridge.scene
    ax = fig.axes[0]
    names = ("set_xlim", "set_ylim", "set_xbound", "set_ybound")

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("injected source apply failure")

    def arm(outcome: Any) -> None:
        if outcome.status.value == "committed":
            for name in names:
                setattr(ax, name, broken)

    proxy.before_outcome = arm
    try:
        with pytest.raises(Exception) as info:  # noqa: PT011 - the cause chain is checked
            nav_main(proxy, scene)
        error: BaseException | None = info.value
        while error is not None and "injected source apply" not in str(error):
            error = error.__cause__ or error.__context__
        assert error is not None, "a failed live apply must surface, not be swallowed"
    finally:
        for name in names:
            ax.__dict__.pop(name, None)
        proxy.before_outcome = None
    with pytest.raises(RuntimeError):
        nav_main(proxy, scene, (1.0, 3.0), (1.0, 2.0))
    bridge.close()
    recovered = make(fig, "live")
    try:
        recovered.render(OutcomeSession(session))
    finally:
        recovered.close()
