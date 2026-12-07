"""Measure ordinary pyplot frames on Agg and the experimental vispy2 backend.

Each run is a fresh Python process. A timed warm sample is setter calls, one
``canvas.draw()`` and a completed frame read back as PNG, on both strategies.
Native numbers are frontend plus readback, not GPU-only or physical-presentation
times. OS, driver and font disk caches are not flushed. The child inherits the
environment, including PYTHONPATH.

This tool takes no GPU lock: wrap a whole native invocation in the shared
``flock`` lease. Example::

    python tools/profile_mpl_backend.py --strategy agg --output /tmp/mpl-profile
"""

from __future__ import annotations

import argparse
from importlib import metadata
from io import BytesIO
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter
from typing import Any

BACKENDS = {"agg": "Agg", "datoviz": "module://vispy2.mpl_backend"}
WORKLOADS = {
    "scatter-100k": ("scatter", 100_000),
    "scatter-1m": ("scatter", 1_000_000),
    "image-256": ("image", 256),
    "image-1024": ("image", 1024),
}
# update_stats names are matched by substring unless --data-counter names them.
KIND_TOKENS = {"scatter": ("point", "scatter"), "image": ("image",)}
DECORATION_TOKENS = ("decoration", "layer", "overlay", "raster")
SEED = 20260101


def scatter_data(rng: Any, count: int) -> tuple[Any, Any, Any]:
    import numpy as np

    colors = np.ones((count, 4))
    colors[:, :3] = rng.uniform(0.2, 1.0, (count, 3))
    return rng.uniform(0.02, 0.98, (count, 2)), colors, rng.uniform(1.0, 6.0, count)


def counter_check(
    kind: str,
    source_view_update: dict[str, int] | None,
    update: dict[str, int] | None,
    names: list[str],
) -> dict[str, Any]:
    """Source view updates must add no data updates; a real data mutation must add some.

    These are logical backend counters. They say nothing about bytes sent to a GPU.
    """
    if source_view_update is None or update is None:
        return {"status": "not_evaluated", "reason": "canvas has no update_stats"}
    keys = names or sorted(
        key
        for key in update
        if any(token in key.lower() for token in KIND_TOKENS[kind])
        and not any(token in key.lower() for token in DECORATION_TOKENS)
    )
    if not keys or any(key not in update for key in keys):
        return {"status": "not_evaluated", "reason": "no matching counter", "counters": keys}
    quiet = all(source_view_update.get(key, 0) == 0 for key in keys)
    positive = any(update[key] > 0 for key in keys)
    return {
        "status": "pass" if quiet and positive else "fail",
        "counters": keys,
        "source_view_update_added_none": quiet,
        "data_update_added_some": positive,
    }


def environment_report() -> dict[str, Any]:
    versions: dict[str, str | None] = {}
    for name in ("matplotlib", "numpy", "pillow", "vispy2", "gsp-core", "gsp-datoviz", "datoviz"):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    origins = {
        name: getattr(sys.modules[name], "__file__", None)
        for name in ("matplotlib", "numpy", "vispy2", "gsp", "gsp_datoviz", "datoviz")
        if name in sys.modules
    }
    return {
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "distribution_versions": versions,
        "module_origins": origins,
        "environment": {
            name: os.environ.get(name) for name in ("PYTHONPATH", "GSP_DATOVIZ_SOURCE")
        },
    }


