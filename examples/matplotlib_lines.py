"""Ordinary pyplot solid lines, finite gaps and mixed line/scatter composition."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any
import numpy as np


def make_figure(plt: Any, *, points: int = 600, case: str = "lines") -> Any:
    figure, axes = plt.subplots(figsize=(9, 4.5), dpi=100)
    x = np.linspace(0, 12, points)
    axes.plot(x, np.sin(x), color="#2878c8", linewidth=2, zorder=2)
    if case == "mixed":
        axes.plot(x, 0.6 * np.cos(x), color="#d45436", linewidth=3, zorder=3)
        axes.scatter(x[::20], np.sin(x[::20]), s=48, color="#26a269", edgecolors="none", zorder=4)
        axes.set_title("Lines and samples")
    else:
        interrupted = 0.6 * np.cos(x)
        interrupted[(x > 5) & (x < 6)] = np.nan
        axes.plot(
            x,
            interrupted,
            color="#d45436",
            linewidth=3,
            zorder=3,
            solid_capstyle="round",
            solid_joinstyle="round",
        )
        axes.set_title("Solid lines and an explicit gap")
    axes.set(xlim=(0, 12), ylim=(-1.5, 1.5), xlabel="Position", ylabel="Signal")
    axes.grid(True)
    return figure


def run(
    backend: str,
    *,
    output: Path | None = None,
    frames: int = 0,
    points: int = 600,
    case: str = "lines",
) -> tuple[str, ...]:
    if backend == "datoviz":
        import vispy2

        vispy2.use_matplotlib_backend()
    else:
        import matplotlib

        matplotlib.use("Agg" if output else "QtAgg")
    import matplotlib.pyplot as plt

    figure = make_figure(plt, points=points, case=case)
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
    parser.add_argument("--backend", choices=("matplotlib", "datoviz"), default="datoviz")
    parser.add_argument("--case", choices=("lines", "mixed"), default="lines")
    parser.add_argument("--points", type=int, default=600)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.points < 2:
        parser.error("points must be at least two")
    run(args.backend, case=args.case, points=args.points, output=args.output)


if __name__ == "__main__":
    main()
