"""Exercise native raw gestures and shutdown; this is not a human interaction review."""

from __future__ import annotations

import os

import vispy2 as vp
from gsp.protocol import CanvasSize, NormalizedRenderTargetRect, QueryRequest, QueryStatus


def check() -> None:
    # Keep experimental 3D opt-in confined to this qualification process.
    os.environ["GSP_DATOVIZ_ENABLE_EXPERIMENTAL_VIEW3D_NAV"] = "1"
    import datoviz as dvz

    for mode in ("single", "horizontal", "vertical"):
        mixed = mode != "single"
        figure = vp.Figure(canvas_size=CanvasSize.pixel_exact(800, 600))
        axes = figure.add_axes(
            allocation=NormalizedRenderTargetRect(0, 0, 1, 0.5) if mode == "vertical" else None
        )
        axes.axis_guides.clear()
        axes.scatter([0.0], [0.0], size=20)
        axes.set_xlim(-1, 1)
        axes.set_ylim(-1, 1)
        axes3d = None
        if mixed:
            axes3d = figure.add_axes(
                projection="3d",
                allocation=NormalizedRenderTargetRect(0, 0.5, 1, 0.5)
                if mode == "vertical"
                else None,
            )
            axes3d.mesh([[-1, -1, 0], [1, -1, 0], [0, 1, 0]], [[0, 1, 2]], color=[0, 80, 220, 255])
            axes3d.fit_camera()
        with vp.open_session("datoviz") as session:
            renderer = figure.display(session, block=False)
            renderer.show(frame_count=1)
            router = dvz.dvz_view_input(renderer.live_view)
            nav2d = renderer.live_navigations[axes.panel.id]
            nav3d = (
                renderer.live_view3d_navigations[axes3d.panel.id] if axes3d is not None else None
            )
            window_width, window_height = 800, 600

            def emit(kind: str, x: float, y: float, *, button: int = 0) -> None:
                event = dvz.DvzInputEvent()
                event.type = dvz.DvzInputEventType.DVZ_INPUT_EVENT_POINTER
                pointer = event.content.pointer
                pointer.type = getattr(dvz.DvzPointerEventType, f"DVZ_POINTER_EVENT_{kind}")
                pointer.pos[:] = (x, y)
                pointer.window_size[:] = (window_width, window_height)
                pointer.button = button
                pointer.content_scale = 1
                pointer.timestamp_ns = dvz.dvz_input_timestamp_ns()
                if kind == "WHEEL":
                    pointer.content.w.dir[1] = 1
                dvz.dvz_input_emit_pointer(router, pointer)

            def drag(nav: object) -> None:
                rect = nav.panel_rect
                x = rect.x + rect.width / 2
                y = window_height - (rect.y + rect.height / 2)
                emit("PRESS", x, y, button=int(dvz.DvzPointerButton.DVZ_POINTER_BUTTON_LEFT))
                # Only raw MOVE is emitted: Datoviz must derive the DRAG exactly once.
                emit("MOVE", x + 40, y + 20)
                emit(
                    "RELEASE",
                    x + 40,
                    y + 20,
                    button=int(dvz.DvzPointerButton.DVZ_POINTER_BUTTON_LEFT),
                )

            old2d = nav2d.view
            old3d = nav3d.view3d if nav3d is not None else None
            drag(nav2d)
            assert nav2d.view != old2d
            assert nav2d.revision_index == 2, nav2d.revision_index
            if nav3d is not None:
                assert nav3d.view3d == old3d, "2D drag changed the other panel"
                current2d = nav2d.view
                drag(nav3d)
                assert nav3d.view3d != old3d
                assert nav2d.view == current2d, "3D drag changed the other panel"
            rect = nav2d.panel_rect
            emit("WHEEL", rect.x + rect.width / 2, window_height - (rect.y + rect.height / 2))
            assert nav2d.revision_index == 3
            if mixed:
                window_width, window_height = 960, 720
                assert dvz.dvz_view_emit_resize(renderer.live_view, 960, 720, 960, 720, 1, 1) == 0
                # Navigation consumes the resized layout after a native frame solves it.
                renderer.show(frame_count=1)
                emit("MOVE", 10, 10)
                assert nav2d.panel_rect.width > 400, nav2d.panel_rect
                assert nav3d is not None
                if mode == "horizontal":
                    assert nav3d.panel_rect.x >= 480, nav3d.panel_rect
                else:
                    assert nav2d.panel_rect.y >= 360, nav2d.panel_rect
                unchanged3d = nav3d.view3d
                drag(nav2d)
                assert nav2d.revision_index == 4
                assert nav3d.view3d == unchanged3d

            # Stop after a real bounded frame, while the normal session loop is running.
            class StopAfterFrame:
                frames = 0

                def __getattr__(self, name: str) -> object:
                    return getattr(dvz, name)

                def dvz_app_run(self, app: object, count: int) -> None:
                    assert count == 1, "unbounded native loop can reap input routers"
                    dvz.dvz_app_run(app, count)
                    self.frames += 1
                    dvz.dvz_app_stop(app)

            pump = StopAfterFrame()
            renderer.dvz = pump
            session.run()
            assert pump.frames == 1
            assert not nav2d._closed
        assert nav2d._closed
        assert nav3d is None or nav3d._closed
    figure, axes = vp.subplots(canvas_size=CanvasSize.pixel_exact(800, 600))
    axes.axis_guides.clear()
    axes.scatter([0], [0], size=20)
    with vp.open_session("matplotlib") as reference:
        layout = figure.resolve_layout(reference)
    with vp.open_session("datoviz") as session:
        renderer = figure.display(session, block=False, layout_snapshot=layout)
        renderer.show(frame_count=1)
        nav2d = renderer.live_navigations[axes.panel.id]
        assert not nav2d.layout_stale
        assert dvz.dvz_view_emit_resize(renderer.live_view, 960, 720, 960, 720, 1, 1) == 0
        assert nav2d.layout_stale
        assert any("consumed_layout_stale_after_resize" in item for item in session.diagnostics)
        result = figure.query(session, QueryRequest("query:resized", axes.panel.id, (100, 100)))
        assert result.status is QueryStatus.STALE
    print("datoviz: raw drag/wheel, single/mixed panel routing, bounded run and teardown passed")


if __name__ == "__main__":
    check()
