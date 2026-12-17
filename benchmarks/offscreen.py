"""One isolated offscreen process. Run with python -m benchmarks.offscreen --help."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time
from importlib.metadata import version

import numpy as np

from .drivers import NativeSession
from .workloads import PIXELS, ZOOM_CENTER, make_figure, zoom_path


def direct(d, x, y):
    scene = d.dvz_scene()
    figure = d.dvz_figure(scene, *PIXELS, 0)
    panel = d.dvz_panel_full(figure)
    visual = d.dvz_point(scene, 0)
    if not all((scene, figure, panel, visual)):
        raise RuntimeError("Scene creation failed")
    d.dvz_visual_set_data_many(
        visual,
        {
            "position": np.column_stack((2 * x - 1, 2 * y - 1, np.zeros(len(x)))).astype("f"),
            "color": np.tile(np.array([40, 120, 200, 255], dtype="u1"), (len(x), 1)),
            "diameter_px": np.full(len(x), 200 / 72, dtype="f"),
        },
    )
    style = d.dvz_point_style_desc()
    style.aspect = d.DVZ_SHAPE_ASPECT_FILLED
    style.stroke_width_px = 0.0
    if d.dvz_point_set_style(visual, ctypes.byref(style)):
        raise RuntimeError("Style rejected")
    d.dvz_visual_set_depth_test(visual, False)
    if d.dvz_panel_add_visual(panel, visual, None):
        raise RuntimeError("Unable to attach points")
    app = d.dvz_app(scene)
    view = d.dvz_view_offscreen(app, figure, *PIXELS)
    controller = d.dvz_panzoom(scene, None)
    if (
        not view
        or not controller
        or d.dvz_view_bind_controller(view, panel, controller, d.DVZ_DIM_MASK_XY)
    ):
        raise RuntimeError("Offscreen controller unavailable")
    pz = d.dvz_controller_panzoom(controller)
    vec = ctypes.c_float * 2

    def move(v):
        z = 1 / (v.x[1] - v.x[0])
        if d.dvz_panzoom_zoom(pz, vec(z, z)) or d.dvz_panzoom_pan(
            pz, vec(1 - sum(v.x), 1 - sum(v.y))
        ):
            raise RuntimeError("Camera update failed")

    def close():
        d.dvz_app_destroy(app)
        d.dvz_scene_destroy(scene)

    return move, app, view, close


def retained(mode, size, seed, workload):
    import vispy2 as vp

    host = NativeSession("stroked")
    if mode == "native":
        from gsp.protocol.canvas_size import CanvasSize

        fig, ax = vp.subplots(canvas_size=CanvasSize.pixel_exact(*PIXELS))
        x, y = np.random.default_rng(seed).normal(0.5, 0.16, (2, size))
        ax.scatter(x, y, color=[40, 120, 200, 255], size=200 / 72)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        host.session.render(fig.to_scene())
    else:
        vp.enable_matplotlib()
        from vispy2 import mpl_native

        mpl_native.configure(session_factory=lambda: host.session)
        import matplotlib.pyplot as plt

        fig, ax, _ = make_figure(plt, workload, size, seed)
        if mode == "bare":
            ax.set_axis_off()
        fig.canvas.draw()
    _, renderer = host.session._offscreen_target(host.scene.id)
    view = renderer._ensure_offscreen_view()
    return host.navigate, renderer.app, view, host.session.close


def peak_kib():
    if sys.platform == "win32":
        # The Windows working set requires a different API.
        return None
    import resource

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value // 1024 if sys.platform == "darwin" else value


def agg(args):
    """Measure Agg redraw of the same pyplot input, without PNG compression."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from .drivers import set_view

    fig, ax, _ = make_figure(plt, args.workload, args.size, args.seed)

    def draw(wait):
        fig.canvas.draw()

    def capture():
        return np.asarray(fig.canvas.buffer_rgba())

    return lambda v: set_view(ax, v), draw, capture, lambda: plt.close(fig)


