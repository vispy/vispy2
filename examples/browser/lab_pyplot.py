"""Matplotlib adapter for the browser host. Imported only for pyplot scripts."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import matplotlib
from matplotlib._pylab_helpers import Gcf
from vispy2 import mpl_native

from lab_backend import Plot, ScenePlot, Scene, _plots, _colormaps, _open_session


class FigureCanvas(mpl_native.FigureCanvas):
    """Native authoring canvas presented by the host, without a window."""

    def render(self) -> tuple[Scene, Any]:
        """Compile pending authoring and return the scene with the canvas-owned session."""
        if self._compiled is None or self._source_changed():
            self.draw()
        assert self._compiled is not None
        return self._compiled.scene, self._session


class PyplotPlot(ScenePlot):
    """A pyplot figure, compiled with the settings in effect when the script showed it."""

    def __init__(self, canvas: FigureCanvas) -> None:
        super().__init__(None)
        self.canvas = canvas
        self._rc = dict(matplotlib.rcParams.copy())
        del self._rc["backend"]

    def _render(self) -> Any:
        if self._source is not None:
            return super()._render()
        with matplotlib.rc_context(self._rc), _registered(_colormaps):
            self._source, session = self.canvas.render()
        return session

    def close(self) -> None:
        # The compiled scene is enough to select the figure again.
        super().close()
        self.canvas.close()


class FigureManager(mpl_native.FigureManager):
    def show(self) -> None:
        assert isinstance(self.canvas, FigureCanvas)
        if not any(self._presents(plot) for plot in _plots):
            _plots.append(PyplotPlot(self.canvas))

    def destroy(self) -> None:
        """Forget a figure that the script closes."""
        _plots[:] = [plot for plot in _plots if not self._presents(plot)]
        super().destroy()

    def _presents(self, plot: Plot) -> bool:
        return isinstance(plot, PyplotPlot) and plot.canvas is self.canvas


FigureCanvas.manager_class = FigureManager  # type: ignore[assignment,method-assign]


@contextmanager
def _registered(colormaps: dict[str, Any]) -> Iterator[None]:
    for name, colormap in colormaps.items():
        matplotlib.colormaps.register(colormap, name=name)
    try:
        yield
    finally:
        for name in colormaps:
            matplotlib.colormaps.unregister(name)


def show(*, block: bool | None = None) -> None:
    """Record the open figures. A blocking show then ends them, as closing windows would."""
    managers = Gcf.get_all_fig_managers()
    for manager in managers:
        if not isinstance(manager, FigureManager):
            raise ValueError("Keep the browser backend selected.")
        manager.show()
    if block or (block is None and not matplotlib.is_interactive()):
        for manager in managers:
            # The host keeps the figure: detach it from pyplot without destroying it.
            Gcf.figs.pop(manager.num, None)


def run(code: Any, namespace: dict[str, Any]) -> None:
    import matplotlib.pyplot as plt

    plt.switch_backend("module://lab_pyplot")
    from vispy2._matplotlib import _host_setup

    def setup(zoom_scale: float, warn: bool) -> None:
        if Gcf.get_all_fig_managers():
            raise RuntimeError("select rendering options before creating figures")
        mpl_native.configure(
            session_factory=_open_session, zoom_scale=zoom_scale, warn_dense_lines=warn
        )

    setup(0.0, True)
    with matplotlib.rc_context():
        plt.ioff()
        before = set(matplotlib.colormaps)
        try:
            token = _host_setup.set(setup)
            try:
                exec(code, namespace)
            finally:
                _host_setup.reset(token)
            show(block=True)
        finally:
            for name in set(matplotlib.colormaps) - before:
                _colormaps[name] = matplotlib.colormaps[name]
                matplotlib.colormaps.unregister(name)
    if not _plots:
        raise ValueError("Leave at least one Matplotlib figure open for the browser.")
