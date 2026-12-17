"""Completed-frame drivers: each ``frame`` returns only after its own work finished.

Only public entry points are used: pyplot, the canvas, and the GSP session protocol.
"""

from __future__ import annotations

from dataclasses import replace
import importlib
from pathlib import Path
from struct import pack
import sys
import time
from typing import Any, Protocol
import zlib

import numpy as np

from .workloads import View

TIMEOUT_S = 120.0
COMPLETION = {
    "qtagg-offscreen": "Agg draw returned; RGBA copied and encoded as PNG (zlib level 1)",
    "native-offscreen": "GSP capture() returned: GPU readback encoded as PNG (zlib level 1)",
    "qtagg-window": "Agg draw, then Qt paint event handled and window backing store flushed",
    "native-window": (
        "process_events() returned after frame submission and a device-idle wait; "
        "acceptance audited by the Datoviz per-frame timing reports"
    ),
}


class Driver(Protocol):
    """One open figure. ``pumps`` counts native event-loop turns, for the frame audit."""

    pumps: int

    def open(self) -> None: ...
    def frame(self, view: View) -> None: ...
    def views(self) -> View: ...
    def png(self, view: View) -> bytes: ...


def encode_png(rgba: Any) -> bytes:
    """Unfiltered level-1 RGBA PNG: the same encoding work as the native capture."""
    pixels = np.ascontiguousarray(rgba, dtype=np.uint8)
    height, width = pixels.shape[:2]
    rows = np.zeros((height, 1 + width * 4), np.uint8)
    rows[:, 1:] = pixels.reshape(height, -1)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return pack(">I", len(data)) + kind + data + pack(">I", zlib.crc32(kind + data))

    header = pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    body = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows.tobytes(), 1))
    return b"\x89PNG\r\n\x1a\n" + body + chunk(b"IEND", b"")


def set_view(axes: Any, view: View) -> None:
    axes.set_xlim(view.x)
    axes.set_ylim(view.y)


class QtAgg:
    """Ordinary Matplotlib. Windowed frames need a draw followed by a paint event."""

    def __init__(self, plt: Any, figure: Any, axes: Any, *, window: bool) -> None:
        self.plt, self.figure, self.axes, self.window = plt, figure, axes, window
        self.pumps = 0
        self.draws = self.paints = 0
        self._drawn = self._painted = False
        self._filter: Any = None

    def open(self) -> None:
        canvas = self.figure.canvas
        if not self.window:
            canvas.draw()
            return
        from matplotlib.backends.qt_compat import QtCore

        driver = self
        paint = QtCore.QEvent.Type.Paint

        class PaintFilter(QtCore.QObject):  # type: ignore[misc,name-defined,unused-ignore]
            def eventFilter(self, watched: Any, event: Any) -> bool:
                if event.type() == paint and driver._drawn:
                    driver._painted = True
                    driver.paints += 1
                return False

        self._filter = PaintFilter()
        canvas.installEventFilter(self._filter)
        canvas.mpl_connect("draw_event", self._on_draw)
        self.plt.show(block=False)
        self._complete()

    def _on_draw(self, event: Any) -> None:
        self._drawn = True
        self.draws += 1

    def _complete(self) -> None:
        canvas = self.figure.canvas
        self._drawn = self._painted = False
        canvas.draw_idle()
        deadline = time.monotonic() + TIMEOUT_S
        # The filter runs before paintEvent, but flush_events returns after it.
        while not self._painted:
            canvas.flush_events()
            if time.monotonic() > deadline:
                raise TimeoutError("QtAgg window did not paint; is it visible?")

    def frame(self, view: View) -> None:
        set_view(self.axes, view)
        if self.window:
            self._complete()
        else:
            self.figure.canvas.draw()
            encode_png(self.figure.canvas.buffer_rgba())

    def views(self) -> View:
        return View(tuple(self.axes.get_xlim()), tuple(self.axes.get_ylim()))

    def png(self, view: View) -> bytes:
        set_view(self.axes, view)
        self.figure.canvas.draw()
        return encode_png(self.figure.canvas.buffer_rgba())


