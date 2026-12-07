"""Experimental pyplot backend hosting Matplotlib figures in owned GSP sessions.

Select it explicitly, then use ordinary pyplot::

    matplotlib.use("module://vispy2.mpl_backend")

Importing this module imports Matplotlib. Sessions open on the first draw or
show. ``savefig`` is a CPU Matplotlib export, not a capture of the hosted
window. Toolbars, picking, canvas timers and ``FuncAnimation`` are not provided.
Accepted draws emit ``draw_event`` from this source canvas; its renderer is None.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import get_ident
from typing import Any

from matplotlib._pylab_helpers import Gcf
from matplotlib.backend_bases import DrawEvent, FigureCanvasBase, FigureManagerBase, _Backend

__all__ = ["FigureCanvas", "FigureManager", "configure"]

_BACKEND_NAME = "module://vispy2.mpl_backend"
_POLL_S = 0.005

_backend = "datoviz"
_session_factory: Callable[[], Any] | None = None
# Canvases that have a manager or own resources, until they are closed.
_live: set[FigureCanvasVispy2] = set()


def configure(backend: str = "datoviz", session_factory: Callable[[], Any] | None = None) -> None:
    """Choose the GSP session used by figures created afterwards.

    ``session_factory`` takes no arguments and must return a new session on each
    call. Ownership transfers to this backend, which closes the session with its
    figure. When a factory is given, ``backend`` is not used to open sessions.
    """
    global _backend, _session_factory
    if not isinstance(backend, str) or not backend:
        raise TypeError("backend must be a non-empty string")
    if session_factory is not None and not callable(session_factory):
        raise TypeError("session_factory must be callable")
    if _live:
        raise RuntimeError("close all managed figures before calling configure()")
    _backend = backend
    _session_factory = session_factory


def _open_session() -> Any:
    if _session_factory is not None:
        return _session_factory()
    from .session import require_session

    return require_session(_backend, extra=_backend)


def _bridge_figure(figure: Any) -> Any:
    from .mpl_bridge import bridge_figure

    return bridge_figure(figure, ownership="live", updates=True)


@contextmanager
def _auto_redraw_suspended(figure: Any) -> Iterator[None]:
    """Keep pyplot's interactive stale hook out of temporary canvas swaps."""
    callback = figure.stale_callback
    figure.stale_callback = None
    try:
        yield
    finally:
        figure.stale_callback = callback


