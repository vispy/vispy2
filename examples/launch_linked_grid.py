"""Build mixed 2D/3D subplots and link the two 2D panels' programmatic x limits."""

from __future__ import annotations

import vispy2 as vp
from gsp.protocol import CanvasSize

from launch_common import run


def make_figure() -> vp.Figure:
    figure, grid = vp.subplots(
        2,
        2,
        projection=[["2d", "2d"], ["2d", "3d"]],
        canvas_size=CanvasSize.pixel_exact(800, 600),
        squeeze=False,
    )
    first, second, image, surface = grid.flat
    first.plot([0, 1, 2], [0, 1, 0], color=[40, 110, 200, 255], width=3)
    second.scatter([0, 1, 2], [0.2, 0.7, 0.4], color=[220, 80, 60, 255], size=15)
    image.hist([0.1, 0.2, 0.8, 1.1, 1.3, 1.6], bins=[0, 0.5, 1, 1.5, 2])
    for axes in (first, second, image):
        axes.fit_data()
    figure.link_axes(first, second, x=True, y=False)
    first.set_xlim(-0.2, 2.2)
    surface.mesh([[-1, -1, 0], [1, -1, 0], [0, 1, 1]], [[0, 1, 2]], color=[60, 120, 220, 255])
    surface.fit_camera()
    return figure


if __name__ == "__main__":
    print(run(make_figure, __doc__, "linked-grid"))
