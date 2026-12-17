"""Offscreen measurement checks that do not require a graphics device."""

from types import SimpleNamespace
import sys
import numpy as np
import pytest

from benchmarks import offscreen


@pytest.mark.parametrize("batch", [1, 4])
@pytest.mark.parametrize("problem", ["none", "dropped", "constant"])
def test_acceptance_and_separate_pixel_replay(monkeypatch, batch, problem):
    frames = []
    captures = []
    closed = []

    def step(*args):
        frames.append(len(args))
        return 0

    def capture(view):
        captures.append(len(frames))
        return np.full(4, 0 if problem == "constant" else len(frames), np.uint8)

    dvz = SimpleNamespace(
        dvz_app_run=step,
        dvz_view_render_once=step,
        DVZ_CANVAS_FRAME_READY=0,
        dvz_view_render_serial=lambda view: 0 if problem == "dropped" else len(frames),
        dvz_view_capture_rgba=capture,
    )
    monkeypatch.setitem(sys.modules, "datoviz", dvz)
    monkeypatch.setattr(offscreen, "version", lambda name: "test")
    monkeypatch.setattr(offscreen, "PIXELS", (1, 1))
    monkeypatch.setattr(
        offscreen, "direct", lambda *args: (lambda v: None, 1, 1, lambda: closed.append(1))
    )
    args = SimpleNamespace(
        mode="direct", seed=1, steps=4, cycles=2, size=1, batch=batch, workload="scatter"
    )
    if problem == "none":
        result = offscreen.run(args)
        assert len(result["samples_ms"]) == 8
        assert captures == [14, 15, 16, 17]
        assert frames[5:13] == ([1] * (batch - 1) + [2]) * (8 // batch)
    else:
        with pytest.raises(RuntimeError, match="accepted" if problem == "dropped" else "distinct"):
            offscreen.run(args)
    assert closed == [1]
