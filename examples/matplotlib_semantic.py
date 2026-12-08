"""Compile a bounded Matplotlib figure once, then use an independent GSP runtime.

The native axes use GSP's theme and layout, as disclosed by the import report.
This example has no live Matplotlib callbacks, raster layers or implicit fallback.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import perf_counter
from typing import Any

import gsp
import numpy as np
from matplotlib.figure import Figure

from vispy2.mpl_bridge import compile_figure


def make_source(points: int = 200, image_side: int = 128) -> Figure:
    """Author an ordinary scatter and nearest-sampled image before compilation."""
    figure = Figure(figsize=(9, 4.5), dpi=100)
    left, right = figure.subplots(1, 2)
    x = np.linspace(0.0, 10.0, points)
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("datoviz", "matplotlib"), default="datoviz")
    parser.add_argument("--points", type=int, default=200)
    parser.add_argument("--image-side", type=int, default=128)
    parser.add_argument(
        "--output", type=Path, help="Render a static PNG instead of opening a window"
    )
    args = parser.parse_args()
    if args.points < 1 or not 1 <= args.image_side <= 4096:
        parser.error("points must be positive; image-side must be between 1 and 4096")
    source = make_source(args.points, args.image_side)
    start = perf_counter()
    compiled = compile_figure(source)
    elapsed = perf_counter() - start
    del source
    import gc

    gc.collect()
    print(json.dumps({"compile_seconds": elapsed, "report": [asdict(d) for d in compiled.report]}))
    with gsp.open_session(args.backend) as session:
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            result: Any = session.render(compiled.scene)
            if args.backend == "datoviz":
                args.output.write_bytes(result.capture_png_bytes())
            else:
                result.figure.savefig(args.output)
        else:
            session.display(compiled.scene)
            session.run()


if __name__ == "__main__":
    main()
