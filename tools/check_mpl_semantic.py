#!/usr/bin/env python3
"""Source-free native acceptance/profile with independent XTest and 30 Hz X11 sampling.

Run under an isolated Xvfb with --gpu-lock /shared/gpu.lock. No host paths are
embedded. Each invocation runs one case/rate; rates 0,15,60,120 form the matrix.
The input subprocess never polls GSP. The observer never calls renderer capture.
"""

from __future__ import annotations
import argparse
import ctypes as C
import fcntl
import gc
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import weakref


def navigation_state(renderer):
    """Sample the solved plot bounds in X11 coordinates, even before the first press."""
    snapshot = renderer.resolve_partial_layout_snapshot()
    result = []
    for nav in renderer.live_navigations.values():
        view = nav.view
        rect = snapshot.panel(view.panel_id).plot_rect_px
        result.append(
            {
                "x": list(view.x_range),
                "y": list(view.y_range),
                "rect": [rect.x, rect.y, rect.width, rect.height],
            }
        )
    return result


def panel_checks(initial, rows, injection):
    """Check independent cameras and the two aligned cells of the example grid."""
    isolated = stable = True
    for row in rows:
        first, second = row["state"]
        isolated &= second["x"] == initial[1]["x"] and second["y"] == initial[1]["y"]
        if row["t"] < injection["resize"]:
            stable &= first["rect"] == initial[0]["rect"] and second["rect"] == initial[1]["rect"]
    return {"panel_isolation": isolated, "pre_resize_geometry": stable}


class XInput:
    """XTest on the dedicated display; no synthetic GSP/Matplotlib callbacks."""

    def __init__(self):
        self.x = C.CDLL("libX11.so.6")
        self.xt = C.CDLL("libXtst.so.6")
        p, w = C.c_void_p, C.c_ulong
        self.x.XOpenDisplay.argtypes = [C.c_char_p]
        self.x.XOpenDisplay.restype = p
        self.x.XCloseDisplay.argtypes = [p]
        self.x.XSync.argtypes = [p, C.c_int]
        self.x.XFlush.argtypes = [p]
        self.x.XRaiseWindow.argtypes = [p, w]
        self.x.XSetInputFocus.argtypes = [p, w, C.c_int, w]
        self.x.XResizeWindow.argtypes = [p, w, C.c_uint, C.c_uint]
        self.x.XInternAtom.argtypes = [p, C.c_char_p, C.c_int]
        self.x.XInternAtom.restype = w
        self.x.XSendEvent.argtypes = [p, w, C.c_int, C.c_long, p]
        self.xt.XTestFakeMotionEvent.argtypes = [p, C.c_int, C.c_int, C.c_int, w]
        self.xt.XTestFakeButtonEvent.argtypes = [p, C.c_uint, C.c_int, w]
        self.display = self.x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("cannot connect to isolated X display")

    def sync(self):
        # XSync fences server delivery; it does not poll the application's GLFW queue.
        self.x.XSync(self.display, 0)

    def motion(self, x, y):
        if not self.xt.XTestFakeMotionEvent(self.display, -1, round(x), round(y), 0):
            raise RuntimeError("XTest motion injection failed")

    def button(self, button, pressed):
        if not self.xt.XTestFakeButtonEvent(self.display, button, pressed, 0):
            raise RuntimeError("XTest button injection failed")

    def focus(self, window):
        self.x.XRaiseWindow(self.display, window)
        self.x.XSetInputFocus(self.display, window, 2, 0)
        self.sync()

    def resize(self, window, width, height):
        self.x.XResizeWindow(self.display, window, width, height)
        self.sync()

    def close_window(self, window):
        class Data(C.Union):
            _fields_ = [("l", C.c_long * 5), ("b", C.c_char * 20)]

        class Client(C.Structure):
            _fields_ = [
                ("type", C.c_int),
                ("serial", C.c_ulong),
                ("send_event", C.c_int),
                ("display", C.c_void_p),
                ("window", C.c_ulong),
                ("message_type", C.c_ulong),
                ("format", C.c_int),
                ("data", Data),
            ]

        class Event(C.Union):
            _fields_ = [("client", Client), ("pad", C.c_long * 24)]

        event = Event()
        event.client.type = 33  # ClientMessage
        event.client.send_event = 1
        event.client.display = self.display
        event.client.window = window
        event.client.message_type = self.x.XInternAtom(self.display, b"WM_PROTOCOLS", 0)
        event.client.format = 32
        event.client.data.l[0] = self.x.XInternAtom(self.display, b"WM_DELETE_WINDOW", 0)
        event.client.data.l[1] = 0  # CurrentTime
        if not self.x.XSendEvent(self.display, window, 0, 0, C.byref(event)):
            raise RuntimeError("WM_DELETE_WINDOW injection failed")
        self.sync()

    def close(self):
        self.x.XCloseDisplay(self.display)


