"""Matplotlib ``Axes3D`` camera and DATA box as a GSP ``View3D`` (ARCH-3D-1 stage 3D-6).

The camera restates Matplotlib's own projection (``Axes3D.get_proj``) for a View3D that
carries a ``DataBox3D``: GSP maps DATA into the box exactly as Matplotlib maps its limits
into ``[0, box_aspect_i]``, so the data is sent unchanged and the camera is expressed in
box-world units. The eye, the view axes (elevation, azimuth, roll and vertical axis) and,
in perspective, the focal length are Matplotlib's.

``Axes3D.transData`` maps ``viewLim`` onto the active (square) axes bbox. The GSP plot
rectangle is that bbox or a larger rectangle (room for guide text) given as ``panel_px``,
and the View3D projection fills it:

- orthographic: ``xlim``/``ylim`` are ``viewLim * dist`` mapped onto ``panel_px``,
  including Matplotlib's slightly off-centre window; this is exact for any rectangle;
- perspective: GSP frustums are symmetric (no lens shift), so the camera looks at the
  panel centre with ``tan(fov_y / 2) = h / f`` (``h`` the panel's half height in window
  units). When the panel is centred on Matplotlib's principal point (the pixel of view
  coordinate ``(0, 0)``, see :func:`principal_point_px`) the camera looks along
  Matplotlib's view axis and the projection is exact. A panel centred elsewhere gets the
  W3 approximation (the approved conversion that aims at the window centre, at most about
  half a pixel).

Private Matplotlib attributes (``_dist``, ``_focal_length``, ``_box_aspect``,
``_vertical_axis`` and ``proj3d._view_axes``) are read only on tested versions.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from gsp.protocol import (
    Camera3D,
    DataBox3D,
    OrthographicProjection3D,
    PerspectiveProjection3D,
    View3D,
)

# Matplotlib versions whose mplot3d internals this importer reads (ARCH-3D-1 section F).
# 3.11.2 changes only axis3d draw/tight-bbox plumbing, which the importer does not read; its
# 3D tests pass on the actual installed 3.11.2 with native capture.
TESTED_MATPLOTLIB_VERSIONS = ("3.11.1", "3.11.2")

__all__ = [
    "TESTED_MATPLOTLIB_VERSIONS",
    "axes_data_box",
    "axes_view3d",
    "principal_point_px",
    "untested_version_reason",
]


def untested_version_reason() -> str | None:
    """Why this Matplotlib's private mplot3d state is not trusted, or None."""
    import matplotlib

    if matplotlib.__version__ not in TESTED_MATPLOTLIB_VERSIONS:
        return (
            f"Matplotlib {matplotlib.__version__} is not in the tested list "
            f"{', '.join(TESTED_MATPLOTLIB_VERSIONS)}"
        )
    return None


def axes_data_box(ax: Any) -> DataBox3D:
    """The axes' current limits (Matplotlib margins included) and box aspect.

    ``_box_aspect`` already carries ``set_box_aspect(..., zoom=)`` and Matplotlib's own
    scale, so the box-world space equals Matplotlib's internal one. Callers refuse reversed
    limits, nonlinear scales and other vertical axes first.
    """
    lo_hi = (ax.get_xlim3d(), ax.get_ylim3d(), ax.get_zlim3d())
    limits = tuple((float(lo), float(hi)) for lo, hi in lo_hi)
    aspect = tuple(float(v) for v in np.asarray(ax._box_aspect, dtype=np.float64))
    return DataBox3D(limits, aspect)  # type: ignore[arg-type]


def principal_point_px(ax: Any) -> tuple[float, float]:
    """Display pixel (y up) where Matplotlib's perspective view axis meets the screen.

    ``Axes3D`` projects view coordinate ``(0, 0)`` there; ``viewLim`` is slightly
    off-centre, so this point is not the axes box centre.
    """
    x, y = ax.transData.transform((0.0, 0.0))
    return float(x), float(y)


