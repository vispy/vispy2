"""Lazy opt-in for the bounded native Matplotlib backend."""

import sys


def use_matplotlib_backend() -> None:
    """Select native semantic rendering before importing pyplot/creating figures.

    Equivalent to ``matplotlib.use('module://vispy2.mpl_native')``. No sessions,
    graphics resources or concrete GSP adapters are imported here.
    """
    import matplotlib
    from matplotlib._pylab_helpers import Gcf

    if Gcf.get_all_fig_managers():
        raise RuntimeError("select the native backend before creating Matplotlib figures")
    if "matplotlib.pyplot" in sys.modules:
        raise RuntimeError("select the native backend before importing matplotlib.pyplot")
    matplotlib.use("module://vispy2.mpl_native")
