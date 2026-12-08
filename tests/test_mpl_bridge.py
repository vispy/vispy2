"""Contract tests for the optional bounded 2D Matplotlib bridge.

The tests target only the proposed public surface::

    from vispy2.mpl_bridge import bridge_figure

    bridge = bridge_figure(matplotlib_figure)
    bridge.scene         # gsp.Scene with figure layers and GPU-routed data visuals
    bridge.route_report  # tuple of JSON-compatible {"artist_id", "route", "reason"} dicts
    bridge.render(session)  # render the scene and register the frame preparer
    bridge.close()       # release the subscription; idempotent

Ground truth is an independently constructed Agg rendering of the same seeded
figure. The bridge scene is composited offscreen by a fresh GSP Matplotlib
session (figure layers make the panel rect equal to the plot rect, so the
scene alone determines the composite). Navigation uses the public
``FrameUpdateSession.refresh_frame`` boundary.

Provenance: the per-column extent comparison is adapted from the research
harness ``experiments/matplotlib_compat/harness/extent_check.py`` and the
ink-masked difference from ``harness/diffstats.py`` in the local
``research/matplotlib-compat`` branch at commit
``670b2874a03897ad4f9fd0d056b90860bdf44951`` (blobs
``bc5b24a90d0b348bad2789938dfa5671b6c197be`` and
``450ec1dc2dbdd03e63ae221365e9a7976e2fec44``). Only the comparison ideas were adapted; thresholds and
code are new.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from dataclasses import fields, replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
DPI = 100.0
FIGSIZE = (4.0, 3.0)
RED = (214, 39, 40)
BLUE = (31, 119, 180)
ORANGE = (255, 127, 14)
GREEN = (44, 160, 44)
CONCRETE_ADAPTERS = ("gsp_matplotlib", "gsp_datoviz", "datoviz")
GUI_MODULES = ("PySide6", "PyQt5", "PyQt6", "tkinter", "gi", "wx")


# ---------------------------------------------------------------------------
# Imports and fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mpl() -> Any:
    return pytest.importorskip("matplotlib")


@pytest.fixture
def session(mpl: Any) -> Any:
    pytest.importorskip("gsp_matplotlib")
    import gsp

    with gsp.open_session("matplotlib") as opened:
        assert isinstance(opened, gsp.FrameUpdateSession)
        yield opened


def _bridge_figure() -> Callable[[Any], Any]:
    # Deliberately not skipped: a missing production module is a contract failure.
    from vispy2.mpl_bridge import bridge_figure

    return bridge_figure


def _data_visual_types() -> tuple[type, ...]:
    from gsp.protocol import ImageVisual, MarkerVisual, PointVisual

    return (PointVisual, MarkerVisual, ImageVisual)


def _data_visuals(scene: Any) -> list[Any]:
    return [v for v in scene.visuals if isinstance(v, _data_visual_types())]


def _point_like(scene: Any) -> list[Any]:
    from gsp.protocol import MarkerVisual, PointVisual

    return [v for v in scene.visuals if isinstance(v, (PointVisual, MarkerVisual))]


def _images(scene: Any) -> list[Any]:
    from gsp.protocol import ImageVisual

    return [v for v in scene.visuals if isinstance(v, ImageVisual)]


class RecordingSession:
    """Delegating session wrapper recording the public calls a bridge makes."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.renders: list[Any] = []
        self.subscribe_calls = 0
        self.subscriptions_closed = 0
        self.prepared: list[tuple[Any, Any]] = []
        self.receipts: list[Any] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def render(self, scene: Any, **kwargs: Any) -> Any:
        self.renders.append(scene)
        return self._inner.render(scene, **kwargs)

    def display(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the offscreen bridge must not open a display")

    def on_prepare_frame(
        self, handler: Any, *, on_outcome: Any = None, scene_id: str | None = None
    ) -> Any:
        from gsp import FrameSubscription

        def recorded(request: Any) -> Any:
            update = handler(request)
            self.prepared.append((request, update))
            return update

        self.subscribe_calls += 1
        inner = self._inner.on_prepare_frame(recorded, on_outcome=on_outcome, scene_id=scene_id)

        def close() -> None:
            self.subscriptions_closed += 1
            inner.close()

        return FrameSubscription(close)

    def refresh_frame(self, **kwargs: Any) -> Any:
        receipt = self._inner.refresh_frame(**kwargs)
        self.receipts.append(receipt)
        return receipt


# ---------------------------------------------------------------------------
# Seeded source figures (built twice: once as source, once as Agg ground truth)
# ---------------------------------------------------------------------------


def _figure(**kwargs: Any) -> Any:
    from matplotlib.figure import Figure

    return Figure(figsize=FIGSIZE, dpi=DPI, **kwargs)


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


def _scatter_xy() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(20261207)
    return rng.uniform(0.5, 9.5, 40), rng.uniform(0.3, 3.0, 40)


QUADRANT_RGBA = np.array(
    [
        [[255, 0, 0, 255], [0, 200, 0, 255], [0, 0, 255, 255]],
        [[230, 230, 0, 255], [0, 200, 200, 255], [200, 0, 200, 255]],
    ],
    dtype=np.uint8,
)
IMAGE_EXTENT = (1.0, 4.0, 3.5, 4.5)


def build_scatter(*, layout: str | None = None) -> Any:
    fig = _figure(layout=layout)
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x, y, s=60, color=_hex(RED), edgecolors="none", marker="o")
    ax.set_xlim(-0.5, 10.5)
    ax.set_ylim(-0.5, 5.5)
    ax.set_title("bridge scatter")
    return fig


def build_scatter_image(origin: str = "upper") -> Any:
    fig = build_scatter()
    ax = fig.axes[0]
    ax.imshow(
        QUADRANT_RGBA,
        extent=IMAGE_EXTENT,
        origin=origin,
        interpolation="nearest",
        aspect="auto",
        zorder=0,
    )
    ax.set_xlim(-0.5, 10.5)
    ax.set_ylim(-0.5, 5.5)
    return fig


