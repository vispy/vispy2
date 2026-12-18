"""Lazy opt-in for the bounded native Matplotlib backend."""

import sys
from contextvars import ContextVar
from collections.abc import Callable
from typing import Literal


# Embedded pyplot hosts own the backend and session, even across repeated scripts.
_host_setup: ContextVar[Callable[[float, bool], None] | None] = ContextVar(
    "vispy2_host_setup", default=None
)


class DenseLinePerformanceWarning(UserWarning):
    """Dense native lines may benefit from another rendering representation."""


def enable_matplotlib(
    *,
    zoom_scale: float = 0.0,
    line_rendering: Literal["stroked", "auto", "envelope"] = "stroked",
    warn_dense_lines: bool = True,
    dense_line_min_samples: int = 100_000,
    dense_line_samples_per_pixel: float = 100.0,
) -> None:
    """Select native semantic rendering before importing pyplot/creating figures.

    For a single linear 2D scatter axes with automatic aspect or adjustable
    data limits, zoom_scale controls the diameter of points and builtin markers.
    Zero preserves Matplotlib sizing. With 0.5 a fourfold zoom doubles the
    diameter, bounded between half and four times the original size.

    A global preference is evaluated separately for each native line. Dense,
    eligible lines may opt into AUTO or ENVELOPE; other lines retain STROKED.
    Thresholds are advisory density heuristics, not latency predictions.
    No sessions, graphics resources or concrete adapters are opened here.
    """
    from gsp.path_rendering import PathRenderingOptions

    if type(warn_dense_lines) is not bool:
        raise TypeError("warn_dense_lines must be a bool")
    options = PathRenderingOptions(
        mode=line_rendering,
        min_samples=dense_line_min_samples,
        min_samples_per_pixel=dense_line_samples_per_pixel,
    )
    from gsp.zoom_scale import ZoomScale

    if isinstance(zoom_scale, bool) or not isinstance(zoom_scale, (int, float)):
        raise TypeError("zoom_scale must be a number")
    ZoomScale(zoom_scale)
    host = _host_setup.get()
    if host is not None:
        if options != PathRenderingOptions():
            raise ValueError("the embedded host owns line rendering")
        host(zoom_scale, warn_dense_lines)
        return
    import matplotlib
    from matplotlib._pylab_helpers import Gcf

    if Gcf.get_all_fig_managers():
        raise RuntimeError("select the native backend before creating Matplotlib figures")
    if "matplotlib.pyplot" in sys.modules:
        raise RuntimeError("select the native backend before importing matplotlib.pyplot")
    from . import mpl_native
    from .mpl_bridge import plot_tracks, _figure_capture
    from .mpl_bridge.extraction import _pin_collection_transform_methods

    _pin_collection_transform_methods()
    plot_tracks.activate()

    mpl_native.configure(
        path_rendering=options, warn_dense_lines=warn_dense_lines, zoom_scale=zoom_scale
    )
    _figure_capture.activate(mpl_native)
    matplotlib.use("module://vispy2.mpl_native")
