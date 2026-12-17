"""One convex polygon repeated at DATA offsets, such as the cells of ``hexbin``."""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt

from ._arrays import _frozen, cycled

Array = npt.NDArray[np.float64]

MAX_TRIANGLES = 250_000
# Neighbouring cells may overlap by rounding of their offsets, relative to the cell size.
CONTACT_TOLERANCE = 1e-9
# Disjoint copies of one polygon put few centres in a cell of its bounding-box size.
MAX_CELL_CENTRES = 64
# Values held at once when projecting a polygon onto its own side normals.
MAX_PROJECTED = 2**20


def is_repeated(artist: Any) -> bool:
    """Whether explicit offsets displace the paths in the units of another transform."""
    from matplotlib.transforms import AffineDeltaTransform

    return (
        getattr(artist, "_offsets") is not None
        and type(artist.get_offset_transform()) is AffineDeltaTransform
    )


def extract(artist: Any, ax: Any) -> tuple[list[str], dict[str, Any]]:
    """Place the polygon at every offset and split each copy into a triangle fan.

    Under an affine data transform ``T``, Matplotlib draws ``T(v) + (T(o) - T(0))``,
    which is ``T(v + o)``. Faces stay in offset order. Fully transparent faces
    and edges paint nothing and are omitted. ``source_cell_ids`` keeps the offset
    index of each triangle.

    Edges follow in one path visual after all the faces. A later face can only cover
    an earlier stroke within half a line width of its own boundary, where its own
    stroke paints next. This needs disjoint cells, opaque paint, one width and a
    stroke on every painted face.
    """
    paths = artist.get_paths()
    reasons = _placement_reasons(artist, ax)
    if len(paths) != 1:
        reasons.append("offset polygon collections must repeat one polygon")
    if reasons:
        return reasons, {}
    ring = _ring(paths[0])
    if ring is None:
        return ["offset polygons must be one closed straight convex ring"], {}
    offsets = np.asarray(np.ma.filled(artist.get_offsets(), np.nan), dtype=np.float64)
    if not offsets.size:
        return ["empty polygon collection"], {}
    if not np.all(np.isfinite(offsets)):
        return ["masked or nonfinite polygon offsets are unsupported"], {}
    count, sides = len(offsets), len(ring)
    if count * (sides - 2) > MAX_TRIANGLES:
        return [f"more than {MAX_TRIANGLES} triangles"], {}
    cells = offsets[:, None] + ring
    with np.errstate(over="ignore"):
        native = cells.astype(np.float32).astype(np.float64)
    if not (np.all(_convex(cells)) and np.all(_convex(native))):
        return ["offset polygon vertices exceed float32 precision"], {}

    faces = np.asarray(artist.get_facecolor(), dtype=np.float64).reshape(-1, 4)
    if not faces.size:
        return ["unfilled polygons are unsupported"], {}
    faces = cycled(faces, (count, 4))
    if not np.all(np.isfinite(faces)):
        return ["nonfinite polygon colours"], {}
    visible = faces[:, 3] > 0
    if not visible.any():
        return ["no visible polygon"], {}
    reasons, edges = _edge_paint(artist, faces)
    if not reasons and edges is not None and not _disjoint(ring, offsets):
        reasons = ["offset polygon edge strokes require disjoint polygons"]
    if reasons:
        return reasons, {}

    fan = np.asarray([[0, i, i + 1] for i in range(1, sides - 1)], dtype=np.intp).ravel()
    data: dict[str, Any] = {
        "positions": _frozen(cells[visible][:, fan].reshape(-1, 2), np.float64),
        "colors": _frozen(np.repeat(faces[visible], len(fan), axis=0), np.float64),
        "source_cell_ids": _frozen(np.repeat(np.flatnonzero(visible), sides - 2), np.int64),
    }
    if edges is not None:
        stroked = edges[:, 3] > 0
        loop = np.r_[np.arange(sides), 0]
        data.update(
            # The two round caps at the closing vertex equal a round join.
            outline=_frozen(cells[stroked][:, loop].reshape(-1, 2), np.float64),
            outline_lengths=(len(loop),) * int(stroked.sum()),
            outline_color=_frozen(edges[stroked], np.float64),
            outline_width=float(np.atleast_1d(artist.get_linewidth())[0]),
            cap="round",
            join="round",
        )
    return [], data


def _placement_reasons(artist: Any, ax: Any) -> list[str]:
    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("polygons are not in data coordinates")
    if getattr(artist.get_offset_transform(), "_base_transform") is not ax.transData:
        reasons.append("polygon offsets are not in data coordinates")
    if not ax.transData.is_affine:
        reasons.append("polygon offsets require an affine data transform")
    if len(artist.get_transforms()):
        reasons.append("scaled polygon collections are unsupported")
    if artist.get_hatch():
        reasons.append("hatch")
    return reasons


