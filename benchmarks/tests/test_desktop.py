"""CPU-only checks; a fake GSP session stands in for the native runtime."""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from benchmarks import desktop, drivers, report  # noqa: E402
from benchmarks.workloads import WORKLOADS, View, make_figure, zoom_path  # noqa: E402


class FakeSession:
    backend_name = "datoviz"

    def __init__(self) -> None:
        self.capabilities = SimpleNamespace(supports_extension=lambda name: True)
        self.diagnostics = ()
        self.scene: Any = None
        self.revision = self.events = self.captures = 0

    def render(self, scene: Any, **kwargs: Any) -> None:
        self.scene = scene

    def display(self, scene: Any, **kwargs: Any) -> None: ...
    def query(self, request: Any, **kwargs: Any) -> None: ...
    def run(self) -> None: ...
    def show(self, **kwargs: Any) -> None: ...
    def close(self) -> None: ...

    def scene_revision(self, scene_id: str | None = None) -> int:
        return self.revision

    def view2d_snapshot(self, **kwargs: Any) -> Any:
        return self.scene.views2d

    def update_scene_2d(self, scene: Any, *, expected_revision: int, **kwargs: Any) -> int:
        from gsp.retained import prepare_retained_2d_update

        assert expected_revision == self.revision
        self.scene = prepare_retained_2d_update(self.scene, scene)
        self.revision += 1
        return self.revision

    def process_events(self) -> bool:
        self.events += 1
        return True

    def capture(self, **kwargs: Any) -> bytes:
        self.captures += 1
        return b"png"


