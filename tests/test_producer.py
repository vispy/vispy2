from __future__ import annotations

from dataclasses import fields
import inspect
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest

import gsp
from gsp import BackendUnavailable
from gsp.backends import BackendSession
from gsp.protocol import (
    AxisDimension,
    CanvasSize,
    ClipScope,
    CoordinateSpace,
    ImageVisual,
    MarkerVisual,
    MeshShading,
    MeshUVMode,
    MeshVisual,
    PathVisual,
    PointVisual,
    QueryResult,
    QueryStatus,
    SegmentVisual,
    TextVisual,
    TextureFilter,
    TickSpecKind,
)
import vispy2 as vp
import vispy2.session as session_module


@pytest.mark.parametrize("kind", ["scatter", "markers"])
@pytest.mark.parametrize("dtype,opacity", [(np.uint8, 255), (np.float32, 0.75)])
def test_direct_color_alpha_preserves_input(kind: str, dtype: Any, opacity: float) -> None:
    _, axes = vp.subplots()
    colors = np.array([[1, 0, 0, opacity], [0, 1, 0, 0]], dtype=dtype)
    colors.setflags(write=False)
    visual = getattr(axes, kind)([0, 1], [1, 0], color=colors, alpha=0.5)
    result = visual.colors if kind == "scatter" else visual.fill_colors
    assert result.dtype == colors.dtype
    np.testing.assert_array_equal(result[:, :3], colors[:, :3])
    np.testing.assert_array_equal(result[:, 3], [128 if dtype == np.uint8 else 0.375, 0])
    assert colors[0, 3] == opacity


@pytest.mark.parametrize("kind", ["scatter", "markers", "mesh"])
@pytest.mark.parametrize("channel", [-1, 256])
def test_direct_integer_color_rejects_overflow(kind: str, channel: int) -> None:
    _, axes = vp.subplots()
    rgba = [255, 0, 0, channel]
    with pytest.raises(ValueError, match="0 to 255"):
        if kind == "mesh":
            axes.mesh([[0, 0], [1, 0], [0, 1]], [[0, 1, 2]], color=rgba)
        elif kind == "markers":
            axes.markers([0], [1], fill_color=rgba)
        else:
            axes.scatter([0, 1], [1, 0], color=[[0, 0, 0, 255], rgba])
    assert not axes.visuals


def test_direct_unsigned_color_validates_before_narrowing() -> None:
    _, axes = vp.subplots()
    rgba = np.array([256, 1, 0, 255], dtype=np.uint16)
    with pytest.raises(ValueError, match="0 to 255"):
        axes.scatter([0], [1], color=rgba)
    rgba[0] = 255
    visual = axes.scatter([0], [1], color=rgba)
    np.testing.assert_array_equal(visual.colors, [[255, 1, 0, 255]])


@pytest.mark.parametrize("alpha", [-0.1, 1.1, np.nan, np.inf])
def test_invalid_direct_alpha_leaves_axes_empty(alpha: float) -> None:
    _, axes = vp.subplots()
    with pytest.raises(ValueError, match="alpha"):
        axes.scatter([0], [1], alpha=alpha)
    assert not axes.visuals


def test_subplots_emits_backend_neutral_scene_records() -> None:
    figure, axes = vp.subplots()
    axes.set_xlim(-2.0, 2.0)
    axes.set_ylim(-1.0, 1.0)
    axes.set_xlabel("x")
    axes.set_ylabel("y")
    axes.set_title("scene")
    axes.set_xticks([-2.0, 0.0, 2.0], labels=["left", "zero", "right"])
    axes.grid(True)
    point = axes.scatter([0.0], [0.5], color=[255, 0, 0, 255], id="visual:point")

    scene = figure.to_scene()

    assert isinstance(scene, gsp.Scene)
    assert scene.id == "scene:main"
    assert tuple(field.name for field in fields(type(scene.panels[0]))) == ("id", "msaa_samples")
    assert scene.panels[0].msaa_samples == 1
    assert scene.panel_layout.kind == "layout.panel.explicit_rects.v1"
    assert scene.panel_layout.placements[0].panel_id == scene.panels[0].id
    assert scene.panel_layout.placements[0].allocation_rect == (
        gsp.protocol.NormalizedRenderTargetRect(0.0, 0.0, 1.0, 1.0)
    )
    assert scene.visuals == (point,)
    assert scene.panels == figure.panels()
    assert scene.attachments == figure.attachments()
    assert scene.views2d == (figure.views()[0],)
    assert scene.views2d[0].x_range == (-2.0, 2.0)
    assert len(scene.axis_guides) == 2
    assert scene.axis_guides[0].dimension is AxisDimension.X
    assert scene.axis_guides[0].tick_spec.kind is TickSpecKind.EXPLICIT
    assert scene.panel_text_guides[0].text == "scene"