class NativeAuthored:
    """The same pyplot script on the native backend: limits are recompiled each frame."""

    def __init__(self, plt: Any, figure: Any, axes: Any, *, window: bool) -> None:
        self.plt, self.figure, self.axes, self.window = plt, figure, axes, window
        self.pumps = 0

    def open(self) -> None:
        if self.window:
            self.plt.show(block=False)
            self.pump()
        else:
            self.figure.canvas.capture_png_bytes()

    def pump(self) -> None:
        self.figure.canvas.flush_events()
        self.pumps += 1
        if not self.plt.get_fignums():
            raise RuntimeError("the native window was closed during the benchmark")

    def frame(self, view: View) -> None:
        set_view(self.axes, view)
        if self.window:
            self.figure.canvas.draw_idle()
            self.pump()
        else:
            self.figure.canvas.draw()
            self.figure.canvas.capture_png_bytes()

    def views(self) -> View:
        live = self.figure.canvas.native_views[0]
        return View(tuple(live.x_range), tuple(live.y_range))

    def png(self, view: View) -> bytes:
        set_view(self.axes, view)
        self.figure.canvas.draw()
        return bytes(self.figure.canvas.capture_png_bytes())


class NativeSession:
    """A caller-supplied GSP session, plus the scene the canvas gave it to render."""

    def __init__(self, line_rendering: str) -> None:
        from gsp import PathRenderingOptions
        from gsp.backends import open_session

        options = PathRenderingOptions(mode=line_rendering)
        self.session: Any = open_session("datoviz", path_rendering=options)
        self.scene: Any = None
        render = self.session.render

        def observed(scene: Any, **kwargs: Any) -> Any:
            self.scene = scene
            return render(scene, **kwargs)

        self.session.render = observed

    def navigate(self, view: View) -> None:
        """Commit new View2D ranges; visuals keep their identity, so none are uploaded."""
        first, *rest = self.scene.views2d
        moved = replace(first, x_range=view.x, y_range=view.y)
        self.scene = replace(self.scene, views2d=(moved, *rest))
        self.session.update_scene_2d(
            self.scene,
            expected_revision=self.session.scene_revision(self.scene.id),
            scene_id=self.scene.id,
        )


class NativeResident(NativeAuthored):
    """Retained view navigation through GSP, without Matplotlib or recompilation."""

    def __init__(
        self, plt: Any, figure: Any, axes: Any, *, window: bool, host: list[NativeSession]
    ) -> None:
        super().__init__(plt, figure, axes, window=window)
        self.host = host

    def frame(self, view: View) -> None:
        (host,) = self.host
        host.navigate(view)
        if self.window:
            self.pump()
        else:
            host.session.capture(scene_id=host.scene.id)

    def png(self, view: View) -> bytes:
        (host,) = self.host
        host.navigate(view)
        return bytes(host.session.capture(scene_id=host.scene.id))


class NativeWheel(NativeAuthored):
    """Real X11 wheel events into the native pan/zoom controller (views are its own)."""

    def __init__(self, plt: Any, figure: Any, axes: Any) -> None:
        super().__init__(plt, figure, axes, window=True)
        self.steps = 0
        self.input: Any = None

    def open(self) -> None:
        super().open()
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        tools = importlib.import_module("check_mpl_semantic")
        window = tools.find_window()
        box = tools.geometry(window)
        self.input = tools.XInput()
        self.input.focus(window)
        self.input.motion(box["x"] + box["width"] // 2, box["y"] + box["height"] // 2)
        self.input.sync()
        for _ in range(4):
            self.pump()

    def frame(self, view: View) -> None:
        before = self.views()
        button = 4 if self.steps // 8 % 2 == 0 else 5
        self.steps += 1
        self.input.button(button, True)
        self.input.button(button, False)
        self.input.sync()
        deadline = time.monotonic() + TIMEOUT_S
        while self.views() == before:
            self.pump()
            if time.monotonic() > deadline:
                raise TimeoutError("wheel input did not reach the native view")