def child(args: argparse.Namespace) -> dict[str, Any]:
    strategy, workload = args.strategy[0], args.workload[0]
    kind, size = WORKLOADS[workload]
    before = perf_counter()
    import matplotlib

    matplotlib.use(BACKENDS[strategy])
    import matplotlib.pyplot as plt
    import numpy as np
    from PIL import Image

    # pyplot loads the backend module lazily; keep that cost out of construction.
    plt.switch_backend(BACKENDS[strategy])
    phases = {"import_s": perf_counter() - before}
    rng = np.random.default_rng(SEED)
    if kind == "scatter":
        offsets, colors, sizes = scatter_data(rng, size)
    else:
        pixels_in = rng.random((size, size), dtype=np.float32)

    before = perf_counter()
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(8, 6), dpi=100)
    if kind == "scatter":
        artist: Any = ax.scatter(offsets[:, 0], offsets[:, 1], s=sizes, c=colors, edgecolors="none")
    else:
        artist = ax.imshow(
            pixels_in,
            interpolation="nearest",
            origin="lower",
            extent=(0, 1, 0, 1),
            aspect="auto",
            cmap="viridis",
            vmin=0,
            vmax=1,
        )
    ax.set(xlim=(0, 1), ylim=(0, 1), title=workload, xlabel="x", ylabel="y")
    phases["source_construction_s"] = perf_counter() - before
    canvas: Any = fig.canvas

    def capture() -> bytes:
        if strategy == "agg":
            stream = BytesIO()
            Image.fromarray(np.asarray(canvas.buffer_rgba())).save(stream, format="png")
            return stream.getvalue()
        # savefig would be a CPU export, so there is deliberately no fallback.
        return bytes(canvas.capture_png_bytes())

    def stats() -> dict[str, int] | None:
        value = getattr(canvas, "update_stats", None)
        return None if value is None else dict(value)

    def delta(old: dict[str, int] | None, new: dict[str, int] | None) -> dict[str, int] | None:
        if old is None or new is None:
            return None
        return {key: value - old.get(key, 0) for key, value in new.items()}

    def pixels(png: bytes) -> Any:
        return np.asarray(Image.open(BytesIO(png)).convert("RGBA"))

    def save(name: str, png: bytes) -> None:
        (args.output / f"{name}.png").write_bytes(png)

    def timed_frame(apply: Any) -> tuple[float, bytes]:
        before = perf_counter()
        apply()
        canvas.draw()
        png = capture()
        return perf_counter() - before, png

    if strategy != "agg" and not hasattr(canvas, "capture_png_bytes"):
        raise RuntimeError("this vispy2 backend has no canvas.capture_png_bytes()")
    before = perf_counter()
    canvas.draw()
    phases["initial_draw_s"] = perf_counter() - before
    before = perf_counter()
    first = capture()
    phases["initial_capture_s"] = perf_counter() - before
    phases["first_completed_frame_s"] = phases["initial_draw_s"] + phases["initial_capture_s"]
    save("initial", first)
    controller = getattr(canvas, "_controller", None)  # Diagnostics only.
    bridge_timings = dict(getattr(controller, "timings", {}))
    initial_routes = getattr(controller, "route_report", None)

    def view(index: int) -> Any:
        inset = 0.04 * (1 + index % 5)

        def apply() -> None:
            ax.set_xlim(inset, 1 - inset)
            ax.set_ylim(inset / 2, 1 - inset / 2)

        return apply

    def data(values: tuple[Any, ...], index: int) -> Any:
        def apply() -> None:
            if kind == "scatter":
                artist.set_offsets(values[0])
                artist.set_facecolor(values[1])
                artist.set_sizes(values[2])
            else:
                artist.set_data(values[0])
                artist.set_clim(0, 1 + 0.02 * (index + 1))

        return apply

    retained_epoch = getattr(canvas, "render_epoch", None)
    retained_diagnostics = tuple(getattr(canvas, "diagnostics", ()))

    # One recorded but unsummarized warm-up precedes each series.
    warmup = {"source_view_update_s": timed_frame(view(4))[0]}
    stats_start = stats()
    source_view_update = []
    previous = first
    for index in range(args.samples):
        elapsed, previous = timed_frame(view(index))
        source_view_update.append(elapsed)
    stats_navigated = stats()
    navigated = previous
    save("source_view_update", navigated)

    update = []
    updated = navigated
    stats_before_update = stats_navigated
    for index in range(-1, args.samples):
        # New data is prepared outside the timer.
        if kind == "scatter":
            values: tuple[Any, ...] = scatter_data(rng, size)
        else:
            values = (rng.random((size, size), dtype=np.float32),)
        elapsed, updated = timed_frame(data(values, index))
        if index < 0:
            warmup["data_update_s"] = elapsed
            stats_before_update = stats()
        else:
            update.append(elapsed)
    stats_updated = stats()
    save("data-update", updated)

    final_controller = getattr(canvas, "_controller", None)
    routes = getattr(canvas, "route_report", getattr(final_controller, "route_report", None))
    routes = None if routes is None else [dict(row) for row in routes]
    source_view_update_delta = delta(stats_start, stats_navigated)
    update_delta = delta(stats_before_update, stats_updated)
    counters = counter_check(kind, source_view_update_delta, update_delta, args.data_counter)
    final_epoch = getattr(canvas, "render_epoch", None)
    checks = {
        "retained_epoch_unchanged": final_epoch == retained_epoch,
        "diagnostics_unchanged": tuple(getattr(canvas, "diagnostics", ())) == retained_diagnostics,
        "source_view_update_changed_pixels": not np.array_equal(pixels(first), pixels(navigated)),
        "data_update_changed_pixels": not np.array_equal(pixels(navigated), pixels(updated)),
        "data_counters": counters,
    }
    height, width = pixels(first).shape[:2]
    result = {
        "strategy": strategy,
        "backend": matplotlib.get_backend(),
        "workload": workload,
        "seed": SEED,
        "view_update_method": "source set_xlim/set_ylim followed by canvas.draw; not native navigation",
        "render_epoch": {"initial": retained_epoch, "final": final_epoch},
        "diagnostics": list(getattr(canvas, "diagnostics", ())),
        "png_size": [width, height],
        "phases": phases,
        "bridge_construction_timings": bridge_timings,
        "warmup": warmup,
        "samples_s": {"source_view_update": source_view_update, "data_update": update},
        "median_s": {
            "source_view_update": median(source_view_update),
            "data_update": median(update),
        },
        "update_stats": {
            "source_view_update": {"before": stats_start, "after": stats_navigated},
            "data_update": {"before": stats_before_update, "after": stats_updated},
            "source_view_update_delta": source_view_update_delta,
            "data_update_delta": update_delta,
        },
        "checks": checks,
        "route_report": {
            "initial": None if initial_routes is None else [dict(row) for row in initial_routes],
            "final": routes,
        },
        "cpu_routed_artists": (
            None if routes is None else [row for row in routes if row.get("route") == "cpu"]
        ),
        "runtime": environment_report(),
    }
    result["passed"] = bool(
        checks["retained_epoch_unchanged"]
        and checks["diagnostics_unchanged"]
        and checks["source_view_update_changed_pixels"]
        and checks["data_update_changed_pixels"]
        and counters["status"] != "fail"
    )
    plt.close(fig)
    return result


