"""Opt-in terminal IPython input hook for native Matplotlib windows.

Prompt draws may replace a shown 2D session when an edit changes its structure.
IPython is optional and never imported here unless a shell is already running.
"""

from __future__ import annotations

from importlib import import_module
import sys
from threading import current_thread, main_thread
import time
from typing import Any
import weakref
from gsp.backends import HostedSession

_GUI = "vispy2"
_IDLE_S = 0.005


def _terminal_shell() -> Any | None:
    """Return the running terminal shell; Jupyter kernels do not qualify."""
    get_ipython = getattr(sys.modules.get("IPython"), "get_ipython", None)
    shell = None if get_ipython is None else get_ipython()
    names = {cls.__name__ for cls in type(shell).__mro__}
    return shell if "TerminalInteractiveShell" in names else None


def _report(message: str) -> None:
    # IPython redirects stderr above the prompt while it waits for input.
    print(f"vispy2: {message}", file=sys.stderr, flush=True)


_sessions: dict[int, weakref.ReferenceType[HostedSession]] = {}


def follow_session(session: object) -> None:
    """Track only caller-owned, hosted sessions, without extending their lifetime."""
    if is_active() and isinstance(session, HostedSession):
        try:
            _sessions[id(session)] = weakref.ref(session)
        except TypeError:
            _report("session does not support weak references; call process_events() manually")


def _service_sessions() -> bool:
    for key, ref in tuple(_sessions.items()):
        session = ref()
        try:
            if session is not None and session.process_events():
                continue
        except Exception as error:
            _report(f"stopped servicing session ({type(error).__name__}: {error})")
        _sessions.pop(key, None)
    return bool(_sessions)


def _inputhook(context: Any) -> None:
    """Service windows until terminal input is ready.

    Returning early is the idle path: prompt_toolkit then blocks until input arrives.
    """
    while not context.input_is_ready():
        native = sys.modules.get("vispy2.mpl_native")
        active = _service_sessions()
        if (native is None or not native._service_prompt(_report)) and not active:
            return
        time.sleep(_IDLE_S)


def is_active() -> bool:
    """Return whether the prompt on this thread services native windows."""
    if current_thread() is not main_thread():
        return False
    shell = _terminal_shell()
    return bool(getattr(shell, "active_eventloop", None) == _GUI)


def enable_ipython() -> None:
    """Keep native Matplotlib windows live while the terminal IPython prompt is idle.

    ``plt.show()`` then returns immediately, and edits to existing artists appear when
    the prompt returns. Call this once, before or after ``use_matplotlib_backend()``.
    It raises ``RuntimeError`` outside terminal IPython or if another GUI hook is active.
    """
    if current_thread() is not main_thread():
        raise RuntimeError("enable_ipython() must be called from the main thread")
    shell = _terminal_shell()
    if shell is None:
        raise RuntimeError("enable_ipython() requires a running terminal IPython session")
    if getattr(shell, "simple_prompt", False):
        raise RuntimeError("IPython input hooks are unavailable with --simple-prompt")
    active = getattr(shell, "active_eventloop", None)
    if active == _GUI:
        return
    if active is not None or getattr(shell, "_inputhook", None) is not None:
        raise RuntimeError(
            f"IPython already runs the {active or 'custom'!r} GUI hook; "
            "run %gui without arguments to remove it first"
        )
    import_module("IPython.terminal.pt_inputhooks").register(_GUI, _inputhook)
    shell.enable_gui(_GUI)
    if not is_active():
        raise RuntimeError("IPython did not accept the VisPy2 input hook")


def disable_ipython() -> None:
    """Remove the prompt hook if it is active, leaving windows and other hooks alone."""
    if is_active():
        shell = _terminal_shell()
        assert shell is not None
        shell.enable_gui(None)
        _sessions.clear()