@pytest.fixture
def native(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    import gsp.backends
    import matplotlib
    import matplotlib.pyplot as plt
    from vispy2 import mpl_native

    previous = matplotlib.get_backend()
    monkeypatch.setattr(gsp.backends, "open_session", lambda *a, **k: FakeSession())
    matplotlib.use("module://vispy2.mpl_native", force=True)
    host: list[drivers.NativeSession] = []

    def factory() -> Any:
        host.append(drivers.NativeSession("stroked"))
        return host[-1].session

    mpl_native.configure(session_factory=factory)
    yield SimpleNamespace(plt=plt, host=host)
    plt.close("all")
    mpl_native.configure()
    plt.switch_backend(previous)


@pytest.mark.parametrize("steps", (4, 5, 60))
def test_zoom_path_always_moves_and_stays_bounded(steps: int) -> None:
    views = zoom_path(steps)
    assert len(views) == steps
    for before, after in zip((views[-1], *views), views):
        assert abs(before.x[0] - after.x[0]) > 1e-6
        assert 0 <= after.x[0] < after.x[1] <= 1 and 0 <= after.y[0] < after.y[1] <= 1


@pytest.mark.parametrize("workload", WORKLOADS)
@pytest.mark.parametrize("window", (False, True))
def test_resident_frames_navigate_without_recompiling(
    native: Any, workload: str, window: bool
) -> None:
    figure, axes, _ = make_figure(native.plt, workload, 400, 1)
    driver = drivers.NativeResident(native.plt, figure, axes, window=window, host=native.host)
    driver.open()
    session = native.host[0].session
    visuals = session.scene.visuals
    compiled = figure.canvas.compile_count
    for view in zoom_path(4):
        driver.frame(view)
        assert desktop._same_view(driver.views(), view)
    assert figure.canvas.compile_count == compiled
    assert all(a is b for a, b in zip(session.scene.visuals, visuals, strict=True))
    assert session.events == driver.pumps == (5 if window else 0)


def test_authored_frame_is_one_compile_and_one_pump(native: Any) -> None:
    figure, axes, _ = make_figure(native.plt, "scatter", 50, 1)
    driver = drivers.NativeAuthored(native.plt, figure, axes, window=True)
    driver.open()
    compiled = figure.canvas.compile_count
    for view in zoom_path(4):
        driver.frame(view)
        assert desktop._same_view(driver.views(), view)
    assert figure.canvas.compile_count == compiled + 4
    assert driver.pumps == 5


def test_png_encoder_is_lossless() -> None:
    from PIL import Image

    rgba = np.random.default_rng(0).integers(0, 256, (7, 5, 4), dtype=np.uint8)
    assert np.array_equal(np.asarray(Image.open(BytesIO(drivers.encode_png(rgba)))), rgba)


def test_summary_withholds_unsupported_tail() -> None:
    assert report.summarize([1.0, 2.0, 3.0])["p50"] == 2
    assert report.summarize([1.0] * 99)["p99"] is None
    assert report.summarize([1.0] * 100)["p99"] == 1
    with pytest.raises(ValueError):
        report.summarize([1.0, float("nan")])


def _run(backend: str, scenario: str, ms: float, **changes: Any) -> dict[str, Any]:
    return {
        "backend": backend,
        "scenario": scenario,
        "workload": "scatter",
        "size": 10,
        "status": "ok",
        "samples_ms": [ms, ms],
        "completed_per_second": 1000 / ms,
        "first_frame_ms": ms,
        "peak_rss_mib": 1.0,
        "data_sha256": "a",
        "qt_platform": "xcb" if backend == "qtagg" else None,
    } | changes


def test_ratios_stay_within_one_completion_boundary() -> None:
    runs = [
        _run("qtagg", "offscreen-authored", 100),
        _run("native", "offscreen-resident", 10),
        _run("native", "window-resident", 1),
        _run("native", "window-wheel", 1),
    ]
    (ratio,) = report.ratios(report.aggregate(runs))
    assert ratio["scenario"] == "offscreen-resident"
    assert ratio["latency_ratio"] == 10 and not ratio["same_script"]


def test_publication_gate() -> None:
    settings = {"repeats": 5, "frames": 60, "host_label": "lab"}
    runs = [_run("qtagg", "window-authored", 2), _run("native", "window-authored", 1)]
    pixels = [{"valid": True, "needs_review": False}]
    compared = report.ratios(report.aggregate(runs))
    assert report.publication_issues(runs, pixels, compared, settings) == []
    runs[0] |= {"qt_platform": "offscreen", "data_sha256": "b"}
    issues = report.publication_issues(runs, [], compared, settings | {"repeats": 1})
    assert len(issues) == 4


def test_pixel_comparison_detects_blank_resized_and_unlike_images() -> None:
    def image(box: tuple[slice, slice] | None, shape: tuple[int, int] = (200, 200)) -> bytes:
        rgba = np.full((*shape, 4), 255, np.uint8)
        if box:
            rgba[(*box, slice(3))] = 0
        return drivers.encode_png(rgba)

    left = image((slice(0, 200), slice(0, 100)))
    assert report.compare_pixels(left, left) | {"valid": True, "needs_review": False} == (
        report.compare_pixels(left, left)
    )
    assert not report.compare_pixels(left, image(None))["valid"]
    assert not report.compare_pixels(left, image((slice(9), slice(9)), (100, 100)))["valid"]
    assert report.compare_pixels(left, image((slice(0, 200), slice(100, 200))))["needs_review"]


def test_frame_audit_rejects_dropped_native_frames() -> None:
    result = {"backend": "native", "scenario": "window-resident", "native_pumps": 2}
    line = f"{desktop.FRAME_REPORT}0 frames=1 run_ms=1\n"
    assert desktop.audit_frames(result, line * 2) is None
    assert "1 accepted" in str(desktop.audit_frames(result, line))
    assert desktop.audit_frames(result | {"backend": "qtagg"}, "") is None


def test_plan_is_seeded_and_wheel_needs_consent(tmp_path: Path) -> None:
    args = desktop.build_parser().parse_args(["--output", str(tmp_path), "--repeats", "2"])
    cases = desktop.plan(args)
    assert cases == desktop.plan(args)
    assert len(cases) == len({c.name for c in cases}) == 2 * 3 * 6
    with pytest.raises(SystemExit):
        desktop.main(["--output", str(tmp_path), "--scenarios", "window-wheel"])


def test_real_qtagg_subprocess_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    command = "--backends qtagg --scenarios offscreen-authored window-authored --sizes 900"
    command += " --workloads scatter image --repeats 1 --warmup 1 --frames 4 --steps 4"
    assert desktop.main(["--output", str(tmp_path / "out"), *command.split()]) == 0
    document = json.loads((tmp_path / "out" / "results.json").read_text())
    assert document["schema"] == report.SCHEMA
    assert len(document["summary"]) == len(document["runs"]) == 4
    assert all(
        r["completed_per_second"] == pytest.approx(4 / r["measured_seconds"])
        for r in document["runs"]
    )
    assert all(len(r["samples_ms"]) == 4 and len(r["images"]) == 3 for r in document["runs"])
    assert not document["publication"]["ready"]
    assert "window scenarios used the Qt offscreen platform" in document["publication"]["issues"]


def test_same_view_tolerance() -> None:
    view = View((0.0, 1.0), (0.0, 1.0))
    assert desktop._same_view(view, view)
    assert not desktop._same_view(View((0.0, 1.001), (0.0, 1.0)), view)