SCALAR = np.array([[0.0, 1.0, 2.0, 3.0], [4.0, np.nan, 6.0, 7.0], [8.0, 9.0, 10.0, 12.0]])
FACE = (204, 224, 255)


def build_scalar_image() -> Any:
    from matplotlib.colors import PowerNorm

    fig = _figure()
    ax = fig.add_subplot()
    ax.set_facecolor(_hex(FACE))
    ax.imshow(
        SCALAR,
        cmap="viridis",
        norm=PowerNorm(gamma=0.5, vmin=0.0, vmax=10.0),
        alpha=0.6,
        extent=(0.0, 4.0, 0.0, 3.0),
        origin="lower",
        interpolation="nearest",
        aspect="auto",
    )
    ax.set_xlim(-0.5, 4.5)
    ax.set_ylim(-0.5, 3.5)
    return fig


def _single_scatter(**kwargs: Any) -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x, y, **{"s": 60, "color": _hex(RED), "edgecolors": "none", **kwargs})
    return fig


def build_unsupported_marker() -> Any:
    star = [(0.0, 1.0), (0.3, -1.0), (-1.0, 0.2), (1.0, 0.2), (-0.3, -1.0)]
    return _single_scatter(marker=star, s=120)


def build_stroked() -> Any:
    return _single_scatter(edgecolors="k", linewidths=1.5)


def build_log() -> Any:
    fig = _single_scatter()
    ax = fig.axes[0]
    offsets = ax.collections[0].get_offsets()
    ax.collections[0].set_offsets(np.column_stack([10 ** (offsets[:, 0] / 3.0), offsets[:, 1]]))
    ax.set_xscale("log")
    ax.set_xlim(1.0, 2000.0)
    return fig


def build_polar() -> Any:
    fig = _figure()
    ax = fig.add_subplot(projection="polar")
    x, y = _scatter_xy()
    ax.scatter(x * 0.6, y, s=60, color=_hex(RED), edgecolors="none")
    return fig


def build_custom_transform() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x / 10.0, y / 3.5, s=60, color=_hex(RED), edgecolors="none", transform=ax.transAxes)
    ax.set_xlim(100.0, 200.0)
    ax.set_ylim(-50.0, 50.0)
    return fig


def build_clip_path() -> Any:
    from matplotlib.patches import Circle

    fig = _single_scatter()
    ax = fig.axes[0]
    ax.set_xlim(0.0, 10.0)
    ax.set_ylim(0.0, 3.5)
    ax.collections[0].set_clip_path(Circle((5.0, 1.75), 1.5, transform=ax.transData))
    return fig


def build_large_offset() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(1.7e9 + x / 10.0, y, s=60, color=_hex(RED), edgecolors="none")
    return fig


def build_lines_and_text() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    t = np.linspace(0.0, 6.0, 200)
    ax.plot(t, np.sin(t), color=_hex(BLUE), linewidth=2)
    ax.text(1.0, 0.5, "label", fontsize=14)
    return fig


def build_mixed() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    x, y = _scatter_xy()
    ax.scatter(x, y + 2.0, s=60, color=_hex(BLUE), edgecolors="k", linewidths=1.5, zorder=1)
    ax.scatter(x, y, s=60, color=_hex(RED), edgecolors="none", zorder=2)
    ax.set_xlim(-0.5, 10.5)
    ax.set_ylim(-0.5, 5.5)
    return fig


def build_interleaved() -> Any:
    from matplotlib.patches import Rectangle

    fig = _figure()
    ax = fig.add_subplot()
    ax.scatter([0.6], [1.0], s=900, color=_hex(BLUE), edgecolors="none", zorder=1)
    ax.add_patch(Rectangle((0.6, 0.6), 2.0, 0.8, facecolor=_hex(ORANGE), zorder=2))
    ax.scatter([2.0], [1.0], s=900, color=_hex(GREEN), edgecolors="none", zorder=3)
    ax.set_xlim(0.0, 4.0)
    ax.set_ylim(0.0, 2.0)
    return fig


def build_grid_over_image() -> Any:
    fig = _figure()
    ax = fig.add_subplot()
    dark = np.zeros((2, 2, 4), dtype=np.uint8)
    dark[...] = (20, 20, 80, 255)
    ax.imshow(dark, extent=(0.0, 4.0, 0.0, 2.0), interpolation="nearest", aspect="auto")
    ax.grid(True, color="white", linewidth=2.0)
    ax.set_xlim(0.0, 4.0)
    ax.set_ylim(0.0, 2.0)
    return fig


def build_overlapping_axes() -> Any:
    fig = _figure()
    lower = fig.add_axes((0.1, 0.1, 0.6, 0.6))
    upper = fig.add_axes((0.4, 0.4, 0.5, 0.5))
    x, y = _scatter_xy()
    lower.scatter(x, y, s=60, color=_hex(RED), edgecolors="none")
    upper.scatter(x, y, s=60, color=_hex(BLUE), edgecolors="none")
    for ax in (lower, upper):
        ax.set_xlim(-0.5, 10.5)
        ax.set_ylim(-0.5, 3.5)
    return fig


FALLBACKS: dict[str, tuple[Callable[[], Any], tuple[str, ...]]] = {
    "unsupported_marker": (build_unsupported_marker, ("marker",)),
    "stroked_edges": (build_stroked, ("edge", "stroke", "linewidth")),
    "log_scale": (build_log, ("log", "scale", "nonlinear")),
    "polar": (build_polar, ("polar", "projection", "rectilinear", "nonlinear")),
    "custom_transform": (build_custom_transform, ("transform", "coordinate")),
    "clip_path": (build_clip_path, ("clip",)),
    "large_offset": (build_large_offset, ("offset", "precision", "float", "large", "magnitude")),
}


