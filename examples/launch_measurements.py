"""Plot measured samples, a reference line, and an explicit text annotation."""

from __future__ import annotations

import numpy as np
import vispy2 as vp
from gsp.protocol import CanvasSize

from launch_common import run


def make_figure() -> vp.Figure:
    figure, axes = vp.subplots(canvas_size=CanvasSize.pixel_exact(800, 600))
    x = np.arange(6, dtype=np.float32)
    y = np.array([0.3, 0.8, 0.7, 1.4, 1.2, 1.8], dtype=np.float32)
    axes.plot(x, 0.3 * x + 0.2, color=[90, 90, 90, 255], width=2)
    axes.scatter(x, y, color=[40, 110, 200, 255], size=12)
    axes.text([0.4], [1.9], ["measured signal"], font_size_px=18)
    axes.set_xlim(-0.4, 5.4)
    axes.set_ylim(0, 2.2)
    return figure


if __name__ == "__main__":
    print(run(make_figure, __doc__, "measurements"))
