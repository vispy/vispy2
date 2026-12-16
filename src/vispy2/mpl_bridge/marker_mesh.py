"""Small vector marker templates beyond the analytic point/marker vocabulary.

Keep the data anchor separate from the display geometry. Each template is
triangulated once, then the renderer projects the anchors, even after zoom.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np
import numpy.typing as npt

from . import patches
from .stock_markers import _snapshot as _frozen

Array = npt.NDArray[np.float64]
_MAX_VERTICES = 600_000


@dataclass(frozen=True, slots=True)
class MarkerMesh:
    offsets_px: Array
    face_count: int
    edges: Array


def _outline(points: Array, closed: bool, width: float, join: str) -> Array:
    """Butt-ended strips and outer joins. Only opaque edge paint may overlap."""
    start = points if closed else points[:-1]
    end = np.roll(points, -1, axis=0) if closed else points[1:]
    delta = end - start
    norm = np.linalg.norm(delta, axis=1)
    if np.any(norm <= 1e-10):
        return np.empty((0, 2))
    normals = np.column_stack((-delta[:, 1], delta[:, 0])) / norm[:, None]
    left = normals * (width / 2)
    a, b, c, d = start - left, start + left, end - left, end + left
    body = np.stack([a, b, c, c, b, d], axis=1).reshape(-1, 2)
    joins = []
    for i in range(0 if closed else 1, len(start)):
        p = start[i]
        prev, cur = normals[i - 1], normals[i]
        turn = prev[0] * cur[1] - prev[1] * cur[0]
        if abs(turn) <= 1e-10:
            continue
        radius = -math.copysign(width / 2, turn)
        outer, inner = p + radius * prev, p + radius * cur
        if join == "round":
            angle = math.atan2(turn, float(prev @ cur))
            steps = max(1, math.ceil(abs(angle) * math.sqrt(width / 0.8)))
            theta = math.atan2(prev[1], prev[0]) + np.linspace(0, angle, steps + 1)
            arc = p + radius * np.column_stack((np.cos(theta), np.sin(theta)))
            for first, last in zip(arc[:-1], arc[1:], strict=True):
                joins.extend([p, first, last])
        else:
            joins.extend([p, outer, inner])
            if join == "miter":
                divisor = 1 + float(prev @ cur)
                if divisor < 0.02:  # Agg's miter limit is ten half widths.
                    return np.empty((0, 2))
                joins.extend([outer, p + radius * (prev + cur) / divisor, inner])
    return np.concatenate([body, np.asarray(joins).reshape(-1, 2)])


def template(
    path: Any, size: float, width: float, join: str, edges: Array, filled: bool, dpi: float
) -> MarkerMesh | None:
    """Resolve one solid paint profile in reference pixels, rejecting unsafe expansion."""
    if not (
        0 < size <= 4096
        and 0 <= width <= 256
        and 0 < dpi <= 2400
        and 1 <= len(edges) <= _MAX_VERTICES // 3
    ):
        return None
    if width and (join not in ("miter", "round", "bevel") or np.any(edges[:, 3] != 1)):
        return None
    if len(path.vertices) > 256:
        return None
    scale = size * dpi / 72
    errors, paths = patches.flatten_path(path, np.diag([scale, scale, 1.0]), np.eye(2))
    if errors or not paths or sum(len(p) for p, _ in paths) > 512:
        return None
    faces = np.empty((0, 2))
    if filled:
        errors, faces = patches.fill_triangles([points for points, _ in paths])
        if errors:
            return None
    parts = [faces]
    if width:
        for points, closed in paths:
            strip = _outline(points, closed, width * dpi / 72, join)
            if not len(strip):
                return None
            parts.append(strip)
    offsets = np.concatenate(parts)
    if (
        not len(offsets)
        or len(offsets) * len(edges) > _MAX_VERTICES
        or not np.isfinite(offsets).all()
        or np.max(np.abs(offsets)) > 8192
    ):
        return None
    return MarkerMesh(_frozen(offsets, np.float64), len(faces), _frozen(edges, np.float64))


def compile_mesh(mesh: MarkerMesh, visual_id: str, positions: Array, colors: Array) -> Any:
    from gsp.protocol import CoordinateSpace, PrimitiveTopology, PrimitiveVisual

    count = len(mesh.offsets_px)
    rgba = np.empty((len(positions), count, 4))
    rgba[:, : mesh.face_count] = colors[:, None, :]
    rgba[:, mesh.face_count :] = mesh.edges[:, None, :]
    return PrimitiveVisual(
        visual_id,
        PrimitiveTopology.TRIANGLE_LIST,
        _frozen(np.repeat(positions, count, axis=0), np.float64),
        colors=_frozen(np.rint(rgba.reshape(-1, 4) * 255), np.uint8),
        coordinate_space=CoordinateSpace.DATA,
        offsets_px=_frozen(np.tile(mesh.offsets_px, (len(positions), 1)), np.float64),
    )