def axes_view3d(
    ax: Any,
    view_id: str,
    panel_id: str,
    box: DataBox3D,
    panel_px: tuple[float, float, float, float] | None = None,
) -> View3D:
    """The camera of a drawn, z-vertical Axes3D, in the box-world units of ``box``.

    ``panel_px`` is the GSP plot rectangle ``(x0, y0, width, height)`` in display pixels
    (y up). It defaults to the axes bbox. A larger rectangle (room for guide text that
    Matplotlib draws outside the axes box) extends the window exactly: orthographic limits
    grow affinely, and in perspective the field of view grows with the panel height. A
    perspective panel centred on :func:`principal_point_px` is exact; one centred
    elsewhere is aimed at (W3, sub-pixel).
    """
    from importlib import import_module

    # mpl_toolkits ships neither stubs nor a py.typed marker: a dynamic boundary.
    art3d = import_module("mpl_toolkits.mplot3d.art3d")
    proj3d = import_module("mpl_toolkits.mplot3d.proj3d")

    dist = float(ax._dist)
    focal = float(ax._focal_length)
    aspect = np.asarray(box.box_aspect, dtype=np.float64)
    elev = np.deg2rad(art3d._norm_angle(ax.elev))
    azim = np.deg2rad(ax.azim)
    roll = np.deg2rad(art3d._norm_angle(ax.roll))
    toward_eye = np.array([np.cos(elev) * np.cos(azim), np.cos(elev) * np.sin(azim), np.sin(elev)])
    centre = 0.5 * aspect
    vertical = np.array([0.0, 0.0, -1.0 if abs(elev) > np.pi / 2 else 1.0])
    right, up, back = proj3d._view_axes(centre + dist * toward_eye, centre, vertical, roll)
    (wx0, wx1), (wy0, wy1) = ax.viewLim.intervalx, ax.viewLim.intervaly
    bbox = ax.bbox
    sx0, sy0, sw, sh = float(bbox.x0), float(bbox.y0), float(bbox.width), float(bbox.height)
    px0, py0, pw, ph = (sx0, sy0, sw, sh) if panel_px is None else panel_px
    radius = 0.5 * float(np.linalg.norm(aspect))
    if math.isinf(focal):
        eye = centre + dist * toward_eye
        target = centre

        def window(
            lo: float, hi: float, start: float, size: float, p0: float, ps: float
        ) -> tuple[float, float]:
            per_px = (hi - lo) * dist / size
            return (lo * dist + (p0 - start) * per_px, lo * dist + (p0 + ps - start) * per_px)

        projection: OrthographicProjection3D | PerspectiveProjection3D = OrthographicProjection3D(
            xlim=window(wx0, wx1, sx0, sw, px0, pw),
            ylim=window(wy0, wy1, sy0, sh, py0, ph),
            near_far=(0.0, 4.0 * dist + 4.0 * radius),
        )
    else:
        # Panel centre in Matplotlib's projected window units (view coordinates / focal).
        # Axes3D keeps its box square, so one window unit spans the same pixels in x and y.
        cx = wx0 + (px0 + 0.5 * pw - sx0) * (wx1 - wx0) / sw
        cy = wy0 + (py0 + 0.5 * ph - sy0) * (wy1 - wy0) / sh
        half = 0.5 * ph * (wy1 - wy0) / sh
        eye = centre + dist * focal * toward_eye
        forward = -back + (cx / focal) * right + (cy / focal) * up
        forward = forward / np.linalg.norm(forward)
        target = eye + forward * dist * focal
        reach = dist * focal
        near = max(1e-3 * reach, 0.1 * (reach - radius)) if reach > radius else 1e-3 * reach
        # Perspective aspect follows the resolved plot rectangle (square pixels).
        projection = PerspectiveProjection3D(
            fov_y_degrees=math.degrees(2.0 * math.atan(half / focal)),
            near_far=(near, 2.0 * reach + 10.0 * radius),
        )
    camera = Camera3D(
        tuple(float(v) for v in eye),  # type: ignore[arg-type]
        tuple(float(v) for v in target),  # type: ignore[arg-type]
        tuple(float(v) for v in up),  # type: ignore[arg-type]
    )
    return View3D(view_id, panel_id, camera, projection, data_box=box)
