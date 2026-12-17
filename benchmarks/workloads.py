"""Seeded pyplot figures and zoom path, shared verbatim by both backends."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from math import isqrt
from typing import Any

import numpy as np

WORKLOADS = ("scatter", "scatter-colors", "line", "image")
FIGSIZE = (9.0, 6.0)
DPI = 100
PIXELS = (900, 600)
ZOOM_CENTER = (0.47, 0.53)
MAX_ZOOM = 20.0


@dataclass(frozen=True)
class View:
    x: tuple[float, float]
    y: tuple[float, float]


def make_figure(plt: Any, workload: str, size: int, seed: int) -> tuple[Any, Any, str]:
    """Author one figure with ordinary pyplot; return it, its axes and a data hash.

    ``size`` counts scatter points, line vertices or image pixels (rounded down to
    a square). The hash is read back from the artist, after Matplotlib accepted it.
    """
    rng = np.random.default_rng(seed)
    figure, axes = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    if workload in ("scatter", "scatter-colors"):
        x, y = rng.normal(0.5, 0.16, (2, size))
        color = rng.random((size, 3)) if workload == "scatter-colors" else "#2878c8"
        artist = axes.scatter(x, y, s=4, c=color, linewidths=0)
        arrays = (np.asarray(artist.get_offsets()), np.asarray(artist.get_facecolors()))
    elif workload == "line":
        x = np.linspace(0, 1, size)
        y = 0.5 + 0.3 * np.sin(12 * x) + rng.normal(0, 0.04, size)
        (line,) = axes.plot(x, y, color="#2878c8", linewidth=1)
        arrays = (np.asarray(line.get_xdata()), np.asarray(line.get_ydata()))
    elif workload == "image":
        side = isqrt(size)
        image = axes.imshow(
            rng.random((side, side), dtype=np.float32),
            extent=(0, 1, 0, 1),
            origin="lower",
            aspect="auto",
            interpolation="nearest",
            cmap="viridis",
            vmin=0,
            vmax=1,
        )
        arrays = (np.asarray(image.get_array()),)
    else:
        raise ValueError(f"unknown workload {workload!r}")
    axes.set(xlim=(0, 1), ylim=(0, 1), title=f"{workload}, {size:,}", xlabel="x", ylabel="y")
    digest = hashlib.sha256()
    for array in arrays:
        digest.update(f"{array.dtype}{array.shape}".encode())
        digest.update(np.ascontiguousarray(array).tobytes())
    return figure, axes, digest.hexdigest()


def zoom_path(steps: int, *, center: tuple[float, float] = ZOOM_CENTER) -> tuple[View, ...]:
    """One closed log-zoom cycle; every step differs from its (cyclic) predecessor."""
    if steps < 4:
        raise ValueError("a zoom path needs at least 4 steps")
    # The quarter-step offset avoids equal neighbours at both turning points.
    phase = (np.arange(steps) + 0.25) / steps
    zoom = MAX_ZOOM ** (1 - np.abs(2 * phase - 1))
    views = []
    for factor in zoom:
        ranges = [(float(c - c / factor), float(c + (1 - c) / factor)) for c in center]
        views.append(View(ranges[0], ranges[1]))
    return tuple(views)
