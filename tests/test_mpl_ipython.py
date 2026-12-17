"""Terminal IPython prompt servicing, with a fake shell and fake native sessions."""

from dataclasses import replace
import os
import subprocess
import sys
from threading import Thread
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")

import vispy2  # noqa: E402
from vispy2 import _ipython  # noqa: E402

from test_mpl_native import author, native  # noqa: E402, F401


class TerminalInteractiveShell:
    """The parts of IPython's GUI-hook contract used here, including its refusal to replace."""

    simple_prompt = False

    def __init__(self, registered):
        self.registered = registered
        # pyplot toggles the display hook when entering and leaving ioff().
        self.events = SimpleNamespace(register=lambda *_: None, unregister=lambda *_: None)
        self.active_eventloop = self._inputhook = None

    def enable_gui(self, gui=None):
        if gui is None:
            self.active_eventloop = self._inputhook = None
        elif self._inputhook is None:
            self.active_eventloop, self._inputhook = gui, self.registered[gui]


class Context:
    """Report terminal input as ready after ``turns`` idle turns."""

    def __init__(self, turns):
        self.turns = turns

    def input_is_ready(self):
        self.turns -= 1
        return self.turns < 0


@pytest.fixture
def shell(monkeypatch):
    import matplotlib.pyplot as plt

    # Keep pyplot's process-global display hook from attaching to the fake shell.
    monkeypatch.setattr(plt, "install_repl_displayhook", lambda: None)
    registered = {}
    shell = TerminalInteractiveShell(registered)
    package = ModuleType("IPython")
    package.version_info = (9, 0, 0)
    package.get_ipython = lambda: shell
    hooks = ModuleType("IPython.terminal.pt_inputhooks")
    hooks.register = registered.__setitem__
    monkeypatch.setitem(sys.modules, "IPython", package)
    monkeypatch.setitem(sys.modules, "IPython.terminal", ModuleType("IPython.terminal"))
    monkeypatch.setitem(sys.modules, "IPython.terminal.pt_inputhooks", hooks)
    shell.sleeps = []
    monkeypatch.setattr(_ipython, "time", SimpleNamespace(sleep=shell.sleeps.append))
    return shell


@pytest.fixture
def prompt(native, shell):  # noqa: F811
    vispy2.enable_ipython()

    def idle(turns=1):
        context = Context(turns)
        shell._inputhook(context)
        return context

    return SimpleNamespace(
        plt=native.plt, sessions=native.sessions, backend=native.backend, shell=shell, idle=idle
    )


def test_import_is_lazy_and_enable_requires_terminal_ipython():
    code = """
import sys
import vispy2
assert 'IPython' not in sys.modules and 'matplotlib' not in sys.modules
try:
    vispy2.enable_ipython()
except RuntimeError as error:
    assert 'terminal IPython' in str(error)
else:
    raise AssertionError('enabled without IPython')
vispy2.disable_ipython()
assert 'IPython' not in sys.modules and 'matplotlib' not in sys.modules
"""
    subprocess.run([sys.executable, "-c", code], env=os.environ.copy(), check=True)


def test_kernel_shell_and_simple_prompt_are_refused(shell, monkeypatch):
    shell.simple_prompt = True
    with pytest.raises(RuntimeError, match="simple-prompt"):
        vispy2.enable_ipython()
    kernel = type("ZMQInteractiveShell", (), {})()
    monkeypatch.setattr(sys.modules["IPython"], "get_ipython", lambda: kernel)
    with pytest.raises(RuntimeError, match="terminal IPython"):
        vispy2.enable_ipython()


def test_other_gui_hook_is_preserved(shell):
    shell.registered["qt"] = other = object()
    shell.enable_gui("qt")
    with pytest.raises(RuntimeError, match="'qt' GUI hook"):
        vispy2.enable_ipython()
    vispy2.disable_ipython()
    assert shell.active_eventloop == "qt" and shell._inputhook is other


def test_enable_disable_and_reenable(shell):
    vispy2.enable_ipython()
    vispy2.enable_ipython()
    assert _ipython.is_active() and shell._inputhook is _ipython._inputhook
    vispy2.disable_ipython()
    vispy2.disable_ipython()
    assert not _ipython.is_active() and shell._inputhook is None
    vispy2.enable_ipython()
    assert _ipython.is_active()


def test_other_threads_neither_enable_nor_count_as_active(shell):
    vispy2.enable_ipython()
    seen = []

    def worker():
        seen.append(_ipython.is_active())
        with pytest.raises(RuntimeError, match="main thread"):
            vispy2.enable_ipython()
        seen.append("refused")

    thread = Thread(target=worker)
    thread.start()
    thread.join()
    assert seen == [False, "refused"]