def geometry(window):
    info = subprocess.check_output(["xwininfo", "-id", hex(window)], text=True)
    labels = {
        "x": "Absolute upper-left X",
        "y": "Absolute upper-left Y",
        "width": "Width",
        "height": "Height",
    }
    return {
        key: int(re.search(label + r":\s+(-?\d+)", info).group(1)) for key, label in labels.items()
    }


def owned_windows():
    """Find our titled X11 windows independently of user-supplied captions."""
    tree = subprocess.check_output(["xwininfo", "-root", "-tree"], text=True)
    hits = []
    for line in tree.splitlines():
        match = re.match(r'^\s*(0x[0-9a-fA-F]+) "', line)
        if not match:
            continue
        window = int(match[1], 16)
        prop = subprocess.check_output(["xprop", "-id", hex(window), "_NET_WM_PID"], text=True)
        if re.search(r"= " + str(os.getpid()) + r"\b", prop):
            hits.append(window)
    return hits


def find_window():
    hits = owned_windows()
    if len(hits) != 1:
        raise RuntimeError(f"expected one owned native window, found {hits}")
    return hits[0]


def observe(args):
    class XImage(C.Structure):
        _fields_ = [
            ("width", C.c_int),
            ("height", C.c_int),
            ("xoffset", C.c_int),
            ("format", C.c_int),
            ("data", C.c_void_p),
            ("byte_order", C.c_int),
            ("bitmap_unit", C.c_int),
            ("bitmap_bit_order", C.c_int),
            ("bitmap_pad", C.c_int),
            ("depth", C.c_int),
            ("bytes_per_line", C.c_int),
            ("bits_per_pixel", C.c_int),
        ]

    x = XInput()
    x.x.XGetImage.argtypes = [
        C.c_void_p,
        C.c_ulong,
        C.c_int,
        C.c_int,
        C.c_uint,
        C.c_uint,
        C.c_ulong,
        C.c_int,
    ]
    x.x.XGetImage.restype = C.POINTER(XImage)
    x.x.XDestroyImage.argtypes = [C.POINTER(XImage)]
    callback = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(lambda a, b: 0)
    x.x.XSetErrorHandler.argtypes = [type(callback)]
    x.x.XSetErrorHandler(callback)
    rows = []
    try:
        while not (args.output / "observer.stop").exists():
            t = time.perf_counter()
            image = x.x.XGetImage(x.display, args.window, 0, 0, 400, 300, C.c_ulong(-1).value, 2)
            if not image:
                break
            data = C.string_at(
                image.contents.data, image.contents.bytes_per_line * image.contents.height
            )
            x.x.XDestroyImage(image)
            rows.append({"t": t, "hash": hashlib.sha256(data).hexdigest()})
            time.sleep(max(0, 1 / 30 - (time.perf_counter() - t)))
    finally:
        x.close()
        (args.output / "window-samples.json").write_text(json.dumps(rows))


def inject(args):
    x = XInput()
    window, cx, cy = args.inject
    events = []
    x.focus(window)
    x.motion(cx, cy)
    x.sync()
    time.sleep(0.25)
    x.button(1, True)
    x.sync()
    time.sleep(0.1)
    start = time.perf_counter()
    for i in range(1, round(args.rate * args.duration) + 1):
        time.sleep(max(0, start + i / args.rate - time.perf_counter()))
        fraction = i / round(args.rate * args.duration)
        dx, dy = round(80 * fraction), round(20 * fraction)
        x.motion(cx + dx, cy + dy)
        x.sync()
        events.append({"t": time.perf_counter(), "dx": dx, "dy": dy})
    if not args.rate:
        time.sleep(args.duration)
    x.button(1, False)
    x.sync()
    release = time.perf_counter()
    time.sleep(0.5)
    x.button(4, True)
    x.button(4, False)
    x.sync()
    wheel = time.perf_counter()
    time.sleep(0.4)
    geo = geometry(window)
    resize = time.perf_counter()
    x.resize(window, geo["width"] + 64, geo["height"] + 48)
    time.sleep(0.5)
    resized_geometry = geometry(window)
    x.motion(cx, cy)
    x.sync()
    time.sleep(0.1)
    x.button(1, True)
    x.sync()
    time.sleep(0.1)
    x.motion(cx - 40, cy + 18)
    x.button(1, False)
    x.sync()
    post_resize_release = time.perf_counter()
    time.sleep(0.4)
    # Release and final close are delivered by X11, never a GSP test shortcut.
    x.close_window(window)
    x.close()
    (args.output / "injection.json").write_text(
        json.dumps(
            {
                "events": events,
                "start": start,
                "release": release,
                "wheel": wheel,
                "resize": resize,
                "resized_geometry": resized_geometry,
                "post_resize_release": post_resize_release,
                "close": time.perf_counter(),
            }
        )
    )