def gpu(args):
    import datoviz as d

    if args.mode == "direct":
        move, app, view, close = direct(
            d, *np.random.default_rng(args.seed).normal(0.5, 0.16, (2, args.size))
        )
    else:
        move, app, view, close = retained(args.mode, args.size, args.seed, args.workload)

    def draw(wait):
        if wait:
            d.dvz_app_run(app, 1)
        elif d.dvz_view_render_once(view) != d.DVZ_CANVAS_FRAME_READY:
            raise RuntimeError("Frame rejected")

    return (
        move,
        draw,
        lambda: d.dvz_view_capture_rgba(view),
        close,
        lambda: d.dvz_view_render_serial(view),
    )


def run(args):
    # At high density the center becomes solid. Follow an outer region instead.
    center = (0.18, 0.18) if args.size >= 10_000_000 else ZOOM_CENTER
    path = zoom_path(args.steps, center=center)
    start = time.perf_counter_ns
    t0 = start()
    if args.mode == "agg":
        move, draw, capture, close = agg(args)
        serial_number = None
    else:
        move, draw, capture, close, serial_number = gpu(args)
    try:
        # The finite app loop waits for the device before returning. A single
        # render_once only submits, so the final frame drains every batch.
        draw(True)
        first = (start() - t0) / 1e6
        for v in path[:5]:
            move(v)
            draw(True)
        samples = []
        serial = serial_number() if serial_number else 0
        before = start()
        for i, v in enumerate(path * args.cycles):
            a = start()
            move(v)
            b = start()
            draw((i + 1) % args.batch == 0)
            samples.append(((b - a) / 1e6, (start() - b) / 1e6))
        elapsed = (start() - before) / 1e9
        if serial_number and serial_number() - serial != len(samples):
            raise RuntimeError("Not every submitted frame was accepted")
        rss = peak_kib()
        checks = []
        for v in path:
            move(v)
            draw(True)
            rgba = capture()
            if rgba.size != np.prod(PIXELS) * 4:
                raise RuntimeError("Wrong framebuffer size")
            checks.append(hashlib.sha256(rgba.tobytes()).hexdigest())
        if len(set(checks)) != args.steps:
            raise RuntimeError("Expected distinct images throughout the zoom sequence")
        return dict(
            center=center,
            mode=args.mode,
            workload=args.workload,
            seed=args.seed,
            size=args.size,
            pixels=PIXELS,
            batch=args.batch,
            first_ms=first,
            peak_rss_kib=rss,
            elapsed_s=elapsed,
            fps=len(samples) / elapsed,
            mean_move_ms=np.mean(samples, axis=0)[0],
            mean_render_ms=np.mean(samples, axis=0)[1],
            samples_ms=samples,
            checks=checks,
            platform=platform.platform(),
            python=platform.python_version(),
            packages={
                p: version(p)
                for p in (
                    ("matplotlib",)
                    if args.mode == "agg"
                    else ("vispy2", "datoviz", "gsp-core", "gsp-datoviz")
                )
            },
        )
    finally:
        close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("direct", "native", "mpl", "bare", "agg"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--steps", type=int, default=48)
    parser.add_argument("--cycles", type=int, default=2)
    parser.add_argument("--size", type=int, default=1_000_000)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument(
        "--workload", choices=("scatter", "scatter-colors", "line", "image"), default="scatter"
    )
    args = parser.parse_args()
    if args.mode in ("direct", "native") and args.workload != "scatter":
        parser.error("Only scatter is supported for direct and native controls")
    if args.mode == "agg" and args.batch != 1:
        parser.error("Agg renders synchronously. Use a batch of one.")
    if min(args.cycles, args.size, args.batch) < 1 or args.cycles * args.steps % args.batch:
        parser.error("Use positive sizes and whole batches")
    for key in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(key, None)
    result = run(args)
    args.output.write_text(json.dumps(result, indent=2))
    print(args.mode, round(result["fps"], 1))