def run_child(args: argparse.Namespace, strategy: str, workload: str, folder: Path) -> Any:
    folder.mkdir(parents=True)
    command = [
        args.python,
        str(Path(__file__).resolve()),
        "--child",
        "--strategy",
        strategy,
        "--workload",
        workload,
        "--samples",
        str(args.samples),
        "--output",
        str(folder),
    ]
    for name in args.data_counter:
        command += ["--data-counter", name]
    environment = {key: value for key, value in os.environ.items() if key != "MPLBACKEND"}
    failure = None
    before = perf_counter()
    with (folder / "stdout.log").open("w") as out, (folder / "stderr.log").open("w") as err:
        try:
            code = subprocess.run(
                command, env=environment, stdout=out, stderr=err, timeout=args.timeout
            ).returncode
            if code:
                failure = f"exit code {code}"
        except subprocess.TimeoutExpired:
            failure = f"timeout after {args.timeout} s"
    wall = perf_counter() - before
    result_path = folder / "result.json"
    if failure is None and not result_path.exists():
        failure = "child wrote no result"
    if failure is None:
        row = json.loads(result_path.read_text())
    else:
        row = {"strategy": strategy, "workload": workload, "passed": False, "failure": failure}
    row["process_wall_s"] = wall
    row["directory"] = str(folder.relative_to(args.output))
    return row


def summary_line(row: dict[str, Any]) -> str:
    label = f"{row['strategy']:8} {row['workload']:13} {row['directory']}"
    if "failure" in row:
        return f"{label}  FAILED: {row['failure']} (see stderr.log)"
    cpu = row["cpu_routed_artists"]
    if row["strategy"] == "agg":
        route = "all CPU"
    elif cpu is None:
        route = "routes not reported"
    else:
        route = f"{len(cpu)} CPU-routed artists"
    return (
        f"{label}  first {row['phases']['first_completed_frame_s']:.3f} s"
        f"  source_view_update {row['median_s']['source_view_update']:.3f} s"
        f"  data {row['median_s']['data_update']:.3f} s"
        f"  counters {row['checks']['data_counters']['status']}  {route}"
        f"  {'ok' if row['passed'] else 'CHECK FAILED'}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--strategy", nargs="+", choices=tuple(BACKENDS), default=["agg"])
    parser.add_argument(
        "--workload", nargs="+", choices=tuple(WORKLOADS), default=["scatter-100k", "image-256"]
    )
    parser.add_argument("--samples", type=int, default=5, help="warm samples per series")
    parser.add_argument("--repeat", type=int, default=1, help="fresh processes per combination")
    parser.add_argument("--timeout", type=float, default=300, help="seconds per child process")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--output", type=Path, required=True, help="new or empty directory")
    parser.add_argument(
        "--data-counter",
        action="append",
        default=[],
        help="update_stats key counting data updates for the selected workload kind",
    )
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.samples < 1 or args.repeat < 1 or not args.timeout > 0:
        parser.error("samples, repeat and timeout must be positive")
    if args.child:
        result = child(args)
        (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        return
    if args.output.exists() and any(args.output.iterdir()):
        parser.error("output directory is not empty; preserve earlier measurements")
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "scope": (
            "Fresh process per run; OS/driver/font disk caches not flushed. Warm samples are "
            "setters, canvas.draw() and completed PNG readback. No GPU-only or "
            "physical-presentation claim."
        ),
        "runs": [],
    }
    for workload in args.workload:
        for strategy in args.strategy:
            for repeat in range(args.repeat):
                folder = args.output / f"{workload}-{strategy}-{repeat}"
                row = run_child(args, strategy, workload, folder)
                report["runs"].append(row)
                # Rewritten after every run so an interrupted series keeps its results.
                (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
                print(summary_line(row), flush=True)
    print(f"Report: {args.output / 'report.json'}")
    if not all(row["passed"] for row in report["runs"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
