"""Compare a histogram with a filled uncertainty band in separate panels."""

from __future__ import annotations

import numpy as np
import vispy2 as vp
from gsp.protocol import CanvasSize

from launch_common import run


def make_figure() -> vp.Figure:
    figure, grid = vp.subplots(1, 2, canvas_size=CanvasSize.pixel_exact(800, 600))
    histogram, band = grid
    samples = np.random.default_rng(7).normal(size=300)
    histogram.hist(samples, bins=np.linspace(-3, 3, 13), color=[50, 125, 190, 255])
    histogram.fit_data()
    x = np.linspace(-3, 3, 61)
    mean = np.exp(-0.5 * x**2)
    band.fill_between(x, mean - 0.12, mean + 0.12, color=[175, 205, 235, 255])
    band.plot(x, mean, color=[40, 100, 170, 255], width=2)
    band.fit_data()
    return figure


if __name__ == "__main__":
    print(run(make_figure, __doc__, "distribution"))
