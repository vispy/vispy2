"""Externally presented plots of one script, for a dedicated browser worker.

``execute()`` runs a script and returns how many plots it made, ``select()`` switches between
them, ``frame()`` emits the active one and ``navigate()`` feeds it pointer input. A plot is
compiled when it is first selected. The companion lab_pyplot module handles pyplot scripts.

Frames are incremental. The first frame after ``execute()`` or ``select()`` is complete, and the
host must reset its DRP2 runtime before executing it. Selecting a plot restores its initial view.

Outside Matplotlib mode a script assigns its result to ``plot``: a ``vispy2.Figure``, a
``gsp.Scene`` (or a list of them), or one Datoviz figure. A Datoviz script also leaves its
``scene`` and, for navigation, the input ``router`` connected to its panels. The host destroys
both.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from importlib.metadata import entry_points
from typing import Any, Protocol

os.environ["DATOVIZ_LIBRARY"] = "/libdatoviz.so"
os.environ["MPLBACKEND"] = "module://lab_pyplot"

import datoviz as dvz
from datoviz.webgpu import emit_frame
from gsp import Scene
from gsp.backends import SessionRequest
from vispy2 import Figure

MODES = ("matplotlib", "vispy2", "gsp", "datoviz")
_provider: Any = entry_points(group="gsp.backends")["datoviz"].load()()


class Plot(Protocol):
    def open(self) -> None:
        """Build the native figure, or rebuild it so that its next frame is complete."""

    def figure(self) -> Any:
        """Return the borrowed native figure."""

    def dispatch(self, event: Any | None) -> None:
        """Send a DvzPointerEvent, or None to reset the view."""

    def close(self) -> None:
        """Release native resources."""


_plots: list[Plot] = []
_active: Plot | None = None
_streaming = False  # Whether the active plot has started emitting frames.
_press: tuple[float, float] | None = None
_colormaps: dict[str, Any] = {}  # Registered by the script, needed by deferred compilation.


def _open_session() -> Any:
    return _provider.open_scene_session(SessionRequest())


class ScenePlot:
    """A VisPy2 figure or GSP scene, with its own session while it is selected."""

    def __init__(self, source: Figure | Scene | None) -> None:
        self.soft_highlights = False
        self.home_distance: float | None = None
        self.motion: dict[str, Any] | None = None
        self._source = source
        self._session: Any = None

    def _render(self) -> Any:
        source = self._source
        assert source is not None
        session = _open_session()
        try:
            session.render(source if isinstance(source, Scene) else source.to_scene())
        except BaseException:
            session.close()
            raise
        return session

    def open(self) -> None:
        previous, self._session = self._session, self._render()
        if previous is not None:
            previous.close()

    def figure(self) -> Any:
        return self._session.scene_figure(interactive=True)

    def light_scale(self) -> float:
        """Compensate for projected density when a perspective cloud recedes."""
        from math import dist

        views = self._session.view3d_snapshot()
        if len(views) != 1 or not hasattr(views[0].projection, "fov_y_degrees"):
            return 1.0
        camera = views[0].camera
        distance = dist(camera.eye, camera.target)
        if self.home_distance is None:
            self.home_distance = distance
        return min(1.0, (self.home_distance / max(distance, 1e-12)) ** 1.8)

    def dispatch(self, event: Any | None) -> None:
        self._session.dispatch_scene_pointer(event)

    def close(self) -> None:
        session, self._session = self._session, None
        if session is not None:
            session.close()


class DatovizPlot:
    """Native objects left in the namespace of a direct Datoviz script."""

    def __init__(self, namespace: dict[str, Any]) -> None:
        self._namespace = namespace

    def open(self) -> None:
        if _streaming:
            raise RuntimeError("Run the Datoviz script again to restart its figure.")
        if not self._namespace.get("scene") or not self._namespace.get("plot"):
            raise ValueError("Leave the Datoviz scene in 'scene' and its figure in 'plot'.")

    def figure(self) -> Any:
        return self._namespace["plot"]

    def dispatch(self, event: Any | None) -> None:
        router = self._namespace.get("router")
        if not router:
            return
        if event is None:
            # Datoviz controllers reset on a double click within their panel.
            width, height = _size(self.figure())
            event = _event("DOUBLE_CLICK", width / 2, height / 2, width, height)
        dvz.dvz_input_emit_pointer(router, ctypes.byref(event))

    def close(self) -> None:
        scene, router = self._namespace.get("scene"), self._namespace.get("router")
        self._namespace.clear()
        # Destroying the scene first disconnects its panels from the router.
        if scene:
            dvz.dvz_scene_destroy(scene)
        if router:
            dvz.dvz_input_router_destroy(router)


def _close() -> None:
    global _active, _press, _streaming

    _active, _press, _streaming = None, None, False
    _colormaps.clear()
    if "matplotlib.pyplot" in sys.modules:
        sys.modules["matplotlib.pyplot"].close("all")
    while _plots:
        _plots.pop().close()


def _run_scene(code: Any, namespace: dict[str, Any], kind: type[Figure] | type[Scene]) -> None:
    exec(code, namespace)
    result = namespace.get("plot")
    sources = result if isinstance(result, (list, tuple)) else [result]
    if not sources or not all(isinstance(source, kind) for source in sources):
        raise ValueError(f"Assign a {kind.__name__}, or a list of them, to 'plot'.")
    plots = [ScenePlot(source) for source in sources]
    if "particle_orbits" in namespace and kind is Figure:
        if len(plots) != 1:
            raise ValueError("Particle motion requires one figure.")
        plots[0].motion = _particle_motion(*namespace["particle_orbits"])
    if namespace.get("soft_highlights") is True:
        for plot in plots:
            plot.soft_highlights = True
    if plots[0].soft_highlights and plots[0].motion is not None:
        points = namespace["particle_orbits"][0]
        if points.blend != "additive" or points.colors is None:
            raise ValueError("Motion with soft highlights requires colored additive points.")
        plots[0].motion["colorEnds"] = points.colors[[0, -1]].tobytes()
    _plots.extend(plots)


def _particle_motion(points: Any, centers: Any, angular_velocity: Any) -> dict[str, Any]:
    """Pack shared or per-particle rotation axes in scene coordinates for the browser host."""
    import numpy as np

    xyz = np.asarray(points.positions, dtype="<f4")
    if xyz.ndim != 2 or xyz.shape[1] != 3 or not 1 <= len(xyz) <= 4_000_000:
        raise ValueError("Particle motion requires 1 to 4,000,000 3D points.")
    axes = np.stack(np.broadcast_arrays(centers, angular_velocity), axis=-2).astype("<f4")
    if axes.shape not in ((2, 3), (1, 2, 3), (len(xyz), 2, 3)) or not np.isfinite(axes).all():
        raise ValueError("Expected finite xyz centers and angular velocities, shared or per point.")
    return dict(count=len(xyz), ends=xyz[[0, -1]].tobytes(), axes=axes.tobytes())


def execute(source: str, mode: str = "matplotlib", index: int = 0) -> int:
    """Run a script, activate one of its plots and return their number."""
    if mode not in MODES:
        raise ValueError(f"Unknown mode {mode!r}. Choose from {', '.join(MODES)}.")
    _close()
    namespace: dict[str, Any] = {"__name__": "__main__"}
    try:
        code = compile(source, "<editor>", "exec")
        if mode == "matplotlib":
            from lab_pyplot import run

            run(code, namespace)
        elif mode == "datoviz":
            # Registered first, so that a failing script also releases its scene.
            _plots.append(DatovizPlot(namespace))
            exec(code, namespace)
        else:
            _run_scene(code, namespace, Figure if mode == "vispy2" else Scene)
        select(index)
    except BaseException:
        _close()
        raise
    return len(_plots)


def select(index: int) -> None:
    """Activate a plot and release the previous one. A failure keeps the active plot."""
    global _active, _press, _streaming
    if not 0 <= index < len(_plots):
        raise IndexError(f"No plot {index}: the script made {len(_plots)}.")
    plot, previous = _plots[index], _active
    if plot is not previous or _streaming:
        plot.open()
        if previous is not None and previous is not plot:
            previous.close()
    _active, _press, _streaming = plot, None, False


def _current() -> Plot:
    if _active is None:
        raise RuntimeError("Run a script first.")
    return _active


def frame(capabilities: str, scale: float) -> Any:
    """Emit the next frame of the active plot."""
    global _streaming
    plot = _current()
    result = emit_frame(plot.figure(), json.loads(capabilities), pixel_ratio=scale)
    if not _streaming and isinstance(plot, ScenePlot) and plot.motion is not None:
        result["motion"] = plot.motion
    if isinstance(plot, ScenePlot) and plot.soft_highlights:
        result["softHighlights"] = True
        if plot.motion is not None:
            result["lightScale"] = plot.light_scale()
    _streaming = True
    return result


def _size(figure: Any) -> tuple[int, int]:
    width, height = ctypes.c_uint32(), ctypes.c_uint32()
    dvz.dvz_figure_size(figure, ctypes.byref(width), ctypes.byref(height))
    return width.value, height.value


def _event(kind: str, x: float, y: float, width: int, height: int) -> Any:
    event = dvz.DvzPointerEvent()
    event.type = int(getattr(dvz, f"DVZ_POINTER_EVENT_{kind}"))
    event.pos[0], event.pos[1] = x, y
    event.window_size[0], event.window_size[1] = width, height
    event.button = int(dvz.DVZ_POINTER_BUTTON_LEFT)
    return event


_POINTER_EVENTS = {
    "zoom": ("WHEEL",),
    "press": ("PRESS", "DRAG_START"),
    "move": ("DRAG",),
    "release": ("DRAG_STOP", "RELEASE"),
}


def navigate(message: str) -> None:
    """Feed the same logical pointer events as a native Datoviz window."""
    global _press
    plot = _current()
    action = json.loads(message)
    kind = action["kind"]
    if kind == "reset":
        plot.dispatch(None)
        return
    width, height = _size(plot.figure())
    x, y = action.get("x", 0.5) * width, action.get("y", 0.5) * height
    if kind == "press":
        _press = x, y
    for name in _POINTER_EVENTS.get(kind, ()):
        event = _event(name, x, y, width, height)
        if action.get("right"):
            event.button = int(dvz.DVZ_POINTER_BUTTON_RIGHT)
        if name == "WHEEL":
            event.content.w.dir[1] = action["steps"]
        elif name.startswith("DRAG") and _press is not None:
            drag = event.content.d
            drag.press_pos[0], drag.press_pos[1] = _press
            drag.shift[0], drag.shift[1] = x - _press[0], y - _press[1]
            drag.is_press_valid = True
        plot.dispatch(event)
    if kind == "release":
        _press = None
