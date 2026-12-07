"""Independent contract tests for the bridge's fast initial layout.

Public surface under test::

    bridge = bridge_figure(figure, *, fast_layout=True)
    bridge.startup_report  # {"requested_fast_layout": bool,
                           #  "strategy": "layout_only" | "full_agg", "reason": str}
    bridge.timings         # phase durations in seconds (no thresholds asserted)

Every fidelity case is bridged twice, with the default fast layout and with the
forced ``fast_layout=False`` baseline, and each composite is compared with an
independently built Agg rendering of the same seeded figure. A renderer-call
spy (test-only instrumentation of ``RendererAgg``) proves that GPU-routed data
is genuinely not rasterized by the fast layout, with the forced baseline as the
positive control. Fault injection patches Matplotlib only, never production
modules. Oracles, builders and source-state snapshots are reused read-only from
``test_mpl_bridge``.
"""

from __future__ import annotations

import functools
import inspect
import json
import math
import threading
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest
from test_mpl_bridge import (
    BLUE,
    FACE,
    GREEN,
    ORANGE,
    QUADRANT_RGBA,
    RED,
    SCALAR,
    _figure,
    _hex,
    _raised_injected,
    _scatter_xy,
    agg_truth,
    assert_close_color,
    axes_box,
    build_scalar_image,
    build_scatter_image,
    composite,
    extent_mismatch,
    failing_artist,
    ink_difference,
    pixel,
    source_state,
    source_state_without_hooks,
)

STRATEGIES = ("layout_only", "full_agg")
CONSTRUCTION_TIMINGS = (
    "extraction_s",
    "routing_s",
    "initial_decoration_raster_s",
    "scene_build_s",
    "construction_s",
)
DRAW_TIMING = {"layout_only": "initial_layout_draw_s", "full_agg": "initial_agg_draw_s"}
SESSION_TIMINGS = ("session_render_s", "subscription_s")


@pytest.fixture
def mpl() -> Any:
    return pytest.importorskip("matplotlib")


@pytest.fixture
def session(mpl: Any) -> Any:
    pytest.importorskip("gsp_matplotlib")
    import gsp

    with gsp.open_session("matplotlib") as opened:
        yield opened


def _bridge(fig: Any, **kwargs: Any) -> Any:
    # Deliberately not skipped: a missing production module is a contract failure.
    from vispy2.mpl_bridge import bridge_figure

    return bridge_figure(fig, **kwargs)


# ---------------------------------------------------------------------------
# Seeded fidelity cases (each builder is called again for the Agg reference)
# ---------------------------------------------------------------------------


def build_autoscaled() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x, y, s=60, color=_hex(RED), edgecolors="none")
    ax.set_title("autoscaled")
    return fig


def build_unresolved_scalar() -> Any:
    """Nonlinear image norm and scatter norm whose limits only a draw resolves."""
    from matplotlib.colors import Normalize, PowerNorm

    fig = _figure()
    ax = fig.add_subplot()
    ax.set_facecolor(_hex(FACE))
    image = ax.imshow(
        SCALAR,
        cmap="viridis",
        alpha=0.6,
        extent=(0.0, 4.0, 0.0, 3.0),
        origin="lower",
        interpolation="nearest",
        aspect="auto",
    )
    image.set_norm(PowerNorm(gamma=0.5))
    x, y = _scatter_xy()
    # Default zorder 1 keeps both GPU candidates below the axis (zorder 1.5).
    scatter = ax.scatter(x * 0.4, y, c=y, cmap="plasma", s=60, edgecolors="none")
    scatter.set_norm(Normalize())
    ax.set_xlim(-0.5, 4.5)
    ax.set_ylim(-0.5, 3.5)
    return fig


def build_legend() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x, y, s=60, color=_hex(RED), edgecolors="none", label="red")
    ax.scatter(x, y + 2.5, s=60, color=_hex(BLUE), edgecolors="none", label="blue")
    ax.legend(loc="upper left")
    return fig


def build_colorbar(linear: bool = False) -> Any:
    from matplotlib.colors import Normalize, PowerNorm

    fig = _figure()
    ax = fig.add_subplot()
    ax.set_facecolor(_hex(FACE))
    image = ax.imshow(
        SCALAR,
        cmap="viridis",
        norm=Normalize(0.0, 12.0) if linear else PowerNorm(gamma=0.5, vmin=0.0, vmax=10.0),
        extent=(0.0, 4.0, 0.0, 3.0),
        origin="lower",
        interpolation="nearest",
        aspect="auto",
    )
    fig.colorbar(image, ax=ax, label="value")
    return fig


