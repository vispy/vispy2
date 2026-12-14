"""Lazy opt-in for the bounded native Matplotlib backend."""

import sys
from typing import Literal


class DenseLinePerformanceWarning(UserWarning):
    """Dense native lines may benefit from another rendering representation."""


def use_matplotlib_backend(
    *,
    line_rendering: Literal["stroked", "auto", "envelope"] = "stroked",
    warn_dense_lines: bool = True,
    dense_line_min_samples: int = 100_000,
    dense_line_samples_per_pixel: float = 100.0,
) -> None:
    """Select native semantic rendering before importing pyplot/creating figures.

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

    mpl_native.configure(path_rendering=options, warn_dense_lines=warn_dense_lines)
    _figure_capture.activate(mpl_native)
    matplotlib.use("module://vispy2.mpl_native")
