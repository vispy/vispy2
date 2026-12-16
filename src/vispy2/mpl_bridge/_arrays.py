"""Owned immutable arrays for detached Matplotlib snapshots."""

from typing import Any
import numpy as np


def _frozen(array: Any, dtype: type[np.generic]) -> np.ndarray:
    """Return an owned array backed by immutable bytes."""
    data = np.asarray(array, dtype=dtype)
    return np.frombuffer(data.tobytes(), dtype=dtype).reshape(data.shape)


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
