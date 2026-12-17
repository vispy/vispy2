"""Owned immutable arrays for detached Matplotlib snapshots."""

from typing import Any
import numpy as np


def _is_frozen(data: np.ndarray) -> bool:
    """Whether ``data`` is a read-only C-contiguous view of an immutable ``bytes``."""
    base: Any = data
    while isinstance(base, np.ndarray):
        base = base.base
    return type(base) is bytes and data.flags.c_contiguous and not data.flags.writeable


def _frozen(array: Any, dtype: type[np.generic]) -> np.ndarray:
    """Return an owned array backed by immutable bytes.

    Reuse immutable storage with a separate array header. Even a read-only
    ndarray allows changes to its shape and dtype metadata.
    """
    data = np.asarray(array, dtype=dtype)
    if _is_frozen(data):
        return data.view()
    # For a broadcast singleton, repeat one packed row directly into immutable
    # storage. Walking the zero-stride view element by element is expensive.
    if data.ndim and data.strides[0] == 0 and data.size:
        raw = data[:1].tobytes() * len(data)
    else:
        raw = data.tobytes()
    return np.frombuffer(raw, dtype=dtype).reshape(data.shape)


def _selected(array: np.ndarray, rows: np.ndarray) -> np.ndarray:
    # Boolean indexing gathers row by row even when it keeps every row.
    if len(rows) == len(array) and bool(rows.all()):
        return array
    kept: np.ndarray = array[rows]
    return kept


def frozen_rows(array: Any, rows: np.ndarray, dtype: type[np.generic]) -> np.ndarray:
    """``_frozen(array[rows], dtype)`` with a single copy when every row is kept."""
    return _frozen(_selected(np.asarray(array), rows), dtype)


def cycled(array: Any, shape: int | tuple[int, ...], rows: np.ndarray | None = None) -> np.ndarray:
    """``np.resize(array, shape)[rows]``: cycle (or truncate) items, then keep ``rows``.

    ``np.resize`` concatenates a Python tuple holding one reference per repeat, which
    dominates when a uniform property is cycled over many markers; ``np.tile`` repeats
    in C with identical values. The result is always a new array. Masked arrays keep
    NumPy's own path.
    """
    result: np.ndarray
    if isinstance(array, np.ma.MaskedArray):
        result = np.resize(array, shape)
        return result if rows is None else _selected(result, rows)
    dims = (int(shape),) if isinstance(shape, (int, np.integer)) else tuple(shape)
    flat = np.ravel(np.asarray(array))
    size = 1
    for length in dims:
        if length < 0:
            raise ValueError("all elements of `new_shape` must be non-negative")
        size *= length
    if flat.size == 0 or size == 0:
        result = np.zeros_like(flat, shape=dims)
    else:
        result = np.tile(flat, -(-size // flat.size))[:size].reshape(dims)
    return result if rows is None else _selected(result, rows)


def finite_rows(values: Any) -> np.ndarray:
    """Rows of a 2-D (possibly masked) array with no masked or nonfinite component.

    Equal to ``~getmaskarray(v).any(axis=1) & isfinite(v.data).all(axis=1)``, but
    combined column by column: NumPy reductions along a short last axis are slow.
    """
    data = np.ma.getdata(values)
    valid = np.ones(len(data), dtype=bool)
    for column in range(data.shape[1]):
        valid &= np.isfinite(data[:, column])
    mask = np.ma.getmask(values)
    if mask is not np.ma.nomask:
        for column in range(data.shape[1]):
            valid &= ~mask[:, column]
    return valid


def source_rows(rows: Any) -> np.ndarray | None:
    """Original item index of each painted marker, or None when they are ``0..N-1``."""
    return None if np.array_equal(rows, np.arange(len(rows))) else _frozen(rows, np.int64)


MAX_PROJECTION_ERROR_PX = 0.25


def float32_projection_error_px(
    limits: tuple[float, float], pixels: float, *coordinates: float
) -> float:
    """Bound the on-screen error of float32 coordinates along one view axis.

    The bound is one float32 spacing at the largest magnitude among the view
    limits and ``coordinates``, expressed in pixels. Visible points lie within
    the limits, so they need no separate pass. Re-evaluate after navigation.
    """
    magnitude = max(abs(float(v)) for v in (*limits, *coordinates))
    span = abs(float(limits[1]) - float(limits[0]))
    if not (span > 0 and np.isfinite(span) and magnitude <= float(np.finfo(np.float32).max)):
        return float("inf")
    return float(np.spacing(np.float32(magnitude))) / span * float(pixels)
