"""Transactional capture of detached artists on managed, zero-axes canvases."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Protocol
from threading import Thread
from dataclasses import dataclass
from os import getpid
from threading import current_thread
from types import ModuleType

from ._figure_source import _Authority, _Extraction, _Ref, _Source, _plain, digest, require

if TYPE_CHECKING:
    from matplotlib.figure import Figure
    from ..mpl_native import FigureCanvasNative, FigureManagerNative
    from gsp._composition.session import _Published
    from gsp.protocol.figure_composition import FigureCompositionV1


class _Verifier(Protocol):
    def verify(self) -> None: ...


class _Session(Protocol):
    _record: _Published | None
    _source_bound: bool
    _failed: bool

    def _observation(self) -> bytes: ...
    def capture(self) -> bytes: ...
    def _guard(self) -> None: ...
    def close(self) -> None: ...
    def _stage(
        self,
        program: FigureCompositionV1,
        revision: int | None,
        dpi: float,
        scale: int,
        /,
        *,
        check_source: Callable[[], None],
    ) -> _Published: ...


class _Binding(Protocol):
    def resolve(self) -> type[_Session]: ...


@dataclass(frozen=True, slots=True, eq=False)
class _Startup:
    api: ModuleType
    authority: _Authority
    canvas_type: type[FigureCanvasNative]
    manager_type: type[FigureManagerNative]
    registry: Mapping[int, object]
    live: set[FigureCanvasNative]
    binding: _Binding
    dispatch: _Verifier
    files: _Verifier


_startup: _Startup | None = None


def activate(api: ModuleType) -> None:
    """Pin upstream methods before pyplot runs. Opening a session remains lazy."""
    from matplotlib._pylab_helpers import Gcf
    from gsp.backends import BackendError

    global _startup
    from gsp._composition.discovery import pin_default, _ExecutionFiles
    from gsp._composition.authority import Dispatch
    from . import _figure_source
    import sys

    _startup = None
    pin: Callable[[str], _Binding] = pin_default
    dispatch: Callable[[ModuleType, ModuleType, type, type], _Verifier] = Dispatch
    files: Callable[[str, tuple[ModuleType, ...]], _Verifier] = _ExecutionFiles
    try:
        authority = _Authority(api.FigureCanvasNative)
        _startup = _Startup(
            api,
            authority,
            api.FigureCanvasNative,
            api.FigureManagerNative,
            Gcf.figs,
            api._live,
            pin(api._backend),
            dispatch(
                sys.modules[__name__],
                _figure_source,
                api.FigureCanvasNative,
                api.FigureManagerNative,
            ),
            files("vispy2", (sys.modules[__name__], _figure_source, api)),
        )
    except (ValueError, ImportError, OSError, BackendError):
        # Absence of the optional profile must not disable ordinary axes.
        return


@dataclass(frozen=True, slots=True, eq=False)
class _Owner:
    startup: _Startup
    canvas: FigureCanvasNative
    figure: Figure
    manager: FigureManagerNative
    number: int | str
    thread: Thread
    process: int

    def check(self) -> None:
        from matplotlib._pylab_helpers import Gcf

        require(
            self.thread is current_thread() and self.process == getpid(),
            "inherited or foreign figure owner",
        )
        s = self.startup
        c = self.canvas
        m = self.manager
        require(
            s is _startup
            and s.api._session_factory is None
            and type(s.api._backend) is str
            and s.api._backend == "datoviz",
            "default native composition session required",
        )
        s.dispatch.verify()
        s.files.verify()
        s.authority.check()
        _plain(c, s.canvas_type)
        _plain(m, s.manager_type)
        require(
            c._composition_owner is self
            and c._pid == self.process
            and c._creator is self.thread
            and c._owner == self.thread.ident
            and c.figure is self.figure
            and self.figure.canvas is c
            and m.canvas is c
            and c.manager is m
            and type(self.number) is int
            and type(m.num) is int
            and m.num == self.number
            and Gcf.figs is s.registry
            and s.registry.get(self.number) is m
            and sum(manager is m for manager in s.registry.values()) == 1
            and s.live is s.api._live
            and c in s.live,
            "changed figure, manager or live registry",
        )
        require(
            not c._closed
            and not c._close_requested
            and not c._pumping
            and not c._shown
            and not c._looping
            and c._compiled is None
            and not c._composition_quarantined,
            "composition is available only on an owned offscreen canvas",
        )


def bind(manager: FigureManagerNative, canvas: FigureCanvasNative) -> _Owner | None:
    if _startup is None or type(canvas) is not _startup.canvas_type:
        return None
    return _Owner(_startup, canvas, canvas.figure, manager, manager.num, current_thread(), getpid())


@dataclass(frozen=True, slots=True, eq=False)
class _Publication:
    owner: _Owner
    session: _Session
    record: _Published
    ticket: _Extraction
    entries: tuple[tuple[int, _Ref], ...]
    counter: int
    count: int

    def trial(self) -> _Source:
        source = _Source(self.owner.startup.authority, self.owner.figure)
        source.refs = dict(self.entries)
        source.next = self.counter
        return source

    def check(self) -> None:

        self.owner.check()
        c = self.owner.canvas
        require(
            c._composition is self
            and c._session is self.session
            and c.compile_count == self.count
            and self.session._record is self.record
            and self.session._source_bound
            and self.record.semantic == self.ticket.witness["semantic"]
            and self.record.generation == self.count - 1
            and self.ticket.key == digest(self.ticket.witness)
            and self.record.semantic == digest(self.ticket.program),
            "stale or unrelated composition publication",
        )


def _owner(canvas: FigureCanvasNative) -> _Owner:
    owner = canvas._composition_owner
    if type(owner) is not _Owner or canvas is not owner.canvas:
        raise ValueError("private figure composition: trusted managed composition required")
    owner.check()
    return owner


def observe(canvas: FigureCanvasNative) -> tuple[_Extraction, bytes]:
    owner = _owner(canvas)
    prior = canvas._composition
    if type(prior) is not _Publication or owner is not prior.owner or canvas._drawing:
        raise ValueError("private figure composition: no idle committed composition")
    canvas._drawing = True
    try:
        return _observe_idle(owner, prior)
    finally:
        canvas._drawing = False
        if canvas._close_requested:
            canvas.close()


def _observe_idle(owner: _Owner, prior: _Publication) -> tuple[_Extraction, bytes]:
    prior.check()
    require(
        owner.startup.binding.resolve() is type(prior.session),
        "changed provider before observation",
    )
    prior.trial().verify(prior.ticket)
    evidence = prior.session._observation()
    prior.check()
    # Do not expose mutable committed witnesses or namespace through observation.
    trial = prior.trial()
    copy = trial.extract(prior.record.generation)
    require(copy.key == prior.ticket.key, "changed figure during observation")
    prior.check()
    return copy, evidence


def capture(canvas: FigureCanvasNative) -> bytes:
    owner = _owner(canvas)
    startup = owner.startup
    prior = canvas._composition
    current: _Session | None = canvas._session
    count = canvas.compile_count
    require(type(count) is int and canvas._drawing, "invalid composition transaction")
    if prior is not None:
        require(
            type(prior) is _Publication and prior.owner is owner, "changed composition ownership"
        )
        prior.check()
        trial = prior.trial()
        revision = prior.record.generation
    else:
        require(current is None and count == 0, "cannot switch a previous canvas to composition")
        trial = _Source(startup.authority, owner.figure)
        revision = 0

    ticket = trial.extract(revision)
    owner.check()
    session_type = startup.binding.resolve()
    if prior is not None:
        if current is None or type(current) is not session_type:
            raise ValueError("private figure composition: untrusted session")
        if ticket.key == prior.ticket.key:
            trial.verify(prior.ticket)
            png = current.capture()
            prior.check()
            return png
        revision += 1
        ticket = trial.extract(revision)
    entries = tuple(trial.refs.items())
    counter = trial.next
    session = current
    if session is None:
        session = session_type()
        session._source_bound = True

    def check() -> None:
        owner.check()
        require(
            canvas._session is current
            and canvas._composition is prior
            and canvas._drawing
            and canvas.compile_count == count
            and session._source_bound
            and session._record is (prior.record if prior else None),
            "changed composition transaction",
        )
        if prior is not None:
            prior.check()
        trial.verify(ticket)
        require(
            counter == trial.next
            and len(entries) == len(trial.refs)
            and all(trial.refs.get(key) is entry for key, entry in entries),
            "changed artist identity namespace",
        )

    try:
        check()
        record = session._stage(
            ticket.program,
            None if not prior else revision - 1,
            ticket.witness["dpi"],
            1,
            check_source=check,
        )
        require(
            record.semantic == ticket.witness["semantic"] and record.generation == count,
            "unpaired source and native generation",
        )
        publication = _Publication(owner, session, record, ticket, entries, counter, count + 1)
        require(startup.binding.resolve() is session_type, "provider changed during rendering")
        check()
        session._guard()
        owner.check()
    except BaseException:
        if session._failed:
            canvas._composition_quarantined = True
        if current is None:
            session.close()
        raise

    # All source, provider and teardown checks have completed. Both recipients
    # are exact types, and no callbacks or graphics operations occur here.
    session._record = record
    canvas._session = session
    canvas._composition = publication
    canvas.compile_count = publication.count
    return record.png
