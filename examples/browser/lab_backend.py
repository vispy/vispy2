"""One externally presented pyplot figure per execution in a dedicated worker."""

import json
import os
from importlib.metadata import entry_points

os.environ["DATOVIZ_LIBRARY"] = "/libdatoviz.so"
os.environ["MPLBACKEND"] = "module://lab_backend"

import matplotlib
from datoviz.webgpu import emit_frame
from gsp.backends import SessionRequest
from vispy2 import mpl_native

FigureCanvas = mpl_native.FigureCanvas
FigureManager = mpl_native.FigureManager
_provider = entry_points(group="gsp.backends")["datoviz"].load()()
_session = None


def _open():
    global _session
    _session = _provider.open_scene_session(SessionRequest())
    return _session


def show(*, block=None):
    """The host presents the final figure after the script returns."""


def execute(source):
    global _session
    import matplotlib.pyplot as plt

    plt.close("all")
    _session = None
    mpl_native.configure(session_factory=_open)
    with matplotlib.rc_context():
        plt.ioff()
        colormaps = set(matplotlib.colormaps)
        try:
            exec(compile(source, "<editor>", "exec"), {"__name__": "__main__"})
        finally:
            for name in set(matplotlib.colormaps) - colormaps:
                matplotlib.colormaps.unregister(name)
        if len(plt.get_fignums()) != 1:
            raise ValueError("Leave exactly one Matplotlib figure open for the browser.")
        figure = plt.gcf()
        if not isinstance(figure.canvas, FigureCanvas):
            raise ValueError("Keep the browser backend selected.")
        figure.canvas.draw()


def frame(capabilities, scale):
    return emit_frame(
        _session.scene_figure(interactive=True), json.loads(capabilities), pixel_ratio=scale
    )


def navigate(message):
    """Feed the same logical pointer events as a native Datoviz window."""
    import datoviz as dvz
    import matplotlib.pyplot as plt

    action = json.loads(message)
    w, h = plt.gcf().canvas.get_width_height()
    x, y = action.get("x", 0.5) * w, action.get("y", 0.5) * h

    def send(kind, px, py, steps=0):
        event = dvz.DvzPointerEvent()
        event.type = int(getattr(dvz, f"DVZ_POINTER_EVENT_{kind}"))
        event.pos[0], event.pos[1] = px, py
        event.window_size[0], event.window_size[1] = w, h
        event.button = int(dvz.DVZ_POINTER_BUTTON_LEFT)
        if kind == "WHEEL":
            event.content.w.dir[1] = steps
        _session.dispatch_scene_pointer(event)

    if action["kind"] == "zoom":
        send("WHEEL", x, y, action["steps"])
    elif action["kind"] == "reset":
        _session.dispatch_scene_pointer(None)
    elif action["kind"] == "press":
        send("PRESS", x, y)
        send("DRAG_START", x, y)
    elif action["kind"] == "move":
        send("DRAG", x, y)
    elif action["kind"] == "release":
        send("DRAG_STOP", x, y)
        send("RELEASE", x, y)