@pytest.mark.parametrize("projection", ["2d", "3d"])
def test_subplots_preserves_canonical_canvas_size(projection: str) -> None:
    canvas_size = CanvasSize.pixel_exact(800, 600)
    figure, _ = vp.subplots(projection=projection, canvas_size=canvas_size)  # type: ignore[call-overload]

    assert figure.canvas_size is canvas_size
    assert figure.to_scene().canvas_size is canvas_size


def test_visual_methods_cover_current_protocol_families() -> None:
    figure, axes = vp.subplots()
    visuals = (
        axes.scatter([0.0], [0.0]),
        axes.markers([0.0], [0.0], shape="square"),
        axes.segments([[0.0, 0.0]], [[1.0, 1.0]]),
        axes.path([[0.0, 0.0], [1.0, 1.0]]),
        axes.imshow(np.zeros((2, 2, 4), dtype=np.uint8)),
        axes.text([0.0], [0.0], "label"),
        axes.mesh(
            [[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]],
            [[0, 1, 2]],
            color=[255, 255, 255, 255],
        ),
    )
    assert tuple(type(item) for item in visuals) == (
        PointVisual,
        MarkerVisual,
        SegmentVisual,
        PathVisual,
        ImageVisual,
        TextVisual,
        MeshVisual,
    )
    assert figure.to_scene().visuals == visuals


def test_affine_helper_and_visual_convenience_emit_protocol_state() -> None:
    _, axes = vp.subplots()
    matrix = np.array([[1.0, 0.0, 2.0], [0.0, 1.0, -1.0], [0.0, 0.0, 1.0]])
    binding = vp.affine2d(matrix)
    visual = axes.scatter([0.0], [0.0], transform=binding)
    assert visual.coordinate_space is CoordinateSpace.DATA
    assert visual.transform is binding
    assert binding.inline is not None
    np.testing.assert_allclose(binding.inline.matrix, matrix)