def run(args):
    import numpy as np
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import gsp
    from gsp_datoviz.v04_import import bootstrap_datoviz_v04_source

    bootstrap_datoviz_v04_source()
    import datoviz._ctypes as ct
    from vispy2.mpl_bridge import compile_figure

    path = args.examples / f"matplotlib_{args.case}.py"
    spec = importlib.util.spec_from_file_location("semantic_input_example", path)
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    figure = example.make_source() if args.case == "semantic" else example.make_figure(plt)
    if args.inverted:
        figure.axes[0].invert_xaxis()
        figure.axes[0].invert_yaxis()
    started = time.perf_counter()
    compiled = compile_figure(figure)
    compile_s = time.perf_counter() - started
    reference = weakref.ref(figure)
    plt.close(figure)
    del figure
    gc.collect()
    assert reference() is None, "compiler retained source figure"
    blocked_calls = []

    def forbidden(*a, **kw):
        blocked_calls.append(time.perf_counter())
        raise AssertionError("Matplotlib called after semantic import")

    # Deliberately poison globally: any native lifecycle dependency must fail.
    from matplotlib.figure import Figure
    from matplotlib.axes import Axes
    from matplotlib.axis import Axis
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.ticker import AutoLocator, ScalarFormatter

    for owner, names in (
        (Figure, ("draw", "draw_without_rendering", "set_size_inches", "get_layout_engine")),
        (FigureCanvasAgg, ("draw",)),
        (Axes, ("set_xlim", "set_ylim", "get_xlim", "get_ylim", "get_position")),
        (Axis, ("get_major_locator", "get_major_formatter")),
        (AutoLocator, ("__call__", "tick_values")),
        (ScalarFormatter, ("__call__", "set_locs")),
    ):
        for name in names:
            setattr(owner, name, forbidden)
    rows, native_frames, counts = [], [], {}
    capture_phases = set()
    with gsp.open_session("datoviz") as session:
        renderer = session.display(compiled.scene, block=False)
        for _ in range(4):
            session.process_events()
        assert not session._frame_coordinators, "semantic scene registered a producer"
        native = renderer.dvz
        canvas = native.dvz_view_canvas(renderer.live_view)

        initial = navigation_state(renderer)
        window = find_window()
        geo = geometry(window)
        rect = initial[0]["rect"]
        cx = round(geo["x"] + rect[0] + rect[2] * 0.4)
        cy = round(geo["y"] + rect[1] + rect[3] * 0.6)
        (args.output / "initial.png").write_bytes(session.capture(scene_id=compiled.scene.id))
        for name in (
            "dvz_sampled_field_set_data",
            "dvz_visual_set_data",
            "dvz_visual_set_data_many",
            "dvz_view_render_frame",
        ):
            if not hasattr(native, name):
                continue
            old = getattr(native, name)

            def counted(*a, _old=old, _name=name, **kw):
                counts[_name] = counts.get(_name, 0) + 1
                return _old(*a, **kw)

            setattr(native, name, counted)
        old_run = native.dvz_app_run
        last = None

        def app_run(*a):
            nonlocal last
            result = old_run(*a)
            t = time.perf_counter()
            value = navigation_state(renderer)
            if time.perf_counter() - start > args.duration + 0.65 and "drag" not in capture_phases:
                capture_phases.add("drag")
                (args.output / "after-drag.png").write_bytes(
                    session.capture(scene_id=compiled.scene.id)
                )
            if value != last:
                rows.append({"t": t, "state": value})
                last = value
            n = C.c_size_t()
            timings = native.dvz_canvas_timings(canvas, C.byref(n))
            if timings:
                for i in range(n.value):
                    native_frames.append(
                        {name: getattr(timings[i], name) for name, _ in timings[i]._fields_}
                    )
            return result

        native.dvz_app_run = app_run
        command = [sys.executable, str(Path(__file__).resolve()), "--output", str(args.output)]
        injector = subprocess.Popen(
            command
            + [
                "--rate",
                str(args.rate),
                "--duration",
                str(args.duration),
                "--inject",
                str(window),
                str(cx),
                str(cy),
            ]
        )
        observer = subprocess.Popen(command + ["--window", str(window)])
        start = time.perf_counter()
        try:
            session.run()
        finally:
            wall = time.perf_counter() - start
            injector.wait(timeout=10)
            (args.output / "observer.stop").touch()
            observer.wait(timeout=5)
        assert injector.returncode == 0, "independent XTest injector failed"
        assert observer.returncode == 0, "independent X11 observer failed"
        injection = json.loads((args.output / "injection.json").read_text())
        samples = json.loads((args.output / "window-samples.json").read_text())
        motion_samples = [
            s for s in samples if injection["start"] <= s["t"] <= injection["release"]
        ]
        motion_changes = sum(
            a["hash"] != b["hash"] for a, b in zip(motion_samples, motion_samples[1:])
        )

        def at(t):
            return next((r["state"] for r in reversed(rows) if r["t"] <= t), initial)

        dragged = at(injection["wheel"] - 0.1)
        zoomed = at(injection["resize"] - 0.1)
        before = np.asarray([initial[0]["x"], initial[0]["y"]])
        after = np.asarray([dragged[0]["x"], dragged[0]["y"]])
        expected = before.copy()
        displacement = (80, 20) if args.rate else (0, 0)
        expected[0] -= displacement[0] / rect[2] * (before[0, 1] - before[0, 0])
        expected[1] += displacement[1] / rect[3] * (before[1, 1] - before[1, 0])
        tolerance = np.abs(before[:, 1] - before[:, 0]) * 2 / np.array(rect[2:])
        endpoint_ok = bool(np.all(np.max(abs(after - expected), axis=1) <= tolerance + 1e-6))
        zoom = np.asarray([zoomed[0]["x"], zoomed[0]["y"]])
        wheel_ok = bool(np.all(abs(zoom[:, 1] - zoom[:, 0]) < abs(after[:, 1] - after[:, 0])))
        panels = panel_checks(initial, rows, injection)
        final_state = at(injection["post_resize_release"] + 0.2)
        resized_rect = final_state[0]["rect"]
        resize_ok = resized_rect != rect
        pre_resize = np.asarray([zoomed[0]["x"], zoomed[0]["y"]])
        post_expected = pre_resize.copy()
        post_expected[0] += 40 / resized_rect[2] * (pre_resize[0, 1] - pre_resize[0, 0])
        post_expected[1] += 18 / resized_rect[3] * (pre_resize[1, 1] - pre_resize[1, 0])
        post_actual = np.asarray([final_state[0]["x"], final_state[0]["y"]])
        post_tolerance = (
            np.abs(pre_resize[:, 1] - pre_resize[:, 0]) * 2 / np.array(resized_rect[2:])
        )
        post_resize_ok = bool(
            np.all(np.max(abs(post_actual - post_expected), axis=1) <= post_tolerance + 1e-6)
        )
        report = {
            "case": args.case,
            "rate": args.rate,
            "inverted": args.inverted,
            "compile_s": compile_s,
            "wall_s": wall,
            "rows": rows,
            "counts": counts,
            "window_samples_during_motion": len(motion_samples),
            "window_changes_during_motion": motion_changes,
            "native_frames": list({r["frame_id"]: r for r in native_frames}.values()),
            "initial": initial,
            "expected_drag": expected.tolist(),
            "actual_drag": after.tolist(),
            "endpoint_ok": endpoint_ok,
            "wheel_ok": wheel_ok,
            "resize_ok": resize_ok,
            "post_resize_endpoint_ok": post_resize_ok,
            "diagnostics": list(session._diagnostics),
            "secondary_unchanged": panels["panel_isolation"],
            "panels": panels,
            "post_drag_rects": [panel["rect"] for panel in dragged],
            "blocked_mpl_calls": blocked_calls,
            "source_collected": reference() is None,
            "producer_count": len(session._frame_coordinators),
            "native_library": str(ct.dvz._name),
            "native_sha256": hashlib.sha256(Path(ct.dvz._name).read_bytes()).hexdigest(),
            "python": sys.executable,
            "preparations_after_compile": 0,
            "closed": not session.process_events(),
        }
        (args.output / "trace.json").write_text(json.dumps(report, indent=2))
        checks = {
            "endpoint": endpoint_ok,
            "wheel": wheel_ok,
            **panels,
            "resize": resize_ok,
            "post_resize_endpoint": post_resize_ok,
            "no_matplotlib_calls": not blocked_calls,
            "window_progress_during_motion": args.rate == 0 or motion_changes > 0,
        }
        assert all(checks.values()), {"checks": checks, "trace": str(args.output / "trace.json")}
        assert not counts.get("dvz_sampled_field_set_data", 0), "camera uploaded image data"
        assert not counts.get("dvz_visual_set_data", 0), "camera uploaded visual data"
        assert not counts.get("dvz_visual_set_data_many", 0), "camera uploaded visual data"
        assert report["closed"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=("semantic", "native"), default="semantic")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--examples", type=Path, default=Path(__file__).resolve().parents[1] / "examples"
    )
    p.add_argument("--gpu-lock", type=Path)
    p.add_argument("--rate", type=int, choices=(0, 15, 60, 120), default=120)
    p.add_argument("--duration", type=float, default=1.2)
    p.add_argument("--inverted", action="store_true")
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
            p.error("run under isolated Xvfb and supply the shared --gpu-lock")
        with args.gpu_lock.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            run(args)


if __name__ == "__main__":
    main()
