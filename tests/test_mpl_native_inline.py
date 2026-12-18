"""Inline IPython display publishes native session captures, never Agg images."""

import base64
import importlib.util
import os
import struct
import subprocess
import sys
import threading
from types import SimpleNamespace
import zlib

import pytest

matplotlib = pytest.importorskip("matplotlib")
pytest.importorskip("IPython")

BACKEND = "module://vispy2.mpl_native_inline"
HAS_NATIVE = all(
    importlib.util.find_spec(module) is not None for module in ("gsp_datoviz", "datoviz")
)


def png(width, height, value=0):
    """A minimal valid RGB PNG of the requested size."""

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    rows = b"".join(b"\x00" + bytes([value % 256]) * (3 * width) for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class Session:
    """Retained-2D fake that records captures and windows."""

    backend_name = "datoviz"

    def __init__(self):
        self.capabilities = SimpleNamespace(supports_extension=lambda name: True)
        self.diagnostics = ()
        self.scene = None
        self.revision = 0
        self.captures = []
        self.shows = 0
        self.closed = False

    def render(self, scene):
        self.scene = scene

    def show(self, **kw):
        self.shows += 1

    def scene_revision(self, scene_id=None):
        return self.revision

    def view2d_snapshot(self, **kw):
        return self.scene.views2d

    def update_scene_2d(self, scene, *, expected_revision, **kw):
        from gsp.retained import prepare_retained_2d_update

        assert expected_revision == self.revision
        self.scene = prepare_retained_2d_update(self.scene, scene)
        self.revision += 1
        return self.revision

    def process_events(self):
        return not self.closed

    def capture(self, *, scene_id=None):
        assert not self.closed and scene_id == self.scene.id
        size = self.scene.canvas_size
        scale = size.requested_device_scale or 1.0
        data = png(round(size.width * scale), round(size.height * scale), self.revision)
        self.captures.append(data)
        return data

    def close(self):
        self.closed = True


class Outputs:
    """Records rich display messages and display-hook (trailing expression) results."""

    def __init__(self, shell, monkeypatch):
        self.items = []
        monkeypatch.setattr(shell.display_pub, "publish", self.publish)
        monkeypatch.setattr(shell.displayhook, "write_format_data", self.hook)

    def publish(self, data, metadata=None, **kw):
        self.items.append(("display", data, metadata or {}))

    def hook(self, data, metadata=None):
        self.items.append(("result", data, metadata or {}))

    def images(self):
        return [
            (base64.b64decode(data["image/png"]), metadata.get("image/png", {}))
            for _, data, metadata in self.items
            if "image/png" in data
        ]

    def mimes(self):
        return [sorted(data) for _, data, _ in self.items]


@pytest.fixture
def inline(monkeypatch):
    from IPython.core.interactiveshell import InteractiveShell

    previous = matplotlib.get_backend()
    shell = InteractiveShell.instance()
    matplotlib.use(BACKEND, force=True)
    import matplotlib.pyplot as plt
    from vispy2 import mpl_native, mpl_native_inline

    plt.ioff()
    sessions = []

    def factory():
        session = Session()
        sessions.append(session)
        return session

    def no_agg(self, *args, **kwargs):
        raise AssertionError("inline display must not call print_figure")

    monkeypatch.setattr(mpl_native.FigureCanvasNative, "print_figure", no_agg)
    mpl_native.configure(session_factory=factory)
    mpl_native_inline.configure()
    mpl_native_inline._install(shell)
    outputs = Outputs(shell, monkeypatch)
    shell.user_ns.update(plt=plt, np=__import__("numpy"))
    with matplotlib.rc_context():
        yield SimpleNamespace(
            plt=plt,
            shell=shell,
            sessions=sessions,
            outputs=outputs,
            module=mpl_native_inline,
            native=mpl_native,
            run=lambda code: shell.run_cell(code, store_history=False),
        )
    plt.close("all")
    for canvas in list(mpl_native._live):
        canvas.close()
    mpl_native_inline._uninstall()
    mpl_native_inline.configure()
    mpl_native.configure()
    plt.switch_backend(previous)


def plot(name="fig", title="A"):
    return (
        f"{name}, ax = plt.subplots(figsize=(4, 3), dpi=100)\n"
        f"ax.plot([0, 1, 2], [0, 1, 0])\n"
        f"ax.set_title({title!r})\n"
    )


def callbacks(shell, event):
    return [
        c
        for c in shell.events.callbacks[event]
        if getattr(c, "__module__", "") == "vispy2.mpl_native_inline"
    ]


def test_import_outside_ipython_installs_nothing_and_show_refuses_explicitly():
    code = f"""
import sys
import matplotlib
matplotlib.use({BACKEND!r})
import matplotlib.pyplot as plt
from vispy2 import mpl_native_inline
assert 'IPython' not in sys.modules
assert mpl_native_inline._shell_installed is None
fig, ax = plt.subplots()
ax.plot([0, 1], [0, 1])
try:
    plt.show()
except RuntimeError as exc:
    assert 'IPython' in str(exc), exc
else:
    raise AssertionError('show without IPython accepted')
assert plt.get_fignums() == [1]
assert fig.canvas._session is None
assert 'gsp_datoviz' not in sys.modules and 'gsp_matplotlib' not in sys.modules
"""
    subprocess.run([sys.executable, "-c", code], env=os.environ.copy(), check=True)


def test_hooks_register_once_and_backend_switch_restores_prior_formatter(inline):
    from matplotlib.figure import Figure

    png_formatter = inline.shell.display_formatter.formatters["image/png"]
    inline.module._uninstall()
    prior = png_formatter.for_type(Figure, lambda figure: "agg-png")
    inline.module._install(inline.shell)
    inline.module._install(inline.shell)
    inline.run(plot())
    assert len(callbacks(inline.shell, "pre_execute")) == 1
    assert len(callbacks(inline.shell, "post_execute")) == 1
    assert isinstance(png_formatter.lookup_by_type(Figure), inline.module._NativePNG)
    # An ordinary Figure without a native canvas keeps the previous formatter.
    assert png_formatter(Figure()) == "agg-png"
    inline.run("plt.switch_backend('agg')")
    inline.run("pass")
    assert not callbacks(inline.shell, "pre_execute")
    assert not callbacks(inline.shell, "post_execute")
    assert png_formatter.lookup_by_type(Figure)(Figure()) == "agg-png"
    if prior is None:
        png_formatter.pop(Figure, None)
    else:
        png_formatter.for_type(Figure, prior)


def test_two_figures_display_in_order_once_then_close_sessions(inline):
    inline.run(plot("a", "first") + plot("b", "second"))
    images = inline.outputs.images()
    assert len(images) == 2
    assert [s.captures[0] for s in inline.sessions] == [data for data, _ in images]
    assert [len(s.captures) for s in inline.sessions] == [1, 1]
    assert all(meta == {"width": 400, "height": 300} for _, meta in images)
    assert all(s.closed and s.shows == 0 for s in inline.sessions)
    assert not inline.plt.get_fignums() and not inline.native._live


@pytest.mark.parametrize(
    "tail",
    ["fig", "plt.show()", "fig.show()", "from IPython.display import display\ndisplay(fig)"],
)
def test_explicit_display_and_cell_end_flush_publish_one_image(inline, tail):
    inline.run(plot() + tail)
    assert len(inline.outputs.images()) == 1
    # A trailing expression goes through the dispatching formatter, not the flush.
    assert [kind for kind, _, _ in inline.outputs.items] == [
        "result" if tail == "fig" else "display"
    ]
    assert inline.outputs.mimes() == [["image/png", "text/plain"]]
    assert len(inline.sessions) == 1 and len(inline.sessions[0].captures) == 1
    assert not inline.plt.get_fignums() and inline.sessions[0].closed


def test_display_of_edited_figure_in_one_cell_shows_two_images(inline):
    inline.run(
        "from IPython.display import display\n"
        + plot()
        + "display(fig)\nax.lines[0].set_ydata([1, 0, 1])\ndisplay(fig)"
    )
    images = inline.outputs.images()
    assert len(images) == 2 and images[0][0] != images[1][0]


def test_dedupe_resets_each_cell_and_closed_figures_redisplay_natively(inline):
    inline.run(plot())
    inline.run("fig")
    images = inline.outputs.images()
    assert len(images) == 2
    # The closed figure is captured through a fresh, closed-again native session.
    assert len(inline.sessions) == 2 and all(s.closed for s in inline.sessions)
    assert not inline.native._live and not inline.plt.get_fignums()


def test_persistent_figures_redisplay_only_after_changes(inline):
    inline.module.configure(close_figures=False)
    inline.run(plot())
    inline.run("pass")
    inline.run("ax.lines[0].set_ydata([1, 0, 1])")
    inline.run("fig")
    images = inline.outputs.images()
    assert len(images) == 3
    assert images[0][0] != images[1][0] and images[1][0] == images[2][0]
    assert len(inline.sessions) == 1 and not inline.sessions[0].closed
    assert inline.sessions[0].revision == 1
    inline.run("plt.close('all')")
    assert inline.sessions[0].closed and not inline.native._live


def test_refusal_is_an_error_output_without_any_image(inline):
    error = inline.shell.showtraceback
    shown = []

    def record(*args, **kwargs):
        shown.append(sys.exc_info()[1])
        return error(*args, **kwargs)

    inline.shell.showtraceback = record
    try:
        inline.run(
            "fig = plt.figure()\nfig.add_subplot(projection='polar').plot([0, 1], [1, 2]); plt.gca().set_rlim(3, 0)"
        )
    finally:
        del inline.shell.showtraceback
    assert not inline.outputs.images()
    assert len(shown) == 1 and "mpl.polar.r.reversed.unsupported" in str(shown[0])
    assert not inline.sessions and not inline.plt.get_fignums()


def test_show_raises_refusal_after_displaying_supported_figures(inline):
    result = inline.run(
        plot("good")
        + "bad = plt.figure()\nbad.add_subplot(projection='polar').plot([0, 1], [1, 2]); plt.gca().set_rlim(3, 0)\n"
        + "plt.show()"
    )
    assert isinstance(result.error_in_exec, ValueError)
    assert "mpl.polar.r.reversed.unsupported" in str(result.error_in_exec)
    assert len(inline.outputs.images()) == 1
    assert len(inline.sessions) == 1 and inline.sessions[0].closed
    assert not inline.plt.get_fignums()


def test_persistent_refused_figure_is_not_retried_every_cell(inline):
    inline.module.configure(close_figures=False)
    shown = []
    error = inline.shell.showtraceback
    inline.shell.showtraceback = lambda *a, **k: shown.append(sys.exc_info()[1])
    try:
        inline.run("bad = plt.figure()\nbad.add_subplot(projection='polar').set_rlim(3, 0)")
        inline.run("pass")
    finally:
        inline.shell.showtraceback = error
    assert len(shown) == 1 and not inline.outputs.images()


def test_later_figure_formatters_are_reclaimed_for_native_figures(inline):
    from IPython.core.pylabtools import select_figure_formats

    inline.module.configure(close_figures=False)
    inline.run(plot("other"))
    inline.outputs.items.clear()
    # What `%matplotlib` does through matplotlib-inline's configure_inline_support.
    select_figure_formats(inline.shell, {"png", "svg"})
    inline.run("pass")
    inline.run("other")
    assert inline.outputs.mimes() == [["image/png", "text/plain"]]
    assert inline.outputs.images()[0][0] == inline.sessions[-1].captures[-1]


def test_device_scale_doubles_framebuffer_and_keeps_logical_metadata(inline):
    inline.module.configure(device_scale=2)
    inline.run(plot())
    ((data, meta),) = inline.outputs.images()
    assert struct.unpack(">II", data[16:24]) == (800, 600)
    assert meta == {"width": 400, "height": 300}
    assert inline.sessions[0].scene.canvas_size.requested_device_scale == 2.0


def test_configuration_is_validated(inline):
    with pytest.raises(ValueError, match="1 or 2"):
        inline.module.configure(device_scale=3)
    with pytest.raises(ValueError, match="1 or 2"):
        inline.module.configure(device_scale=2.0)
    with pytest.raises(TypeError, match="bool"):
        inline.module.configure(close_figures=1)


def test_inline_canvas_never_opens_a_window(inline):
    result = inline.run(plot() + "fig.canvas._show()")
    assert isinstance(result.error_in_exec, RuntimeError)
    assert "never open windows" in str(result.error_in_exec)
    assert len(inline.outputs.images()) == 1
    assert all(s.shows == 0 for s in inline.sessions)


def test_other_thread_display_is_refused_by_the_owner_check(inline):
    inline.module.configure(close_figures=False)
    inline.run(plot())
    formatter = inline.shell.display_formatter.formatters["image/png"].lookup_by_type
    errors = []

    def other():
        try:
            formatter(type(inline.shell.user_ns["fig"]))(inline.shell.user_ns["fig"])
        except RuntimeError as exc:
            errors.append(exc)

    thread = threading.Thread(target=other)
    thread.start()
    thread.join()
    assert errors and "owning" in str(errors[0])


@pytest.mark.skipif(not HAS_NATIVE, reason="native candidate runtime not installed")
def test_native_session_capture_is_the_displayed_png(inline, monkeypatch):
    """GPU: run under the GPU lock. The displayed PNG is the session's capture."""
    from PIL import Image
    from io import BytesIO
    import numpy as np

    from vispy2.session import require_session

    captured = []

    def factory():
        session = require_session("datoviz", extra="datoviz")
        capture = session.capture

        def record(**kw):
            data = capture(**kw)
            captured.append(bytes(data))
            return data

        session.capture = record
        session.show = lambda **kw: pytest.fail("inline display opened a native window")
        return session

    inline.native.configure(session_factory=factory)
    inline.run(
        "fig, ax = plt.subplots(figsize=(4, 3), dpi=100)\n"
        "ax.plot([0, 1, 2], [0, 1, 0], color='tab:red', linewidth=3)\n"
        "fig2, ax2 = plt.subplots(figsize=(3, 2), dpi=150)\n"
        "ax2.scatter([0, 1, 2], [1, 0, 1], s=80, edgecolors='none')\n"
    )
    images = inline.outputs.images()
    assert [data for data, _ in images] == captured and len(captured) == 2
    assert [meta for _, meta in images] == [
        {"width": 400, "height": 300},
        {"width": 450, "height": 300},
    ]
    first = np.asarray(Image.open(BytesIO(images[0][0])).convert("RGB")).astype(int)
    assert first.shape == (300, 400, 3)
    red = (first[..., 0] > 150) & (first[..., 1] < 120) & (first[..., 2] < 120)
    assert red.sum() > 200
    assert not inline.native._live
