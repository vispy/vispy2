"""Optional kernel display must not change explicit desktop display or require video."""

from types import SimpleNamespace
import pytest
import vispy2 as vp
from vispy2 import notebook


def test_show_in_kernel_displays_inline(monkeypatch):
    display = pytest.importorskip("IPython.display")
    f = vp.Figure()
    seen = []
    monkeypatch.setattr(notebook, "_in_kernel", lambda: True)
    monkeypatch.setattr(notebook, "view", lambda figure: ("output", figure))
    monkeypatch.setattr(display, "display", seen.append)
    assert f.show() is None
    assert seen == [("output", f)]
    with pytest.raises(ValueError, match="non-blocking"):
        f.show(block=False)


def test_failed_notebook_creation_closes_session(monkeypatch):
    pytest.importorskip("IPython")
    closed = []

    def render(scene):
        raise ValueError("unsupported")

    fake = SimpleNamespace(render=render, close=lambda: closed.append(True))
    monkeypatch.setattr(notebook, "require_session", lambda *a, **kw: fake)
    f, _ = vp.subplots()
    with pytest.raises(ValueError, match="unsupported"):
        notebook.view(f)
    assert closed == [True]


def test_encoder_failure_preserves_settled_image_and_close(monkeypatch):
    pytest.importorskip("anywidget")
    from vispy2._notebook_widget import LiveView

    sent = []
    closed = []
    moves = []
    session = SimpleNamespace(
        capture=lambda: b"exact",
        close=lambda: closed.append(True),
        navigate_offscreen=lambda *a, **kw: moves.append((a, kw)),
    )
    w = LiveView(session, b"initial", video=True)

    def fail():
        raise RuntimeError("no encoder")

    monkeypatch.setattr(w, "_compress", fail)
    monkeypatch.setattr(w, "send", lambda msg, buffers: sent.append((msg, buffers)))
    try:
        assert w._repr_mimebundle_()[0]["image/png"] == b"initial"
        w._receive(
            None,
            dict(
                seq=1,
                events=[dict(kind="press", x=0.2, y=0.3), dict(kind="move", x=0.6, y=0.3)],
                video=True,
            ),
            [],
        )
        w._receive(None, dict(seq=2, events=[dict(kind="release", x=0.6, y=0.3)], video=False), [])
        assert all(m[1]["origin"] == (0.2, 0.3) for m in moves)
        assert sent == [
            ({"seq": 1, "kind": "fallback"}, [b"exact"]),
            ({"seq": 2, "kind": "png"}, [b"exact"]),
        ]
    finally:
        w.close()
        w.close()
    assert closed == [True]
