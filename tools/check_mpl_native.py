"""Real X11 acceptance for the one-line pyplot entry point, using installed wheels.

Run under isolated Xvfb with --gpu-lock. Instrumentation may inspect native test
handles; the product backend uses only public GSP sessions. Each case exercises
continuous motion, final release, wheel, resize, post-resize drag and WM close.
"""

from __future__ import annotations

import argparse
import ctypes as C
import fcntl
import gc
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import weakref

try:
    from .check_mpl_semantic import (
        XInput,
        find_window,
        geometry,
        inject,
        navigation_state,
        observe,
        panel_checks,
    )
except ImportError:
    from check_mpl_semantic import (
        XInput,
        find_window,
        geometry,
        inject,
        navigation_state,
        observe,
        panel_checks,
    )

ROOT = Path(__file__).resolve().parents[1]


def multi_window(plt):
    """Native WM close of one manager must not close another manager's app."""
    import re

    figures = []
    for number in range(2):
        figure, axes = plt.subplots()
        axes.scatter([0, 1], [number, number + 1], edgecolors="none")
        axes.set_title(f"Native window {number + 1}")
        figures.append(figure)
    plt.show(block=False)
    for _ in range(4):
        figures[0].canvas.flush_events()
    tree = subprocess.check_output(["xwininfo", "-root", "-tree"], text=True)
    windows = []
    for line in tree.splitlines():
        if '"GSP Datoviz review"' not in line:
            continue
        window = int(line.split()[0], 16)
        pid = subprocess.check_output(["xprop", "-id", hex(window), "_NET_WM_PID"], text=True)
        if re.search(r"= " + str(os.getpid()) + r"\b", pid):
            windows.append(window)
    assert len(windows) == 2, windows
    input = XInput()
    try:
        input.close_window(sorted(windows)[0])
    finally:
        input.close()
    deadline = time.monotonic() + 3
    while len(plt.get_fignums()) > 1:
        assert time.monotonic() < deadline, "WM close did not retire one native manager"
        figures[-1].canvas.flush_events()
    assert len(plt.get_fignums()) == 1, "closing one native window closed both"
    survivor = next(f for f in figures if not f.canvas._closed)
    before = survivor.canvas.capture_png_bytes()
    survivor.axes[0].collections[0].set_offsets([[0, 2], [1, 1]])
    survivor.canvas.draw()
    survivor.canvas.flush_events()
    assert not survivor.canvas._closed
    assert survivor.canvas.capture_png_bytes() != before
    plt.close("all")
    assert not plt.get_fignums()
    return {"native_close_one": True, "other_window_updates": True, "close_all": True}


def painter_order(plt, output):
    """Check real mixed-family occlusion, independently of compiler ordering."""
    from io import BytesIO
    from PIL import Image

    checks = {}
    for point_order, expected in ((3, (0, 0, 255)), (5, (0, 204, 0))):
        figure, axes = plt.subplots()
        axes.plot([0, 1], [0.5, 0.5], color="#ff0000", linewidth=12, zorder=2)
        axes.scatter([0.5], [0.5], color="#00cc00", s=600, edgecolors="none", zorder=point_order)
        axes.plot([0, 1], [0.5, 0.5], color="#0000ff", linewidth=12, zorder=4)
        axes.set(xlim=(0, 1), ylim=(0, 1))
        plt.show(block=False)
        canvas = figure.canvas
        renderer = canvas._session._scene_renderers[canvas._compiled.scene.id][1]
        rect = next(iter(renderer.live_navigations.values())).panel_rect
        image = Image.open(BytesIO(canvas.capture_png_bytes())).convert("RGB")
        color = image.getpixel(
            (round(rect.x + 0.5 * rect.width), round(image.height - rect.y - 0.5 * rect.height))
        )
        image.save(output / f"painter-z{point_order}.png")
        print(
            f"painter point order {point_order}: {color}, expected {expected}, rect {rect}, image {image.size}",
            flush=True,
        )
        checks[f"painter_point_z{point_order}"] = color == expected
        plt.close(figure)
    return checks


