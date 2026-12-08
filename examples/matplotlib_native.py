"""Ordinary pyplot with one opt-in call for native semantic rendering."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any
import numpy as np


def make_figure(plt: Any, *, points: int = 200, image_side: int = 128) -> Any:
    figure, (left, right) = plt.subplots(1, 2, figsize=(9, 4.5), dpi=100)
    x = np.linspace(0, 10, points)
    left.scatter(x, np.sin(x), s=16, color="#2878c8", edgecolors="none")
    left.set(xlim=(0, 10), ylim=(-1.5, 1.5), title="Samples", xlabel="Position", ylabel="Signal")
    left.grid(True)
    rows, columns = np.mgrid[0:image_side, 0:image_side]
    pixels = np.sin(columns / image_side * 6) * np.cos(rows / image_side * 4)
    right.imshow(
        pixels,
        extent=(0, 8, 0, 6),
        origin="lower",
        interpolation="nearest",
        aspect="auto",
        cmap="viridis",
        vmin=-1,
        vmax=1,
    )
    right.set(title="Detector", xlabel="Column", ylabel="Row")
    return figure


def run(
    backend: str,
    *,
    output: Path | None = None,
    frames: int = 0,
    points: int = 200,
    image_side: int = 128,
) -> tuple[str, ...]:
    if backend == "datoviz":
        import vispy2

        vispy2.use_matplotlib_backend()
    else:
        import matplotlib

        matplotlib.use("Agg" if output else "QtAgg")
    import matplotlib.pyplot as plt

    figure = make_figure(plt, points=points, image_side=image_side)
    try:
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            if backend == "datoviz":
                figure.canvas.draw()
                output.write_bytes(figure.canvas.capture_png_bytes())
            else:
                figure.savefig(output)
        elif frames:
            plt.show(block=False)
            for _ in range(frames):
                figure.canvas.flush_events()
        else:
            plt.show()
        return (
            tuple(figure.canvas.diagnostics)
            if backend == "datoviz"
            else ("Ordinary Matplotlib Agg/QtAgg reference, without GSP rendering.",)
        )
    finally:
        plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("datoviz", "matplotlib"), default="datoviz")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--points", type=int, default=200)
    parser.add_argument("--image-side", type=int, default=128)
    args = parser.parse_args()
    if args.points < 1 or not 1 <= args.image_side <= 4096:
        parser.error("points must be positive; image-side must be between 1 and 4096")
    run(args.backend, output=args.output, points=args.points, image_side=args.image_side)


if __name__ == "__main__":
    main()
