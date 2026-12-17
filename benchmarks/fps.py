"""Measure continuous, visibly changing X11 window frames on a dedicated Xvfb."""

from __future__ import annotations

import argparse
import ctypes as ct

import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import time
import zlib

import numpy as np
from . import desktop, drivers
from .workloads import make_figure, zoom_path

CASES = {
    "positions": ("scatter-colors", 100_000),
    "million": ("scatter", 1_000_000),
    "navigation": ("scatter", 1_000_000),
}
WARMUP = 5
STEPS = 48


class Image(ct.Structure):
    # Stable prefix of XImage. Only observe the interior of a private display.
    _fields_ = (
        [(k, ct.c_int) for k in ("width", "height", "xoffset", "format")]
        + [("data", ct.c_void_p)]
        + [
            (k, ct.c_int)
            for k in (
                "byte_order",
                "bitmap_unit",
                "bitmap_bit_order",
                "bitmap_pad",
                "depth",
                "bytes_per_line",
            )
        ]
    )


class Screen:
    def __init__(self):
        lib = self.lib = ct.CDLL("libX11.so.6")
        ptr, i, u = ct.c_void_p, ct.c_int, ct.c_ulong
        for name, result, args in [
            ("XOpenDisplay", ptr, [ct.c_char_p]),
            ("XDefaultRootWindow", u, [ptr]),
            ("XGetImage", ct.POINTER(Image), [ptr, u, i, i, ct.c_uint, ct.c_uint, u, i]),
            ("XDestroyImage", i, [ct.POINTER(Image)]),
            ("XCloseDisplay", i, [ptr]),
        ]:
            fn = getattr(lib, name)
            fn.argtypes = args
            fn.restype = result
        self.display = lib.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("Cannot open private X display")
        self.root = lib.XDefaultRootWindow(self.display)

    def sample(self):
        image = self.lib.XGetImage(self.display, self.root, 160, 260, 700, 140, 0xFFFFFFFF, 2)
        if not image:
            raise RuntimeError("No window pixels")
        try:
            v = image.contents
            return zlib.crc32(ct.string_at(v.data, v.bytes_per_line * v.height))
        finally:
            self.lib.XDestroyImage(image)

    def close(self):
        self.lib.XCloseDisplay(self.display)


def observe(screen, previous):
    deadline = time.perf_counter() + 2
    while (current := screen.sample()) == previous:
        if time.perf_counter() > deadline:
            raise RuntimeError("Window pixels did not change")
        time.sleep(0.0005)
    return current


def measure(name, backend, frames):
    host = []
    if backend == "native":
        import vispy2

        vispy2.use_matplotlib_backend()
        if name == "navigation":
            from vispy2 import mpl_native

            def factory():
                host.append(drivers.NativeSession("stroked"))
                return host[-1].session

            mpl_native.configure(session_factory=factory)
    else:
        import matplotlib

        matplotlib.use("QtAgg")
    import matplotlib.pyplot as plt

    workload, size = CASES[name]
    fig, ax, digest = make_figure(plt, workload, size, 20261217)
    if backend == "qtagg":
        driver = drivers.QtAgg(plt, fig, ax, window=True)
    elif name == "navigation":
        driver = drivers.NativeResident(plt, fig, ax, window=True, host=host)
    else:
        driver = drivers.NativeAuthored(plt, fig, ax, window=True)
    driver.open()
    screen = Screen()
    artist = ax.collections[0]
    base = np.array(artist.get_offsets(), copy=True)
    buf = np.empty_like(base)
    shifts = (
        np.column_stack(
            [
                np.cos(np.arange(STEPS) * 2 * np.pi / STEPS),
                np.sin(np.arange(STEPS) * 2 * np.pi / STEPS),
            ]
        )
        * 0.12
    )
    path = zoom_path(STEPS)
    time.sleep(0.1)
    previous = screen.sample()
    hashes = []
    started = time.perf_counter()
    for i in range(frames + WARMUP):
        idx = i % STEPS
        if i == WARMUP:
            started = time.perf_counter()
        if name == "navigation":
            driver.frame(path[idx])
        else:
            np.add(base, shifts[idx], out=buf)
            artist.set_offsets(buf)
            if backend == "qtagg":
                driver._complete()
            else:
                fig.canvas.draw_idle()
                driver.pump()
        previous = observe(screen, previous)
        hashes.append(previous)
    elapsed = time.perf_counter() - started
    screen.close()
    if name != "navigation" and not np.array_equal(artist.get_offsets(), buf):
        raise RuntimeError("Position update lost")
    if name == "navigation" and not desktop._same_view(driver.views(), path[idx]):
        raise RuntimeError("Wrong final view")
    if backend == "qtagg" and driver.draws != frames + WARMUP + 1:
        raise RuntimeError("Unexpected draw count")
    return dict(
        case=name,
        backend=backend,
        frames=frames,
        seconds=elapsed,
        fps=frames / elapsed,
        input_sha256=digest,
        observations=hashes,
        native_pumps=driver.pumps,
    )