# ---------------------------------------------------------------------------
# Ground truth, composites and comparisons
# ---------------------------------------------------------------------------


def agg_truth(build: Callable[[], Any], **limits: Any) -> tuple[Any, np.ndarray]:
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = build()
    if limits:
        fig.axes[0].set_xlim(*limits["xlim"])
        fig.axes[0].set_ylim(*limits["ylim"])
    FigureCanvasAgg(fig)
    fig.canvas.draw()
    return fig, np.asarray(fig.canvas.buffer_rgba())[..., :3].astype(np.int16).copy()


def composite(scene: Any, path: Path) -> np.ndarray:
    import gsp
    from PIL import Image

    with gsp.open_session("matplotlib") as fresh:
        fresh.render(scene, target=path)
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB")).astype(np.int16)


def layers_only(scene: Any) -> np.ndarray:
    """Straight-alpha composite of the figure layers alone, phase then order."""
    from gsp.protocol import FigureLayerPhase

    height, width = scene.figure_layers[0].image.shape[:2]
    out = np.zeros((height, width, 3))
    for phase in (FigureLayerPhase.UNDERLAY, FigureLayerPhase.OVERLAY):
        for layer in sorted(
            (x for x in scene.figure_layers if x.phase is phase), key=lambda x: x.order
        ):
            rgba = layer.image.astype(float) / 255.0
            out = rgba[..., :3] * rgba[..., 3:] + out * (1.0 - rgba[..., 3:])
    return np.round(out * 255.0).astype(np.int16)


def pixel(ref_fig: Any, ax_index: int, x: float, y: float) -> tuple[int, int]:
    height = ref_fig.canvas.get_width_height(physical=True)[1]
    px, py = ref_fig.axes[ax_index].transData.transform((x, y))
    return int(np.floor(height - py)), int(np.floor(px))


def axes_box(ref_fig: Any, ax_index: int, inset: int = 3) -> tuple[int, int, int, int]:
    height = ref_fig.canvas.get_width_height(physical=True)[1]
    x0, y0, x1, y1 = ref_fig.axes[ax_index].bbox.extents
    return int(height - y1) + inset, int(height - y0) - inset, int(x0) + inset, int(x1) - inset


def extent_mismatch(
    ref: np.ndarray, cand: np.ndarray, box: tuple[int, int, int, int], thr: int = 200
) -> tuple[int, int, int]:
    """Return (worst_px, columns_over_2px, inked_columns) of per-column ink extents.

    A column's top/bottom ink in one image is compared with the union of the
    neighbouring columns c-1..c+1 in the other, in both directions, so subpixel
    antialiasing shifts are tolerated but missing extrema or points are not.
    """
    r0, r1, c0, c1 = box
    a = ref[r0:r1, c0:c1].mean(-1) < thr
    b = cand[r0:r1, c0:c1].mean(-1) < thr

    def span(mask: np.ndarray, c: int) -> tuple[int, int] | None:
        rows = np.nonzero(mask[:, max(c - 1, 0) : c + 2].any(1))[0]
        return (int(rows.min()), int(rows.max())) if len(rows) else None

    worst = bad = inked = 0
    for c in range(a.shape[1]):
        ca, cb = np.nonzero(a[:, c])[0], np.nonzero(b[:, c])[0]
        if not len(ca) and not len(cb):
            continue
        inked += 1
        d = 0
        for own, other in ((ca, span(b, c)), (cb, span(a, c))):
            if not len(own):
                continue
            if other is None:
                d = max(d, int(own.max() - own.min()) + 1)
            else:
                d = max(d, other[0] - int(own.min()), int(own.max()) - other[1])
        worst = max(worst, d)
        bad += d > 2
    return worst, bad, inked


def ink_difference(ref: np.ndarray, cand: np.ndarray, mask: np.ndarray | None = None) -> float:
    """Fraction of non-white pixels (in either image) differing by more than 48."""
    diff = np.abs(ref - cand).max(-1)
    ink = (ref.min(-1) < 245) | (cand.min(-1) < 245)
    if mask is not None:
        ink &= mask
    return float((diff[ink] > 48).mean()) if ink.any() else 0.0


def color_footprint(img: np.ndarray, rgb: tuple[int, int, int], box: Any, tol: int = 40) -> int:
    r0, r1, c0, c1 = box
    region = img[r0:r1, c0:c1]
    return int((np.abs(region - np.array(rgb)).max(-1) <= tol).sum())


def assert_close_color(actual: Any, expected: Any, tol: int, what: str) -> None:
    delta = np.abs(np.asarray(actual, int)[:3] - np.asarray(expected, int)[:3]).max()
    assert delta <= tol, f"{what}: {tuple(actual)} != {tuple(expected)} (tol {tol})"


def assert_faithful_cpu_composite(ref_fig: Any, ref: np.ndarray, cand: np.ndarray) -> None:
    assert cand.shape == ref.shape
    assert ink_difference(ref, cand) <= 0.005
    for index, ax in enumerate(ref_fig.axes):
        worst, bad, inked = extent_mismatch(ref, cand, axes_box(ref_fig, index))
        assert inked > 0 or ax.name != "rectilinear"
        assert (worst, bad) <= (2, 0), (index, worst, bad)


# ---------------------------------------------------------------------------
# Source-state snapshots
# ---------------------------------------------------------------------------


def _freeze(value: Any) -> Any:
    if value is None:
        return None
    data = np.ma.getdata(value)
    mask = np.ma.getmaskarray(value)
    return (data.shape, str(data.dtype), data.tobytes(), mask.tobytes())


