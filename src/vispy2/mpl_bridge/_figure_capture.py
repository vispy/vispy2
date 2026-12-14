"""Transactional capture of detached artists on managed, zero-axes canvases."""

from dataclasses import dataclass
from os import getpid
from threading import current_thread

from gsp._composition.evidence import digest, require


from ._figure_source import _Authority, _Source, _plain


@dataclass(frozen=True, slots=True, eq=False)
class _Startup:
    api: object
    authority: _Authority
    canvas_type: type
    manager_type: type
    registry: object
    live: object
    binding: object
    dispatch: object
    files: object


_startup = None


def activate(api):
    """Pin upstream methods before pyplot runs. Opening a session remains lazy."""
    from matplotlib._pylab_helpers import Gcf
    from gsp.backends import BackendError

    global _startup
    from gsp._composition.discovery import pin_default, _ExecutionFiles
    from gsp._composition.authority import Dispatch
    from . import _figure_source
    import sys

    _startup = None
    try:
        authority = _Authority(api.FigureCanvasNative)
        _startup = _Startup(
            api,
            authority,
            api.FigureCanvasNative,
            api.FigureManagerNative,
            Gcf.figs,
            api._live,
            pin_default(api._backend),
            Dispatch(
                sys.modules[__name__],
                _figure_source,
                api.FigureCanvasNative,
                api.FigureManagerNative,
            ),
            _ExecutionFiles("vispy2", (sys.modules[__name__], _figure_source, api)),
        )
    except (ValueError, ImportError, OSError, BackendError):
        # Absence of the optional profile must not disable ordinary axes.
        return


@dataclass(frozen=True, slots=True, eq=False)
class _Owner:
    startup: _Startup
    canvas: object
    figure: object
    manager: object
    number: int
    thread: object
    process: int

    def check(self):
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


def bind(manager, canvas):
    if _startup is None or type(canvas) is not _startup.canvas_type:
        return None
    return _Owner(_startup, canvas, canvas.figure, manager, manager.num, current_thread(), getpid())


@dataclass(frozen=True, slots=True, eq=False)
class _Publication:
    owner: _Owner
    session: object
    record: object
    ticket: object
    entries: tuple
    counter: int
    count: int

    def trial(self):
        source = _Source(self.owner.startup.authority, self.owner.figure)
        source.refs = dict(self.entries)
        source.next = self.counter
        return source

    def check(self):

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


def _owner(canvas):
    owner = canvas._composition_owner
    require(
        type(owner) is _Owner and canvas is owner.canvas, "trusted managed composition required"
    )
    owner.check()
    return owner


def observe(canvas):
    owner = _owner(canvas)
    prior = canvas._composition
    require(
        type(prior) is _Publication and owner is prior.owner and not canvas._drawing,
        "no idle committed composition",
    )
    canvas._drawing = True
    try:
        return _observe_idle(owner, prior)
    finally:
        canvas._drawing = False
        if canvas._close_requested:
            canvas.close()


def _observe_idle(owner, prior):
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


def capture(canvas):
    owner = _owner(canvas)
    startup = owner.startup
    prior = canvas._composition
    current = canvas._session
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
        require(type(current) is session_type, "untrusted session")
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

    def check():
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