def build_tight() -> Any:
    fig = _figure(layout="tight")
    x, y = _scatter_xy()
    for index, (ax, rgb) in enumerate(zip(fig.subplots(2, 1), (RED, BLUE))):
        ax.scatter(x, y * (index + 1), s=40, color=_hex(rgb), edgecolors="none")
        ax.set_title(f"panel {index}")
        ax.set_ylabel(f"long y label {index}")
    return fig


def build_constrained() -> Any:
    fig = build_scatter_image("upper")
    fig.set_layout_engine("constrained")
    ax = fig.axes[0]
    ax.set_xlabel("x label", fontsize=14)
    ax.set_ylabel("y label", fontsize=14)
    fig.suptitle("constrained suptitle")
    return fig


def build_shared_inverted() -> Any:
    fig = _figure()
    left, right = fig.subplots(1, 2, sharey=True)
    x, y = _scatter_xy()
    left.scatter(x, y, s=60, color=_hex(RED), edgecolors="none")
    right.scatter(x * 2.0, y + 1.0, s=60, color=_hex(GREEN), edgecolors="none")
    left.set_xlim(10.5, -0.5)  # explicit inverted x
    right.invert_yaxis()  # shared and autoscaled inverted y
    return fig


def _probe_images(origin: str) -> Callable[[Any, np.ndarray, np.ndarray, str], None]:
    def probe(ref_fig: Any, ref: np.ndarray, cand: np.ndarray, what: str) -> None:
        rows = (0, 1) if origin == "upper" else (1, 0)
        for display_row, y in zip(rows, (4.3, 3.7)):
            for column, x in enumerate((1.5, 2.5, 3.5)):
                expected = QUADRANT_RGBA[display_row, column]
                assert_close_color(ref[pixel(ref_fig, 0, x, y)], expected, 2, "Agg truth")
                at = pixel(ref_fig, 0, x, y)
                assert_close_color(cand[at], expected, 4, f"{what} {origin} {x},{y}")

    return probe


def _probe_scalar_cells(ref_fig: Any, ref: np.ndarray, cand: np.ndarray, what: str) -> None:
    for row in range(SCALAR.shape[0]):
        for col in range(SCALAR.shape[1]):
            at = pixel(ref_fig, 0, col + 0.5, row + 0.5)
            if np.isnan(SCALAR[row, col]):
                assert_close_color(ref[at], FACE, 2, "Agg masked cell")
            assert_close_color(cand[at], ref[at], 4, f"{what} cell {row},{col}")


