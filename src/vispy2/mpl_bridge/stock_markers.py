"""Resolve stock, centered marker paint from a drawn 2D artist."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from ._arrays import _frozen, source_rows
import numpy.typing as npt


@dataclass(frozen=True, slots=True, eq=False)
class StockPaint:
    profile: str
    quarter_turns: int
    source_count: int
    source_indices: np.ndarray
    nominal_points: np.ndarray
    width_points: float
    edge_colors: np.ndarray


def _stock(obj: Any, cls: type) -> bool:
    return type(obj) is cls and not any(callable(getattr(cls, key, None)) for key in vars(obj))


def _codes_equal(left: npt.ArrayLike | None, right: npt.ArrayLike | None) -> bool:
    """Compare optional path codes; absent codes only match absent codes."""
    if left is None or right is None:
        return left is None and right is None
    return np.array_equal(left, right)


def stock_geometry(style: Any, key: str) -> bool:
    """Authenticate the original Path and local affine before calling transformed()."""
    from matplotlib.markers import MarkerStyle
    from matplotlib.path import Path
    from matplotlib.transforms import Affine2D

    if not _stock(style, MarkerStyle):
        return False
    path = style._path
    transform = style._transform
    if not _stock(path, Path) or not _stock(transform, Affine2D):
        return False
    canonical = MarkerStyle(key, style.get_fillstyle())
    expected = canonical.get_path()
    return (
        type(path.vertices) is np.ndarray
        and (path.codes is None or type(path.codes) is np.ndarray)
        and np.array_equal(path.vertices, expected.vertices)
        and _codes_equal(path.codes, expected.codes)
        and type(transform._mtx) is np.ndarray
        and np.array_equal(transform._mtx, canonical.get_transform().get_matrix())
    )


def _path_match(path: Any, key: str) -> bool:
    from matplotlib.markers import MarkerStyle
    from matplotlib.path import Path

    style = MarkerStyle(key)
    expected = style.get_path().transformed(style.get_transform())
    return (
        _stock(path, Path)
        and _codes_equal(path.codes, expected.codes)
        and np.array_equal(path.vertices, expected.vertices)
    )


def _axes_ok(artist: Any, *, allow_legend: bool = False) -> bool:
    ax = artist.axes
    return (
        ax is not None
        and ax.name == "rectilinear"
        and ax.get_xscale() == ax.get_yscale() == "linear"
        and (allow_legend or ax.get_legend() is None)
        and artist.get_snap() is None
    )


def _channels_ok(colors: np.ndarray) -> bool:
    return bool(np.all((colors >= 0) & (colors <= 1)))


def collection_paint(
    artist: Any,
    valid: np.ndarray,
    extents: np.ndarray,
    faces: np.ndarray,
    edges: np.ndarray,
    widths: np.ndarray,
) -> StockPaint | None:
    """Check stock size matrices after draw and keep pre-compaction ordinals."""
    from matplotlib.collections import PathCollection
    from matplotlib.transforms import IdentityTransform

    if (
        not _stock(artist, PathCollection)
        or not _axes_ok(artist)
        or artist.colorbar is not None
        or not _stock(artist.get_transform(), IdentityTransform)
        or not 1 <= len(extents) <= 65536
        or len(valid) >= 2**32
        or not np.isfinite(widths[0])
        or widths[0] <= 0
        or not np.all(widths == widths[0])
        or not _channels_ok(faces)
        or not _channels_ok(edges)
        or any(dashes is not None for _, dashes in artist.get_linestyle())
    ):
        return None
    path = artist.get_paths()[0]
    key = next((k for k in ("o", "^", "<", "v", ">") if _path_match(path, k)), None)
    if key is None:
        return None
    join = artist.get_joinstyle() or "round"
    if join not in ("round", "miter"):
        return None
    scale = np.sqrt(artist.get_sizes()) * artist.figure.dpi / 72.0
    expected = np.zeros((len(scale), 3, 3))
    expected[:, 0, 0] = expected[:, 1, 1] = scale
    expected[:, 2, 2] = 1.0
    if not np.array_equal(expected, artist.get_transforms()):
        return None
    return StockPaint(
        "disc" if key == "o" else f"triangle-{join}",
        0 if key == "o" else "^<v>".index(key),
        len(valid),
        _frozen(np.flatnonzero(valid), np.uint32),
        _frozen(extents, np.float64),
        float(widths[0]),
        _frozen(edges, np.float64),
    )


def line_paint(artist: Any, xy: np.ndarray) -> dict[str, Any] | None:
    """Mirror Lines.draw for a single stock marker style and no subsampling."""
    from matplotlib.colors import to_rgba
    from matplotlib.lines import Line2D
    from matplotlib.markers import MarkerStyle

    if (
        not _stock(artist, Line2D)
        or not _axes_ok(artist, allow_legend=True)
        or not _stock(artist._marker, MarkerStyle)
    ):
        return None
    key = artist.get_marker()
    if type(key) is not str or key not in ("+", "^", "<", "v", ">", "o", "."):
        return None
    if key == ".":
        if artist.get_linestyle() not in ("None", "none", "", " "):
            return None
    style = artist._marker
    ref = MarkerStyle(key)
    width = float(artist.get_markeredgewidth())
    size = float(artist.get_markersize())
    if key == ".":
        size *= 0.5
    valid = np.isfinite(xy).all(axis=1)
    n = int(np.count_nonzero(valid))
    if (
        not stock_geometry(style, key)
        or artist.get_transform() is not artist.axes.transData
        or artist.get_drawstyle() != "default"
        or artist.get_fillstyle() != "full"
        or artist.get_markevery() is not None
        or not artist.get_antialiased()
        or not 1 <= n <= 65536
        or len(xy) >= 2**32
        or not np.isfinite(width)
        or width <= 0
        or not np.isfinite(size)
        or size <= 0
        or style.get_user_transform() is not None
        or style.is_filled() != ref.is_filled()
        or style.get_capstyle() != ref.get_capstyle()
        or style.get_joinstyle() != ref.get_joinstyle()
        or style.get_snap_threshold() != ref.get_snap_threshold()
        or not _path_match(style.get_path().transformed(style.get_transform()), key)
    ):
        return None
    alpha = artist.get_alpha()
    face_arg = artist.get_markerfacecolor()
    face = to_rgba(face_arg, alpha)
    edge = to_rgba(artist.get_markeredgecolor(), alpha)
    if (
        isinstance(artist._markeredgecolor, str)
        and artist._markeredgecolor == "auto"
        and not (isinstance(face_arg, str) and face_arg.lower() == "none")
    ):
        edge = (*edge[:3], face[3])
    if not edge[3] or not _channels_ok(np.asarray([face, edge])):
        return None
    profile = {"+": "open-plus", "o": "disc", ".": "disc"}.get(key, "triangle-miter")
    paint = StockPaint(
        profile,
        0 if key in ("+", "o", ".") else "^<v>".index(key),
        len(xy),
        _frozen(np.flatnonzero(valid), np.uint32),
        _frozen(np.full(n, size), np.float64),
        width,
        _frozen(np.tile(edge, (n, 1)), np.float64),
    )
    return dict(
        marker=profile,
        marker_positions=_frozen(xy[valid], np.float64),
        marker_indices=source_rows(np.flatnonzero(valid)),
        marker_colors=_frozen(np.tile(face, (n, 1)), np.float64),
        marker_sizes=_frozen(np.full(n, size**2), np.float64),
        stock_paint=paint,
    )