def _ring(path: Any) -> Array | None:
    """The distinct vertices of a closed straight strictly convex path."""
    from matplotlib.path import Path

    codes, vertices = path.codes, np.asarray(path.vertices, dtype=np.float64)
    if (
        codes is None
        or len(codes) < 4
        or codes[0] != Path.MOVETO
        or codes[-1] != Path.CLOSEPOLY
        or np.any(codes[1:-1] != Path.LINETO)
        or not np.all(np.isfinite(vertices))
    ):
        return None
    ring: Array = vertices[:-1]
    return ring if _convex(ring[None])[0] else None


def _convex(cells: Array) -> npt.NDArray[np.bool_]:
    """Whether each ``(N, K, 2)`` ring turns strictly one way, exactly once around."""
    with np.errstate(all="ignore"):
        sides = np.roll(cells, -1, axis=1) - cells
        following = np.roll(sides, -1, axis=1)
        cross = sides[..., 0] * following[..., 1] - sides[..., 1] * following[..., 0]
        dot = np.sum(sides * following, axis=2)
        total = np.abs(np.sum(np.arctan2(cross, dot), axis=1))
        one_way = np.all(cross > 0, axis=1) | np.all(cross < 0, axis=1)
        result: npt.NDArray[np.bool_] = one_way & (np.abs(total - 2 * np.pi) < 1e-3)
    return result


def _edge_paint(artist: Any, faces: Array) -> tuple[list[str], Array | None]:
    """Resolved edge RGBA per cell, or None when no edge is painted."""
    edges = np.asarray(artist.get_edgecolor(), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=np.float64))
    if not (edges.size and np.any(edges[:, 3] != 0) and np.any(widths != 0)):
        return [], None
    edges = cycled(edges, (len(faces), 4))
    reasons = []
    if not np.all(np.isfinite(widths)) or np.any(widths <= 0) or np.ptp(widths) != 0:
        reasons.append("offset polygon edges require one finite positive width")
    if any(dashes is not None for _, dashes in artist.get_linestyle()):
        reasons.append("dashed offset polygon edges are unsupported")
    if str(artist.get_joinstyle() or "round") != "round":
        reasons.append("offset polygon edges require round joins")
    if artist.get_snap() or not np.all(artist.get_antialiased()):
        reasons.append("offset polygon edges must be unsnapped and antialiased")
    if (
        not np.all(np.isfinite(edges))
        or np.any((edges[:, 3] != 0) & (edges[:, 3] != 1))
        or np.any((faces[:, 3] != 0) & (faces[:, 3] != 1))
        or np.any((faces[:, 3] == 1) & (edges[:, 3] != 1))
    ):
        reasons.append("offset polygon edges require opaque faces, each with an opaque edge")
    return reasons, edges


def _disjoint(ring: Array, offsets: Array) -> bool:
    """Whether no two copies of a convex ring share interior area.

    Two copies of one convex polygon are disjoint exactly when the normal of one of its
    sides separates them. Only copies whose bounding boxes meet are compared, found
    by sorting the offsets into a grid of that size.
    """
    if len(offsets) == 1:
        return True
    low, size = ring.min(axis=0), np.ptp(ring, axis=0)
    unit = (ring - low) / size
    centres = (offsets - offsets.min(axis=0)) / size
    if np.max(centres) >= 2**30:
        return False  # The grid keys below must stay exact in int64.
    sides = np.roll(unit, -1, axis=0) - unit
    normals = np.stack([sides[:, 1], -sides[:, 0]], axis=1)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    chunk = max(1, MAX_PROJECTED // len(unit))
    extents = np.concatenate(
        [
            np.ptp(unit @ normals[start : start + chunk].T, axis=0)
            for start in range(0, len(normals), chunk)
        ]
    )

    grid = np.floor(centres).astype(np.int64)
    stride = int(grid[:, 1].max()) + 3  # Spare rows keep neighbouring columns apart.
    keys = grid[:, 0] * stride + grid[:, 1]
    order = np.argsort(keys, kind="stable")
    keys, centres = keys[order], centres[order]
    for shift in (0, 1, stride - 1, stride, stride + 1):
        start = np.searchsorted(keys, keys + shift, side="left")
        stop = np.searchsorted(keys, keys + shift, side="right")
        if np.max(stop - start) > MAX_CELL_CENTRES:
            return False
        if shift == 0:
            start = np.arange(len(keys)) + 1
        for step in range(int(np.max(stop - start))):
            first = np.flatnonzero(start + step < stop)
            delta = centres[start[first] + step] - centres[first]
            separated = np.abs(delta @ normals.T) >= extents - CONTACT_TOLERANCE
            if not np.all(np.any(separated, axis=1)):
                return False
    return True