def source_state(fig: Any, *, limits: bool = True, hooks: bool = False) -> dict[str, Any]:
    import matplotlib
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage

    engine = fig.get_layout_engine()
    state: dict[str, Any] = {
        "canvas": (id(fig.canvas), type(fig.canvas)),
        "canvas_figure": fig.canvas.figure is fig,
        "dpi": fig.dpi,
        "size": tuple(fig.get_size_inches()),
        "layout_engine": None if engine is None else (id(engine), type(engine)),
        "figure_patch": (fig.patch.get_visible(), tuple(fig.patch.get_facecolor())),
        "backend": repr(dict.__getitem__(matplotlib.rcParams, "backend")),
        "axes": [],
    }
    if hooks:
        state["figure_stale_callback"] = fig.stale_callback
        state["canvas_callbacks"] = {k: len(v) for k, v in fig.canvas.callbacks.callbacks.items()}
    for ax in fig.axes:
        entry: dict[str, Any] = {
            "id": id(ax),
            "position": tuple(np.round(ax.get_position().bounds, 9)),
            "autoscale": (ax.get_autoscalex_on(), ax.get_autoscaley_on()),
            "scale": (ax.name, ax.get_xscale(), ax.get_yscale()),
            "axison": ax.axison,
            "navigate": ax.get_navigate(),
            "children": [],
        }
        if limits:
            entry["limits"] = (tuple(ax.get_xlim()), tuple(ax.get_ylim()))
        if hooks:
            entry["stale_callback"] = ax.stale_callback
            entry["callbacks"] = {k: len(v) for k, v in ax.callbacks.callbacks.items()}
        for child in ax.get_children():
            item: tuple[Any, ...] = (
                type(child).__name__,
                id(child),
                child.get_visible(),
                child.get_alpha(),
                child.get_zorder(),
                child.get_animated(),
                child.get_clip_on(),
                id(child.get_clip_path()),
            )
            if hooks:
                item += (child.stale_callback,)
            if isinstance(child, Collection):
                item += tuple(
                    _freeze(v)
                    for v in (
                        child.get_offsets(),
                        child.get_facecolor(),
                        child.get_edgecolor(),
                        child.get_sizes(),
                        child.get_linewidths(),
                    )
                )
            if isinstance(child, AxesImage):
                item += (
                    _freeze(child.get_array()),
                    tuple(child.get_extent()),
                    id(child.cmap),
                    id(child.norm),
                    child.norm.vmin,
                    child.norm.vmax,
                    child.get_interpolation(),
                )
            entry["children"].append(item)
        state["axes"].append(entry)
    return state


def failing_artist(fail_at: int | None) -> Any:
    """An Artist that raises on its ``fail_at``-th visible draw."""
    from matplotlib.artist import Artist

    class FailingArtist(Artist):
        def __init__(self) -> None:
            super().__init__()
            # Above all data: a pure overlay that keeps the GPU route available.
            self.set_zorder(5)
            self.fail_at = fail_at
            self.draws = 0

        def draw(self, renderer: Any) -> None:
            if not self.get_visible():
                return
            self.draws += 1
            if self.fail_at is not None and self.draws >= self.fail_at:
                raise RuntimeError("injected draw failure")

    return FailingArtist()


def _raised_injected(exc: BaseException | None) -> bool:
    while exc is not None:
        if "injected draw failure" in str(exc):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


# ---------------------------------------------------------------------------
# Route-report helpers
# ---------------------------------------------------------------------------


def checked_report(bridge: Any, fig: Any) -> list[dict[str, Any]]:
    report = bridge.route_report
    assert isinstance(report, tuple)
    assert all(isinstance(entry, dict) for entry in report)
    entries = list(report)
    assert json.loads(json.dumps(entries)) == entries
    for entry in entries:
        assert {"artist_id", "route", "reason"} <= entry.keys()
        assert isinstance(entry["artist_id"], str) and entry["artist_id"]
        assert entry["route"] in ("gpu", "cpu")
        assert isinstance(entry["reason"], str)
        if entry["route"] == "cpu":
            assert entry["reason"].strip()
    ids = [entry["artist_id"] for entry in entries]
    assert len(ids) == len(set(ids))
    data_artists = sum(
        len(ax.collections) + len(ax.images) + len(ax.lines) + len(ax.patches) + len(ax.artists)
        for ax in fig.axes
    )
    assert len(entries) >= data_artists, "every source data artist must be reported"
    return entries


