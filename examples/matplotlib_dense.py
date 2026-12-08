"""An explicit ENVELOPE opt-in for one dense signal and a sparse reference."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any
import numpy as np


def make_figure(plt: Any) -> Any:
    figure, axes = plt.subplots(figsize=(9, 4.5), dpi=100)
    x = np.linspace(0, 12, 200_000)
    signal = np.sin(x) + 0.13 * np.sin(900 * x)
    axes.plot(x, signal, color="#2878c8", linewidth=2, label="Dense signal")
    axes.plot(
        [0, 4, 8, 12], [0.6, 0.4, 0.8, 0.6], color="#d45436", linewidth=2, label="Sparse reference"
    )
    axes.set(
        xlim=(0, 12),
        ylim=(-1.5, 1.5),
        title="Dense signal and sparse reference",
        xlabel="Position",
        ylabel="Signal",
    )
    axes.grid(True)
    return figure


def run(
    backend: str, *, output: Path | None = None, frames: int = 0, line_rendering: str = "envelope"
) -> tuple[str, ...]:
    if backend == "datoviz":
        import vispy2

        vispy2.use_matplotlib_backend(line_rendering=line_rendering)
    else:
        import matplotlib

        matplotlib.use("Agg" if output else "QtAgg")
    import matplotlib.pyplot as plt

    figure = make_figure(plt)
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
            else ("Ordinary Matplotlib reference; dense-line reduction is a native opt-in.",)
        )
    finally:
        plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("matplotlib", "datoviz"), default="datoviz")
    parser.add_argument(
        "--line-rendering", choices=("stroked", "auto", "envelope"), default="envelope"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run(args.backend, output=args.output, line_rendering=args.line_rendering)


if __name__ == "__main__":
    main()