def test_show_default_is_nonblocking_only_with_active_hook(prompt, monkeypatch):
    loops = []
    monkeypatch.setattr(prompt.backend._BackendNative, "mainloop", lambda: loops.append(1))
    author(prompt.plt)
    prompt.plt.show()
    assert prompt.sessions[0].shows == 1 and not loops
    prompt.plt.show(block=True)
    assert len(loops) == 1
    vispy2.disable_ipython()
    prompt.plt.show()
    assert len(loops) == 2


def test_hook_returns_without_sleeping_when_idle_or_input_ready(prompt):
    prompt.idle(100)
    assert not prompt.shell.sleeps
    author(prompt.plt)
    prompt.idle(100)  # Authored but not shown.
    assert not prompt.shell.sleeps
    prompt.plt.show()
    prompt.idle(0)
    assert prompt.sessions[0].events == 0 and not prompt.shell.sleeps
    prompt.idle(3)
    assert prompt.sessions[0].events == 3 and prompt.shell.sleeps == [_ipython._IDLE_S] * 3


def test_edits_coalesce_into_same_window_and_keep_native_pan(prompt):
    figure, axes = prompt.plt.subplots()
    (line,) = axes.plot([0, 1, 2], [0, 1, 0])
    points = axes.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
    prompt.plt.show()
    (session,) = prompt.sessions
    session.scene = replace(
        session.scene, views2d=(replace(session.scene.views2d[0], x_range=(8, 12)),)
    )
    line.set_ydata([3, 4, 5])
    points.set_offsets([[0, 0], [1, 1], [2, 0]])
    points.set_facecolor("red")
    prompt.idle(5)
    assert session.updates == 1 and figure.canvas.compile_count == 2
    assert session.shows == 1 and session.events == 5 and prompt.sessions == [session]
    assert session.scene.views2d[0].x_range == (8, 12)
    heights = [
        np.asarray(getattr(v, "positions", getattr(v, "vertices", None)))[:, 1]
        for v in session.scene.visuals
    ]
    assert any(np.array_equal(y, [3, 4, 5]) for y in heights)
    assert any(np.array_equal(y, [0, 1, 0]) for y in heights)
    line.set_ydata([5, 4, 3])
    prompt.idle()
    assert session.updates == 2


def test_rejected_edit_reports_once_keeps_scene_and_recovers(prompt, capsys, monkeypatch):
    figure, _, points = author(prompt.plt)
    other = author(prompt.plt)[2]
    prompt.plt.show()
    first, second = prompt.sessions
    accepted = first.scene

    def unavailable():
        raise RuntimeError("no replacement session")

    monkeypatch.setattr(prompt.backend, "_open_session", unavailable)
    points.set_offsets([[0, 0]])
    other.set_offsets([[0, 0], [1, 1], [2, 0]])
    prompt.idle(20)
    prompt.idle(20)
    error = capsys.readouterr().err
    assert error.count("vispy2: figure 1 update failed") == 1 and "no replacement session" in error
    assert first.scene is accepted and not first.closed
    assert figure.canvas.compile_count == 2
    assert second.updates == 1 and first.events == second.events == 40
    with pytest.raises(RuntimeError, match="pending authored"):
        figure.canvas.sync_native_limits()
    with pytest.raises(ValueError, match="point count"):
        figure.canvas.draw()
    points.set_offsets([[0, 1], [1, 2], [2, 1]])
    prompt.idle(3)
    assert first.updates == 1 and not capsys.readouterr().err
    figure.canvas.sync_native_limits()


def test_failed_window_is_suspended_while_others_continue(prompt, capsys):
    points = author(prompt.plt)[2]
    author(prompt.plt)
    prompt.plt.show()
    first, second = prompt.sessions
    working = first.process_events
    calls = []

    def broken():
        calls.append(1)
        raise OSError("device lost")

    first.process_events = broken
    prompt.idle(10)
    assert len(calls) == 1 and second.events == 10
    assert capsys.readouterr().err.count("device lost") == 1
    prompt.plt.close(2)
    sleeps = len(prompt.shell.sleeps)
    prompt.idle(10)  # Nothing left to service: block in prompt_toolkit instead of polling.
    assert len(prompt.shell.sleeps) == sleeps and len(calls) == 1
    first.process_events = working
    points.set_offsets([[0, 0], [1, 1], [2, 0]])
    prompt.idle(2)
    assert first.updates == 1 and first.events == 2


def test_explicit_flush_still_raises(prompt):
    figure, _, points = author(prompt.plt)
    prompt.plt.show()
    points.set_offsets([[0, 0]])
    figure.canvas.draw_idle()
    with pytest.raises(ValueError, match="point count"):
        figure.canvas.flush_events()


def test_native_close_ends_servicing_and_new_figure_resumes(prompt):
    author(prompt.plt)
    prompt.plt.show()
    prompt.sessions[0].lifetime = 2
    context = prompt.idle(50)
    assert context.turns > 40 and prompt.sessions[0].closed
    assert not prompt.plt.get_fignums()
    author(prompt.plt)
    prompt.plt.show()
    prompt.idle(4)
    assert prompt.sessions[1].events == 4