def gpu_entries(report: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [entry for entry in report if entry["route"] == "gpu"]


def assert_all_cpu(bridge: Any, fig: Any, keywords: tuple[str, ...] = ()) -> None:
    report = checked_report(bridge, fig)
    assert not gpu_entries(report), "no false GPU success when content is CPU-routed"
    assert not _data_visuals(bridge.scene), "CPU-routed data must not also be emitted"
    cpu = [entry for entry in report if entry["route"] == "cpu"]
    assert cpu
    if keywords:
        reasons = " | ".join(entry["reason"].lower() for entry in cpu)
        assert any(word in reasons for word in keywords), reasons


def assert_bridge_scene(bridge: Any, ref: np.ndarray) -> None:
    import gsp

    scene = bridge.scene
    assert isinstance(scene, gsp.Scene)
    assert scene.figure_layers, "decorations must be carried by figure layers"
    assert scene.canvas_size is not None
    assert not scene.axis_guides and not scene.panel_text_guides and not scene.colorbar_guides
    for layer in scene.figure_layers:
        assert layer.image.shape == (*ref.shape[:2], 4)


# ---------------------------------------------------------------------------
# Import isolation
# ---------------------------------------------------------------------------


def _fresh_modules(code: str) -> dict[str, Any]:
    script = f"import sys, json\nsys.path.insert(0, {str(SRC)!r})\n{code}"
    env = {k: v for k, v in os.environ.items() if k not in ("MPLBACKEND", "PYTHONPATH")}
    out = subprocess.run(
        [sys.executable, "-I", "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


_LOADED = (
    "def loaded(names):\n"
    "    return sorted(m for m in sys.modules if m.split('.')[0] in names)\n"
    f"HEAVY = {('matplotlib',) + CONCRETE_ADAPTERS + GUI_MODULES!r}\n"
)


def test_plain_vispy2_import_loads_no_matplotlib_or_adapter() -> None:
    result = _fresh_modules(_LOADED + "import vispy2\nprint(json.dumps(loaded(HEAVY)))")
    assert result == []


def test_bridge_module_import_is_lazy() -> None:
    result = _fresh_modules(
        _LOADED
        + "import vispy2\nimport vispy2.mpl_bridge as m\n"
        + "assert callable(m.bridge_figure)\nprint(json.dumps(loaded(HEAVY)))"
    )
    assert result == []


def test_production_sources_import_no_concrete_adapter_or_eager_matplotlib() -> None:
    offenders = []
    for path in sorted((SRC / "vispy2").rglob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        top_level = set(map(id, tree.body))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                root = name.split(".")[0]
                if root in CONCRETE_ADAPTERS:
                    offenders.append(f"{path.name}:{node.lineno} imports {name}")
                # Explicitly selected backend modules need Matplotlib classes.
                if (
                    root == "matplotlib"
                    and id(node) in top_level
                    and path.name not in ("mpl_backend.py", "mpl_native.py")
                ):
                    offenders.append(f"{path.name}:{node.lineno} eagerly imports {name}")
    assert offenders == []


def test_bridge_changes_no_backend_gui_or_pyplot_state() -> None:
    builder = (
        "from matplotlib.figure import Figure\n"
        "import matplotlib\n"
        "backend = repr(dict.__getitem__(matplotlib.rcParams, 'backend'))\n"
        "fig = Figure(figsize=(4, 3), dpi=100)\n"
        "ax = fig.add_subplot()\n"
        "ax.scatter([0, 1, 2], [2, 1, 0], s=60, color='red', edgecolors='none')\n"
        "canvas = fig.canvas\n"
        "from vispy2.mpl_bridge import bridge_figure\n"
        "b = bridge_figure(fig)\n"
        "b.scene, b.route_report\n"
        "b.close()\n"
        "figs = sys.modules['matplotlib.pyplot'].get_fignums() "
        "if 'matplotlib.pyplot' in sys.modules else []\n"
        "assert fig.canvas is canvas\n"
        "print(json.dumps({'backend': backend == repr(dict.__getitem__("
        "matplotlib.rcParams, 'backend')), 'gui': loaded(GUI), 'figs': figs}))\n"
    )
    result = _fresh_modules(_LOADED + f"GUI = {GUI_MODULES!r}\n" + builder)
    assert result == {"backend": True, "gui": [], "figs": []}


# ---------------------------------------------------------------------------
# Oracle positive controls (independent of the bridge)
# ---------------------------------------------------------------------------


def test_oracles_detect_missing_points_and_inverted_images(mpl: Any) -> None:
    ref_fig, ref = agg_truth(build_scatter)
    blank_fig = build_scatter()
    blank_fig.axes[0].collections[0].set_visible(False)
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    FigureCanvasAgg(blank_fig)
    blank_fig.canvas.draw()
    blank = np.asarray(blank_fig.canvas.buffer_rgba())[..., :3].astype(np.int16)
    worst, bad, inked = extent_mismatch(ref, ref, axes_box(ref_fig, 0))
    assert (worst, bad) == (0, 0) and inked > 50
    worst, bad, _ = extent_mismatch(ref, blank, axes_box(ref_fig, 0))
    assert worst > 2 and bad > 0
    assert color_footprint(blank, RED, axes_box(ref_fig, 0)) == 0

    upper_fig, upper = agg_truth(lambda: build_scatter_image("upper"))
    lower_fig, lower = agg_truth(lambda: build_scatter_image("lower"))
    probe = pixel(upper_fig, 0, 3.5, 4.25)
    assert_close_color(upper[probe], QUADRANT_RGBA[0, 2], 2, "upper origin top-right")
    assert_close_color(lower[probe], QUADRANT_RGBA[1, 2], 2, "lower origin top-right")


# ---------------------------------------------------------------------------
# Positive GPU routes
# ---------------------------------------------------------------------------


def test_circular_scatter_is_gpu_routed_and_faithful(mpl: Any, tmp_path: Path) -> None:
    fig = build_scatter()
    source = fig.axes[0].collections[0]
    offsets = np.asarray(source.get_offsets(), dtype=np.float64).copy()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_scatter)
        assert_bridge_scene(bridge, ref)
        report = checked_report(bridge, fig)
        assert len(gpu_entries(report)) == 1

        from gsp.protocol import CoordinateSpace, MarkerShape, MarkerVisual

        (visual,) = _point_like(bridge.scene)
        assert visual.coordinate_space is CoordinateSpace.DATA
        if visual.transform is None:
            np.testing.assert_allclose(visual.positions[:, :2], offsets, rtol=1e-6)
        if isinstance(visual, MarkerVisual):
            assert visual.shape is MarkerShape.DISC
            assert visual.stroke_width == 0.0
            colors = visual.fill_colors
        else:
            colors = visual.colors
        assert colors is not None, "solid scatter colour must be evaluated into the payload"
        rgba = np.broadcast_to(np.asarray(colors), (len(offsets), 4))
        assert np.abs(rgba.astype(int) - np.array([*RED, 255])).max() <= 1
        # GSP sizes are rendered pixel diameters; s=60 is an area in points^2.
        diameters = np.broadcast_to(np.asarray(visual.sizes, dtype=float), (len(offsets),))
        np.testing.assert_allclose(diameters, np.sqrt(60.0) * DPI / 72.0, rtol=0.02)

        (view,) = bridge.scene.views2d
        assert view.x_range == pytest.approx(fig.axes[0].get_xlim())
        assert view.y_range == pytest.approx(fig.axes[0].get_ylim())

        # Positive control: the layers alone must not contain the GPU-routed
        # points, so a missing data visual would leave the composite blank.
        box = axes_box(ref_fig, 0)
        assert color_footprint(layers_only(bridge.scene), RED, box) == 0

        cand = composite(bridge.scene, tmp_path / "scatter.png")
        assert cand.shape == ref.shape
        worst, bad, inked = extent_mismatch(ref, cand, box)
        assert inked > 50 and (worst, bad) <= (2, 0), (worst, bad)
        reference_ink = color_footprint(ref, RED, box)
        ratio = color_footprint(cand, RED, box) / reference_ink
        assert 0.95 <= ratio <= 1.05, ratio
        for x, y in offsets[:5]:
            assert_close_color(cand[pixel(ref_fig, 0, x, y)], RED, 12, "point centre")
        outside = (slice(0, box[0] - 4), slice(None))
        assert ink_difference(ref[outside], cand[outside]) <= 0.005, "decorations differ"
    finally:
        bridge.close()


@pytest.mark.parametrize("origin", ["upper", "lower"])
def test_rgba_image_nearest_preserves_orientation(mpl: Any, tmp_path: Path, origin: str) -> None:
    build = lambda: build_scatter_image(origin)  # noqa: E731
    fig = build()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build)
        assert_bridge_scene(bridge, ref)
        report = checked_report(bridge, fig)
        assert len(gpu_entries(report)) == 2

        from gsp.protocol import ImageInterpolation

        (image,) = _images(bridge.scene)
        assert image.interpolation is ImageInterpolation.NEAREST
        assert image.image.shape[:2] == QUADRANT_RGBA.shape[:2]

        cand = composite(bridge.scene, tmp_path / f"image-{origin}.png")
        assert cand.shape == ref.shape
        rows = (0, 1) if origin == "upper" else (1, 0)
        for display_row, y in zip(rows, (4.3, 3.7)):
            for column, x in enumerate((1.5, 2.5, 3.5)):
                expected = QUADRANT_RGBA[display_row, column]
                assert_close_color(ref[pixel(ref_fig, 0, x, y)], expected, 2, "Agg truth")
                assert_close_color(cand[pixel(ref_fig, 0, x, y)], expected, 4, f"{origin} {x},{y}")
        worst, bad, _ = extent_mismatch(ref, cand, axes_box(ref_fig, 0))
        assert (worst, bad) <= (2, 0), (worst, bad)
    finally:
        bridge.close()


def test_scalar_image_evaluates_actual_norm_cmap_and_alpha(mpl: Any, tmp_path: Path) -> None:
    from matplotlib import colormaps

    fig = build_scalar_image()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_scalar_image)
        assert_bridge_scene(bridge, ref)
        checked_report(bridge, fig)
        assert len(_images(bridge.scene)) == 1, "scalar image must be GPU-routed"
        cand = composite(bridge.scene, tmp_path / "scalar.png")
        linear_gap = 0
        for row in range(SCALAR.shape[0]):
            for col in range(SCALAR.shape[1]):
                at = pixel(ref_fig, 0, col + 0.5, row + 0.5)
                value = SCALAR[row, col]
                if np.isnan(value):
                    assert_close_color(ref[at], FACE, 2, "Agg masked cell")
                    assert_close_color(cand[at], FACE, 4, "masked cell must stay transparent")
                    continue
                assert_close_color(cand[at], ref[at], 4, f"cell {row},{col}")
                linear = np.array(colormaps["viridis"](min(value / 10.0, 1.0))[:3]) * 255
                blended = 0.6 * linear + 0.4 * np.array(FACE)
                linear_gap = max(linear_gap, int(np.abs(blended - ref[at]).max()))
        # Positive control: a colormap-name / linear-norm shortcut would be visibly wrong.
        assert linear_gap > 12
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Explicit CPU fallback, never silently approximated or lost
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", sorted(FALLBACKS))
def test_unsupported_content_falls_back_to_cpu_with_reason(
    mpl: Any, tmp_path: Path, case: str
) -> None:
    build, keywords = FALLBACKS[case]
    fig = build()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build)
        assert_bridge_scene(bridge, ref)
        assert_all_cpu(bridge, fig, keywords)
        assert_faithful_cpu_composite(ref_fig, ref, composite(bridge.scene, tmp_path / "f.png"))
    finally:
        bridge.close()