def authored_updates(figure, canvas, session, renderer):
    """Exercise the explicit authoring path before poisoning runtime operations."""
    from dataclasses import replace
    import numpy as np
    from vispy2.mpl_bridge import SemanticImportError

    axes = figure.axes[0]
    authored_x = tuple(axes.get_xlim())
    scene = canvas._compiled.scene
    shifted = replace(scene.views2d[0], x_range=tuple(x + 0.7 for x in authored_x))
    session.update_scene_2d(
        replace(scene, views2d=(shifted, *scene.views2d[1:])),
        expected_revision=session.scene_revision(scene.id),
        scene_id=scene.id,
    )
    native_before = canvas.native_views
    before_png = canvas.capture_png_bytes()
    point = axes.collections[0]
    offsets = np.asarray(point.get_offsets()).copy()
    offsets[:, 1] += 0.15
    point.set_offsets(offsets)
    image = figure.axes[1].images[0]
    image.set_data(-np.asarray(image.get_array()))
    for line in axes.lines:
        line.set_ydata(np.asarray(line.get_ydata()) + 0.15)
    previous_compile = canvas.compile_count
    for _ in range(8):
        canvas.draw_idle()
    canvas.flush_events()
    checks = {
        "coalesced": canvas.compile_count == previous_compile + 1,
        "pan_preserved": canvas.native_views == native_before,
        "source_limits_stay_authored": tuple(axes.get_xlim()) == authored_x,
        "changed_pixels": canvas.capture_png_bytes() != before_png,
        "renderer_retained": session._scene_renderers[scene.id][1] is renderer,
    }
    if axes.lines:
        previous_scene = session._scene_renderers[scene.id][0]
        old_handles = dict(renderer.visuals)
        before_line = canvas.capture_png_bytes()
        axes.lines[0].set_ydata(np.asarray(axes.lines[0].get_ydata()) + 0.2)
        axes.lines[0].set_color("#8b36c8")
        axes.lines[0].set_linewidth(4)
        canvas.draw()
        checks["path_only_changed_pixels"] = canvas.capture_png_bytes() != before_line
        checks["path_handles_retained"] = all(
            renderer.visuals[key] is value for key, value in old_handles.items()
        )
        from gsp.protocol import PathVisual

        unchanged = {v.id: v for v in previous_scene.visuals if not isinstance(v, PathVisual)}
        checks["path_update_reuses_other_visuals"] = all(
            v is unchanged[v.id]
            for v in session._scene_renderers[scene.id][0].visuals
            if v.id in unchanged
        )
    # Same-value source setters must reset the native pan, not be mistaken for
    # an unchanged source snapshot. Restore the pan afterward to test explicit sync.
    axes.set_xlim(authored_x)
    canvas.draw()
    checks["same_value_limit_override"] = canvas.native_views[0].x_range == authored_x
    current = canvas._compiled.scene
    session.update_scene_2d(
        replace(current, views2d=(shifted, *current.views2d[1:])),
        expected_revision=session.scene_revision(scene.id),
        scene_id=scene.id,
    )
    canvas.sync_native_limits()
    checks["explicit_sync"] = tuple(axes.get_xlim()) == shifted.x_range
    axes.set_xlim(authored_x)
    canvas.draw()
    checks["authored_limit_override"] = canvas.native_views[0].x_range == authored_x
    before_invalid = canvas.capture_png_bytes()
    line = axes.plot([0, 1], [0, 1], linestyle="--")[0]
    try:
        canvas.draw()
    except ValueError as exc:
        if "retained 2D update cannot change attachments" not in str(exc):
            raise
        checks["topology_rejected"] = True
    else:
        checks["topology_rejected"] = False
    line.remove()
    line = axes.plot([0, 1], [0, 1], marker="o", drawstyle="steps-post")[0]
    try:
        canvas.draw()
    except SemanticImportError:
        checks["unsupported_rejected"] = True
    else:
        checks["unsupported_rejected"] = False
    checks["last_scene_preserved"] = (
        not session._closed and session.capture(scene_id=scene.id) == before_invalid
    )
    line.remove()
    canvas.draw()
    assert all(checks.values()), checks
    return checks


