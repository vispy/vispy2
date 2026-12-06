"""Fit a static scene containing a mesh, bounded spheres, and vectors."""

from __future__ import annotations

import vispy2 as vp

from gallery_02_perspective_3d import make_figure as make_gallery_figure
from launch_common import run


def make_figure() -> vp.Figure:
    # The release review requests the explicit shared sphere lighting contract.
    figure = make_gallery_figure(sphere_shading="lambert")
    for axes in figure.axes:
        axes.set_title(None)
    return figure


if __name__ == "__main__":
    print(run(make_figure, __doc__, "geometry3d"))
