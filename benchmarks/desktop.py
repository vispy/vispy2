"""Compare ordinary Matplotlib QtAgg with the native pyplot backend on scripted zooms.

Run from the repository root: ``python -m benchmarks.desktop --help``.
Every repetition is a fresh process; see ``benchmarks/README.md`` for the method.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import gc
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import random
import resource
import subprocess
import sys
import time
from typing import Any

from . import report
from .workloads import MAX_ZOOM, PIXELS, WORKLOADS, ZOOM_CENTER, View, make_figure, zoom_path

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = {
    "offscreen-authored": ("qtagg", "native"),
    "offscreen-resident": ("native",),
    "window-authored": ("qtagg", "native"),
    "window-resident": ("native",),
    "window-wheel": ("native",),
}
DEFAULT_SCENARIOS = tuple(s for s in SCENARIOS if s != "window-wheel")
SIZES = (10_000, 100_000, 1_000_000)
FRAME_REPORT = "app_frame_timing: view="
PACKAGES = "vispy2 gsp-core gsp-datoviz datoviz matplotlib numpy pillow PySide6 PyQt6".split()


@dataclass(frozen=True)
class Case:
    backend: str
    scenario: str
    workload: str
    size: int
    repeat: int
    seed: int
    steps: int
    warmup: int
    frames: int
    line_rendering: str
    images: bool

    @property
    def name(self) -> str:
        return f"{self.workload}-{self.size}-{self.scenario}-{self.backend}-r{self.repeat}"


def _same_view(actual: View, expected: View) -> bool:
    """Limits agree to a millionth of the visible span."""
    return all(
        abs(a - b) <= 1e-6 * abs(e[1] - e[0])
        for got, e in ((actual.x, expected.x), (actual.y, expected.y))
        for a, b in zip(got, e, strict=True)
    )


def _loaded_runtime() -> dict[str, str] | None:
    """Identify the native library actually mapped into this process (Linux only)."""
    maps = Path("/proc/self/maps")
    if not maps.exists():
        return None
    for line in maps.read_text().splitlines():
        path = Path(line.split(maxsplit=5)[-1])
        if path.name.startswith("libdatoviz") and path.is_file():
            return {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    return None


def run_case(case: Case, output: Path) -> dict[str, Any]:
    """Measure one case in this process."""
    from . import drivers

    surface, _, path = case.scenario.partition("-")
    window = surface == "window"
    host: list[drivers.NativeSession] = []
    if case.backend == "native":
        import vispy2

        vispy2.use_matplotlib_backend(line_rendering=case.line_rendering)  # type: ignore[arg-type]
        if path == "resident":
            from vispy2 import mpl_native

            def session_factory() -> Any:
                host.append(drivers.NativeSession(case.line_rendering))
                return host[-1].session

            mpl_native.configure(session_factory=session_factory)
    else:
        import matplotlib

        matplotlib.use("QtAgg")
    import matplotlib.pyplot as plt

    start = time.perf_counter()
    figure, axes, data_sha256 = make_figure(plt, case.workload, case.size, case.seed)
    driver: drivers.Driver
    if case.backend == "qtagg":
        driver = drivers.QtAgg(plt, figure, axes, window=window)
    elif path == "authored":
        driver = drivers.NativeAuthored(plt, figure, axes, window=window)
    elif path == "resident":
        driver = drivers.NativeResident(plt, figure, axes, window=window, host=host)
    else:
        driver = drivers.NativeWheel(plt, figure, axes)
    driver.open()
    first_frame_ms = (time.perf_counter() - start) * 1e3

    views = zoom_path(case.steps)
    samples = []
    gc.collect()
    measured_start = 0.0
    for i in range(case.warmup + case.frames):
        if i == case.warmup:
            measured_start = time.perf_counter()
        view = views[i % len(views)]
        before = driver.views() if path == "wheel" else None
        start = time.perf_counter()
        driver.frame(view)
        elapsed = (time.perf_counter() - start) * 1e3
        if i >= case.warmup:
            samples.append(elapsed)
        # Checked outside the timed interval.
        actual = driver.views()
        if actual == before or (path != "wheel" and not _same_view(actual, view)):
            raise RuntimeError(f"frame {i} completed with the wrong view: {actual}")
    measured_seconds = time.perf_counter() - measured_start
    if isinstance(driver, drivers.QtAgg) and window:
        expected = case.warmup + case.frames + 1
        if driver.draws != expected:
            raise RuntimeError(f"expected {expected} Agg draws, observed {driver.draws}")
        if tuple(figure.canvas.get_width_height(physical=True)) != PIXELS:
            raise RuntimeError("the Qt canvas was resized; use an unscaled, floating window")
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    pngs = []
    if case.images and path != "wheel":
        for index in (0, case.steps // 4, case.steps // 2):
            png = driver.png(views[index])
            name = f"{case.name}-v{index}.png"
            (output / "images" / name).write_bytes(png)
            pngs.append({"view": index, "file": f"images/{name}", "sha256": _digest(png)})
        if len({p["sha256"] for p in pngs}) != len(pngs):
            raise RuntimeError("different zoom views produced identical images")
    qt_platform = None
    if case.backend == "qtagg":
        from matplotlib.backends.qt_compat import QtWidgets

        qt_platform = str(QtWidgets.QApplication.platformName())
    result = {
        **asdict(case),
        "status": "ok",
        "completion": drivers.COMPLETION[
            f"qtagg-{surface}"
            if case.backend == "qtagg"
            else ("native-window" if window else "native-offscreen")
        ],
        "samples_ms": samples,
        "measured_seconds": measured_seconds,
        "completed_per_second": len(samples) / measured_seconds,
        "latency_ms": report.summarize(samples),
        "first_frame_ms": first_frame_ms,
        "peak_rss_mib": peak_rss / 1024 ** (2 if sys.platform == "darwin" else 1),
        "data_sha256": data_sha256,
        "native_pumps": driver.pumps,
        "qt_platform": qt_platform,
        "native_runtime": _loaded_runtime() if case.backend == "native" else None,
        "images": pngs,
    }
    plt.close(figure)
    return result


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def audit_frames(result: dict[str, Any], log: str) -> str | None:
    """Every native window pump must have one accepted-frame report from Datoviz."""
    if result["backend"] != "native" or not result["scenario"].startswith("window"):
        return None
    accepted = log.count(FRAME_REPORT)
    result["native_frames_accepted"] = accepted
    if accepted != result["native_pumps"]:
        return f"{result['native_pumps']} event-loop turns but {accepted} accepted native frames"
    return None


def spawn(case: Case, output: Path, timeout: float, present_mode: str | None) -> dict[str, Any]:
    env = os.environ | {
        "QT_SCALE_FACTOR": "1",
        "QT_AUTO_SCREEN_SCALE_FACTOR": "0",
        "QT_ENABLE_HIGHDPI_SCALING": "0",
        "PYTHONHASHSEED": "0",
        "MATPLOTLIBRC": str(ROOT / "benchmarks" / "matplotlibrc"),
    }
    env.pop("MPLBACKEND", None)
    if case.scenario.startswith("window") and case.backend == "native":
        env["DVZ_APP_FRAME_TIMING"] = "1"
    if present_mode:
        env["DVZ_PRESENT_MODE"] = present_mode
    path = output / "runs" / f"{case.name}.json"
    command = [sys.executable, "-m", "benchmarks.desktop", "--output", str(output)]
    command += ["--child", json.dumps(asdict(case))]
    failed = {**asdict(case), "status": "failed"}
    try:
        done = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {**failed, "error": f"timed out after {timeout:g} s"}
    path.with_suffix(".log").write_text(done.stdout)
    if done.returncode or not path.exists():
        lines = done.stdout.strip().splitlines() or ["no output"]
        return {**failed, "error": f"exit {done.returncode}: {lines[-1]}"}
    result: dict[str, Any] = json.loads(path.read_text())
    error = audit_frames(result, done.stdout)
    return {**failed, "error": error} if error else result


def environment() -> dict[str, Any]:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    source = hashlib.sha256()
    for path in sorted((ROOT / "src" / "vispy2").rglob("*.py")):
        source.update(str(path.relative_to(ROOT)).encode() + path.read_bytes())
    cpu = platform.processor() or platform.machine()
    info = Path("/proc/cpuinfo")
    if info.exists():
        names = [s for s in info.read_text().splitlines() if s.startswith("model name")]
        cpu = names[0].partition(":")[2].strip() if names else cpu
    return {
        "python": platform.python_version(),
        "system": f"{platform.system()} {platform.release()}",
        "cpu": cpu,
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
        "versions": versions,
        # Names only: values can hold private paths.
        "runtime_overrides": sorted(
            k for k in os.environ if k.startswith(("DVZ_", "GSP_", "QT_", "MPL", "OMP_"))
        ),
        "vispy2_source_sha256": source.hexdigest(),
    }


def cross_validate(runs: list[dict[str, Any]], output: Path) -> list[dict[str, Any]]:
    """Compare first-repetition images of every native case with authored QtAgg ones."""
    index = {
        (r["workload"], r["size"], r["scenario"], r["backend"]): r
        for r in runs
        if r["status"] == "ok" and r["images"]
    }
    rows = []
    for (workload, size, scenario, backend), run in index.items():
        surface = scenario.partition("-")[0]
        base = index.get((workload, size, f"{surface}-authored", "qtagg"))
        if backend != "native" or base is None:
            continue
        for ours, theirs in zip(run["images"], base["images"], strict=True):
            pixels = report.compare_pixels(
                (output / theirs["file"]).read_bytes(), (output / ours["file"]).read_bytes()
            )
            rows.append({"reference": theirs["file"], "candidate": ours["file"], **pixels})
    return rows


def plan(args: argparse.Namespace) -> list[Case]:
    """Shuffle within each repetition so drift does not follow one backend."""
    order = random.Random(args.seed)
    cases = []
    for repeat in range(args.repeats):
        block = [
            Case(
                backend=backend,
                scenario=scenario,
                workload=workload,
                size=size,
                repeat=repeat,
                seed=args.seed,
                steps=args.steps,
                warmup=args.warmup,
                frames=args.frames,
                line_rendering=args.line_rendering,
                images=repeat == 0,
            )
            for workload in args.workloads
            for size in args.sizes
            for scenario in args.scenarios
            for backend in SCENARIOS[scenario]
            if backend in args.backends
        ]
        order.shuffle(block)
        cases += block
    return cases


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True, help="new or empty directory")
    backends = ("qtagg", "native")
    p.add_argument("--backends", nargs="+", choices=backends, default=list(backends))
    p.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=list(DEFAULT_SCENARIOS))
    p.add_argument("--workloads", nargs="+", choices=WORKLOADS, default=["scatter"])
    p.add_argument("--sizes", nargs="+", type=int, default=list(SIZES))
    p.add_argument("--repeats", type=int, default=5, help="fresh processes per case")
    p.add_argument("--warmup", type=int, default=10)
    p.add_argument("--frames", type=int, default=60, help="measured frames per process")
    p.add_argument("--steps", type=int, default=60, help="frames in one zoom cycle")
    p.add_argument("--seed", type=int, default=20261217)
    p.add_argument("--timeout", type=float, default=900, help="seconds per process")
    p.add_argument("--line-rendering", choices=("stroked", "auto", "envelope"), default="stroked")
    p.add_argument("--present-mode", help="DVZ_PRESENT_MODE for native windows, e.g. mailbox")
    p.add_argument("--host-label", default="", help="public text: CPU, GPU, driver, display")
    p.add_argument(
        "--allow-input-injection",
        action="store_true",
        help="let window-wheel move the pointer and focus of this X11 display",
    )
    p.add_argument("--child", help=argparse.SUPPRESS)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    output: Path = args.output.resolve()
    if args.child:
        case = Case(**json.loads(args.child))
        result = run_case(case, output)
        (output / "runs" / f"{case.name}.json").write_text(json.dumps(result))
        return 0
    if min(args.repeats, args.frames, *args.sizes) < 1 or args.warmup < 0 or args.steps < 4:
        parser.error("repeats, frames and sizes must be positive, warmup >= 0, steps >= 4")
    if "window-wheel" in args.scenarios and not args.allow_input_injection:
        parser.error("window-wheel needs --allow-input-injection; use a dedicated X11 display")
    if output.exists() and any(output.iterdir()):
        parser.error("--output must be new or empty, so old runs are never mixed in")
    cases = plan(args)
    if not cases:
        parser.error("no case: resident and wheel scenarios exist only for --backends native")
    for name in ("runs", "images"):
        (output / name).mkdir(parents=True)

    runs = []
    for i, case in enumerate(cases, 1):
        result = spawn(case, output, args.timeout, args.present_mode)
        runs.append(result)
        detail = (
            f"p50 {result['latency_ms']['p50']:.2f} ms"
            if result["status"] == "ok"
            else f"FAILED: {result['error']}"
        )
        print(f"[{i}/{len(cases)}] {case.name}: {detail}", flush=True)

    settings = {
        k: getattr(args, k)
        for k in (
            "backends scenarios workloads sizes repeats warmup frames steps seed "
            "line_rendering present_mode host_label"
        ).split()
    } | {"pixels": PIXELS, "zoom_center": ZOOM_CENTER, "max_zoom": MAX_ZOOM}
    rows = report.aggregate(runs)
    compared = report.ratios(rows)
    pixels = cross_validate(runs, output)
    issues = report.publication_issues(runs, pixels, compared, settings)
    document = {
        "schema": report.SCHEMA,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "unit": "ms per completed frame",
        "settings": settings,
        "environment": environment(),
        "summary": rows,
        "ratios": compared,
        "pixel_validation": pixels,
        "publication": {"ready": not issues, "issues": issues},
        "limitations": report.LIMITATIONS,
        "runs": runs,
    }
    (output / "results.json").write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")
    print(f"results: {args.output / 'results.json'}")
    print("publication issues: " + ("; ".join(issues) or "none"))
    return int(any(r["status"] != "ok" for r in runs))


if __name__ == "__main__":
    raise SystemExit(main())