class FigureCanvasVispy2(FigureCanvasBase):
    """A source canvas (device pixel ratio 1) presented by an owned GSP session."""

    def __init__(self, figure: Any = None) -> None:
        super().__init__(figure)
        self._owner = get_ident()
        self._session: Any = None
        self._controller: Any = None
        self._drawing = False
        self._pumping = False
        self._looping = False
        self._pending_draw = False
        self._close_requested = False
        self._force = False
        self._shown = False
        self._shown_epoch = 0
        self._closed = False

    def _require_owner(self) -> None:
        if get_ident() != self._owner:
            raise RuntimeError("this figure canvas requires its owning thread")

    @property
    def _busy(self) -> bool:
        return self._drawing or self._pumping

    def draw(self) -> None:
        """Render once, then refresh the retained scene from the source figure."""
        self._require_owner()
        if self._closed or self._drawing:
            return
        if self._pumping:
            self._pending_draw = True
            return
        self._pending_draw = False
        force, self._force = self._force, False
        self._drawing = True
        try:
            idle = self._idle_draw_cntx()  # type: ignore[attr-defined]
            with (
                idle,
                _auto_redraw_suspended(self.figure),
                self.callbacks.blocked(signal="draw_event"),
            ):
                if self._controller is None:
                    self._start()
                else:
                    self._refresh(force)
                # A rendered figure is clean, as after any Matplotlib draw.
                if not self._force and not getattr(self._controller, "source_dirty", False):
                    for artist in self.figure.findobj():
                        artist.stale = False
            # This bridge has no Matplotlib drawing renderer. Report acceptance
            # on the source canvas, with an explicit unsupported renderer value.
            event = DrawEvent("draw_event", self, None)  # type: ignore[arg-type]
            self.callbacks.process("draw_event", event)
        except BaseException:
            self._force = self._force or force
            raise
        finally:
            self._drawing = False
            if self._close_requested:
                self.close()

    def draw_idle(self, *args: Any, **kwargs: Any) -> None:
        """Request one redraw at the next ``flush_events``, pause or event loop turn.

        Requests coalesce. Before the first render this does nothing, so that
        ``pyplot.savefig`` and plotting commands never open a session.
        """
        self._require_owner()
        if not self._closed and self._controller is not None:
            self._pending_draw = True

    def invalidate(self) -> None:
        """Force a source refresh on the next draw, after in-place data mutation."""
        self._require_owner()
        if self._closed:
            return
        self._force = True
        if self._controller is not None:
            invalidate = getattr(self._controller, "invalidate_source", None)
            if invalidate is not None:
                invalidate()
        self.figure.stale = True

    def _start(self) -> None:
        controller = _bridge_figure(self.figure)
        session = None
        try:
            session = _open_session()
            if any(other._session is session for other in _live):
                session = None  # Owned by another figure: leave it open.
                raise RuntimeError("session_factory must return a new session for each figure")
            controller.render(session)
        except BaseException as error:
            for resource in (controller, session):
                if resource is not None:
                    try:
                        resource.close()
                    except Exception as cleanup:
                        error.add_note(f"cleanup also failed: {cleanup!r}")
            raise
        self._controller, self._session = controller, session
        _live.add(self)

    def _refresh(self, force: bool) -> None:
        refresh = getattr(self._controller, "refresh_source", None)
        if refresh is None:
            if force or self.figure.stale:
                raise RuntimeError(
                    "the Matplotlib controller has no refresh_source(); "
                    "close and recreate the figure to show source changes"
                )
        elif force:
            refresh(force=True)
        else:
            refresh()
        if self._shown and getattr(self._controller, "render_epoch", 0) != self._shown_epoch:
            self._shown = False
            self._session.show(scene_id=self._controller.scene.id)
            self._shown = True
            self._shown_epoch = getattr(self._controller, "render_epoch", 0)

    def _show(self) -> None:
        self._require_owner()
        if self._closed:
            return
        if self._controller is None or self._force or self.figure.stale:
            self.draw()
        if self._shown or self._closed or self._controller is None or self._busy:
            return
        if getattr(self._session, "backend_name", None) == "matplotlib":
            raise RuntimeError(
                "the GSP Matplotlib reference adapter cannot be hosted by this backend: "
                "its windows go through pyplot, which is this backend; use savefig or Datoviz"
            )
        missing = [
            name
            for name in ("show", "process_events")
            if not callable(getattr(self._session, name, None))
        ]
        if missing:
            raise RuntimeError(
                f"the GSP session cannot host a window; it lacks {', '.join(missing)}()"
            )
        self._session.show(scene_id=self._controller.scene.id)
        self._shown = True
        self._shown_epoch = getattr(self._controller, "render_epoch", 0)

    def _pump(self) -> None:
        """Run pending redraws around one bounded native event iteration."""
        if self._closed or self._busy or get_ident() != self._owner:
            return
        if self._pending_draw:
            self.draw()
        if self._closed or not self._shown:
            return
        self._pumping = True
        try:
            from gsp import FrameHeldError

            try:
                alive = self._session.process_events()
            except FrameHeldError:
                self._pending_draw = True
                alive = True
        finally:
            self._pumping = False
            if self._close_requested:
                self.close()
        if self._closed:
            return
        if not alive:
            if self.manager is not None:
                Gcf.destroy(self.manager)
            else:
                self.close()
        elif self._pending_draw or self.figure.stale:
            self.draw()

    def flush_events(self) -> None:
        self._require_owner()
        _pump_all(self)

    def start_event_loop(self, timeout: float = 0) -> None:
        """Pump windows for ``timeout`` seconds, or until stopped if not positive.

        An untimed loop also returns once no window is left to produce events.
        """
        self._require_owner()
        deadline = time.monotonic() + timeout if timeout > 0 else None
        self._looping = True
        try:
            while self._looping:
                _pump_all(self)
                if deadline is None:
                    if _dispatching() or not _has_windows():
                        break
                    time.sleep(_POLL_S)
                else:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(min(_POLL_S, remaining))
        finally:
            self._looping = False

    def stop_event_loop(self) -> None:
        self._require_owner()
        self._looping = False

    def new_timer(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("canvas timers and FuncAnimation are not supported yet")

    @property
    def render_epoch(self) -> int:
        return 0 if self._controller is None else self._controller.render_epoch

    @property
    def diagnostics(self) -> tuple[str, ...]:
        return () if self._controller is None else self._controller.diagnostics

    def capture_png_bytes(self) -> bytes:
        """Completed GSP readback, including PNG encoding, not CPU export."""
        self._require_owner()
        if self._closed:
            raise RuntimeError("canvas is closed")
        if self._busy:
            raise RuntimeError("cannot capture during a canvas transaction")
        if self._controller is None or self._pending_draw or self._force or self.figure.stale:
            self.draw()
        capture = getattr(self._session, "capture", None)
        if not callable(capture):
            raise RuntimeError("the GSP session does not provide completed PNG capture")
        return bytes(capture(scene_id=self._controller.scene.id))

    @property
    def route_report(self) -> tuple[dict[str, str], ...]:
        return () if self._controller is None else self._controller.route_report

    @property
    def timings(self) -> dict[str, float]:
        return {} if self._controller is None else dict(self._controller.timings)

    @property
    def update_stats(self) -> dict[str, int]:
        """GSP submitted operation counts; these are not physical GPU transfer bytes."""
        self._require_owner()
        if self._controller is None:
            return {}
        stats = getattr(self._session, "frame_update_stats", None)
        return {} if stats is None else dict(stats(scene_id=self._controller.scene.id))

    def print_figure(self, filename: Any, *args: Any, **kwargs: Any) -> Any:
        """Export with Matplotlib on the CPU, leaving the source and window as they were.

        PNG and the other formats of Matplotlib's own writers are Matplotlib's
        rendering of the source figure; they promise no parity with the window.
        """
        self._require_owner()
        if kwargs.get("backend") == _BACKEND_NAME:
            raise ValueError("savefig cannot export through the hosted vispy2 backend")
        from .mpl_bridge.raster import source_transaction

        with _auto_redraw_suspended(self.figure), source_transaction(self.figure) as agg:
            return agg.print_figure(filename, *args, **kwargs)

    def close(self) -> None:
        """Close the controller, then the owned session. Safe to call repeatedly."""
        self._require_owner()
        if self._closed:
            return
        if self._busy:
            self._close_requested = True
            return
        controller, session = self._controller, self._session
        self._controller = self._session = None
        self._closed = True
        self._shown = self._looping = self._pending_draw = self._close_requested = False
        try:
            try:
                if controller is not None:
                    controller.close()
            finally:
                if session is not None:
                    session.close()
        finally:
            _live.discard(self)
            if self.manager is not None and self.figure.canvas is self:
                # Matplotlib's usual teardown: the figure gets a base canvas back.
                FigureCanvasBase(self.figure)


def _managed(extra: FigureCanvasVispy2 | None = None) -> list[FigureCanvasVispy2]:
    canvases = [
        manager.canvas
        for manager in Gcf.get_all_fig_managers()
        if isinstance(manager, FigureManagerVispy2)
    ]
    if extra is not None and extra not in canvases:
        canvases.append(extra)
    return [c for c in canvases if isinstance(c, FigureCanvasVispy2) and c._owner == get_ident()]


def _dispatching() -> bool:
    """Whether this thread is inside a native event callback."""
    return any(c._pumping and c._owner == get_ident() for c in _live)


def _has_windows() -> bool:
    return any(c._shown for c in _managed())


def _pump_all(extra: FigureCanvasVispy2 | None = None) -> None:
    if _dispatching():  # Never re-enter native event processing from a callback.
        return
    for canvas in _managed(extra):
        canvas._pump()


class FigureManagerVispy2(FigureManagerBase):
    """Nonblocking window lifecycle for one figure and its owned session."""

    def __init__(self, canvas: FigureCanvasVispy2, num: int | str) -> None:
        super().__init__(canvas, num)
        _live.add(canvas)

    def show(self) -> None:
        canvas = self.canvas
        assert isinstance(canvas, FigureCanvasVispy2)
        canvas._show()

    def destroy(self) -> None:
        canvas = self.canvas
        assert isinstance(canvas, FigureCanvasVispy2)
        canvas.close()

    @classmethod
    def start_main_loop(cls) -> None:
        """Block until every shown window of this thread has closed."""
        while not _dispatching() and _has_windows():
            _pump_all()
            time.sleep(_POLL_S)


FigureCanvasVispy2.manager_class = FigureManagerVispy2  # type: ignore[assignment,method-assign]


@_Backend.export
class _BackendVispy2(_Backend):
    FigureCanvas = FigureCanvasVispy2
    FigureManager = FigureManagerVispy2
    mainloop = FigureManagerVispy2.start_main_loop


# ``export`` assigns these names at runtime; declare them for readers and tools.
FigureCanvas = FigureCanvasVispy2
FigureManager = FigureManagerVispy2