def test_lines_and_text_only_report_no_gpu_success(mpl: Any, tmp_path: Path) -> None:
    fig = build_lines_and_text()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_lines_and_text)
        assert_all_cpu(bridge, fig)
        assert_faithful_cpu_composite(ref_fig, ref, composite(bridge.scene, tmp_path / "l.png"))
    finally:
        bridge.close()


def test_mixed_axes_routes_only_the_supported_scatter(mpl: Any, tmp_path: Path) -> None:
    fig = build_mixed()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_mixed)
        report = checked_report(bridge, fig)
        assert len(gpu_entries(report)) == 1
        assert any(
            "edge" in e["reason"].lower()
            or "stroke" in e["reason"].lower()
            or "linewidth" in e["reason"].lower()
            for e in report
            if e["route"] == "cpu"
        )
        (visual,) = _point_like(bridge.scene)
        x, y = _scatter_xy()
        if visual.transform is None:
            np.testing.assert_allclose(visual.positions[:, :2], np.column_stack([x, y]), rtol=1e-6)
        cand = composite(bridge.scene, tmp_path / "mixed.png")
        worst, bad, _ = extent_mismatch(ref, cand, axes_box(ref_fig, 0))
        assert (worst, bad) <= (2, 0), (worst, bad)
        box = axes_box(ref_fig, 0)
        assert color_footprint(layers_only(bridge.scene), BLUE, box) > 0, "CPU scatter lost"
        assert color_footprint(layers_only(bridge.scene), RED, box) == 0
    finally:
        bridge.close()


