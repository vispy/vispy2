"""Ordinary pyplot scatter and image, presented by the experimental vispy2 backend.

Without options this opens an interactive window with ``plt.show()``. --frames
updates the data a bounded number of times in a window and exits. --output saves
initial, navigation and data-update frames with a JSON report, without a window.
Use ``--backend agg`` for Matplotlib's own CPU rendering of the same code.

Saved frames are completed renders read back as PNG; they do not show that a
window presented them.
"""

from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np

BACKENDS = {"vispy2": "module://vispy2.mpl_backend", "agg": "Agg"}


def make_figure(plt: Any) -> tuple[Any, Any, Any]:
    """Return a dark figure with scatter and nearest-neighbour image axes."""
    plt.style.use("dark_background")
    fig, (left, right) = plt.subplots(1, 2, figsize=(9, 4.5), dpi=100)
    fig.subplots_adjust(left=0.08, right=0.98, bottom=0.13, top=0.9, wspace=0.28)

    x, offsets, colors, sizes = scatter_data(0.0)
    scatter = left.scatter(x, offsets[:, 1], s=sizes, c=colors, edgecolors="none")
    left.set(xlim=(0, 10), ylim=(-1.6, 1.6), title="Samples", xlabel="Position", ylabel="Response")

    image = right.imshow(
        image_data(0.0),
        interpolation="nearest",
        origin="lower",
        extent=(0, 48, 0, 32),
        aspect="auto",
        cmap="viridis",
        vmin=-1,
        vmax=1,
    )
    right.set(title="Detector", xlabel="Column", ylabel="Row")
    return fig, scatter, image


def scatter_data(phase: float) -> tuple[Any, Any, Any, Any]:
    x = np.linspace(0.2, 9.8, 200)
    offsets = np.column_stack((x, np.sin(x + phase)))
    colors = matplotlib.colormaps["plasma"]((x / 10 + phase / 6) % 1)
    sizes = 20 + 40 * (0.5 + 0.5 * np.cos(2 * x - phase))
    return x, offsets, colors, sizes


def image_data(phase: float) -> Any:
    rows, columns = np.mgrid[0:32, 0:48]
    return np.sin(columns / 6 + phase) * np.cos(rows / 5)


def update_data(scatter: Any, image: Any, phase: float) -> None:
    """Change the data with ordinary setters, keeping every shape."""
    _, offsets, colors, sizes = scatter_data(phase)
    scatter.set_offsets(offsets)
    scatter.set_facecolor(colors)
    scatter.set_sizes(sizes)
    image.set_data(image_data(phase))
    image.set_clim(-1.2, 1.2)


def capture_png(canvas: Any, backend: str) -> bytes:
    """Read back the last completed frame. Never substitutes a ``savefig`` export."""
    if backend == "agg":
        from PIL import Image

        stream = BytesIO()
        Image.fromarray(np.asarray(canvas.buffer_rgba())).save(stream, format="png")
        return stream.getvalue()
    capture = getattr(canvas, "capture_png_bytes", None)
    if capture is None:
        raise RuntimeError("this vispy2 backend has no canvas.capture_png_bytes()")
    return bytes(capture())


def route_report(canvas: Any) -> list[dict[str, str]] | None:
    """Return per-artist CPU/GPU routes, or None when the canvas reports none."""
    report = getattr(canvas, "route_report", None)
    if report is None:  # Diagnostic only: the experimental canvas may not expose it.
        report = getattr(getattr(canvas, "_controller", None), "route_report", None)
    return None if report is None else [dict(row) for row in report]


def save(fig: Any, scatter: Any, image: Any, backend: str, output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    canvas = fig.canvas
    steps: list[dict[str, Any]] = []

    def record(name: str) -> None:
        (output / f"{name}.png").write_bytes(capture_png(canvas, backend))
        stats = getattr(canvas, "update_stats", None)
        steps.append(
            {
                "step": name,
                "update_stats": None if stats is None else dict(stats),
                "render_epoch": getattr(canvas, "render_epoch", None),
                "diagnostics": list(getattr(canvas, "diagnostics", ())),
            }
        )

    canvas.draw()
    record("initial")
    left, right = fig.axes
    left.set(xlim=(2, 8), ylim=(-1.3, 1.3))
    right.set(xlim=(8, 40), ylim=(4, 28))
    canvas.draw_idle()
    canvas.flush_events()
    record("navigation")
    update_data(scatter, image, 1.5)
    canvas.draw_idle()
    canvas.flush_events()
    record("data-update")

    routes = route_report(canvas)
    report = {
        "backend": backend,
        "view_update_method": "source set_xlim/set_ylim followed by draw; not native navigation",
        "capture": "completed frame read back as PNG; physical presentation not verified",
        "route_report": routes,
        "cpu_fallback": (
            "Agg renders everything on the CPU"
            if backend == "agg"
            else "not reported by this canvas"
            if routes is None
            else [row for row in routes if row.get("route") == "cpu"]
        ),
        "steps": steps,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=tuple(BACKENDS), default="vispy2")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="save frames and report.json to this directory")
    mode.add_argument("--frames", type=int, help="update this many times, then exit")
    args = parser.parse_args()
    if args.frames is not None and args.frames < 1:
        parser.error("--frames must be positive")

    matplotlib.use(BACKENDS[args.backend])
    import matplotlib.pyplot as plt

    fig, scatter, image = make_figure(plt)
    try:
        if args.output is not None:
            print(json.dumps(save(fig, scatter, image, args.backend, args.output), indent=2))
        elif args.frames is not None:
            if args.backend == "agg":
                print("Agg has no window: running the updates offscreen.")
                fig.canvas.draw()
            else:
                plt.show(block=False)
            for frame in range(args.frames):
                if not plt.fignum_exists(fig.number):
                    break
                update_data(scatter, image, 0.15 * (frame + 1))
                fig.canvas.draw_idle()
                if args.backend != "agg":
                    plt.pause(0.02)
        else:
            plt.show()
    finally:
        plt.close(fig)


if __name__ == "__main__":
    main()