@pytest.mark.parametrize("filter_mode", ["nearest", "linear"])
def test_textured_mesh_emits_texture_resource_and_filter(filter_mode: str) -> None:
    figure, axes = vp.subplots()
    visual = axes.mesh(
        [[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]],
        [[0, 1, 2], [0, 2, 3]],
        color=[255, 255, 255, 255],
        coordinate_space="ndc",
        texture=np.zeros((2, 2, 4), dtype=np.uint8),
        uvs=[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        texture_filter=filter_mode,
    )
    scene = figure.to_scene()
    assert visual.shading is MeshShading.TEXTURE2D_UNLIT
    assert visual.uv_mode is MeshUVMode.VERTEX
    assert visual.texture_filter is TextureFilter(filter_mode)
    assert scene.textures[0].id == visual.texture2d_id


def test_scalar_color_and_colorbar_resources_are_preserved() -> None:
    figure, axes = vp.subplots()
    scale = axes.color_scale(cmap="viridis", clim=(0.0, 1.0), id="scale:main")
    visual = axes.imshow(
        np.array([[0.0, 1.0]], dtype=np.float32),
        color_scale=scale,
        id="visual:image",
    )
    guide = axes.colorbar(scale, label="value", linked_visual_ids=[visual.id])
    scene = figure.to_scene()
    assert scene.color_scales == (scale,)
    assert scene.colorbar_guides == (guide,)
    assert visual.color_scale_id == scale.id


def test_to_scene_lowers_multi_axes_to_explicit_horizontal_panels() -> None:
    figure = vp.Figure()
    axes2d = figure.add_axes()
    axes3d = figure.add_axes(projection="3d")

    scene = figure.to_scene()

    assert scene.panels == (axes2d.panel, axes3d.panel)
    assert scene.views2d == (axes2d.view,)
    assert scene.views3d == (axes3d.view,)
    assert tuple(placement.allocation_rect for placement in scene.panel_layout.placements) == (
        gsp.protocol.NormalizedRenderTargetRect(0.0, 0.0, 0.5, 1.0),
        gsp.protocol.NormalizedRenderTargetRect(0.5, 0.0, 0.5, 1.0),
    )


@pytest.mark.parametrize("projections", [("2d", "3d"), ("3d", "2d")])
def test_mixed_multi_panel_scene_routes_visuals_views_and_guides(
    projections: tuple[str, str],
) -> None:
    """Mixed panels retain independent semantic state when lowered to one scene."""
    figure = vp.Figure(canvas_size=CanvasSize.pixel_exact(640, 480))
    axes = [figure.add_axes(projection=projection) for projection in projections]  # type: ignore[misc]

    visual_ids: list[str] = []
    for index, axis in enumerate(axes):
        axis.set_title(f"panel {index}")
        if isinstance(axis, vp.Axes3D):
            visual = axis.mesh(
                [[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 1.0, 0.5]],
                [[0, 1, 2]],
                color=[60, 120, 220, 255],
                id=f"visual:mesh-{index}",
            )
        else:
            visual = axis.scatter(
                [float(index)],
                [float(index + 1)],
                color=[220, 60, 80, 255],
                id=f"visual:point-{index}",
            )
        visual_ids.append(visual.id)

    scene = figure.to_scene()

    assert tuple(panel.id for panel in scene.panels) == ("panel:1", "panel:2")
    views_by_panel = {view.panel_id: view for view in (*scene.views2d, *scene.views3d)}
    assert tuple(views_by_panel[panel.id].panel_id for panel in scene.panels) == tuple(
        panel.id for panel in scene.panels
    )
    assert tuple(visual.id for visual in scene.visuals) == tuple(visual_ids)
    assert tuple(attachment.visual_id for attachment in scene.attachments) == tuple(visual_ids)
    assert tuple(attachment.panel_id for attachment in scene.attachments) == (
        "panel:1",
        "panel:2",
    )
    assert tuple(attachment.view_id for attachment in scene.attachments) == tuple(
        views_by_panel[attachment.panel_id].id for attachment in scene.attachments
    )
    assert tuple(guide.panel_id for guide in scene.panel_text_guides) == (
        "panel:1",
        "panel:2",
    )
    assert tuple(placement.panel_id for placement in scene.panel_layout.placements) == (
        "panel:1",
        "panel:2",
    )
    assert tuple(placement.allocation_rect for placement in scene.panel_layout.placements) == (
        gsp.protocol.NormalizedRenderTargetRect(0.0, 0.0, 0.5, 1.0),
        gsp.protocol.NormalizedRenderTargetRect(0.5, 0.0, 0.5, 1.0),
    )


class FakeRenderResult:
    def __init__(
        self,
        layout_snapshot: gsp.protocol.ResolvedLayoutSnapshot | None = None,
    ) -> None:
        self.layout_snapshot = layout_snapshot


class FakeSession:
    backend_name = "fake"

    def __init__(self) -> None:
        self.scenes: list[gsp.Scene] = []
        self.renders: list[tuple[gsp.Scene, dict[str, Any]]] = []
        self.render_result: object = object()
        self.queries: list[tuple[gsp.protocol.QueryRequest, str | None]] = []
        self.query_error: RuntimeError | None = None
        self.query_result = QueryResult(
            request_id="query:fake",
            status=QueryStatus.MISS,
            hit=False,
            panel_coordinate=(0.0, 0.0),
        )

    def display(self, scene: gsp.Scene, **kwargs: Any) -> tuple[gsp.Scene, dict[str, Any]]:
        self.scenes.append(scene)
        return scene, kwargs

    def render(self, scene: gsp.Scene, **kwargs: Any) -> Any:
        self.renders.append((scene, kwargs))
        return self.render_result

    def query(
        self, request: gsp.protocol.QueryRequest, *, scene_id: str | None = None
    ) -> QueryResult:
        self.queries.append((request, scene_id))
        if self.query_error is not None:
            raise self.query_error
        return self.query_result


def test_resolve_layout_returns_only_protocol_snapshot() -> None:
    figure, axes = vp.subplots()
    axes.scatter([0.0], [0.0])
    session = FakeSession()
    layout = gsp.protocol.ResolvedLayoutSnapshot(
        snapshot_id="layout:resolved",
        render_target=gsp.protocol.RenderTarget(800.0, 600.0),
        panels=(
            gsp.protocol.ResolvedPanelLayout(
                panel_id=axes.panel.id,
                panel_rect_px=gsp.protocol.LogicalPixelRect(0.0, 0.0, 800.0, 600.0),
                plot_rect_px=gsp.protocol.LogicalPixelRect(100.0, 80.0, 620.0, 440.0),
                view_id=axes.view.id,
            ),
        ),
    )
    session.render_result = FakeRenderResult(layout)

    assert figure.resolve_layout(cast(BackendSession, session)) is layout
    assert session.renders == [
        (figure.to_scene(), {}),
    ]


def test_attachment_clip_scope_is_axes_owned_not_view_owned() -> None:
    figure, axes = vp.subplots()
    first = axes.scatter([0.0], [0.0])
    assert not hasattr(axes.view, "clip")
    assert figure.to_scene().attachments[0].clip_scope is ClipScope.PLOT

    assert axes.set_clip_scope(ClipScope.RENDER_TARGET) is ClipScope.RENDER_TARGET
    second = axes.scatter([1.0], [1.0])
    attachments = {item.visual_id: item for item in figure.to_scene().attachments}
    assert attachments[first.id].clip_scope is ClipScope.RENDER_TARGET
    assert attachments[second.id].clip_scope is ClipScope.RENDER_TARGET


def test_vispy2_emission_features_are_local_typed_and_non_wire() -> None:
    assert vp.EMISSION_FEATURES == frozenset(vp.EmissionFeature)
    assert {feature.value for feature in vp.EMISSION_FEATURES} == {
        "vispy2.emit.meshvisual.material.texture2d_unlit.v1",
        "vispy2.emit.meshvisual.texture_filter.linear.v1",
    }
    figure, _ = vp.subplots()
    assert "vispy2.emit." not in repr(figure.to_scene())


def test_resolve_layout_rejects_backend_without_snapshot() -> None:
    figure, axes = vp.subplots()
    axes.scatter([0.0], [0.0])
    session = FakeSession()
    session.render_result = object()

    with pytest.raises(RuntimeError, match="did not return a resolved layout"):
        figure.resolve_layout(cast(BackendSession, session))


def test_display_uses_caller_owned_session_without_retaining_it() -> None:
    figure, axes = vp.subplots()
    axes.scatter([0.0], [0.0])
    session = FakeSession()
    scene, options = figure.display(cast(BackendSession, session), block=False)
    assert scene is session.scenes[0]
    assert options == {"block": False}
    assert all(getattr(figure, item.name) is not session for item in fields(figure))
    assert all(getattr(axes, item.name) is not session for item in fields(axes))


def test_mixed_multi_panel_scene_is_passed_whole_to_adapter_session() -> None:
    """The adapter receives one scene and can route queries by panel id."""
    figure = vp.Figure()
    axes2d = figure.add_axes()
    axes3d = figure.add_axes(projection="3d")
    axes2d.scatter([0.0], [1.0], id="visual:2d")
    axes3d.mesh(
        [[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 1.0, 0.5]],
        [[0, 1, 2]],
        color=[60, 120, 220, 255],
        id="visual:3d",
    )
    session = FakeSession()

    scene, options = figure.display(cast(BackendSession, session), block=False)

    assert scene is session.scenes[0]
    assert options == {"block": False}
    assert tuple(panel.id for panel in scene.panels) == (axes2d.panel.id, axes3d.panel.id)
    assert tuple(attachment.panel_id for attachment in scene.attachments) == (
        axes2d.panel.id,
        axes3d.panel.id,
    )

    request = gsp.protocol.QueryRequest(
        id="query:3d-panel",
        panel_id=axes3d.panel.id,
        coordinate=(0.25, 0.75),
    )
    assert figure.query(cast(BackendSession, session), request) is session.query_result
    assert session.queries == [(request, "scene:main")]


@pytest.mark.parametrize("projections", [("2d", "3d"), ("3d", "2d")])
def test_mixed_multi_panel_scene_resolves_end_to_end_with_matplotlib(
    projections: tuple[str, str],
) -> None:
    """A produced mixed scene executes through a real adapter as one figure."""
    pytest.importorskip("gsp_matplotlib")
    figure = vp.Figure(canvas_size=CanvasSize.pixel_exact(640, 360))
    axes = [figure.add_axes(projection=projection) for projection in projections]  # type: ignore[misc]
    for index, axis in enumerate(axes):
        axis.set_title(f"panel {index}")
        if isinstance(axis, vp.Axes3D):
            axis.mesh(
                [[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [0.0, 1.0, 0.5]],
                [[0, 1, 2]],
                color=[60, 120, 220, 255],
            )
        else:
            axis.scatter([0.0], [0.0], color=[220, 60, 80, 255])

    with vp.open_session("matplotlib", require={"visual.points", "visual.mesh"}) as session:
        snapshot = figure.resolve_layout(session)

    assert tuple(panel.panel_id for panel in snapshot.panels) == tuple(
        panel.id for panel in figure.panels()
    )
    assert tuple(panel.view_id for panel in snapshot.panels) == tuple(
        figure.to_scene().primary_view_for_panel(panel.id).id for panel in figure.panels()
    )
    assert snapshot.render_target.logical_width_px == 640
    assert snapshot.render_target.logical_height_px == 360


def test_query_targets_stable_scene_id_without_retaining_session() -> None:
    figure, axes = vp.subplots()
    axes.scatter([0.0], [0.0])
    session = FakeSession()
    request = gsp.protocol.QueryRequest(
        id="query:point",
        panel_id=axes.panel.id,
        coordinate=(0.0, 0.0),
    )

    result = figure.query(cast(BackendSession, session), request)

    assert result is session.query_result
    assert session.queries == [(request, "scene:main")]
    assert figure.to_scene().id == "scene:main"
    assert all(getattr(figure, item.name) is not result for item in fields(figure))
    assert all(getattr(figure, item.name) is not session for item in fields(figure))
    assert all(getattr(axes, item.name) is not session for item in fields(axes))


def test_query_forwards_session_lifecycle_errors_unchanged() -> None:
    figure, axes = vp.subplots()
    axes.scatter([0.0], [0.0])
    session = FakeSession()
    expected = RuntimeError("session is closed")
    session.query_error = expected
    request = gsp.protocol.QueryRequest(
        id="query:closed",
        panel_id=axes.panel.id,
        coordinate=(0.0, 0.0),
    )

    with pytest.raises(RuntimeError) as raised:
        figure.query(cast(BackendSession, session), request)

    assert raised.value is expected
    assert session.queries == [(request, "scene:main")]


def test_query_signature_has_no_backend_or_renderer_retention_escape() -> None:
    forbidden = {
        "backend",
        "backend_name",
        "renderer",
        "native_handle",
        "target",
        "output",
    }
    signature = inspect.signature(vp.Figure.query)
    assert tuple(signature.parameters) == ("self", "session", "request")
    assert forbidden.isdisjoint(signature.parameters)


def test_nonblocking_show_requires_explicit_session() -> None:
    figure, _ = vp.subplots()
    with pytest.raises(ValueError, match="explicit caller-owned session"):
        figure.show(block=False)


def test_savefig_reports_actionable_missing_extra(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise BackendUnavailable("backend 'matplotlib' is not installed")

    monkeypatch.setattr(session_module, "_open_session", unavailable)
    figure, _ = vp.subplots()
    with pytest.raises(RuntimeError, match=r"install vispy2\[matplotlib\]"):
        figure.savefig(tmp_path / "figure.png")


@pytest.mark.parametrize("backend", [None, "matplotlib", "datoviz"])
def test_one_shot_backend_selection(monkeypatch: pytest.MonkeyPatch, backend: str | None) -> None:
    from unittest.mock import MagicMock, call

    opened = MagicMock()
    session = opened.return_value.__enter__.return_value
    monkeypatch.setattr(session_module, "_open_session", opened)
    fig, _ = vp.subplots()
    options = {} if backend is None else {"backend": backend}
    fig.show(**options)
    opened.assert_called_once_with(backend or "datoviz", require=(), adaptation=())
    assert session.method_calls == [call.display(fig.to_scene(), block=False), call.run()]
    opened.return_value.__exit__.assert_called_once_with(None, None, None)

    opened.reset_mock()
    fig.savefig("plot.png", **options)
    opened.assert_called_once_with(backend or "matplotlib", require={"output.file"}, adaptation=())
    assert session.method_calls == [call.render(fig.to_scene(), target="plot.png")]
    opened.return_value.__exit__.assert_called_once_with(None, None, None)


def test_show_preserves_caller_ownership() -> None:
    from unittest.mock import MagicMock, call

    fig, _ = vp.subplots()
    session = MagicMock()
    with pytest.raises(ValueError, match="either backend or session"):
        fig.show(session=session, backend="matplotlib")
    fig.show(session=session, block=False)
    assert session.method_calls == [call.display(fig.to_scene(), block=False)]


@pytest.mark.parametrize("failure", ["display", "run", "render"])
def test_one_shot_closes_on_failure(monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    from unittest.mock import MagicMock

    opened = MagicMock()
    monkeypatch.setattr(session_module, "_open_session", opened)
    session = opened.return_value.__enter__.return_value
    getattr(session, failure).side_effect = ValueError("provider failed")
    fig, _ = vp.subplots()
    with pytest.raises(ValueError, match="provider failed"):
        if failure == "render":
            fig.savefig("plot.png")
        else:
            fig.show()
    opened.return_value.__exit__.assert_called_once()


def test_show_reports_missing_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*args: Any, **kwargs: Any) -> Any:
        raise BackendUnavailable("provider missing")

    monkeypatch.setattr(session_module, "_open_session", unavailable)
    fig, _ = vp.subplots()
    with pytest.raises(RuntimeError, match=r"install vispy2\[datoviz\]"):
        fig.show()
    with pytest.raises(BackendUnavailable, match="provider missing"):
        fig.show(backend="unknown")
