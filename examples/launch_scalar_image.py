"""Display a scalar field with a shared color scale, colorbar, and point overlay."""

from __future__ import annotations

import numpy as np
import vispy2 as vp
from gsp.protocol import CanvasSize

from launch_common import run


def make_figure() -> vp.Figure:
    figure, axes = vp.subplots(canvas_size=CanvasSize.pixel_exact(800, 600))
    x = np.linspace(-3, 3, 80)
    y = np.linspace(-2, 2, 60)
    values = (np.sin(x)[None, :] * np.cos(y)[:, None]).astype(np.float32)
    scale = axes.color_scale(cmap="viridis", clim=(-1, 1))
    image = axes.imshow(
        values,
        extent=(-3, 3, -2, 2),
        origin="lower",
        interpolation="nearest",
        color_scale=scale,
    )
    axes.colorbar(scale, label="signal", ticks=[-1, 0, 1], linked_visual_ids=[image.id])
    axes.scatter([-1.5, 0, 1.5], [0.5, 0, -0.5], color=[230, 60, 60, 255], size=14)
    axes.set_xlim(-3, 3)
    axes.set_ylim(-2, 2)
    return figure


if __name__ == "__main__":
    print(run(make_figure, __doc__, "scalar-image"))
