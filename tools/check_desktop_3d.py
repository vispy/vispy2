"""Check installed VisPy2 wheels with real X11 input on a disposable Xvfb display.

Run with python -I and the combined wheel environment. This tool creates its
own display so that synthetic pointer events never reach a user's desktop.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time

import numpy as np
from PIL import ImageGrab

import vispy2 as vp
from gsp.protocol import CanvasSize, QueryStatus, View3DMeshTrianglePickRequest


def exercise(perspective: bool, tools: dict) -> dict:
    fig, axes = vp.subplots(projection="3d", canvas_size=CanvasSize.pixel_exact(640, 480))
    axes.mesh([[-1, -1, 0], [1, -1, 0], [0, 1, 0]], [[0, 1, 2]], color=[0, 90, 220, 255])
    axes.set_camera(eye=(0, 0, 4), target=(0, 0, 0), up=(0, 1, 0))
    if perspective:
        axes.set_perspective(fov_y_degrees=42, near=0.1, far=20)
    else:
        axes.set_orthographic(xlim=(-2, 2), ylim=(-1.5, 1.5), near=0.1, far=20)
    with vp.open_session("datoviz") as session:
        renderer = fig.display(session, block=False)
        session.show()
        inp = tools["XInput"]()
        try:

            def pump():
                inp.sync()
                for _ in range(3):
                    assert session.process_events(), "native window closed unexpectedly"

            pump()
            window = tools["find_window"]()
            inp.focus(window)
            geo = tools["geometry"](window)
            x, y = geo["x"] + geo["width"] // 2, geo["y"] + geo["height"] // 2

            def snapshot():
                (view,) = session.view3d_snapshot()
                state = renderer.resolve_retained_view3d_state_snapshot()
                np.testing.assert_allclose(state["camera_eye"], view.camera.eye, atol=1e-5)
                np.testing.assert_allclose(state["camera_target"], view.camera.target, atol=1e-5)
                return view, state

            def drag(button, dx, dy):
                inp.motion(x, y)
                pump()
                inp.button(button, True)
                pump()
                for i in range(1, 5):
                    inp.motion(x + dx * i / 4, y + dy * i / 4)
                    pump()
                inp.button(button, False)
                pump()

            def pixels():
                return np.asarray(
                    ImageGrab.grab(
                        (x - 300, y - 220, x + 300, y + 220), xdisplay=os.environ["DISPLAY"]
                    )
                )

            stats = renderer.retained_view3d_update_stats
            uploads = (stats.vertex_uploads, stats.index_uploads, stats.visual_rebuilds)
            home, before = snapshot()
            first = pixels()
            drag(1, 80, 40)
            moved, after = snapshot()
            assert moved.camera != home.camera and moved.revision > home.revision
            assert after["native_revision"] > before["native_revision"]
            assert np.count_nonzero(first != pixels()) > 100
            for state, status in ((before, QueryStatus.STALE), (after, QueryStatus.HIT)):
                request = View3DMeshTrianglePickRequest(
                    view_id=moved.id,
                    panel_xy=(320, 240),
                    expected_view_projection_snapshot_id=state["view_projection_snapshot_id"],
                )
                result = renderer.query_view3d_mesh_triangle_pick(
                    request, layout_snapshot_id=after["layout_snapshot_id"]
                )
                assert result.status is status, result
            drag(3, 30, 20)
            panned, _ = snapshot()
            assert panned.camera.target != moved.camera.target
            inp.motion(x, y)
            inp.button(4, True)
            inp.button(4, False)
            pump()
            zoomed, _ = snapshot()
            if perspective:
                assert zoomed.camera.target == panned.camera.target
                assert np.linalg.norm(
                    np.subtract(zoomed.camera.eye, zoomed.camera.target)
                ) < np.linalg.norm(np.subtract(panned.camera.eye, panned.camera.target))
            else:
                assert zoomed.camera == panned.camera
                assert zoomed.projection.xlim[1] < panned.projection.xlim[1]
            time.sleep(0.35)
            for _ in range(2):
                inp.button(1, True)
                inp.button(1, False)
                pump()
            reset, _ = snapshot()
            assert reset.camera == home.camera and reset.projection == home.projection
            np.testing.assert_array_equal(pixels(), first)
            stats = renderer.retained_view3d_update_stats
            assert uploads == (stats.vertex_uploads, stats.index_uploads, stats.visual_rebuilds)
            inp.close_window(window)
            assert not session.process_events()
            return dict(
                projection="perspective" if perspective else "orthographic",
                snapshot=session.capabilities.snapshot_id,
                revision=reset.revision,
                native_revision=after["native_revision"],
                mesh_uploads=uploads,
            )
        finally:
            inp.close()


if __name__ == "__main__":
    if not sys.flags.isolated or not __debug__:
        raise SystemExit("Run with python -I and assertions enabled")
    if len(sys.argv) == 1:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("DVZ_", "DATOVIZ_", "GSP_", "VISPY2_"))
        }
        subprocess.run(
            ["xvfb-run", "-a", sys.executable, "-I", __file__, "--child"],
            env=env,
            check=True,
            timeout=90,
        )
    elif sys.argv[1:] == ["--child"]:
        assert Path(vp.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
        tools = runpy.run_path(str(Path(__file__).with_name("check_mpl_semantic.py")))
        print(json.dumps([exercise(p, tools) for p in (False, True)]))
