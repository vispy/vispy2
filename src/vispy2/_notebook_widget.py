"""Single-view Jupyter comm transport. Import only in a notebook kernel."""

from fractions import Fraction
from pathlib import Path
from typing import Any

import anywidget


class LiveView(anywidget.AnyWidget):
    """Own a retained offscreen scene for the lifetime of this widget."""

    _esm = Path(__file__).with_name("_notebook.js").read_text(encoding="utf-8")

    def __init__(self, session: Any, initial: bytes, *, video: bool = False) -> None:
        super().__init__()
        self._session = session
        self._initial = initial
        self._video = video
        self._encoder: Any = None
        self._origin: tuple[float, float] | None = None
        self._right = False
        self.on_msg(self._receive)

    def _repr_mimebundle_(self, **kwargs: Any) -> Any:
        bundle = super()._repr_mimebundle_(**kwargs)
        if bundle:
            bundle[0]["image/png"] = self._initial
        return bundle

    def _receive(self, widget: Any, data: Any, buffers: Any) -> None:
        if self._session is None or not isinstance(data, dict):
            return
        if data.get("close") is True:
            self.close()
            return
        seq = data.get("seq")
        events = data.get("events")
        if type(seq) is not int or not isinstance(events, list) or len(events) > 32:
            return
        try:
            for event in events:
                self._input(event)
            payload, kind = self._frame(data.get("video") is True)
            self.send(dict(seq=seq, kind=kind), buffers=[payload])
        except Exception as error:
            self._encoder = None
            self.send(dict(seq=seq, error=str(error)[:160]))

    def _input(self, event: dict[str, Any]) -> None:
        kind = event["kind"]
        x, y = float(event.get("x", 0.5)), float(event.get("y", 0.5))
        if kind == "press":
            self._origin = (x, y)
            self._right = event.get("right") is True
        self._session.navigate_offscreen(
            kind, x, y, origin=self._origin, steps=float(event.get("steps", 0)), right=self._right
        )
        if kind in ("release", "reset"):
            self._origin = None
            self._right = False

    def _frame(self, moving: bool) -> tuple[bytes, str]:
        if moving and self._video:
            try:
                return self._compress()
            except Exception:
                # A missing codec or a lost encoder must never discard the view.
                self._video = False
        self._encoder = None
        return self._session.capture(), "fallback" if moving else "png"

    def _compress(self) -> tuple[bytes, str]:
        import av
        import numpy as np

        width, height, rgba = self._session.capture_rgba8()
        if width % 2 or height % 2 or width * height > 1920 * 1080:
            raise ValueError("Video requires even dimensions up to 1080p")
        if self._encoder is None:
            c = av.CodecContext.create("libx264", "w")
            c.width, c.height = width, height
            c.time_base = Fraction(1, 30)
            c.framerate = 30
            c.pix_fmt = "yuv420p"
            c.options = dict(preset="veryfast", tune="zerolatency", crf="18", profile="baseline")
            self._encoder = c
        pixels = np.frombuffer(rgba, dtype=np.uint8).reshape(height, width, 4)
        (packet,) = self._encoder.encode(av.VideoFrame.from_ndarray(pixels, format="rgba"))
        return bytes(packet), "key" if packet.is_keyframe else "delta"

    def close(self) -> None:
        """Release both the kernel renderer and the comm, including on repeated close."""
        session = getattr(self, "_session", None)
        self._session = self._encoder = None
        try:
            if session is not None:
                session.close()
        finally:
            super().close()