def test_painter_interleaving_is_never_reordered(mpl: Any, tmp_path: Path) -> None:
    fig = build_interleaved()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_interleaved)
        report = checked_report(bridge, fig)
        # GPU data sits in one phase; both scatters cannot be GPU around a CPU patch.
        assert len(gpu_entries(report)) <= 1
        assert len(_point_like(bridge.scene)) <= 1
        cand = composite(bridge.scene, tmp_path / "interleaved.png")
        for (x, y), expected in (
            ((0.45, 1.0), BLUE),
            ((0.75, 1.0), ORANGE),
            ((2.0, 1.0), GREEN),
        ):
            at = pixel(ref_fig, 0, x, y)
            assert_close_color(ref[at], expected, 3, "Agg truth")
            assert_close_color(cand[at], expected, 6, f"painter order at {x},{y}")
        worst, bad, _ = extent_mismatch(ref, cand, axes_box(ref_fig, 0))
        assert (worst, bad) <= (2, 0), (worst, bad)
    finally:
        bridge.close()


def test_grid_drawn_over_image_stays_over_image(mpl: Any, tmp_path: Path) -> None:
    fig = build_grid_over_image()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_grid_over_image)
        checked_report(bridge, fig)
        cand = composite(bridge.scene, tmp_path / "grid.png")
        ax = ref_fig.axes[0]
        xt = [t for t in ax.get_xticks() if 0.0 < t < 4.0]
        yt = [t for t in ax.get_yticks() if 0.0 < t < 2.0]
        r0, r1, _, _ = axes_box(ref_fig, 0, inset=6)
        _, col = pixel(ref_fig, 0, xt[0], 1.0)
        band = (slice(r0, r1), slice(col - 1, col + 2))
        assert ref[band].mean() > 120, "Agg truth: white grid over the dark image"
        assert abs(cand[band].mean() - ref[band].mean()) <= 20, "grid hidden under image"
        cell = pixel(ref_fig, 0, (xt[0] + xt[1]) / 2, (yt[0] + yt[1]) / 2)
        assert_close_color(ref[cell], (20, 20, 80), 2, "Agg image between grid lines")
        assert_close_color(cand[cell], (20, 20, 80), 4, "image between grid lines")
    finally:
        bridge.close()


def test_overlapping_axes_route_the_figure_to_cpu(mpl: Any, tmp_path: Path) -> None:
    fig = build_overlapping_axes()
    bridge = _bridge_figure()(fig)
    try:
        ref_fig, ref = agg_truth(build_overlapping_axes)
        assert_all_cpu(bridge, fig)
        cand = composite(bridge.scene, tmp_path / "overlap.png")
        assert cand.shape == ref.shape
        assert ink_difference(ref, cand) <= 0.005
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Source preservation and detached data
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("variant", ["plain", "constrained", "agg_canvas", "fallback"])
def test_source_state_is_restored_after_extraction_and_close(mpl: Any, variant: str) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    if variant == "fallback":
        fig = build_stroked()
    else:
        fig = (
            build_scatter_image()
            if variant != "constrained"
            else build_scatter(layout="constrained")
        )
    if variant == "agg_canvas":
        FigureCanvasAgg(fig)
    if variant == "constrained":
        fig.draw_without_rendering()
    before = source_state(fig, hooks=True)
    bridge = _bridge_figure()(fig)
    # Hooks may be installed while the bridge is alive; everything else is restored.
    assert source_state(fig) == source_state_without_hooks(before)
    bridge.close()
    bridge.close()
    assert source_state(fig, hooks=True) == before


def source_state_without_hooks(state: dict[str, Any]) -> dict[str, Any]:
    hooks = ("figure_stale_callback", "canvas_callbacks")
    stripped = {k: v for k, v in state.items() if k not in hooks}
    stripped["axes"] = []
    for entry in state["axes"]:
        axis = {k: v for k, v in entry.items() if k not in ("stale_callback", "callbacks")}
        axis["children"] = [child[:8] + child[9:] for child in entry["children"]]
        stripped["axes"].append(axis)
    return stripped


@pytest.mark.parametrize("fail_at", [1, 2, 3])
def test_source_state_is_restored_when_extraction_fails(mpl: Any, fail_at: int) -> None:
    fig = build_scatter_image()
    failing = failing_artist(fail_at)
    fig.axes[0].add_artist(failing)
    before = source_state(fig, hooks=True)
    try:
        bridge = _bridge_figure()(fig)
    except Exception as exc:  # noqa: BLE001 - any explicit failure is acceptable
        assert _raised_injected(exc)
        raised = True
    else:
        raised = False
        assert source_state(fig) == source_state_without_hooks(before)
        bridge.close()
    assert source_state(fig, hooks=True) == before
    if fail_at == 1:
        assert raised, "CPU-routed unknown artist must be drawn by the extraction"


def test_scene_does_not_retain_mutable_source_arrays(mpl: Any) -> None:
    fig = build_scatter_image()
    ax = fig.axes[0]
    scatter, image = ax.collections[0], ax.images[0]
    sources = [scatter.get_offsets(), np.ma.getdata(image.get_array())]
    bridge = _bridge_figure()(fig)
    try:
        visuals = _data_visuals(bridge.scene)
        assert len(visuals) == 2
        arrays = [
            (visual.id, field.name, getattr(visual, field.name))
            for visual in visuals
            for field in fields(visual)
            if isinstance(getattr(visual, field.name), np.ndarray)
        ]
        assert arrays
        for _, _, array in arrays:
            for source in sources:
                assert not np.shares_memory(array, np.ma.getdata(source))
        copies = [(vid, name, array.copy()) for vid, name, array in arrays]
        for source in sources:
            np.ma.getdata(source)[...] = 0
        for (_, name, array), (_, _, copy) in zip(arrays, copies, strict=True):
            np.testing.assert_array_equal(array, copy, err_msg=name)
    finally:
        bridge.close()


# ---------------------------------------------------------------------------
# Session lifecycle and one coordinated navigation step
# ---------------------------------------------------------------------------


