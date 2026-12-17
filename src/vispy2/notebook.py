"""Optional kernel-rendered notebook output for native figures."""

from __future__ import annotations

import sys
from typing import Any, TYPE_CHECKING

from .session import require_session

if TYPE_CHECKING:
    from ._figure import Figure


def _in_kernel() -> bool:
    get_shell = getattr(sys.modules.get("IPython"), "get_ipython", None)
    return get_shell is not None and getattr(get_shell(), "kernel", None) is not None


def view(figure: Figure, *, video: bool = False) -> Any:
    """Return one live notebook view, or an inline PNG for static scenes.

    Display the return value as the last expression of a cell. Call close() on
    a live view before replacing it. The optional video transport sends H.264
    while moving and a PNG at rest. The initial PNG is the saved fallback.
    """
    from IPython.display import Image

    session: Any = require_session("datoviz", extra="datoviz")
    try:
        session.render(figure.to_scene())
        try:
            from ._notebook_widget import LiveView
        except ModuleNotFoundError as exc:
            if exc.name != "anywidget":
                raise
            if video:
                raise RuntimeError("Install vispy2[video] to use notebook video") from exc
        else:
            prepare = getattr(session, "prepare_offscreen_navigation", None)
            if prepare is not None and prepare():
                result = LiveView(session, session.capture(), video=video)
                session = None  # The widget now owns the session.
                return result
        return Image(data=session.capture(), format="png")
    finally:
        if session is not None:
            session.close()
