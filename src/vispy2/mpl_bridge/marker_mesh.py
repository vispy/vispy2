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
from ._arrays import _frozen

Array = npt.NDArray[np.float64]
_MAX_VERTICES = 600_000


@dataclass(frozen=True, slots=True)
class MarkerMesh:
    offsets_px: Array
    face_count: int
    edges: Array
    alternate: tuple[int, int, Array] | None = None


def two_tone(first: MarkerMesh, second: MarkerMesh, color: Array) -> MarkerMesh | None:
    """Keep both face/edge passes adjacent within each marker in painter order."""
    start = len(first.offsets_px)
    if (start + len(second.offsets_px)) * len(first.edges) > _MAX_VERTICES:
        return None
    return MarkerMesh(
        _frozen(np.concatenate([first.offsets_px, second.offsets_px]), np.float64),
        first.face_count,
        first.edges,
        (start, start + second.face_count, _frozen(color, np.float64)),
    )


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
            # At the tip of a retraced spoke a round join sweeps a semicircle.
            if join != "round" or prev @ cur >= 0:
                continue
            turn = 0.0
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
                # Agg bevels a miter longer than the stroke width in pixels, in half widths.
                if divisor * width**2 >= 2:
                    joins.extend([outer, p + radius * (prev + cur) / divisor, inner])
    return np.concatenate([body, np.asarray(joins).reshape(-1, 2)])


def round_strokes(
    strokes: Array, size: float, width: float, colors: Array, dpi: float
) -> MarkerMesh | None:
    """Tessellate independent capsules. Segment offsets only allow flat caps."""
    if not (0 < size <= 4096 and 0 < width <= 256 and 0 < dpi <= 2400):
        return None
    scale = dpi / 72
    radius = width * scale / 2
    steps = 2 * max(2, math.ceil(math.pi * math.sqrt(radius / 0.4) / 2))
    if (steps + 1) * 6 * len(strokes) * len(colors) > _MAX_VERTICES:
        return None
    triangles = []
    for a, b in strokes * (size * scale):
        vector = b - a
        length = np.linalg.norm(vector)
        if not np.isfinite(length) or length <= 1e-10:
            return None
        tangent = vector / length
        normal = np.array([-tangent[1], tangent[0]])
        theta = np.linspace(0, math.pi, steps + 1)[:, None]
        arc = radius * (np.cos(theta) * normal - np.sin(theta) * tangent)
        arc[-1] = -arc[0]
        u = arc[0]
        triangles.extend([a - u, a + u, b - u, b - u, a + u, b + u])
        for first, last in zip(arc[:-1], arc[1:], strict=True):
            triangles.extend([a, a + first, a + last, b, b - first, b - last])
    offsets = np.asarray(triangles)
    if not np.isfinite(offsets).all() or np.max(np.abs(offsets)) > 8192:
        return None
    return MarkerMesh(_frozen(offsets, np.float64), 0, _frozen(colors, np.float64))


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
        rings = []
        for points, _ in paths:
            # Explicit LINETO back to the start closes the fill but does not
            # join the two stroke ends. A retraced asterisk encloses no area.
            if np.array_equal(points[0], points[-1]):
                points = points[:-1]
            if len(points) % 2 == 0 and np.all(points[1::2] == points[1]):
                continue
            rings.append(points)
        errors, faces = patches.fill_triangles(rings)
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
    if mesh.alternate is not None:
        start, end, color = mesh.alternate
        rgba[:, start:end] = color
    return PrimitiveVisual(
        visual_id,
        PrimitiveTopology.TRIANGLE_LIST,
        _frozen(np.repeat(positions, count, axis=0), np.float64),
        colors=_frozen(np.rint(rgba.reshape(-1, 4) * 255), np.uint8),
        coordinate_space=CoordinateSpace.DATA,
        offsets_px=_frozen(np.tile(mesh.offsets_px, (len(positions), 1)), np.float64),
    )