def trial(name, backend, frames, log):
    cmd = [
        sys.executable,
        "-m",
        "benchmarks.fps",
        "--child",
        name,
        backend,
        "--frames",
        str(frames),
    ]
    env = os.environ | {
        "DVZ_APP_FRAME_TIMING": "1",
        "MATPLOTLIBRC": str(Path(__file__).with_name("matplotlibrc")),
    }
    run = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=180)
    log.write_text(run.stdout + run.stderr)
    run.check_returncode()
    result = json.loads(
        next(line[7:] for line in run.stderr.splitlines() if line.startswith("RESULT "))
    )
    if backend == "native" and run.stdout.count(desktop.FRAME_REPORT) != result["native_pumps"]:
        raise RuntimeError("Datoviz accepted-frame count mismatch")
    return result


def summarize(rows, repeats, frames):
    summary = {}
    for name in CASES:
        group = [r for r in rows if r["case"] == name]
        if len({r["input_sha256"] for r in group}) != 1:
            raise ValueError("Inputs differ")
        summary[name] = {}
        for backend in ("qtagg", "native"):
            samples = [r for r in group if r["backend"] == backend]
            if len(samples) != repeats:
                raise ValueError("Missing or repeated process")
            for r in samples:
                obs = r["observations"]
                if (
                    r["frames"] != frames
                    or len(obs) != frames + WARMUP
                    or any(a == b for a, b in zip(obs, obs[1:]))
                ):
                    raise ValueError("Invalid frame stream")
            rates = [r["frames"] / r["seconds"] for r in samples]
            summary[name][backend] = dict(median=median(rates), low=min(rates), high=max(rates))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", nargs=2)
    parser.add_argument("--frames", type=int, default=48)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if os.environ.get("VISPY2_PRIVATE_XVFB") != "1":
        parser.error("Use a dedicated 1440x960 Xvfb with VISPY2_PRIVATE_XVFB=1")
    if args.child:
        print(
            "RESULT " + json.dumps(measure(*args.child, args.frames)), file=sys.stderr, flush=True
        )
        return
    if not args.output or args.frames < 1 or args.repeats < 1:
        parser.error("Need output and positive counts")
    args.output.mkdir()
    rows = []
    rng = random.Random(20261217)
    for i in range(args.repeats):
        order = [(k, b) for k in CASES for b in ("native", "qtagg")]
        rng.shuffle(order)
        for k, b in order:
            r = trial(k, b, args.frames, args.output / f"{i}-{k}-{b}.log")
            rows.append(r)
            print(i, k, b, round(r["fps"], 2), flush=True)
    summary = summarize(rows, args.repeats, args.frames)
    doc = dict(
        environment=desktop.environment(),
        frames=args.frames,
        repeats=args.repeats,
        warmup=WARMUP,
        results=summary,
        runs=rows,
    )
    (args.output / "results.json").write_text(json.dumps(doc, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
