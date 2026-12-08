"""Review window placement: PID scoping, monitor choice, fitting and bounded waiting."""

from __future__ import annotations

from contextlib import contextmanager
import socket

import pytest

from tools import review_windows as windows


class FakeProcess:
    def __init__(self, pid, exited=False):
        self.pid, self.exited = pid, exited

    def poll(self):
        return 0 if self.exited else None


class FakeDesktop:
    """Answer the read queries like an EWMH desktop and record every placement."""

    def __init__(self):
        self.clients = {}
        self.moves = {}
        self.pointer_position = (0, 0)

    def add(self, window, pid, rect, host=None, state="IsViewable", override="no"):
        self.clients[window] = (pid, rect, host or socket.gethostname(), state, override)

    def run(self, *command):
        if command[:2] == ("xrandr", "--listactivemonitors"):
            return (
                "Monitors: 2\n"
                " 0: +DP-2 3840/698x2160/393+0+1680  DP-2\n"
                " 1: +DP-0 2160/700x3840/390+3840+0  DP-0\n"
            )
        if command[:2] == ("xprop", "-root"):
            if command[2] == "_NET_CLIENT_LIST":
                ids = ", ".join(hex(item) for item in self.clients)
                return f"_NET_CLIENT_LIST(WINDOW): window id # {ids}\n"
            if command[2] == "_NET_SUPPORTED":
                return "_NET_SUPPORTED(ATOM) = _NET_MOVERESIZE_WINDOW\n"
            return f"{command[2]}:  not found.\n"
        pid, (x, y, width, height), host, state, override = self.clients[int(command[2], 16)]
        if command[0] == "xwininfo":
            return (
                f"  Absolute upper-left X:  {x}\n  Absolute upper-left Y:  {y}\n"
                f"  Width: {width}\n  Height: {height}\n"
                f"  Map State: {state}\n  Override Redirect State: {override}\n"
            )
        if "_NET_FRAME_EXTENTS" in command:
            return "_NET_FRAME_EXTENTS(CARDINAL) = 4, 4, 30, 4\n"
        return f'_NET_WM_PID(CARDINAL) = {pid}\nWM_CLIENT_MACHINE(STRING) = "{host}"\n'

    def pointer(self):
        return self.pointer_position

    def move_resize(self, window, rect, ewmh):
        self.moves[window] = rect


@pytest.fixture
def desktop(monkeypatch):
    fake = FakeDesktop()

    @contextmanager
    def x11():
        yield fake

    monkeypatch.setattr(windows.sys, "platform", "linux")
    monkeypatch.setenv("DISPLAY", ":test")
    monkeypatch.setattr(windows.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(windows, "_run", fake.run)
    monkeypatch.setattr(windows, "_x11", x11)
    monkeypatch.setattr(windows.time, "sleep", lambda _: None)
    return fake


def test_only_windows_of_the_supplied_processes_are_moved(desktop):
    desktop.add(0x10, 999, (0, 0, 900, 900))  # unrelated application
    desktop.add(0x11, 101, (0, 0, 600, 400), host="elsewhere")  # remote PID collision
    desktop.add(0x12, 101, (0, 0, 2000, 2000), state="IsUnMapped")
    desktop.add(0x13, 101, (0, 0, 1500, 1500), override="yes")  # popup
    desktop.add(0x14, 101, (5, 5, 100, 100))  # smaller secondary window
    desktop.add(0x15, 101, (10, 10, 600, 400))
    desktop.add(0x16, 202, (20, 20, 700, 500))

    windows.arrange_process_windows(
        [FakeProcess(101), FakeProcess(202)], area=(3840, 0, 2160, 3840)
    )

    assert set(desktop.moves) == {0x15, 0x16}
    left, right = desktop.moves[0x15], desktop.moves[0x16]
    assert left[2:] == (600, 400) and right[2:] == (700, 500)
    # Frames (4px sides) are 16px apart and centered on the offset monitor.
    assert (right[0] - 4) - (left[0] + left[2] + 4) == 16
    assert (left[0] - 4) - 3840 == 6000 - (right[0] + right[2] + 4)
    # Tops align below a 30px title bar; the taller frame is vertically centered.
    assert left[1] == right[1] == (3840 - 534) // 2 + 30


@pytest.mark.parametrize(
    ("pointer", "area"),
    [((100, 2000), (0, 1680, 3840, 2160)), ((4000, 100), (3840, 0, 2160, 3840))],
)
def test_desktop_area_follows_the_pointer_across_offset_monitors(desktop, pointer, area):
    desktop.pointer_position = pointer
    assert windows.desktop_area() == area


@pytest.mark.parametrize(
    "area", [(3840, 0, 2160, 3840), (-1920, 40, 1920, 1000), (0, 0, 3000, 500)]
)
def test_oversized_pair_shrinks_inside_the_area_keeping_aspect(area):
    sizes = [(1600, 1200), (1200, 900)]
    extents = [(2, 2, 20, 2)] * 2
    first, second = windows.side_by_side(area, sizes, extents)
    x, y, width, height = area
    assert x <= first[0] and second[0] + second[2] <= x + width
    assert all(y <= r[1] and r[1] + r[3] <= y + height for r in (first, second))
    assert second[0] - (first[0] + first[2]) == windows.GAP
    for (_, _, outer_width, outer_height), (w, h) in zip((first, second), sizes):
        assert outer_width - 4 < w
        assert (outer_width - 4) / (outer_height - 22) == pytest.approx(w / h, rel=0.01)


def test_wait_is_bounded_when_one_window_never_appears(desktop):
    desktop.add(0x20, 101, (0, 0, 600, 400))
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    result = windows._wait_for_windows(
        [FakeProcess(101), FakeProcess(202)], windows.TIMEOUT, lambda: now[0], sleep
    )
    assert result is None
    assert windows.TIMEOUT <= now[0] < windows.TIMEOUT + 2 * windows.POLL


def test_process_exit_cancels_the_wait_without_moving_anything(desktop):
    desktop.add(0x20, 101, (0, 0, 600, 400))
    desktop.add(0x21, 202, (0, 0, 600, 400))
    windows.arrange_process_windows(
        [FakeProcess(101), FakeProcess(202, exited=True)], area=(0, 0, 1920, 1080)
    )
    assert not desktop.moves


@pytest.mark.parametrize("missing", ["display", "platform", "tools", "xrandr-failure"])
def test_unsupported_environments_do_nothing(desktop, monkeypatch, missing):
    if missing == "display":
        monkeypatch.delenv("DISPLAY")
    elif missing == "platform":
        monkeypatch.setattr(windows.sys, "platform", "darwin")
    elif missing == "tools":
        monkeypatch.setattr(windows.shutil, "which", lambda name: None)
    else:
        monkeypatch.setattr(windows, "_run", lambda *command: None)
        assert windows.desktop_area() is None
    windows.arrange_process_windows([FakeProcess(101), FakeProcess(202)])
    assert not desktop.moves


def test_query_failure_is_reported_not_raised(desktop, monkeypatch, capsys):
    def broken(pids):
        raise RuntimeError("boom")

    monkeypatch.setattr(windows, "find_windows", broken)
    windows.arrange_process_windows([FakeProcess(101), FakeProcess(202)], area=(0, 0, 1920, 1080))
    assert "boom" in capsys.readouterr().err
