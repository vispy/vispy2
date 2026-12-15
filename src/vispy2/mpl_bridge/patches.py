"""Exact DATA geometry for general Matplotlib patches: flattening, nonzero fill, outlines.

Provenance: independent implementation for the VisPy2 Matplotlib bridge.

A patch path is mapped to DATA coordinates with its affine patch transform, and
Bezier segments are flattened with Matplotlib's own ``Path.iter_bezier``
decomposition and ``BezierSegment`` evaluation. The number of uniform parameter
steps per curve bounds the chord deviation in source canvas pixels by
``TOLERANCE_PX``: for a degree-``d`` segment the deviation is at most
``d (d - 1) max|second difference| / (8 n^2)``.

Filling follows Agg's nonzero winding rule. The qualified subset is a set of
simple rings (no self-contact) whose pairwise relation is either disjoint
interiors (touching boundaries allowed) or strict nesting without contact. Each
nested region is filled when the summed orientation of its enclosing rings is
nonzero, and is triangulated as a polygon with holes (hole bridging, then ear
clipping). Every triangulation is verified: all triangles are counter-clockwise
and their area equals the region area. Anything else is a reason string.

Importing this module does not import Matplotlib.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import numpy as np
import numpy.typing as npt

if TYPE_CHECKING:
    from matplotlib.bezier import BezierSegment
    from matplotlib.path import Path

TOLERANCE_PX = 0.05
MAX_VERTICES = 4096
MAX_EAR_TESTS = 2 * MAX_VERTICES**2
_AREA_RTOL = 1e-9

Array = npt.NDArray[np.float64]


def _bezier_pieces(path: Path) -> Iterator[tuple[BezierSegment, int]]:
    """Yield ``(segment, code)`` pairs from ``Path.iter_bezier``.

    Matplotlib's bundled stubs declare bare segments, while the runtime yields
    pairs. Read that method dynamically to preserve the runtime signature.
    """
    for segment, code in getattr(path, "iter_bezier")(simplify=False, remove_nans=False):
        yield segment, code


def flatten_path(
    path: Any, affine: Array, to_px: Array
) -> tuple[list[str], list[tuple[Array, bool]]]:
    """Return DATA subpaths ``(vertices, closed)`` of ``path`` after ``affine``.

    ``affine`` is the 3x3 patch transform; ``to_px`` the 2x2 linear part of the
    DATA-to-canvas transform, used only to choose the flattening step count.
    Consecutive duplicate vertices are removed; a closed subpath does not repeat
    its first vertex. Subpaths without a segment are dropped.
    """
    from matplotlib.path import Path

    vertices = np.asarray(path.vertices, dtype=np.float64)
    codes = None if path.codes is None else np.asarray(path.codes)
    if codes is not None and np.any(codes == Path.STOP):
        return ["paths with STOP codes are unsupported"], []
    used = vertices if codes is None else vertices[codes != Path.CLOSEPOLY]
    if not np.all(np.isfinite(used)):
        return ["masked or nonfinite path vertices"], []
    if len(vertices) == 0:
        return [], []
    mapped = vertices @ affine[:2, :2].T + affine[:2, 2]
    data_path = Path(mapped, codes)
    subpaths: list[tuple[list[Array], bool]] = []
    total = 0
    for segment, code in _bezier_pieces(data_path):
        control = np.asarray(segment.control_points, dtype=np.float64)
        if code == Path.MOVETO:
            subpaths.append(([control[0]], False))
            continue
        points, closed = subpaths[-1]
        degree = len(control) - 1
        if degree == 1:
            points.append(control[1])
        else:
            second = np.diff(control @ to_px.T, n=2, axis=0)
            bound = degree * (degree - 1) * float(np.max(np.hypot(*second.T))) / 8.0
            steps = max(1, math.ceil(math.sqrt(bound / TOLERANCE_PX)))
            total += steps
            if total > MAX_VERTICES:
                return [f"flattened patch has more than {MAX_VERTICES} vertices"], []
            points.extend(np.asarray(segment(np.linspace(0, 1, steps + 1)[1:]), dtype=np.float64))
        if code == Path.CLOSEPOLY:
            subpaths[-1] = (points, True)
            subpaths.append(([points[0]], False))  # Agg restarts at the closed start.
        total += 1
        if total > MAX_VERTICES:
            return [f"flattened patch has more than {MAX_VERTICES} vertices"], []
    result = []
    for points, closed in subpaths:
        run = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        run = run[np.r_[True, np.any(run[1:] != run[:-1], axis=1)]]
        if closed and len(run) > 1 and np.array_equal(run[0], run[-1]):
            run = run[:-1]
        if len(run) >= 2:
            result.append((run, closed))
    return [], result


def signed_area(ring: Array) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _orient(a: Array, b: Array, c: Array) -> Array:
    return (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (
        c[..., 0] - a[..., 0]
    )


def _contacts(a0: Array, a1: Array, b0: Array, b1: Array, eps: float) -> npt.NDArray[np.bool_]:
    """Pairwise segment contact (crossing, touching or collinear overlap), conservative."""
    a0, a1 = a0[:, None], a1[:, None]
    b0, b1 = b0[None], b1[None]
    d1, d2 = _orient(b0, b1, a0), _orient(b0, b1, a1)
    d3, d4 = _orient(a0, a1, b0), _orient(a0, a1, b1)
    d1, d2, d3, d4 = (np.where(np.abs(d) <= eps, 0.0, d) for d in (d1, d2, d3, d4))
    straddle = (d1 * d2 <= 0) & (d3 * d4 <= 0)
    collinear = (d1 == 0) & (d2 == 0) & (d3 == 0) & (d4 == 0)
    boxes = np.ones(straddle.shape, dtype=bool)
    for i in range(2):
        boxes &= np.maximum(a0[..., i], a1[..., i]) >= np.minimum(b0[..., i], b1[..., i])
        boxes &= np.maximum(b0[..., i], b1[..., i]) >= np.minimum(a0[..., i], a1[..., i])
    return np.where(collinear, boxes, straddle & boxes)


def _eps(points: Array) -> float:
    scale = float(np.max(np.abs(points))) if len(points) else 1.0
    return 1e-12 * max(scale, 1e-300) ** 2


def _collinear(ring: Array) -> bool:
    """All vertices on one line: the ring encloses no area and Agg paints no fill."""
    far = ring[np.argmax(np.hypot(*(ring - ring[0]).T))]
    return bool(np.all(np.abs(_orient(ring[0], far, ring)) <= _eps(ring)))


def is_simple(ring: Array, *, closed: bool = True) -> bool:
    """Check a closed ring or open stroke for self-contact or a zero-angle spike."""
    n = len(ring) if closed else len(ring) - 1
    if n < (3 if closed else 1):
        return False
    starts = ring[:n]
    ends = np.roll(ring, -1, axis=0) if closed else ring[1:]
    eps = _eps(ring)
    idx = np.arange(n)
    for start in range(0, n, 64):
        block = slice(start, start + 64)
        hits = _contacts(starts[block], ends[block], starts, ends, eps)
        distance = np.abs(idx[block, None] - idx[None])
        if np.any(hits & (distance > 1) & (distance < (n - 1 if closed else n))):
            return False
    prev = np.roll(ring, 1, axis=0) if closed else ring[:-2]
    middle = ring if closed else ring[1:-1]
    following = ends if closed else ring[2:]
    turn = _orient(prev, middle, following)
    dot = np.sum((middle - prev) * (following - middle), axis=1)
    return not np.any((np.abs(turn) <= eps) & (dot < 0))


def simple_stroke(points: Array, closed: bool) -> bool:
    """Agg covers a stroke once, even where a native polyline could double-paint."""
    return len(points) <= MAX_VERTICES and is_simple(points, closed=closed)


def _inside(point: Array, ring: Array) -> bool:
    """Strict point-in-ring by crossing number (``point`` must not lie on the ring)."""
    x, y = point
    a, b = ring, np.roll(ring, -1, axis=0)
    cross = (a[:, 1] > y) != (b[:, 1] > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xs = a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return bool(np.count_nonzero(cross & (xs > x)) % 2)


def _box(ring: Array) -> Array:
    return np.concatenate([ring.min(axis=0), ring.max(axis=0)])


def _triangles_overlap(t: Array, u: Array) -> bool:
    """Positive-area overlap of two counter-clockwise triangles (separating axes)."""
    for tri, other in ((t, u), (u, t)):
        for k in range(3):
            a, b = tri[k], tri[(k + 1) % 3]
            normal = np.array([b[1] - a[1], a[0] - b[0]])
            span = np.ptp(tri @ normal) + np.ptp(other @ normal)
            low = (other @ normal).min()
            high = (tri @ normal).max()
            if low >= high - 1e-12 * max(span, 1e-300):
                return False
    return True


def _disjoint_interiors(a: list[Array], b: list[Array]) -> bool:
    for t in a:
        tb = _box(t)
        for u in b:
            ub = _box(u)
            if np.any(tb[2:] < ub[:2]) or np.any(ub[2:] < tb[:2]):
                continue
            if _triangles_overlap(t, u):
                return False
    return True


def _ear_clip(
    points: Array, order: list[int], *, preserve_vertices: bool = False
) -> list[tuple[int, int, int]] | None:
    """Ear clipping of a counter-clockwise (possibly bridged) polygon; None on failure."""
    eps = _eps(points)
    poly = list(order)
    triangles: list[tuple[int, int, int]] = []

    def turn(i: int, j: int, k: int) -> float:
        return float(_orient(points[i], points[j], points[k]))

    work = 0
    guard = 0
    i = 0
    while len(poly) > 3:
        guard += 1
        if guard > 4 * len(poly) + 16:
            return None
        n = len(poly)
        p, c, q = poly[(i - 1) % n], poly[i % n], poly[(i + 1) % n]
        t = turn(p, c, q)
        if abs(t) <= eps:
            # Collinear: drop c only when it lies between p and q (no area lost).
            # Indexed meshes must keep shared vertices to avoid T-junctions.
            if not preserve_vertices and np.dot(points[c] - points[p], points[q] - points[c]) > 0:
                poly.pop(i % n)
                guard = 0
                continue
            i += 1
            continue
        if t > 0:
            work += n
            if preserve_vertices and work > MAX_EAR_TESTS:
                raise OverflowError("planar tessellation exceeds the candidate work limit")
            tri = points[[p, c, q]]
            others = points[poly]
            coincident = np.zeros(len(poly), dtype=bool)
            for w in tri:
                coincident |= np.all(others == w, axis=1)
            inside = (
                (_orient(tri[0], tri[1], others) >= -eps)
                & (_orient(tri[1], tri[2], others) >= -eps)
                & (_orient(tri[2], tri[0], others) >= -eps)
            )
            ear = not np.any(inside & ~coincident)
            if ear:
                triangles.append((p, c, q))
                poly.pop(i % n)
                guard = 0
                continue
        i += 1
    if len(poly) == 3:
        if turn(*poly) > eps:
            triangles.append((poly[0], poly[1], poly[2]))
        elif turn(*poly) < -eps:
            return None
    return triangles


def _bridge(points: Array, outer: list[int], hole: list[int]) -> list[int] | None:
    """Splice ``hole`` (clockwise) into ``outer`` (counter-clockwise) via a visible vertex."""
    m = max(hole, key=lambda k: (points[k, 0], points[k, 1]))
    mx, my = points[m]
    best, best_x = None, math.inf
    n = len(outer)
    for e in range(n):
        a, b = outer[e], outer[(e + 1) % n]
        ay, by = points[a, 1], points[b, 1]
        if (ay - my) * (by - my) > 0 or ay == by:
            continue
        x = points[a, 0] + (my - ay) * (points[b, 0] - points[a, 0]) / (by - ay)
        if mx <= x < best_x:
            best_x, best = x, e
    if best is None:
        return None
    a, b = outer[best], outer[(best + 1) % len(outer)]
    candidate = best if points[a, 0] >= points[b, 0] else (best + 1) % n
    if not (points[outer[candidate], 0] == best_x and points[outer[candidate], 1] == my):
        hit = np.array([best_x, my])
        tri = np.array([points[m], hit, points[outer[candidate]]])
        if _orient(*tri) < 0:
            tri = tri[[0, 2, 1]]
        chosen = candidate
        best_key = None
        for k in range(n):
            v = points[outer[k]]
            prev, nxt = points[outer[k - 1]], points[outer[(k + 1) % n]]
            if _orient(prev, v, nxt) > 0 or k == candidate:
                continue  # Only reflex vertices can block the bridge.
            if (
                _orient(tri[0], tri[1], v) >= 0
                and _orient(tri[1], tri[2], v) >= 0
                and _orient(tri[2], tri[0], v) >= 0
            ):
                d = v - points[m]
                key = (abs(math.atan2(d[1], d[0])), float(np.hypot(*d)))
                if best_key is None or key < best_key:
                    best_key, chosen = key, k
        candidate = chosen
    p = outer[candidate]
    # The bridge must not touch any other edge.
    seg0, seg1 = points[[m]], points[[p]]
    edges = [(outer[k], outer[(k + 1) % n]) for k in range(n)]
    edges += [(hole[k], hole[(k + 1) % len(hole)]) for k in range(len(hole))]
    edges = [e for e in edges if m not in e and p not in e]
    if edges:
        pairs = np.array(edges)
        if np.any(_contacts(seg0, seg1, points[pairs[:, 0]], points[pairs[:, 1]], _eps(points))):
            return None
    start = hole.index(m)
    loop = hole[start:] + hole[:start]
    return outer[: candidate + 1] + loop + [m, p] + outer[candidate + 1 :]


def _triangulate_region(outer: Array, holes: list[Array]) -> Array | None:
    """Triangles (K, 3, 2) of ``outer`` minus ``holes``, verified by area; None on failure."""
    if signed_area(outer) < 0:
        outer = outer[::-1]
    holes = [h if signed_area(h) < 0 else h[::-1] for h in holes]
    points = np.concatenate([outer, *holes]) if holes else outer
    order = list(range(len(outer)))
    offset = len(outer)
    rings = []
    for h in holes:
        rings.append(list(range(offset, offset + len(h))))
        offset += len(h)
    rings.sort(key=lambda r: -float(points[r, 0].max()))
    for hole in rings:
        bridged = _bridge(points, order, hole)
        if bridged is None:
            return None
        order = bridged
    edges = np.diff(np.r_[outer, outer[:1]], axis=0)
    turns = edges[:, 0] * np.roll(edges[:, 1], -1) - edges[:, 1] * np.roll(edges[:, 0], -1)
    if not holes and np.all(turns >= -_eps(outer)):
        triangles = [(0, k, k + 1) for k in range(1, len(outer) - 1)]
    else:
        found = _ear_clip(points, order)
        if found is None:
            return None
        triangles = found
    if not triangles:
        return None
    tris: Array = points[np.asarray(triangles)]
    areas = 0.5 * _orient(tris[:, 0], tris[:, 1], tris[:, 2])
    expected = signed_area(outer) + sum(signed_area(h) for h in holes)
    if np.any(areas < -_eps(points)) or not math.isclose(
        float(areas.sum()), expected, rel_tol=_AREA_RTOL, abs_tol=_eps(points)
    ):
        return None
    return tris[areas > 0]


def fill_triangles(rings: list[Array]) -> tuple[list[str], Array]:
    """Nonzero-winding fill of closed ``rings`` as (K*3, 2) DATA triangle vertices.

    Zero-area rings paint nothing and are dropped. Returns reasons when the
    rings fall outside the qualified subset or a triangulation cannot be verified.
    """
    rings = [r for r in rings if len(r) >= 3 and not _collinear(r)]
    if not rings:
        return [], np.empty((0, 2))
    for ring in rings:
        if not is_simple(ring):
            return ["self-intersecting or self-touching patch rings are unsupported"], np.empty(
                (0, 2)
            )
    count = len(rings)
    boxes = [_box(r) for r in rings]
    pieces: dict[int, list[Array]] = {}
    parent_candidates: list[list[int]] = [[] for _ in rings]
    eps = _eps(np.concatenate(rings))
    for i in range(count):
        for j in range(i + 1, count):
            bi, bj = boxes[i], boxes[j]
            if np.any(bi[2:] < bj[:2]) or np.any(bj[2:] < bi[:2]):
                continue
            a, b = rings[i], rings[j]
            touch = np.any(_contacts(a, np.roll(a, -1, axis=0), b, np.roll(b, -1, axis=0), eps))
            if touch:
                for k in (i, j):
                    if k not in pieces:
                        tri = _triangulate_region(rings[k], [])
                        if tri is None:
                            return ["patch ring triangulation could not be verified"], np.empty(
                                (0, 2)
                            )
                        pieces[k] = list(tri)
                if not _disjoint_interiors(pieces[i], pieces[j]):
                    return ["overlapping or nested-touching patch rings are unsupported"], np.empty(
                        (0, 2)
                    )
            elif _inside(b[0], a):
                parent_candidates[j].append(i)
            elif _inside(a[0], b):
                parent_candidates[i].append(j)
    areas = [abs(signed_area(r)) for r in rings]
    parent = [min(c, key=lambda k: areas[k]) if c else None for c in parent_candidates]
    winding: list[int] = []
    for k in range(count):
        w = 0
        node: int | None = k
        while node is not None:
            w += 1 if signed_area(rings[node]) > 0 else -1
            node = parent[node]
        winding.append(w)
    out = []
    for k in range(count):
        if winding[k] == 0:
            continue
        holes = [rings[c] for c in range(count) if parent[c] == k]
        tri = _triangulate_region(rings[k], holes)
        if tri is None:
            return ["patch triangulation could not be verified"], np.empty((0, 2))
        out.append(tri.reshape(-1, 2))
    if not out:
        return [], np.empty((0, 2))
    return [], np.concatenate(out)


def stroke_runs(
    subpaths: list[tuple[Array, bool]], cap: str, join: str, *, dashed: bool = False
) -> tuple[list[str], list[Array], str]:
    """Open DATA polylines and one cap that stroke ``subpaths`` as Agg does.

    A closed ring is opened at the midpoint of its longest edge and walked once
    around, so every vertex gets a real join and the two butt ends abut on a
    straight segment (nothing is painted twice, which would darken antialiased
    fringes). A closed ring without
    area (all vertices on one line) turns back at its ends, where a miter or
    bevel join adds nothing: it is a butt-capped band between its extremes.
    Open subpaths keep the patch cap; every run must share one cap.

    ``dashed`` (GSP-VIS-022): Agg dashes a closed ring from its first vertex once
    around, with the patch cap on every dash end and no join across that start,
    which is exactly an open ring repeating its first vertex with the patch cap.
    """
    if dashed:
        runs = []
        for run, closed in subpaths:
            if closed and _collinear(run):
                return ["dashed zero-area closed rings are unsupported"], [], cap
            runs.append(np.r_[run, run[:1]] if closed else run)
        return [], runs, cap
    runs, caps = [], set()
    for run, closed in subpaths:
        if not closed:
            runs.append(run)
            caps.add(cap)
        elif _collinear(run):
            if join == "round":
                return ["stroked zero-area closed rings with round joins are unsupported"], [], cap
            far = run[np.argmax(np.hypot(*(run - run[0]).T))]
            along = (run - run[0]) @ (far - run[0])
            runs.append(run[[np.argmin(along), np.argmax(along)]])
            caps.add("butt")
        else:
            edges = np.roll(run, -1, axis=0) - run
            k = int(np.argmax(np.hypot(*edges.T)))
            middle = run[k] + 0.5 * edges[k]
            loop = np.roll(run, -(k + 1), axis=0)  # Starts at the end of edge k.
            runs.append(np.r_[[middle], loop, [middle]])
            caps.add("butt")
    if len(caps) > 1:
        return ["patch edges mixing closed rings and capped open subpaths"], [], cap
    return [], runs, caps.pop()