def _probe_unresolved(ref_fig: Any, ref: np.ndarray, cand: np.ndarray, what: str) -> None:
    from matplotlib import colormaps

    image = ref_fig.axes[0].images[0]
    scatter = ref_fig.axes[0].collections[0]
    # Control: Agg resolved the limits from the data (masked NaN excluded).
    assert (image.norm.vmin, image.norm.vmax) == (0.0, 12.0)
    _, y = _scatter_xy()
    assert (scatter.norm.vmin, scatter.norm.vmax) == pytest.approx((y.min(), y.max()))
    # Cells left of every scatter point (x < 0.2 minus marker radius) carry the image alone.
    for row in range(SCALAR.shape[0]):
        at = pixel(ref_fig, 0, 0.05, row + 0.5)
        assert_close_color(cand[at], ref[at], 4, f"{what} unresolved image cell {row}")
    # Control: the resolved (0, 12) power norm differs from a linear (0, 12) shortcut.
    at = pixel(ref_fig, 0, 0.05, 0.5)
    linear = 0.6 * np.array(colormaps["viridis"](0.0)[:3]) * 255 + 0.4 * np.array(FACE)
    assert np.allclose(linear, ref[at], atol=4)  # value 0 maps identically...
    at = pixel(ref_fig, 0, 0.05, 2.5)
    linear = 0.6 * np.array(colormaps["viridis"](8.0 / 12.0)[:3]) * 255 + 0.4 * np.array(FACE)
    assert np.abs(linear - ref[at]).max() > 12  # ...but 8 does not.
    offsets = np.asarray(scatter.get_offsets())
    order = np.argsort(offsets[:, 1])
    for x, y in offsets[order[[0, len(order) // 2, -1]]]:
        at = pixel(ref_fig, 0, x, y)
        assert_close_color(cand[at], ref[at], 14, f"{what} mapped scatter colour at {x},{y}")


# name: (builder, expected fast strategy or None for either, min GPU routes, probe)
CASES: dict[str, tuple[Callable[[], Any], str | None, int, Any]] = {
    "autoscaled_scatter": (build_autoscaled, "layout_only", 1, None),
    "image_upper": (lambda: build_scatter_image("upper"), "layout_only", 2, _probe_images("upper")),
    "image_lower": (lambda: build_scatter_image("lower"), "layout_only", 2, _probe_images("lower")),
    "scalar_resolved": (build_scalar_image, "layout_only", 1, _probe_scalar_cells),
    "scalar_unresolved": (build_unresolved_scalar, "layout_only", 1, _probe_unresolved),
    "legend": (build_legend, "layout_only", 2, None),
    # A power-norm colorbar axis uses a nonlinear scale: either strategy is acceptable.
    "colorbar_power": (build_colorbar, None, 0, _probe_scalar_cells),
    "colorbar_linear": (lambda: build_colorbar(True), "layout_only", 0, _probe_scalar_cells),
    "tight": (build_tight, "layout_only", 2, None),
    "constrained": (build_constrained, "layout_only", 2, _probe_images("upper")),
    "shared_inverted": (build_shared_inverted, "layout_only", 2, None),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def scalar_state(fig: Any) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """(norm identities/limits, draw-time mapped colour caches) of ScalarMappables."""
    from matplotlib.cm import ScalarMappable
    from matplotlib.collections import Collection

    norms, caches = [], []
    for ax in fig.axes:
        for child in ax.get_children():
            if not isinstance(child, ScalarMappable):
                continue
            norms.append(
                (id(child), id(child.norm), child.norm.vmin, child.norm.vmax, id(child.cmap))
            )
            if isinstance(child, Collection):
                caches.append((id(child), np.asarray(child.get_facecolor()).tobytes()))
    return norms, caches


def full_state(fig: Any, *, hooks: bool) -> tuple[Any, Any, Any]:
    """Reuse the read-only snapshot; it assumes every Collection has sizes."""
    from matplotlib.collections import Collection

    patched = []
    for ax in fig.axes:
        for child in ax.get_children():
            if isinstance(child, Collection) and not hasattr(child, "get_sizes"):
                child.get_sizes = lambda: None  # transient, removed below
                patched.append(child)
    try:
        return (*scalar_state(fig), source_state(fig, hooks=hooks))
    finally:
        for child in patched:
            del child.get_sizes


def assert_restored(after: Any, before: Any, what: str, *, hooks: bool = True) -> None:
    """Compare in diagnostic order: norm limits, mapped colour caches, everything else."""
    assert after[0] == before[0], f"{what}: norm limits leaked from the startup draw"
    assert after[1] == before[1], f"{what}: draw-time mapped colour caches leaked"
    expected = before[2] if hooks else source_state_without_hooks(before[2])
    assert after[2] == expected, f"{what}: source state not restored"


def check_report_and_timings(bridge: Any, *, requested: bool) -> str:
    report = bridge.startup_report
    assert isinstance(report, dict)
    assert set(report) == {"requested_fast_layout", "strategy", "reason"}
    assert json.loads(json.dumps(report)) == report
    assert report["requested_fast_layout"] is requested
    assert report["strategy"] in STRATEGIES
    assert isinstance(report["reason"], str) and report["reason"].strip()
    if not requested:
        assert report["strategy"] == "full_agg"
    report["strategy"] = "tampered"
    assert bridge.startup_report["strategy"] in STRATEGIES, "report must not be mutable state"

    strategy = bridge.startup_report["strategy"]
    timings = bridge.timings
    for key in (*CONSTRUCTION_TIMINGS, DRAW_TIMING[strategy]):
        assert key in timings, (key, sorted(timings))
    for key, value in timings.items():
        assert isinstance(value, float) and math.isfinite(value) and value >= 0.0, (key, value)
    # Structural consistency only, no performance threshold: phases nest in construction.
    phases = sum(
        timings[k] for k in (*CONSTRUCTION_TIMINGS[:-1], DRAW_TIMING[strategy]) if k in timings
    )
    assert phases <= timings["construction_s"] * 1.001 + 1e-4, timings
    return strategy


def gpu_count(bridge: Any) -> int:
    return sum(entry["route"] == "gpu" for entry in bridge.route_report)


def outside_axes_mask(ref_fig: Any, shape: tuple[int, ...]) -> np.ndarray:
    mask = np.ones(shape[:2], dtype=bool)
    for index in range(len(ref_fig.axes)):
        r0, r1, c0, c1 = axes_box(ref_fig, index, inset=-3)
        mask[max(r0, 0) : r1, max(c0, 0) : c1] = False
    return mask


def assert_matches_agg(bridge: Any, ref_fig: Any, ref: np.ndarray, cand: np.ndarray, what: str):
    assert cand.shape == ref.shape, what
    for index in range(len(ref_fig.axes)):
        worst, bad, _ = extent_mismatch(ref, cand, axes_box(ref_fig, index))
        assert (worst, bad) <= (2, 0), (what, index, worst, bad)
    outside = ink_difference(ref, cand, outside_axes_mask(ref_fig, ref.shape))
    assert outside <= 0.005, (what, "decorations/layout differ", outside)
    # Inside the plot, GPU markers on a fractional axes origin (tight layout) shift
    # antialiasing by subpixels; the extent check above bounds the geometry.
    overall = ink_difference(ref, cand)
    assert overall <= 0.06, (what, overall)
    # GPU views carry the Agg-resolved (autoscaled, shared, inverted) limits in order.
    limits = [(tuple(ax.get_xlim()), tuple(ax.get_ylim())) for ax in ref_fig.axes]
    for view in bridge.scene.views2d:
        assert any(
            view.x_range == pytest.approx(x, rel=1e-9, abs=1e-12)
            and view.y_range == pytest.approx(y, rel=1e-9, abs=1e-12)
            for x, y in limits
        ), (what, view.x_range, view.y_range, limits)


def _arrays(visual: Any) -> dict[str, np.ndarray]:
    from dataclasses import fields

    return {
        f.name: getattr(visual, f.name)
        for f in fields(visual)
        if isinstance(getattr(visual, f.name), np.ndarray)
    }


def assert_equivalent_scenes(fast: Any, base: Any) -> None:
    """The fast layout may only change how the initial layout is computed."""
    assert fast.route_report == base.route_report
    a, b = fast.scene, base.scene
    assert a.canvas_size == b.canvas_size
    assert a.panel_layout == b.panel_layout
    assert a.views2d == b.views2d
    assert [type(v) for v in a.visuals] == [type(v) for v in b.visuals]
    for va, vb in zip(a.visuals, b.visuals, strict=True):
        arrays_a, arrays_b = _arrays(va), _arrays(vb)
        assert arrays_a.keys() == arrays_b.keys()
        for name in arrays_a:
            np.testing.assert_array_equal(arrays_a[name], arrays_b[name], err_msg=name)
    assert [layer.phase for layer in a.figure_layers] == [layer.phase for layer in b.figure_layers]
    for la, lb in zip(a.figure_layers, b.figure_layers, strict=True):
        delta = np.abs(la.image.astype(int) - lb.image.astype(int)).max(-1)
        assert (delta > 8).mean() <= 0.0005, (la.id, int(delta.max()), float((delta > 8).mean()))


# ---------------------------------------------------------------------------
# Public signature and report
# ---------------------------------------------------------------------------


def test_fast_layout_is_keyword_only_and_defaults_on(mpl: Any) -> None:
    from vispy2.mpl_bridge import bridge_figure

    parameter = inspect.signature(bridge_figure).parameters["fast_layout"]
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert parameter.default is True
    with pytest.raises(TypeError):
        bridge_figure(build_autoscaled(), True)  # type: ignore[misc]
    default = bridge_figure(build_autoscaled())
    try:
        assert default.startup_report["requested_fast_layout"] is True
        assert default.startup_report["strategy"] == "layout_only"
    finally:
        default.close()


@pytest.mark.parametrize("fast", [True, False])
def test_report_and_timings_through_session_render(mpl: Any, session: Any, fast: bool) -> None:
    bridge = _bridge(build_scatter_image(), fast_layout=fast)
    try:
        strategy = check_report_and_timings(bridge, requested=fast)
        assert strategy == ("layout_only" if fast else "full_agg")
        assert gpu_count(bridge) == 2
        bridge.render(session)
        timings = bridge.timings
        for key in SESSION_TIMINGS:
            assert key in timings, (key, sorted(timings))
            assert isinstance(timings[key], float) and math.isfinite(timings[key])
            assert timings[key] >= 0.0
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Fidelity: fast layout and forced baseline against independent Agg references
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", sorted(CASES))
def test_fast_and_baseline_match_agg_and_restore_source(
    mpl: Any, tmp_path: Path, case: str
) -> None:
    build, expected_strategy, min_gpu, probe = CASES[case]
    ref_fig, ref = agg_truth(build)
    bridges = {}
    try:
        for fast in (True, False):
            what = f"{case} fast_layout={fast}"
            fig = build()
            before = full_state(fig, hooks=True)
            bridge = bridges[fast] = _bridge(fig, fast_layout=fast)
            assert_restored(full_state(fig, hooks=False), before, what, hooks=False)

            strategy = check_report_and_timings(bridge, requested=fast)
            if fast and expected_strategy is not None:
                assert strategy == expected_strategy, (what, bridge.startup_report)
            assert gpu_count(bridge) >= min_gpu, (what, bridge.route_report)

            cand = composite(bridge.scene, tmp_path / f"{case}-{fast}.png")
            assert_matches_agg(bridge, ref_fig, ref, cand, what)
            if probe is not None:
                probe(ref_fig, ref, cand, what)
            bridge.close()
            assert_restored(full_state(fig, hooks=True), before, f"{what} closed")
        assert_equivalent_scenes(bridges[True], bridges[False])
    finally:
        for bridge in bridges.values():
            bridge.close()


def test_unresolved_norms_are_resolved_without_changing_the_source(mpl: Any) -> None:
    """A transient draw must resolve the norm for the payload without keeping it."""
    for fast in (True, False):
        fig = build_unresolved_scalar()
        image, scatter = fig.axes[0].images[0], fig.axes[0].collections[0]
        bridge = _bridge(fig, fast_layout=fast)
        try:
            assert gpu_count(bridge) == 1, (fast, bridge.route_report)
            cpu = [row for row in bridge.route_report if row["route"] == "cpu"]
            assert len(cpu) == 1 and "translucent" in cpu[0]["reason"]
            assert "painter" in cpu[0]["reason"]
            assert image.norm.vmin is None and image.norm.vmax is None
            assert scatter.norm.vmin is None and scatter.norm.vmax is None
        finally:
            bridge.close()


# ---------------------------------------------------------------------------
# Renderer-call positive control: GPU data is not rasterized by the fast layout
# ---------------------------------------------------------------------------


class RendererSpy:
    """Record real Agg primitive calls; Matplotlib's disabled-draw no-ops bypass them."""

    WRAPPED = ("draw_image", "draw_markers", "draw_path_collection", "draw_quad_mesh")

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from matplotlib.backends.backend_agg import RendererAgg
        from matplotlib.figure import Figure

        self.calls: list[tuple[str, Any]] = []
        self.layout_calls: list[dict[str, Any]] = []
        self.watch: list[Any] = []
        spy = self
        update = RendererAgg._update_methods

        def update_methods(renderer: Any) -> None:
            update(renderer)
            for name in self.WRAPPED:
                setattr(renderer, name, spy._wrap(name, getattr(renderer, name)))

        monkeypatch.setattr(RendererAgg, "_update_methods", update_methods)
        for name in ("draw_path", "draw_text"):
            monkeypatch.setattr(RendererAgg, name, self._wrap(name, getattr(RendererAgg, name)))
        original = Figure.draw_without_rendering

        # wraps() keeps __module__, so a production override guard sees the stock method.
        @functools.wraps(original)
        def draw_without_rendering(figure: Any) -> Any:
            spy.layout_calls.append(
                {
                    "visible": [a.get_visible() for a in spy.watch],
                    "patched": ["draw" in vars(a) for a in spy.watch],
                }
            )
            return original(figure)

        monkeypatch.setattr(Figure, "draw_without_rendering", draw_without_rendering)

    def _wrap(self, name: str, inner: Callable[..., Any]) -> Callable[..., Any]:
        def recorded(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, args, kwargs))
            return inner(*args, **kwargs)

        return recorded

    def reset(self) -> None:
        self.calls.clear()
        self.layout_calls.clear()

    @staticmethod
    def _faces(name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> list[Any]:
        # Bound class methods carry the renderer as args[0]; instance methods do not.
        if name == "draw_markers":
            return [args[5] if len(args) > 5 else kwargs.get("rgbFace")]
        if name == "draw_path_collection":
            return list(np.atleast_2d(args[6])) if len(args) > 6 else []
        if name == "draw_path":
            return [args[4] if len(args) > 4 else kwargs.get("rgbFace")]
        return []

    def painted(self, rgb: tuple[int, int, int]) -> int:
        target = np.array(rgb) / 255.0
        hits = 0
        for name, args, kwargs in self.calls:
            for face in self._faces(name, args, kwargs):
                if face is not None and np.size(face) >= 3:
                    hits += bool(np.abs(np.asarray(face)[:3] - target).max() < 1.5 / 255)
        return hits

    def images_with(self, rgba: np.ndarray) -> int:
        hits = 0
        for name, args, _ in self.calls:
            if name == "draw_image":
                image = np.asarray(args[3])
                hits += bool((image.reshape(-1, image.shape[-1]) == rgba).all(-1).any())
        return hits

    def count(self, *names: str) -> int:
        return sum(name in names for name, _, _ in self.calls)


def test_fast_layout_does_not_rasterize_gpu_routed_data(
    mpl: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = RendererSpy(monkeypatch)
    blue = QUADRANT_RGBA[0, 2]
    observed = {}
    for fast in (False, True):
        fig = build_scatter_image("upper")
        ax = fig.axes[0]
        spy.watch = [ax.collections[0], ax.images[0]]
        spy.reset()
        bridge = _bridge(fig, fast_layout=fast)
        try:
            assert gpu_count(bridge) == 2, bridge.route_report
            observed[fast] = {
                "strategy": bridge.startup_report["strategy"],
                "scatter": spy.painted(RED),
                "image": spy.images_with(blue),
                "decorations": spy.count("draw_path", "draw_text"),
                "layout": list(spy.layout_calls),
            }
        finally:
            bridge.close()
    base, fast_ = observed[False], observed[True]
    # Positive control: the forced baseline really rasterizes the routed data with Agg,
    # so the spy sees the instance-level Agg primitives a full draw uses.
    assert base["strategy"] == "full_agg"
    assert base["scatter"] >= 1 and base["image"] >= 1, base
    assert fast_["strategy"] == "layout_only"
    assert fast_["scatter"] == 0, "fast layout rasterized the GPU-routed scatter"
    assert fast_["image"] == 0, "fast layout rasterized the GPU-routed image"
    # The same spy still sees the CPU decoration raster in the fast path.
    assert fast_["decorations"] > 0, fast_
    # Layout semantics come from the public API, with the data neither hidden nor patched.
    assert fast_["layout"], "layout_only must use Figure.draw_without_rendering()"
    for call in fast_["layout"]:
        assert call == {"visible": [True, True], "patched": [False, False]}, call


# ---------------------------------------------------------------------------
# Documented full_agg fallbacks
# ---------------------------------------------------------------------------


def _with_custom_artist() -> Any:
    fig = build_scatter_image()
    fig.axes[0].add_artist(failing_artist(None))
    return fig


def _with_custom_collection() -> Any:
    from matplotlib.collections import PathCollection

    class CustomCollection(PathCollection):
        def draw(self, renderer: Any) -> None:
            super().draw(renderer)

    fig = build_scatter_image()
    ax = fig.axes[0]
    source = ax.collections[0]
    custom = CustomCollection(
        source.get_paths(),
        sizes=source.get_sizes(),
        offsets=source.get_offsets(),
        offset_transform=ax.transData,
        facecolors=_hex(ORANGE),
        edgecolors="none",
        zorder=3,
    )
    ax.add_collection(custom)
    return fig


def _with_figure_subclass() -> Any:
    from matplotlib.figure import Figure

    from test_mpl_bridge import DPI, FIGSIZE

    class CustomFigure(Figure):
        def draw(self, renderer: Any) -> None:
            super().draw(renderer)

    fig = CustomFigure(figsize=FIGSIZE, dpi=DPI)
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x, y, s=60, color=_hex(RED), edgecolors="none")
    ax.set_xlim(-0.5, 10.5)
    ax.set_ylim(-0.5, 5.5)
    return fig


def _with_axes_subclass() -> Any:
    from matplotlib.axes import Axes

    class CustomAxes(Axes):
        def draw(self, renderer: Any) -> None:
            super().draw(renderer)

    fig = _figure()
    ax = fig.add_subplot(axes_class=CustomAxes)
    x, y = _scatter_xy()
    ax.scatter(x, y, s=60, color=_hex(RED), edgecolors="none")
    ax.set_xlim(-0.5, 10.5)
    ax.set_ylim(-0.5, 5.5)
    return fig


def _instance_override(target: Callable[[Any], Any]) -> Callable[[], Any]:
    def build() -> Any:
        fig = build_scatter_image()
        artist = target(fig)
        inner = artist.draw
        artist.draw = lambda renderer: inner(renderer)
        return fig

    return build


FALLBACK_CASES: dict[str, Callable[[], Any]] = {
    "custom_artist": _with_custom_artist,
    "custom_collection_subclass": _with_custom_collection,
    "figure_subclass_draw": _with_figure_subclass,
    "axes_subclass_draw": _with_axes_subclass,
    "figure_instance_draw": _instance_override(lambda fig: fig),
    "axes_instance_draw": _instance_override(lambda fig: fig.axes[0]),
    "scatter_instance_draw": _instance_override(lambda fig: fig.axes[0].collections[0]),
}


@pytest.mark.parametrize("case", sorted(FALLBACK_CASES))
def test_custom_draw_behavior_forces_full_agg(
    mpl: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, case: str
) -> None:
    build = FALLBACK_CASES[case]
    layout_reason = _layout_only_reason()
    spy = RendererSpy(monkeypatch)
    fig = build()
    before = full_state(fig, hooks=True)
    spy.reset()
    bridge = _bridge(fig)
    try:
        strategy = check_report_and_timings(bridge, requested=True)
        assert strategy == "full_agg", bridge.startup_report
        assert bridge.startup_report["reason"] != layout_reason
        assert not spy.layout_calls, "custom draw code must not run under a disabled renderer"
        assert spy.painted(RED) >= 1, "full_agg fallback must really draw with Agg"
        ref_fig, ref = agg_truth(build)
        cand = composite(bridge.scene, tmp_path / f"{case}.png")
        assert_matches_agg(bridge, ref_fig, ref, cand, case)
    finally:
        bridge.close()
    assert_restored(full_state(fig, hooks=True), before, case)


def _layout_only_reason() -> str:
    bridge = _bridge(build_autoscaled())
    try:
        assert bridge.startup_report["strategy"] == "layout_only"
        return str(bridge.startup_report["reason"])
    finally:
        bridge.close()


def test_missing_draw_without_rendering_falls_back(
    mpl: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from matplotlib.figure import Figure

    layout_reason = _layout_only_reason()
    monkeypatch.delattr(Figure, "draw_without_rendering")
    fig = build_scatter_image()
    before = full_state(fig, hooks=True)
    bridge = _bridge(fig)
    try:
        strategy = check_report_and_timings(bridge, requested=True)
        assert strategy == "full_agg"
        assert bridge.startup_report["reason"] != layout_reason
        assert "draw_without_rendering" in bridge.startup_report["reason"]
        assert gpu_count(bridge) == 2
        ref_fig, ref = agg_truth(build_scatter_image)
        cand = composite(bridge.scene, tmp_path / "missing.png")
        assert_matches_agg(bridge, ref_fig, ref, cand, "missing draw_without_rendering")
    finally:
        bridge.close()
    assert_restored(full_state(fig, hooks=True), before, "missing draw_without_rendering")


def test_fast_layout_false_is_the_normal_baseline(
    mpl: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = RendererSpy(monkeypatch)
    bridge = _bridge(build_autoscaled(), fast_layout=False)
    try:
        report = bridge.startup_report
        assert report["requested_fast_layout"] is False
        assert report["strategy"] == "full_agg"
        assert not spy.layout_calls
        assert spy.painted(RED) >= 1
    finally:
        bridge.close()


def test_fast_layout_rejects_non_bool(mpl: Any) -> None:
    for value in (1, None, "yes"):
        with pytest.raises(TypeError):
            _bridge(build_autoscaled(), fast_layout=value)


# ---------------------------------------------------------------------------
# Source restoration on failure, and thread ownership
# ---------------------------------------------------------------------------


def _failing_after(original: Callable[..., Any], fail_at: int) -> Callable[..., Any]:
    """Run the real draw (so it mutates the source), then raise from the N-th call on."""
    state = {"calls": 0}

    @functools.wraps(original)  # Looks stock, so the fault fires inside the real path.
    def failing(self: Any, *args: Any, **kwargs: Any) -> Any:
        state["calls"] += 1
        result = original(self, *args, **kwargs)
        if state["calls"] >= fail_at:
            raise RuntimeError("injected draw failure")
        return result

    return failing


def _build_mutable() -> Any:
    """Undrawn constrained figure, autoscaled limits and unresolved norms."""
    fig = build_unresolved_scalar()
    fig.set_layout_engine("constrained")
    ax = fig.axes[0]
    ax.autoscale(True)
    ax.set_title("mutable title", fontsize=16)
    return fig


@pytest.mark.parametrize(
    ("where", "fail_at", "fast"),
    [
        ("layout", 1, True),
        ("canvas", 1, True),
        ("canvas", 2, True),
        ("canvas", 3, True),
        ("canvas", 1, False),
        ("canvas", 2, False),
    ],
)
def test_source_state_is_restored_when_startup_fails(
    mpl: Any, monkeypatch: pytest.MonkeyPatch, where: str, fail_at: int, fast: bool
) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = _build_mutable()
    before = full_state(fig, hooks=True)
    if where == "layout":
        monkeypatch.setattr(
            Figure, "draw_without_rendering", _failing_after(Figure.draw_without_rendering, 1)
        )
    else:
        monkeypatch.setattr(FigureCanvasAgg, "draw", _failing_after(FigureCanvasAgg.draw, fail_at))
    try:
        bridge = _bridge(fig, fast_layout=fast)
    except Exception as exc:  # noqa: BLE001 - an explicit failure is acceptable
        assert _raised_injected(exc), exc
    else:
        # A documented fallback is also acceptable, never a silent layout_only success.
        if where == "layout":
            assert bridge.startup_report["strategy"] == "full_agg", bridge.startup_report
        bridge.close()
    monkeypatch.undo()
    assert_restored(full_state(fig, hooks=True), before, f"failure {where}:{fail_at}")


def test_fast_bridge_keeps_owner_thread_boundary(mpl: Any) -> None:
    bridge = _bridge(build_scatter_image())
    errors: list[BaseException] = []

    def foreign() -> None:
        try:
            bridge.close()
        except BaseException as exc:  # noqa: BLE001 - recorded for the owner thread
            errors.append(exc)

    worker = threading.Thread(target=foreign)
    worker.start()
    worker.join()
    try:
        assert len(errors) == 1 and isinstance(errors[0], RuntimeError), errors
        assert bridge.startup_report["strategy"] == "layout_only"
    finally:
        bridge.close()


@pytest.mark.parametrize("fast", [False, True])
def test_source_norms_still_autoscale_after_later_data_edits(mpl: Any, fast: bool) -> None:
    """Drawing the bridge must not lock future source data to old color limits."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    source, reference = build_unresolved_scalar(), build_unresolved_scalar()
    for fig in (source, reference):
        fig.axes[0].collections[0].set_edgecolor("face")
    with _bridge(source, fast_layout=fast):
        pass
    images = []
    for fig in (source, reference):
        ax = fig.axes[0]
        ax.images[0].set_data(SCALAR * 100)
        ax.collections[0].set_array(np.asarray(ax.collections[0].get_array()) * 20)
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        images.append(np.asarray(canvas.buffer_rgba()).copy())
    np.testing.assert_array_equal(images[0], images[1])
    for original, expected in zip(source.axes[0].collections, reference.axes[0].collections):
        assert original.norm.vmin == expected.norm.vmin
        assert original.norm.vmax == expected.norm.vmax
        np.testing.assert_array_equal(original.get_facecolor(), expected.get_facecolor())
        np.testing.assert_array_equal(original.get_edgecolor(), expected.get_edgecolor())


@pytest.mark.parametrize("fast", [False, True])
def test_tight_layout_does_not_change_future_source_subplot_placement(mpl: Any, fast: bool) -> None:
    source, reference = build_tight(), build_tight()
    with _bridge(source, fast_layout=fast):
        pass
    added = source.add_subplot(3, 1, 3)
    expected = reference.add_subplot(3, 1, 3)
    np.testing.assert_allclose(added.get_position().bounds, expected.get_position().bounds)
