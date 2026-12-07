"""Lifecycle tests for ``vispy2.mpl_backend`` with fake sessions and controllers."""

from __future__ import annotations

import subprocess
import sys
import threading
from types import SimpleNamespace
from typing import Any

import matplotlib
import pytest

BACKEND = "module://vispy2.mpl_backend"


class FakeSession:
    backend_name = "fake"

    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.shown: list[str] = []
        self.events = 0
        self.closed = 0
        self.alive_for: int | None = None
        self.on_events: Any = None

    def show(self, *, scene_id: str) -> None:
        self.shown.append(scene_id)

    def process_events(self) -> bool:
        self.events += 1
        if self.on_events is not None:
            self.on_events()
        return self.alive_for is None or self.events < self.alive_for

    def close(self) -> None:
        self.closed += 1
        self.log.append("session.close")


class FakeController:
    def __init__(self, figure: Any, log: list[str]) -> None:
        self.figure = figure
        self.log = log
        self.scene = SimpleNamespace(id=f"scene:{id(self)}")
        self.renders: list[Any] = []
        self.refreshes: list[dict[str, Any]] = []
        self.closed = 0
        self.fail: BaseException | None = None
        self.on_render: Any = None

    def render(self, session: Any) -> None:
        if self.fail is not None:
            raise self.fail
        self.renders.append(session)
        if self.on_render is not None:
            self.on_render()

    def refresh_source(self, **kwargs: Any) -> None:
        self.refreshes.append(kwargs)

    def close(self) -> None:
        self.closed += 1
        self.log.append("controller.close")


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Any:
    previous = matplotlib.get_backend()
    matplotlib.use(BACKEND, force=True)
    import matplotlib.pyplot as plt

    plt.switch_backend(BACKEND)
    from vispy2 import mpl_backend

    state = SimpleNamespace(plt=plt, backend=mpl_backend, log=[], sessions=[], controllers=[])
    state.prepare = None

    def session_factory() -> FakeSession:
        state.sessions.append(FakeSession(state.log))
        return state.sessions[-1]

    def bridge(figure: Any) -> FakeController:
        controller = FakeController(figure, state.log)
        if state.prepare is not None:
            state.prepare(controller)
        state.controllers.append(controller)
        return controller

    monkeypatch.setattr(mpl_backend, "_bridge_figure", bridge)
    mpl_backend.configure(session_factory=session_factory)
    yield state
    plt.ioff()
    plt.close("all")
    for canvas in list(mpl_backend._live):
        canvas.close()
    mpl_backend.configure()
    plt.switch_backend(previous)


