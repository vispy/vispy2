"""Measure fresh-process bridge startup stages without imposing timing thresholds.

Each sample starts a new Python process. Native samples acquire the supplied
shared GPU lock independently. OS, driver and font disk caches are not flushed.
First content means a completed offscreen capture, not physical presentation.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from typing import Any


def sample(args: argparse.Namespace) -> dict[str, Any]:
    start = perf_counter()
    stages: dict[str, float] = {}
    before = perf_counter()
    import numpy as np

    stages["numpy_import_s"] = perf_counter() - before
    before = perf_counter()
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    stages["matplotlib_import_s"] = perf_counter() - before
    before = perf_counter()
    figure = Figure(figsize=(6, 4), dpi=100, layout=args.layout)
    axes = figure.subplots()
    if args.case == "scatter":
        x = np.linspace(0, 10, args.points)
        axes.scatter(x, np.sin(x), s=8, edgecolors="none")
    else:
        axes.imshow(
            np.arange(512 * 512, dtype=float).reshape(512, 512),
            interpolation="nearest",
            origin="upper",
            aspect="auto",
        )
    axes.set_title(f"Startup: {args.case}")
    axes.set_xlabel("Position")
    axes.set_ylabel("Response")
    stages["source_setup_s"] = perf_counter() - before
    warm = []
    bridge_timings: dict[str, float] = {}
    startup_report: dict[str, Any] = {}
    route_report: Any = []
    if args.backend == "agg":
        before = perf_counter()
        canvas = FigureCanvasAgg(figure)
        canvas.draw()
        np.asarray(canvas.buffer_rgba()).copy()
        stages["agg_first_draw_and_buffer_s"] = perf_counter() - before
        first = perf_counter() - start
        for limits in ((1, 9), (2, 8), (3, 7)):
            before = perf_counter()
            axes.set_xlim(limits)
            canvas.draw()
            np.asarray(canvas.buffer_rgba()).copy()
            warm.append(perf_counter() - before)
    else:
        before = perf_counter()
        import gsp
        from gsp import FrameReason

        stages["gsp_import_s"] = perf_counter() - before
        before = perf_counter()
        from vispy2.mpl_bridge import bridge_figure

        stages["vispy2_bridge_import_s"] = perf_counter() - before
        from dataclasses import replace
        import inspect

        options: dict[str, Any] = {}
        if "fast_layout" in inspect.signature(bridge_figure).parameters:
            options["fast_layout"] = args.strategy == "fast"
        elif args.strategy == "fast":
            raise RuntimeError(
                "candidate has no fast_layout API; cannot claim optimized measurement"
            )
        before = perf_counter()
        session = gsp.open_session(args.backend)
        stages["session_open_s"] = perf_counter() - before
        with session:
            before = perf_counter()
            bridge = bridge_figure(figure, **options)
            stages["bridge_construction_s"] = perf_counter() - before
            with bridge:
                assert bridge.scene.visuals, "positive control: no typed data was emitted"
                before = perf_counter()
                result = bridge.render(session)
                stages["session_render_and_subscribe_s"] = perf_counter() - before

                def capture() -> None:
                    if args.backend == "datoviz":
                        assert result.capture_png_bytes()
                    else:
                        result.figure.canvas.draw()
                        np.asarray(result.figure.canvas.buffer_rgba()).copy()

                before = perf_counter()
                capture()
                stages["first_capture_s"] = perf_counter() - before
                first = perf_counter() - start
                for revision, limits in enumerate(((1, 9), (2, 8), (3, 7))):
                    before = perf_counter()
                    session.refresh_frame(
                        expected_revision=revision,
                        source_generation=0,
                        views2d=(replace(bridge.scene.views2d[0], x_range=limits),),
                        reason=FrameReason.NAVIGATION,
                    )
                    capture()
                    warm.append(perf_counter() - before)
                bridge_timings = dict(bridge.timings)
                startup_report = getattr(bridge, "startup_report", {"strategy": "legacy_full_agg"})
                if args.strategy == "fast" and startup_report["strategy"] != "layout_only":
                    raise RuntimeError(f"fast fixture fell back to full drawing: {startup_report}")
                route_report = bridge.route_report
    assert 0 < sum(stages.values()) <= first + 0.001
    return {
        "backend": args.backend,
        "strategy": args.strategy,
        "case": args.case,
        "points": args.points if args.case == "scatter" else None,
        "layout": args.layout,
        "first_completed_capture_s": first,
        "stages": stages,
        "unattributed_before_first_capture_s": first - sum(stages.values()),
        "bridge_timings": bridge_timings,
        "startup_report": startup_report,
        "routes": route_report,
        "warm_updates_with_capture_s": warm,
        "python": sys.version,
        "prefix": sys.prefix,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("agg", "matplotlib", "datoviz"), required=True)
    parser.add_argument("--strategy", choices=("full", "fast"), default="full")
    parser.add_argument("--case", choices=("scatter", "image"), default="scatter")
    parser.add_argument("--layout", choices=("tight", "constrained"))
    parser.add_argument("--points", type=int, default=100_000)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--gpu-lock", type=Path)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.points <= 0 or args.repeat <= 0:
        parser.error("points and repeat must be positive")
    if args.child:
        print(json.dumps(sample(args)))
        return
    if args.output is None:
        parser.error("--output is required")
    if args.backend == "datoviz" and args.gpu_lock is None:
        parser.error("native samples require an explicit shared --gpu-lock")
    if args.output.exists():
        parser.error("output already exists; preserve earlier measurements")
    runs = []
    for repeat in range(args.repeat):
        command = [
            args.python,
            str(Path(__file__).resolve()),
            "--child",
            "--backend",
            args.backend,
            "--strategy",
            args.strategy,
            "--case",
            args.case,
            "--points",
            str(args.points),
        ]
        if args.layout is not None:
            command.extend(("--layout", args.layout))
        if args.backend == "datoviz":
            command = ["flock", "-w", "30", str(args.gpu_lock), *command]
        environment = dict(os.environ, MPLBACKEND="Agg", GSP_DATOVIZ_SOURCE="none")
        environment.pop("PYTHONPATH", None)
        started = perf_counter()
        completed = subprocess.run(
            command, env=environment, capture_output=True, text=True, timeout=120, check=True
        )
        row = json.loads(completed.stdout.strip().splitlines()[-1])
        row["repeat"] = repeat
        row["process_wall_including_gpu_lease_and_teardown_s"] = perf_counter() - started
        stderr_path = args.output.with_name(f"{args.output.stem}-{repeat}.stderr")
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        stderr_path.write_text(completed.stderr)
        row["runtime_stderr_file"] = stderr_path.name
        runs.append(row)
    report = {
        "scope": (
            "Fresh process and renderer per run; OS/driver/font disk caches not flushed. "
            "Native first content/warm updates include waited PNG readback. "
            "Stage clock starts in child after Python startup and harness stdlib imports. "
            "No physical-presentation or GPU-only timing claim."
        ),
        "runs": runs,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
