"""Exact triangulation of closed monotone band polygons (``fill_between`` regions).

Independent implementation. A closed polygon is a *monotone band* along axis
``a`` when its boundary, starting at a vertex of minimal ``a``, runs with
non-decreasing ``a`` to a vertex of maximal ``a`` and then with non-increasing
``a`` back to the start. Every line perpendicular to ``a`` strictly inside the
band's extent then crosses the boundary exactly twice, once per chain, so both
the nonzero and even-odd fill rules paint exactly the interval between the two
chains, including where the chains cross. Vertical runs (steps, end caps)
appear as jumps between left and right limits of a chain.

Between consecutive breakpoints of both chains each chain is one straight
piece, so the filled set is a trapezoid, or two triangles meeting at the
crossing point when the chains cross inside the strip. Each strip is emitted as
exactly two triangles (possibly degenerate), so the vertex count depends only
on the breakpoints, not on the values. Anything else is rejected.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt


def _chains(
    points: npt.NDArray[np.float64],
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]] | None:
    """Split a closed ring (no repeated closing vertex) into two a-monotone chains."""
    a = points[:, 0]
    start = int(np.argmin(a))
    # Among minimal vertices, start where the ring leaves the minimum increasing.
    ring = np.roll(points, -start, axis=0)
    a = ring[:, 0]
    n = len(ring)
    k = 0
    while k + 1 < n and a[k + 1] >= a[k]:
        k += 1
    first = ring[: k + 1]
    second = np.concatenate([ring[k:], ring[:1]])[::-1]
    # ``second`` runs from the start to the turning vertex once reversed.
    if np.any(np.diff(second[:, 0]) < 0) or np.any(np.diff(first[:, 0]) < 0):
        return None
    if first[0, 0] != second[0, 0] or first[-1, 0] != second[-1, 0]:
        return None
    return first, second


def _right_limit(chain: npt.NDArray[np.float64], x: float) -> float:
    cx = chain[:, 0]
    k = int(np.searchsorted(cx, x, side="right")) - 1
    x0, y0 = chain[k]
    x1, y1 = chain[k + 1]
    return float(y0 + (y1 - y0) * (x - x0) / (x1 - x0))


def _left_limit(chain: npt.NDArray[np.float64], x: float) -> float:
    cx = chain[:, 0]
    k = int(np.searchsorted(cx, x, side="left"))
    x0, y0 = chain[k - 1]
    x1, y1 = chain[k]
    return float(y0 + (y1 - y0) * (x - x0) / (x1 - x0))


def triangulate_band(ring: npt.NDArray[np.float64], axis: int) -> npt.NDArray[np.float64] | None:
    """Return (6 * strips, 2) triangle vertices for a monotone band, or ``None``.

    ``ring`` holds the polygon vertices without the closing repeat. ``axis`` is
    0 for x-monotone (``fill_between``) and 1 for y-monotone (``fill_betweenx``).
    """
    points = np.asarray(ring, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
        return None
    if not np.all(np.isfinite(points)):
        return None
    if axis == 1:
        points = points[:, ::-1]
    chains = _chains(points)
    if chains is None:
        return None
    first, second = chains
    breaks = np.unique(np.concatenate([first[:, 0], second[:, 0]]))
    if len(breaks) < 2:
        return None
    triangles = []
    for xa, xb in zip(breaks[:-1], breaks[1:]):
        p0, p1 = _right_limit(first, xa), _left_limit(first, xb)
        q0, q1 = _right_limit(second, xa), _left_limit(second, xb)
        d0, d1 = p0 - q0, p1 - q1
        if d0 * d1 < 0:  # The chains cross strictly inside the strip.
            t = d0 / (d0 - d1)
            xc = xa + t * (xb - xa)
            yc = p0 + t * (p1 - p0)
            triangles += [(xa, p0), (xa, q0), (xc, yc), (xc, yc), (xb, p1), (xb, q1)]
        else:
            triangles += [(xa, p0), (xb, p1), (xb, q1), (xa, p0), (xb, q1), (xa, q0)]
    result = np.asarray(triangles, dtype=np.float64)
    return result[:, ::-1].copy() if axis == 1 else result


def band_area(triangles: npt.NDArray[np.float64]) -> float:
    """Total unsigned area of a triangle list (for independent verification)."""
    t = np.asarray(triangles, dtype=np.float64).reshape(-1, 3, 2)
    u, v = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    return float(np.sum(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])) / 2)


def rectangular_span(ring: npt.NDArray[np.float64]) -> npt.NDArray[np.float64] | None:
    """Remove redundant collinear samples without admitting backtracking or a second circuit."""
    delta = np.roll(ring, -1, axis=0) - ring
    if not np.all(np.count_nonzero(delta, axis=1) == 1):
        return None
    directions = np.sign(delta)
    corners = ring[np.any(directions != np.roll(directions, 1, axis=0), axis=1)]
    if corners.shape != (4, 2) or any(len(np.unique(col)) != 2 for col in corners.T):
        return None
    return np.asarray(corners[[0, 1, 2, 0, 2, 3]], dtype=np.float64)