def test_caller_owned_session_services_once_per_turn_and_retires(shell):
    from unittest.mock import Mock

    session = Mock()
    session.show = Mock()
    session.process_events = Mock()
    session.process_events.side_effect = [True, False]
    vispy2.enable_ipython()
    fig, ax = vispy2.subplots()
    ax.scatter([0, 1], [0, 1])
    for _ in range(2):
        fig.show(session=session, block=False)
    _ipython._inputhook(Context(4))
    assert session.process_events.call_count == 2
    assert not _ipython._sessions
    session.close.assert_not_called()


def test_hidden_matplotlib_window_is_exposed_before_polling(shell, monkeypatch):
    import matplotlib.pyplot as plt
    from matplotlib.backend_bases import FigureCanvasBase, FigureManagerBase

    plt.switch_backend("Agg")
    calls = []
    monkeypatch.setattr(FigureManagerBase, "show", lambda self: calls.append("show"))
    monkeypatch.setattr(FigureCanvasBase, "flush_events", lambda self: calls.append("poll"))
    vispy2.enable_ipython()
    fig, ax = vispy2.subplots()
    ax.scatter([0, 1], [0, 1])
    with plt.ioff(), vispy2.open_session("matplotlib") as session:
        fig.show(session=session, block=False)
        assert calls == ["show"]
        _ipython._inputhook(Context(2))
    assert calls == ["show", "poll", "poll"]


def test_session_is_exposed_only_for_the_active_hook(shell):
    from unittest.mock import Mock, call

    session = Mock()
    session.show = Mock()  # Runtime protocol checks only see assigned attributes.
    session.process_events = Mock()
    fig, _ = vispy2.subplots()
    displayed = call.display(fig.to_scene(), block=False)
    fig.show(session=session, block=False)
    assert session.mock_calls == [displayed]
    session.reset_mock()
    vispy2.enable_ipython()
    fig.show(session=session, block=False)
    assert session.mock_calls == [displayed, call.show()]
    unhosted = Mock(spec=["display"])
    fig.show(session=unhosted, block=False)
    assert unhosted.mock_calls == [displayed]


def test_prompt_replaces_scene_after_structural_edits_and_keeps_pan(prompt):
    fig, ax, points = author(prompt.plt)
    prompt.plt.show()
    (original,) = prompt.sessions
    original.scene = replace(
        original.scene, views2d=(replace(original.scene.views2d[0], x_range=(7, 9)),)
    )
    points.set_offsets([[1, 1], [2, 2]])
    prompt.idle()
    assert original.closed and len(prompt.sessions) == 2
    assert fig.canvas.native_views[0].x_range == (7, 9)
    (line,) = ax.plot([0, 1], [1, 2])
    ax.set_title("New title")
    prompt.idle()
    assert len(prompt.sessions) == 3 and prompt.sessions[1].closed
    line.set_data([0, 1, 2], [1, 2, 1])
    prompt.idle()
    assert len(prompt.sessions) == 4 and prompt.sessions[2].closed
    ax.set_title("Changed again")
    prompt.idle()
    assert len(prompt.sessions) == 5 and prompt.sessions[3].closed
    line.set_ydata([3, 2, 1])
    prompt.idle()
    assert prompt.sessions[-1].updates == 1
    assert fig.canvas.native_views[0].x_range == (7, 9)
    assert prompt.plt.gcf() is fig


@pytest.mark.parametrize("stage", ["render", "show", "process_events"])
def test_failed_replacement_retires_only_the_candidate(prompt, monkeypatch, stage, capsys):
    fig, ax, points = author(prompt.plt)
    prompt.plt.show()
    (first,) = prompt.sessions
    factory = prompt.backend._open_session

    def fail(*args, **kwargs):
        raise RuntimeError("staging failed")

    def create():
        candidate = factory()
        setattr(candidate, stage, fail)
        return candidate

    monkeypatch.setattr(prompt.backend, "_open_session", create)
    (line,) = ax.plot([0, 1], [0, 1])
    prompt.idle(5)
    assert "staging failed" in capsys.readouterr().err
    assert prompt.sessions[1].closed and not first.closed
    assert fig.canvas._session is first and first.events == 5
    line.remove()
    points.set_offsets([[0, 1], [1, 2], [2, 1]])
    prompt.idle()
    assert first.updates == 1


def test_prompt_never_replaces_after_generic_adapter_error(prompt, monkeypatch, capsys):
    fig, _, points = author(prompt.plt)
    prompt.plt.show()
    (session,) = prompt.sessions

    def refuse(*a, **kw):
        raise ValueError("stale revision")

    monkeypatch.setattr(session, "update_scene_2d", refuse)
    points.set_offsets([[0, 1]])
    prompt.idle()
    assert "stale revision" in capsys.readouterr().err
    assert prompt.sessions == [session] and not session.closed
