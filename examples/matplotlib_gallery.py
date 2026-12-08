"""Independent gallery adaptations for the native pyplot backend.

See docs/matplotlib-gallery.md for upstream themes, deliberate differences and
unsupported features. These are maintained examples, not unmodified upstream scripts.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

CASES = ("steps", "gaps", "stacked", "grid", "images", "scatter", "bars", "histograms")


def make_figure(plt: Any, *, case: str = "steps") -> Any:
    if case not in CASES:
        raise ValueError(f"unknown gallery case: {case}")
    shape = (3, 1) if case in ("steps", "stacked") else (2, 2)
    figure, axes = plt.subplots(*shape, figsize=(10, 8), dpi=100, squeeze=False)
    x = np.linspace(0, 10, 121)
    for index, ax in enumerate(axes.flat):
        if case == "steps":
            where = ("pre", "post", "mid")[index]
            sx = np.arange(10)
            sy = np.sin(sx * 0.6)
            ax.step(sx, sy, where=where, color="#2878c8", linewidth=2)
            ax.scatter(sx, sy, s=22, color="#d45436", edgecolors="none")
            title = f"Step placement: {where}"
        elif case == "gaps":
            y = np.sin(x)
            if index == 0:
                ax.plot(x, y, color="#2878c8")
                title = "Complete signal"
            elif index == 1:
                keep = (x < 3) | (x > 5)
                ax.plot(x[keep], y[keep], color="#2878c8")
                title = "Removed samples: connected"
            else:
                mask = (x >= 3) & (x <= 5)
                values = np.ma.masked_where(mask, y) if index == 2 else np.where(mask, np.nan, y)
                ax.plot(x, values, color="#2878c8")
                title = "Masked gap" if index == 2 else "NaN gap"
        elif case in ("stacked", "grid"):
            y = np.sin(x * (index + 1)) * np.exp(-x / 8)
            ax.plot(x, y, color="#2878c8", linewidth=2)
            ax.plot(x, -y * 0.6, color="#d45436", linewidth=1)
            title = f"Channel {index + 1}"
            if case == "grid" and index == 3:
                ax.invert_xaxis()
                title += " (inverted X)"
        elif case == "images":
            row, col = np.mgrid[0:32, 0:40]
            image = np.sin(col / 5 + index) * np.cos(row / 4)
            ax.imshow(
                image,
                extent=(0, 10, -2, 2),
                origin="lower" if index % 2 else "upper",
                interpolation="nearest",
                aspect="auto",
                cmap=("viridis", "plasma", "gray", "coolwarm")[index],
                vmin=-1,
                vmax=1,
            )
            title = f"Nearest image {index + 1}"
        elif case == "bars":
            groups = np.arange(5)
            first = np.array([3.0, -1.5, 2.2, 4.1, -0.6])
            second = np.array([1.2, 2.5, -2.0, 1.8, 3.1])
            if index == 0:
                ax.bar(groups - 0.2, first, width=0.4, color="#2878c8", edgecolor="none")
                ax.bar(groups + 0.2, second, width=0.4, color="#d45436", edgecolor="none")
                title = "Grouped bars, signed heights"
            elif index == 1:
                ax.bar(groups, np.abs(first), color="#2878c8", edgecolor="none")
                ax.bar(groups, np.abs(second), bottom=np.abs(first), color="#e0a030")
                title = "Stacked bars (explicit bottom)"
            elif index == 2:
                ax.barh(groups, first, height=0.6, left=0.5, color="#3a9a5a", edgecolor="none")
                title = "Horizontal bars, left=0.5"
            else:
                ax.bar(groups, first, width=-0.6, align="edge", color="#8050b0", edgecolor="none")
                title = "Edge-aligned negative width"
        elif case == "histograms":
            rng = np.random.default_rng(7 + index)
            samples = rng.normal(index - 1.5, 1 + 0.2 * index, 2000)
            if index == 0:
                ax.hist(samples, bins=30, color="#2878c8")
                title = "Histogram, 30 bins"
            elif index == 1:
                ax.hist(samples, bins=np.linspace(-6, 4, 21), density=True, color="#d45436")
                title = "Density, explicit edges"
            elif index == 2:
                ax.hist(samples, bins=25, orientation="horizontal", color="#3a9a5a")
                title = "Horizontal histogram"
            else:
                other = rng.normal(1, 0.6, 1500)
                ax.hist([samples, other], bins=20, stacked=True, color=["#8050b0", "#e0a030"])
                title = "Stacked histograms"
        else:
            rng = np.random.default_rng(42 + index)
            sx = rng.uniform(0, 10, 160)
            sy = np.sin(sx) + rng.normal(0, 0.12, len(sx))
            ax.scatter(
                sx,
                sy,
                s=rng.uniform(8, 70, len(sx)),
                c=sy,
                cmap="viridis",
                edgecolors="none",
                vmin=-1.5,
                vmax=1.5,
            )
            title = f"Sized/color-mapped samples {index + 1}"
        ax.set(title=title, xlabel="Position", ylabel="Value")
        ax.grid(True)
    figure.tight_layout()
    return figure


def run(
    backend: str, *, case: str = "steps", output: Path | None = None, frames: int = 0
) -> tuple[str, ...]:
    if backend == "datoviz":
        import vispy2

        vispy2.use_matplotlib_backend()
    else:
        import matplotlib

        matplotlib.use("Agg" if output else "QtAgg")
    import matplotlib.pyplot as plt

    figure = make_figure(plt, case=case)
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
            else ("Ordinary Matplotlib reference; no GSP rendering.",)
        )
    finally:
        plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="steps")
    parser.add_argument("--backend", choices=("datoviz", "matplotlib"), default="datoviz")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--frames", type=int, default=0)
    args = parser.parse_args()
    if args.frames < 0:
        parser.error("frames must be nonnegative")
    notes = run(args.backend, case=args.case, output=args.output, frames=args.frames)
    print(json.dumps({"case": args.case, "backend": args.backend, "diagnostics": notes}))


if __name__ == "__main__":
    main()