def _navigate(recording: RecordingSession, scene: Any, xlim: Any, ylim: Any) -> Any:
    from gsp import FrameReason

    (view,) = scene.views2d
    generation = max((r.source_generation for r in recording.receipts if r), default=0)
    return recording.refresh_frame(
        expected_revision=recording.scene_revision(scene.id),
        source_generation=generation,
        scene_id=scene.id,
        views2d=(replace(view, x_range=tuple(xlim), y_range=tuple(ylim)),),
        reason=FrameReason.NAVIGATION,
    )


NAV_XLIM, NAV_YLIM = (2.0, 7.0), (1.0, 4.8)


def test_render_registers_preparer_and_close_is_idempotent(mpl: Any, session: Any) -> None:
    unrendered = _bridge_figure()(build_scatter())
    unrendered.close()
    unrendered.close()

    fig = build_scatter()
    bridge = _bridge_figure()(fig)
    recording = RecordingSession(session)
    bridge.render(recording)
    assert recording.renders and recording.renders[-1].id == bridge.scene.id
    assert recording.subscribe_calls == 1
    assert recording.subscriptions_closed == 0
    bridge.close()
    assert recording.subscriptions_closed == 1
    bridge.close()
    assert recording.subscriptions_closed == 1
    with pytest.raises(RuntimeError, match="preparer"):
        _navigate(recording, bridge.scene, NAV_XLIM, NAV_YLIM)


def test_one_navigation_commits_coherent_frame_with_retained_data(
    mpl: Any, session: Any, tmp_path: Path
) -> None:
    fig = build_scatter_image()
    ax = fig.axes[0]
    bridge = _bridge_figure()(fig)
    recording = RecordingSession(session)
    try:
        bridge.render(recording)
        scene = bridge.scene
        visuals = scene.visuals
        payloads = [
            getattr(v, f.name)
            for v in _data_visuals(scene)
            for f in fields(v)
            if isinstance(getattr(v, f.name), np.ndarray)
        ]
        revision = recording.scene_revision(scene.id)
        pre_state = source_state(fig)

        receipt = _navigate(recording, scene, NAV_XLIM, NAV_YLIM)
        assert receipt is not None
        assert receipt.revision == revision + 1
        request, update = recording.prepared[-1]
        assert update is not None and update.request is request
        (view,) = update.views2d
        assert view.x_range == pytest.approx(NAV_XLIM)
        assert view.y_range == pytest.approx(NAV_YLIM)
        # Preparation is a source-preserving transaction: the committed view lives
        # in the GSP frame, and the source figure (limits included) is restored.
        assert source_state(fig) == pre_state
        assert ax.get_xlim() != pytest.approx(view.x_range)

        after = bridge.scene
        assert len(after.visuals) == len(visuals)
        assert all(a is b for a, b in zip(after.visuals, visuals, strict=True))
        retained = [
            getattr(v, f.name)
            for v in _data_visuals(after)
            for f in fields(v)
            if isinstance(getattr(v, f.name), np.ndarray)
        ]
        assert all(a is b for a, b in zip(retained, payloads, strict=True))

        moved = replace(
            scene,
            views2d=update.views2d,
            figure_layers=update.layers,
            canvas_size=request.canvas_size,
        )
        cand = composite(moved, tmp_path / "navigated.png")
        nav_fig, nav_ref = agg_truth(build_scatter_image, xlim=NAV_XLIM, ylim=NAV_YLIM)
        _, old_ref = agg_truth(build_scatter_image)
        box = axes_box(nav_fig, 0)
        worst, bad, _ = extent_mismatch(nav_ref, cand, box)
        assert (worst, bad) <= (2, 0), (worst, bad)
        # Positive control: the pre-navigation frame would not pass.
        stale_worst, stale_bad, _ = extent_mismatch(old_ref, cand, box)
        assert stale_worst > 2 and stale_bad > 0
        assert_close_color(cand[pixel(nav_fig, 0, 2.5, 4.3)], QUADRANT_RGBA[0, 1], 4, "image")
        # Ticks and labels outside the plot follow the committed limits.
        margin = np.ones(nav_ref.shape[:2], dtype=bool)
        r0, r1, c0, c1 = axes_box(nav_fig, 0, inset=-2)
        margin[r0:r1, c0:c1] = False
        assert ink_difference(nav_ref, cand, margin) <= 0.01
        assert ink_difference(old_ref, nav_ref, margin) > 0.05, "control: ticks must change"
    finally:
        bridge.close()


def test_failed_navigation_keeps_previous_frame_and_restores_source(mpl: Any, session: Any) -> None:
    fig = build_scatter_image()
    failing = failing_artist(None)
    fig.axes[0].add_artist(failing)
    bridge = _bridge_figure()(fig)
    recording = RecordingSession(session)
    try:
        bridge.render(recording)
        scene = bridge.scene
        assert len(_data_visuals(scene)) == 2, "overlay artist must not block the GPU route"
        revision = recording.scene_revision(scene.id)
        before = source_state(fig)
        failing.fail_at = failing.draws + 1
        try:
            receipt = _navigate(recording, scene, NAV_XLIM, NAV_YLIM)
        except Exception as exc:  # noqa: BLE001 - explicit failure is acceptable
            assert _raised_injected(exc)
        else:
            assert receipt is None, "a failed preparation must not commit a frame"
        assert failing.draws >= failing.fail_at, "navigation must re-rasterize CPU content"
        assert recording.scene_revision(scene.id) == revision
        assert source_state(fig) == before, "limits and visibility roll back on failure"
        assert all(a is b for a, b in zip(bridge.scene.visuals, scene.visuals, strict=True))

        failing.fail_at = None
        assert _navigate(recording, scene, NAV_XLIM, NAV_YLIM) is not None
        assert recording.scene_revision(scene.id) == revision + 1
    finally:
        bridge.close()