def test_imports_stay_lazy_and_load_no_adapter() -> None:
    code = """
import sys
import vispy2, vispy2.mpl_bridge
assert "matplotlib" not in sys.modules
assert "vispy2.mpl_backend" not in sys.modules
import matplotlib
matplotlib.use("module://vispy2.mpl_backend")
import matplotlib.pyplot as plt
plt.plot([0, 1])
adapters = ("gsp_matplotlib", "gsp_datoviz", "datoviz", "PySide6", "PyQt6")
assert not [name for name in adapters if name in sys.modules]
assert plt.gcf().canvas.__class__.__module__ == "vispy2.mpl_backend"
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_lazy_resources_then_one_render_and_refreshes(env: Any) -> None:
    figure, axes = env.plt.subplots()
    (line,) = axes.plot([0, 1])
    figure.canvas.draw_idle()
    assert not env.sessions and not env.controllers
    figure.canvas.draw()
    assert not figure.stale
    (session,), (controller,) = env.sessions, env.controllers
    assert controller.renders == [session] and not session.shown
    line.set_ydata([1, 0])
    assert figure.stale
    figure.canvas.draw()
    figure.canvas.invalidate()
    assert figure.stale
    figure.canvas.draw_idle()
    figure.canvas.draw_idle()
    assert controller.refreshes == [{}]
    figure.canvas.flush_events()
    figure.canvas.flush_events()
    figure.canvas.draw()
    assert controller.refreshes == [{}, {"force": True}, {}]
    assert len(controller.renders) == 1 and figure.canvas.device_pixel_ratio == 1


def test_show_nonblocking_two_figures_exposes_each_scene_once(env: Any) -> None:
    first, second = env.plt.figure(), env.plt.figure()
    env.plt.show(block=False)
    env.plt.show(block=False)
    assert [s.shown for s in env.sessions] == [[c.scene.id] for c in env.controllers]
    assert len(env.sessions) == 2 and all(not c.refreshes for c in env.controllers)
    assert all(s.events == 0 for s in env.sessions)
    second.canvas.flush_events()
    assert [s.events for s in env.sessions] == [1, 1]
    env.plt.close(first)
    assert [s.closed for s in env.sessions] == [1, 0]
    assert env.log == ["controller.close", "session.close"]
    assert env.plt.get_fignums() == [second.number]


def test_blocking_show_pumps_until_every_window_closes(env: Any) -> None:
    env.plt.figure(), env.plt.figure()
    env.plt.show(block=False)
    env.sessions[0].alive_for, env.sessions[1].alive_for = 2, 4
    env.plt.show(block=True)
    assert [s.events for s in env.sessions] == [2, 4]
    assert [s.closed for s in env.sessions] == [1, 1]
    assert [c.closed for c in env.controllers] == [1, 1]
    assert not env.plt.get_fignums() and not env.backend._live


def test_pause_draws_shows_and_pumps(env: Any) -> None:
    (line,) = env.plt.plot([0, 1])
    env.plt.pause(0.02)
    (session,), (controller,) = env.sessions, env.controllers
    assert session.shown and session.events >= 2 and not controller.refreshes
    line.set_ydata([1, 0])
    env.plt.pause(0.01)
    assert controller.refreshes == [{}]
    session.alive_for = 0
    env.plt.pause(0.01)
    assert session.closed == 1 and not env.plt.get_fignums()


def test_event_loop_stop_and_callbacks_are_deferred(env: Any) -> None:
    figure = env.plt.figure()
    env.plt.show(block=False)
    (session,), (controller,) = env.sessions, env.controllers

    def callback() -> None:
        figure.canvas.draw()
        assert not controller.refreshes
        figure.canvas.flush_events()
        env.plt.show(block=True)
        figure.canvas.stop_event_loop()

    session.on_events = callback
    figure.canvas.start_event_loop(0)
    assert session.events == 1 and controller.refreshes == [{}]

    def close() -> None:
        env.plt.close(figure)
        assert session.closed == 0 and controller.closed == 0

    session.on_events = close
    figure.canvas.flush_events()
    assert session.closed == 1 and controller.closed == 1 and not env.backend._live


def test_reentrant_draw_and_interactive_mode(env: Any) -> None:
    env.plt.ion()
    figure = env.plt.figure()
    assert not env.sessions

    def during(controller: FakeController) -> None:
        def render() -> None:
            figure.canvas.draw()
            figure.canvas.draw_idle()
            figure.patch.set_alpha(0.5)

        controller.on_render = render

    env.prepare = during
    figure.canvas.draw()
    (controller,) = env.controllers
    assert len(controller.renders) == 1 and not controller.refreshes
    assert figure.stale_callback is not None
    figure.patch.set_alpha(0.2)  # Fires the stale hook several times.
    assert not controller.refreshes
    figure.canvas.flush_events()
    assert controller.refreshes == [{}]


def test_setup_failure_releases_resources_and_retries(env: Any) -> None:
    def fail(controller: FakeController) -> None:
        controller.fail = TypeError("no frame outcomes")

    env.prepare = fail
    figure = env.plt.figure()
    with pytest.raises(TypeError, match="no frame outcomes"):
        figure.canvas.draw()
    assert env.sessions[0].closed == 1 and env.controllers[0].closed == 1
    env.prepare = None
    figure.canvas.draw()
    assert env.sessions[1].closed == 0 and env.controllers[1].renders == [env.sessions[1]]


def test_factory_may_not_share_a_session(env: Any) -> None:
    shared = FakeSession(env.log)
    env.backend.configure(session_factory=lambda: shared)
    first, second = env.plt.figure(), env.plt.figure()
    first.canvas.draw()
    with pytest.raises(RuntimeError, match="new session"):
        second.canvas.draw()
    assert shared.closed == 0 and env.controllers[1].closed == 1


@pytest.mark.parametrize("kind", ["missing", "reference"])
def test_unhostable_session_fails_explicitly_but_draws(env: Any, kind: str) -> None:
    session = FakeSession(env.log)
    if kind == "missing":
        session.process_events = None  # type: ignore[assignment,method-assign]
    else:
        session.backend_name = "matplotlib"
    env.backend.configure(session_factory=lambda: session)
    figure = env.plt.figure()
    figure.canvas.draw()
    with pytest.raises(RuntimeError, match="host"):
        env.plt.show(block=False)
    assert not session.shown


def test_configure_rejected_while_figures_live(env: Any) -> None:
    env.plt.figure()
    with pytest.raises(RuntimeError, match="close all"):
        env.backend.configure()
    env.plt.close("all")
    env.backend.configure()


@pytest.mark.parametrize("suffix", ["png", "pdf", "svg"])
def test_savefig_is_cpu_only_and_preserves_source(env: Any, tmp_path: Any, suffix: str) -> None:
    env.plt.ion()
    figure, axes = env.plt.subplots(figsize=(2, 1), dpi=100, layout="constrained")
    axes.plot([0, 1])
    canvas, size = figure.canvas, tuple(figure.get_size_inches())
    position = axes.get_position().bounds
    target = tmp_path / f"figure.{suffix}"
    env.plt.savefig(target, dpi=200, bbox_inches=None)
    assert target.stat().st_size > 0 and not env.sessions
    if suffix == "png":
        assert env.plt.imread(target).shape[:2] == (200, 400)
    assert figure.canvas is canvas and canvas.manager is not None
    assert figure.dpi == 100 and tuple(figure.get_size_inches()) == size
    assert axes.get_position().bounds == position
    canvas.draw()
    canvas.flush_events()
    figure.savefig(target, dpi=50, bbox_inches="tight")
    assert figure.canvas is canvas and figure.dpi == 100
    assert not env.controllers[0].refreshes
    with pytest.raises(ValueError, match="hosted"):
        figure.savefig(target, backend=BACKEND)


def test_wrong_thread_and_idempotent_close(env: Any) -> None:
    figure = env.plt.figure()
    env.plt.show(block=False)
    canvas, manager = figure.canvas, figure.canvas.manager
    errors: list[BaseException] = []

    def other() -> None:
        for call in (canvas.draw, manager.destroy, canvas.flush_events):
            try:
                call()
            except RuntimeError as error:
                errors.append(error)

    thread = threading.Thread(target=other)
    thread.start()
    thread.join()
    assert len(errors) == 3 and env.sessions[0].closed == 0
    manager.destroy()
    manager.destroy()
    env.plt.close(figure)
    canvas.draw()
    assert env.sessions[0].closed == 1 and env.controllers[0].closed == 1
    assert figure.canvas is not canvas
