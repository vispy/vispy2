"""Place the two live review windows side by side on Linux/X11, on a best-effort basis.

Call ``desktop_area()`` before launching, then run ``arrange_process_windows`` in a daemon
thread.  Only viewable windows whose ``_NET_WM_PID`` is one of the supplied processes are
ever touched.  Anything unsupported (no X11, missing tool, timeout) leaves windows alone.

i3 ignores configure requests for tiled windows, so there the two matched windows (and only
those) are made floating through ``i3-msg``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
import ctypes
import ctypes.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any, NamedTuple

Rect = tuple[int, int, int, int]  # x, y, width, height
Extents = tuple[int, int, int, int]  # left, right, top, bottom

TIMEOUT = 8.0
POLL = 0.2
GAP = 16
_X_LOCK = threading.Lock()


class Window(NamedTuple):
    id: int
    rect: Rect  # client area in root coordinates


def _supported() -> bool:
    return sys.platform.startswith("linux") and bool(os.environ.get("DISPLAY"))


def _run(*command: str) -> str | None:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=1,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


# Read queries ------------------------------------------------------------------------------


def _parse_monitors(text: str) -> list[Rect]:
    pattern = r"(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)"
    return [(int(x), int(y), int(w), int(h)) for w, h, x, y in re.findall(pattern, text)]


def _intersect(a: Rect, b: Rect) -> Rect | None:
    x, y = max(a[0], b[0]), max(a[1], b[1])
    right = min(a[0] + a[2], b[0] + b[2])
    bottom = min(a[1] + a[3], b[1] + b[3])
    return (x, y, right - x, bottom - y) if right > x and bottom > y else None


def _window_ids(text: str) -> list[int]:
    return [int(item, 16) for item in re.findall(r"0x[0-9a-fA-F]+", text)]


def _root_property(name: str) -> str | None:
    text = _run("xprop", "-root", name)
    return text if text and ("=" in text or "#" in text) else None


def _i3_socket() -> str | None:
    """Return the IPC socket of an i3 managing *this* DISPLAY (never trusts $I3SOCK)."""
    check = _window_ids(_root_property("_NET_SUPPORTING_WM_CHECK") or "")
    if not check or not shutil.which("i3-msg"):
        return None
    if '= "i3"' not in (_run("xprop", "-id", hex(check[0]), "_NET_WM_NAME") or ""):
        return None
    match = re.search(r'= "(.+)"', _root_property("I3_SOCKET_PATH") or "")
    return match.group(1) if match else None


def _work_areas() -> list[Rect]:
    """Areas free of panels, as reported by i3 or by EWMH; empty if unknown."""
    socket_path = _i3_socket()
    if socket_path:
        text = _run("i3-msg", "-s", socket_path, "-t", "get_workspaces")
        try:
            return [
                (r["x"], r["y"], r["width"], r["height"])
                for r in (item["rect"] for item in json.loads(text or "[]") if item["visible"])
            ]
        except (ValueError, KeyError, TypeError):
            return []
    values = [int(v) for v in re.findall(r"\d+", (_root_property("_NET_WORKAREA") or ""))]
    current = re.search(r"= (\d+)", _root_property("_NET_CURRENT_DESKTOP") or "")
    index = 4 * int(current.group(1)) if current else 0
    area = values[index : index + 4]
    return [(area[0], area[1], area[2], area[3])] if len(area) == 4 else []


def desktop_area() -> Rect | None:
    """Return the usable area of the monitor containing the pointer, or ``None``."""
    if not _supported():
        return None
    try:
        monitors = _parse_monitors(_run("xrandr", "--listactivemonitors") or "")
        if not monitors:
            return None
        with _x11() as x11:
            pointer = x11.pointer()
        monitor = monitors[0]
        if pointer:
            for x, y, width, height in monitors:
                if x <= pointer[0] < x + width and y <= pointer[1] < y + height:
                    monitor = (x, y, width, height)
                    break
        for work_area in _work_areas():
            usable = _intersect(monitor, work_area)
            if usable:
                return usable
        return monitor
    except Exception:  # Placement is optional; it must never break a review.
        return None


def _inspect(window: int, frame: bool = False) -> Window | None:
    """Return the geometry of a viewable window.

    Override-redirect windows (popups) are rejected unless inspecting a WM ``frame``.
    """
    text = _run("xwininfo", "-id", hex(window))
    if not text or "Map State: IsViewable" not in text:
        return None
    if not frame and "Override Redirect State: yes" in text:
        return None
    values = []
    for label in ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height"):
        match = re.search(rf"{label}:\s+(-?\d+)", text)
        if not match:
            return None
        values.append(int(match.group(1)))
    return Window(window, (values[0], values[1], values[2], values[3]))


def _owner(window: int) -> int | None:
    """Return the local PID that owns a window according to ``_NET_WM_PID``."""
    text = _run("xprop", "-id", hex(window), "_NET_WM_PID", "WM_CLIENT_MACHINE") or ""
    pid = re.search(r"^_NET_WM_PID\(CARDINAL\) = (\d+)\s*$", text, re.MULTILINE)
    host = re.search(r'^WM_CLIENT_MACHINE\(\w+\) = "(.*)"', text, re.MULTILINE)
    # A forwarded X client on another machine can have a colliding PID.
    if host and host.group(1).split(".")[0] != socket.gethostname().split(".")[0]:
        return None
    return int(pid.group(1)) if pid else None


def find_windows(pids: Sequence[int]) -> dict[int, Window]:
    """Map each PID to its largest viewable window; PIDs without one are absent."""
    listed = _root_property("_NET_CLIENT_LIST")
    if listed is None:  # No window manager: enumerate the whole tree instead.
        tree = _run("xwininfo", "-root", "-tree") or ""
        candidates = _window_ids("\n".join(re.findall(r"^\s+0x[0-9a-f]+ ", tree, re.MULTILINE)))
    else:
        candidates = _window_ids(listed)
    found: dict[int, Window] = {}
    for candidate in candidates:
        pid = _owner(candidate)
        if pid not in pids:
            continue
        window = _inspect(candidate)
        if window is None or min(window.rect[2:]) < 64:
            continue
        previous = found.get(pid)
        if previous is None or window.rect[2] * window.rect[3] > (
            previous.rect[2] * previous.rect[3]
        ):
            found[pid] = window
    return found


def _frame_extents(window: Window, i3: bool) -> Extents:
    if i3:  # i3's _NET_FRAME_EXTENTS is a placeholder; measure its frame window.
        tree = _run("xwininfo", "-tree", "-id", hex(window.id)) or ""
        parent = re.search(r"Parent window id: (0x[0-9a-f]+)", tree)
        frame = _inspect(int(parent.group(1), 16), frame=True) if parent else None
        if frame:
            x, y, width, height = window.rect
            fx, fy, fwidth, fheight = frame.rect
            return (x - fx, fx + fwidth - x - width, y - fy, fy + fheight - y - height)
        return (0, 0, 0, 0)
    text = _run("xprop", "-id", hex(window.id), "_NET_FRAME_EXTENTS") or ""
    match = re.search(r"= (\d+), (\d+), (\d+), (\d+)", text)
    if not match:
        return (0, 0, 0, 0)
    left, right, top, bottom = (int(v) for v in match.groups())
    return (left, right, top, bottom)


# Geometry ----------------------------------------------------------------------------------


def side_by_side(
    area: Rect, sizes: Sequence[tuple[int, int]], extents: Sequence[Extents], gap: int = GAP
) -> list[Rect]:
    """Return outer (framed) rectangles, centered in ``area``, for client ``sizes``.

    Clients keep their natural size when the group fits; otherwise all shrink by one
    common factor, preserving aspect ratios.  Frames and the gap are not scaled.
    """
    x, y, width, height = area
    frame_widths = [e[0] + e[1] for e in extents]
    frame_heights = [e[2] + e[3] for e in extents]
    total_gap = gap * (len(sizes) - 1)
    scale = min(
        1.0,
        (width - total_gap - sum(frame_widths)) / sum(w for w, _ in sizes),
        *((height - frame) / h for (_, h), frame in zip(sizes, frame_heights)),
    )
    scale = max(scale, 0.0)
    outer = [
        (max(1, int(w * scale)) + fw, max(1, int(h * scale)) + fh)
        for (w, h), fw, fh in zip(sizes, frame_widths, frame_heights)
    ]
    left = x + max(0, (width - total_gap - sum(w for w, _ in outer)) // 2)
    top = y + max(0, (height - max(h for _, h in outer)) // 2)
    result = []
    for outer_width, outer_height in outer:
        result.append((left, top, outer_width, outer_height))
        left += outer_width + gap
    return result


# X11 requests ------------------------------------------------------------------------------


class _ClientMessage(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("data", ctypes.c_long * 5),
    ]


class _Event(ctypes.Union):
    _fields_ = [("client", _ClientMessage), ("pad", ctypes.c_long * 24)]


class _X11:
    def __init__(self, library: Any, display: int) -> None:
        self.library, self.display = library, display
        self.root = library.XDefaultRootWindow(display)

    def pointer(self) -> tuple[int, int] | None:
        window = [ctypes.c_ulong() for _ in range(2)]
        position = [ctypes.c_int() for _ in range(4)]
        mask = ctypes.c_uint()
        found = self.library.XQueryPointer(
            self.display,
            self.root,
            *(ctypes.byref(item) for item in (*window, *position, mask)),
        )
        return (position[0].value, position[1].value) if found else None

    def move_resize(self, window: int, rect: Rect, ewmh: bool) -> None:
        if not ewmh:
            self.library.XMoveResizeWindow(self.display, window, *rect)
            return
        event = _Event()
        event.client.type = 33  # ClientMessage
        event.client.window = window
        event.client.message_type = self.library.XInternAtom(
            self.display, b"_NET_MOVERESIZE_WINDOW", False
        )
        event.client.format = 32
        # StaticGravity (client coordinates), x/y/width/height present, source = pager.
        event.client.data[:] = (10 | (0xF << 8) | (2 << 12), *rect)
        # SubstructureRedirectMask | SubstructureNotifyMask
        self.library.XSendEvent(
            self.display, self.root, False, (1 << 20) | (1 << 19), ctypes.byref(event)
        )


@contextmanager
def _x11() -> Iterator[_X11]:
    library = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    pointer, window = ctypes.c_void_p, ctypes.c_ulong
    handler_type = ctypes.CFUNCTYPE(ctypes.c_int, pointer, pointer)
    signatures: dict[str, tuple[Any, list[Any]]] = {
        "XOpenDisplay": (pointer, [ctypes.c_char_p]),
        "XCloseDisplay": (ctypes.c_int, [pointer]),
        "XDefaultRootWindow": (window, [pointer]),
        "XQueryPointer": (ctypes.c_int, [pointer, window] + [pointer] * 7),
        "XInternAtom": (window, [pointer, ctypes.c_char_p, ctypes.c_int]),
        "XSendEvent": (ctypes.c_int, [pointer, window, ctypes.c_int, ctypes.c_long, pointer]),
        "XMoveResizeWindow": (
            ctypes.c_int,
            [pointer, window, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint],
        ),
        "XSync": (ctypes.c_int, [pointer, ctypes.c_int]),
        "XSetErrorHandler": (pointer, [pointer]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(library, name)
        function.restype, function.argtypes = restype, argtypes
    with _X_LOCK:
        display = library.XOpenDisplay(None)
        if not display:
            raise OSError("cannot open the X display")
        # Xlib's default handler exits the whole process, e.g. if a window just closed.
        ignore = handler_type(lambda _display, _event: 0)
        previous = library.XSetErrorHandler(ctypes.cast(ignore, pointer))
        try:
            yield _X11(library, display)
        finally:
            library.XSync(display, False)
            library.XSetErrorHandler(previous)
            library.XCloseDisplay(display)


# Arrangement -------------------------------------------------------------------------------


def _wait_for_windows(
    processes: Sequence[subprocess.Popen[Any]],
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Window] | None:
    """Wait until every process shows a window whose geometry has stopped changing.

    Gives up (``None``) at the deadline or as soon as any process exits.
    """
    pids = [process.pid for process in processes]
    previous: list[Window] | None = None
    while clock() < deadline and all(process.poll() is None for process in processes):
        found = find_windows(pids)
        windows = [found[pid] for pid in pids] if all(pid in found for pid in pids) else None
        if windows and windows == previous:
            return windows
        previous = windows
        sleep(POLL)
    return None


def arrange_process_windows(
    processes: Sequence[subprocess.Popen[Any]], area: Rect | None = None
) -> None:
    """Place the windows of two running processes side by side, left to right in order.

    Blocks for at most about eight seconds. Never raises and never signals the processes.
    """
    processes = list(processes)
    if len(processes) != 2 or not _supported():
        return
    if not all(shutil.which(tool) for tool in ("xprop", "xwininfo", "xrandr")):
        return
    try:
        area = area or desktop_area()
        if area is None:
            return
        windows = _wait_for_windows(processes, time.monotonic() + TIMEOUT)
        if windows is None:
            return
        socket_path = _i3_socket()
        if socket_path:
            for window in windows:
                _run("i3-msg", "-s", socket_path, f"[id={window.id}] floating enable")
            time.sleep(POLL)  # Floating restores the natural size and may change borders.
            windows = _wait_for_windows(processes, time.monotonic() + 1.0)
            if windows is None:
                return
        extents = [_frame_extents(window, bool(socket_path)) for window in windows]
        targets = side_by_side(area, [window.rect[2:] for window in windows], extents)
        if any(process.poll() is not None for process in processes):
            return
        if socket_path:
            for window, (x, y, width, height) in zip(windows, targets):
                _run(
                    "i3-msg",
                    "-s",
                    socket_path,
                    f"[id={window.id}] resize set {width} px {height} px, "
                    f"move absolute position {x} px {y} px",
                )
            return
        supported = _root_property("_NET_SUPPORTED") or ""
        ewmh = "_NET_MOVERESIZE_WINDOW" in supported
        with _x11() as x11:
            for window, (x, y, width, height), (left, right, top, bottom) in zip(
                windows, targets, extents
            ):
                # EWMH StaticGravity and unmanaged windows take client coordinates; a
                # non-EWMH window manager reads a configure request as the frame corner.
                if ewmh or not supported:
                    x, y = x + left, y + top
                client = (x, y, max(1, width - left - right), max(1, height - top - bottom))
                x11.move_resize(window.id, client, ewmh)
    except Exception as error:  # Placement is optional; it must never break a review.
        print(f"Could not arrange review windows: {error}", file=sys.stderr)