def run(args):
    import vispy2

    vispy2.use_matplotlib_backend(line_rendering=args.line_rendering)
    import matplotlib.pyplot as plt
    import numpy as np

    sys.path.insert(0, str(ROOT / "examples"))
    from matplotlib_native import make_figure

    multi_checks = multi_window(plt)
    if args.lines:
        multi_checks.update(painter_order(plt, args.output))
    figure = make_figure(plt, points=args.points, image_side=args.image_side)
    if args.lines:
        x = np.linspace(0, 10, args.points)
        figure.axes[0].plot(x, 0.6 * np.cos(x), color="#d45436", linewidth=2, zorder=3)
        y = 0.8 * np.sin(x)
        y[(x > 4) & (x < 5)] = np.nan
        figure.axes[0].plot(x, y, color="#26a269", linewidth=3, zorder=4)
    if args.colored_points:
        t = np.linspace(0, 1, args.points)
        figure.axes[0].collections[0].set_facecolors(
            np.column_stack((t, 1 - t, np.full(len(t), 0.4), np.ones(len(t))))
        )
    if args.inverted:
        figure.axes[0].invert_xaxis()
        figure.axes[0].invert_yaxis()
    canvas = figure.canvas
    reference = weakref.ref(figure)
    start = time.perf_counter()
    plt.show(block=False)
    startup = time.perf_counter() - start
    for _ in range(4):
        canvas.flush_events()
    session = canvas._session  # qualification instrumentation only
    renderer = session._scene_renderers[canvas._compiled.scene.id][1]
    native = renderer.dvz
    native_library = str(native.dvz._name) if hasattr(native, "dvz") else None
    if native_library is None:
        import datoviz._ctypes as ct

        native_library = str(ct.dvz._name)
    assert not session._frame_coordinators
    window = find_window()
    geo = geometry(window)

    startup_compile_s = canvas.compile_seconds
    authored_checks = authored_updates(figure, canvas, session, renderer)
    initial = navigation_state(renderer)
    (args.output / "initial.png").write_bytes(canvas.capture_png_bytes())
    counts = {}
    originals = {}
    for name in (
        "dvz_visual_set_data",
        "dvz_visual_set_data_many",
        "dvz_sampled_field_set_data",
        "dvz_path_set_subpaths",
    ):
        if not hasattr(native, name):
            continue
        originals[name] = getattr(native, name)

        def counted(*a, _name=name, **kw):
            counts[_name] = counts.get(_name, 0) + 1
            return originals[_name](*a, **kw)

        setattr(native, name, counted)
    rows = []
    timing_rows = []
    old_run = native.dvz_app_run
    native_canvas = native.dvz_view_canvas(renderer.live_view)

    def app_run(*a):
        result = old_run(*a)
        rows.append({"t": time.perf_counter(), "state": navigation_state(renderer)})
        count = C.c_size_t()
        timings = native.dvz_canvas_timings(native_canvas, C.byref(count))
        if timings:
            timing_rows.extend(
                {name: getattr(timings[i], name) for name, _ in timings[i]._fields_}
                for i in range(count.value)
            )
        return result

    native.dvz_app_run = app_run
    blocked = []

    def forbidden(*a, **kw):
        blocked.append(time.perf_counter())
        raise AssertionError("Matplotlib operation during native interaction")

    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    from matplotlib.axes import Axes
    from matplotlib.axis import Axis
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.ticker import AutoLocator, ScalarFormatter

    patches = []
    for owner, names in (
        (Figure, ("draw", "draw_without_rendering", "set_size_inches", "get_layout_engine")),
        (FigureCanvasAgg, ("draw",)),
        (Line2D, ("get_xydata", "get_path")),
        (Axes, ("set_xlim", "set_ylim", "get_xlim", "get_ylim", "get_position")),
        (Axis, ("get_major_locator", "get_major_formatter")),
        (AutoLocator, ("__call__", "tick_values")),
        (ScalarFormatter, ("__call__", "set_locs")),
    ):
        for name in names:
            patches.append((owner, name, getattr(owner, name)))
            setattr(owner, name, forbidden)
    rect = initial[0]["rect"]
    cx = round(geo["x"] + rect[0] + 0.4 * rect[2])
    cy = round(geo["y"] + rect[1] + 0.6 * rect[3])
    command = [sys.executable, str(Path(__file__).resolve()), "--output", str(args.output)]
    emitter = subprocess.Popen(
        command
        + [
            "--inject",
            str(window),
            str(cx),
            str(cy),
            "--rate",
            str(args.rate),
            "--duration",
            str(args.duration),
        ]
    )
    observer = subprocess.Popen(command + ["--window", str(window)])
    start = time.perf_counter()
    compile_before = canvas.compile_count
    try:
        plt.show(block=True)
    finally:
        wall = time.perf_counter() - start
        emitter.wait(timeout=10)
        (args.output / "observer.stop").touch()
        observer.wait(timeout=5)
        native.dvz_app_run = old_run
        for name, value in originals.items():
            setattr(native, name, value)
        for owner, name, value in patches:
            setattr(owner, name, value)
    assert emitter.returncode == observer.returncode == 0
    injection = json.loads((args.output / "injection.json").read_text())
    samples = json.loads((args.output / "window-samples.json").read_text())
    during = [s for s in samples if injection["start"] <= s["t"] <= injection["release"]]
    changes = sum(a["hash"] != b["hash"] for a, b in zip(during, during[1:]))

    def at(t):
        return next((r["state"] for r in reversed(rows) if r["t"] <= t), initial)

    dragged = at(injection["wheel"] - 0.1)
    zoomed = at(injection["resize"] - 0.1)
    before_post = at(injection["post_resize_release"] - 0.15)
    after_post = at(injection["close"] - 0.1)
    before = np.asarray([initial[0]["x"], initial[0]["y"]])
    expected = before.copy()
    if args.rate:
        expected[0] -= 80 / rect[2] * np.ptp(before[0]) * np.sign(before[0, 1] - before[0, 0])
        expected[1] += 20 / rect[3] * (before[1, 1] - before[1, 0])
    actual = np.asarray([dragged[0]["x"], dragged[0]["y"]])
    tolerance = np.abs(np.diff(before, axis=1)).ravel() / np.array(rect[2:]) * 1.2
    endpoint = bool(np.all(np.max(abs(actual - expected), axis=1) <= tolerance + 1e-6))
    post_before = np.asarray([before_post[0]["x"], before_post[0]["y"]])
    post_expected = post_before.copy()
    post_rect = before_post[0]["rect"]
    post_expected[0] += 40 / post_rect[2] * (post_before[0, 1] - post_before[0, 0])
    post_expected[1] += 18 / post_rect[3] * (post_before[1, 1] - post_before[1, 0])
    post_actual = np.asarray([after_post[0]["x"], after_post[0]["y"]])
    post_tolerance = np.abs(np.diff(post_before, axis=1)).ravel() / np.array(post_rect[2:]) * 1.2
    post_ok = bool(
        np.all(np.max(abs(post_actual - post_expected), axis=1) <= post_tolerance + 1e-6)
    )
    checks = {
        "endpoint": endpoint,
        "wheel": abs(np.diff(zoomed[0]["x"])[0]) < abs(np.diff(dragged[0]["x"])[0]),
        **panel_checks(initial, rows, injection),
        "resize": post_rect[2] > rect[2] and post_rect[3] > rect[3],
        "post_resize_endpoint": post_ok,
        "native_close": canvas._closed and session._closed and not plt.get_fignums(),
        "no_matplotlib_calls": not blocked,
        "no_compiles_during_input": canvas.compile_count == compile_before,
        "no_data_uploads": not any(counts.values()),
        "observed_progress": args.rate == 0 or changes > 0,
    }
    report = {
        "checks": {k: bool(v) for k, v in checks.items()},
        "authored_checks": authored_checks,
        "multi_window_checks": multi_checks,
        "startup_compile_s": startup_compile_s,
        "rows": rows,
        "startup_s": startup,
        "compile_s": canvas.compile_seconds,
        "compile_count": canvas.compile_count,
        "wall_s": wall,
        "counts": counts,
        "blocked_mpl_calls": blocked,
        "window_changes_during_motion": changes,
        "expected": expected.tolist(),
        "actual": actual.tolist(),
        "post_expected": post_expected.tolist(),
        "post_actual": post_actual.tolist(),
        "native_frames": list({r["frame_id"]: r for r in timing_rows}.values()),
        "native_library": native_library,
        "native_sha256": hashlib.sha256(Path(native_library).read_bytes()).hexdigest(),
        "points": args.points,
        "colored_points": args.colored_points,
        "lines": args.lines,
        "line_rendering": args.line_rendering,
        "image_side": args.image_side,
        "inverted": args.inverted,
        "python": sys.executable,
    }
    del canvas, figure
    gc.collect()
    report["source_collected_after_close"] = reference() is None
    report["checks"]["source_collected_after_close"] = report["source_collected_after_close"]
    (args.output / "trace.json").write_text(json.dumps(report, indent=2) + "\n")
    for group in ("checks", "authored_checks", "multi_window_checks"):
        assert all(report[group].values()), (group, report[group])
    print(json.dumps({k: v for k, v in report.items() if k not in ("rows", "native_frames")}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--gpu-lock", type=Path)
    p.add_argument("--rate", type=int, choices=(0, 15, 60, 120), default=120)
    p.add_argument("--duration", type=float, default=1.2)
    p.add_argument("--line-rendering", choices=("stroked", "auto", "envelope"), default="stroked")
    p.add_argument("--points", type=int, default=200)
    p.add_argument("--image-side", type=int, default=128)
    p.add_argument("--inverted", action="store_true")
    p.add_argument("--colored-points", action="store_true")
    p.add_argument(
        "--lines",
        action="store_true",
        help="Qualify mixed solid paths/scatter and authored path values",
    )
    p.add_argument("--inject", nargs=3, type=int)
    p.add_argument("--window", type=int)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.inject:
        inject(args)
    elif args.window:
        observe(args)
    else:
        if not args.gpu_lock or not os.environ.get("DISPLAY"):
            p.error("run under isolated Xvfb with --gpu-lock")
        (args.output / "observer.stop").unlink(missing_ok=True)
        with args.gpu_lock.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(args)


if __name__ == "__main__":
    main()
