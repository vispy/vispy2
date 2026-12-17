"""Browser lab backend: real scene-only sessions and CPU frame emission, without a window."""

from __future__ import annotations

import ctypes
import importlib.util
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

matplotlib = pytest.importorskip("matplotlib")
dvz = pytest.importorskip("datoviz")
pytest.importorskip("gsp_datoviz")

BROWSER = Path(__file__).parents[1] / "examples" / "browser"
TEMPLATES: dict[str, str] = json.loads((BROWSER / "templates.json").read_text())
CAPABILITIES = json.dumps(
    {
        "supported_shader_formats": ["wgsl"],
        "supported_texture_formats": ["rgba16float", "r16float"],
        "supported_sample_counts": [1, 4],
        "supports_color_blending": True,
        "max_buffer_size": 1 << 28,
        "max_texture_dimension_2d": 8192,
        "max_bind_groups": 4,
        "max_vertex_buffers": 8,
        "max_color_attachments": 8,
        "min_texture_copy_bytes_per_row_alignment": 256,
    }
)
TWO_FIGURES = """
import matplotlib.pyplot as plt
for k in range(2):
    plt.figure(figsize=(4 + k, 3))
    plt.plot([0, 1, k])
    plt.show()
"""


def _load(name: str, path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def _emit(figure: Any, capabilities: dict[str, Any], *, pixel_ratio: float) -> dict[str, int]:
    """Emit native DRP2 packets as datoviz.webgpu does; return the bytes in each span."""
    config = dvz.dvz_frame_plan_emit_config()
    config.external_color_target = True
    width, height = ctypes.c_uint32(), ctypes.c_uint32()
    dvz.dvz_figure_size(figure, ctypes.byref(width), ctypes.byref(height))
    config.target_width = round(width.value * pixel_ratio)
    config.target_height = round(height.value * pixel_ratio)
    config.device_scale_x = config.device_scale_y = pixel_ratio
    caps = dvz.dvz_capability_snapshot()
    caps.supports_color_blending = True
    artifact = dvz.dvz_figure_emit_frame(figure, ctypes.byref(caps), None, ctypes.byref(config))
    assert artifact
    try:
        sizes = {"width": width.value}
        for kind in ("SETUP", "UPDATE", "FRAME"):
            packet, arena = ctypes.c_void_p(), ctypes.c_void_p()
            size, arena_size = ctypes.c_uint64(), ctypes.c_uint64()
            assert dvz.dvz_scene_frame_artifact_get_packet(
                artifact,
                getattr(dvz, f"DVZ_DRP2_PACKET_{kind}"),
                ctypes.byref(packet),
                ctypes.byref(size),
                ctypes.byref(arena),
                ctypes.byref(arena_size),
            )
            sizes[kind] = size.value + arena_size.value
        return sizes
    finally:
        dvz.dvz_scene_frame_artifact_destroy(artifact)


@pytest.fixture
def lab(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    # Match the scene-only host configuration in worker.js.
    monkeypatch.setenv("GSP_DATOVIZ_ENABLE_EXPERIMENTAL_VIEW3D_NAV", "1")
    monkeypatch.setenv("DATOVIZ_LIBRARY", "")
    monkeypatch.setenv("MPLBACKEND", "")
    previous = matplotlib.get_backend()
    if importlib.util.find_spec("datoviz.webgpu") is None:
        # Older native wheels lack the browser emitter.
        webgpu = ModuleType("datoviz.webgpu")
        webgpu.emit_frame = _emit  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "datoviz.webgpu", webgpu)
    module = _load("lab_backend", BROWSER / "lab_backend.py", monkeypatch)
    monkeypatch.syspath_prepend(str(BROWSER))
    monkeypatch.delitem(sys.modules, "lab_pyplot", raising=False)
    monkeypatch.setattr(module, "emit_frame", _emit)
    opened: list[Any] = []
    open_session = module._open_session

    def record() -> Any:
        opened.append(open_session())
        return opened[-1]

    monkeypatch.setattr(module, "_open_session", record)
    module.opened = opened
    yield module
    module._close()
    assert all(session._closed for session in opened)
    from vispy2 import mpl_native

    mpl_native.configure()
    matplotlib.pyplot.switch_backend(previous)


def _drag(lab: Any, dx: float = 0.1) -> None:
    for kind, x in (("press", 0.5), ("move", 0.5 + dx), ("release", 0.5 + dx)):
        lab.navigate(json.dumps({"kind": kind, "x": x, "y": 0.5}))


def _x_range(lab: Any) -> tuple[float, float]:
    (view,) = lab.opened[-1].view2d_snapshot()
    low, high = view.x_range
    return float(low), float(high)


def test_figures_compile_when_selected_and_restart_a_complete_stream(lab: Any) -> None:
    assert lab.execute(TWO_FIGURES) == 2
    assert len(lab.opened) == 1
    first = lab.frame(CAPABILITIES, 1.0)
    assert first["width"] == 400 and first["SETUP"] > 0
    home = _x_range(lab)
    _drag(lab)
    assert _x_range(lab) != home
    assert lab.frame(CAPABILITIES, 1.0)["SETUP"] == 0

    lab.select(1)
    assert len(lab.opened) == 2 and lab.opened[0]._closed
    assert lab.frame(CAPABILITIES, 1.0)["width"] == 500
    # The host resets its runtime on each selection: returning needs every resource again.
    lab.select(0)
    assert lab.opened[1]._closed
    assert lab.frame(CAPABILITIES, 1.0) == first
    assert _x_range(lab) == home
    lab.select(0)
    assert lab.frame(CAPABILITIES, 1.0) == first


def test_execute_activates_the_requested_figure_only(lab: Any) -> None:
    assert lab.execute(TWO_FIGURES, index=1) == 2
    assert len(lab.opened) == 1
    assert lab.frame(CAPABILITIES, 1.0)["width"] == 500
    for index in (-1, 2):
        with pytest.raises(IndexError):
            lab.select(index)
    assert lab.frame(CAPABILITIES, 1.0)["width"] == 500
    with pytest.raises(IndexError):
        lab.execute(TWO_FIGURES, index=2)


@pytest.mark.parametrize(
    ("body", "widths"),
    [
        ("plt.plot([0, 1])", [640]),
        ("plt.subplots(figsize=(3, 3)); plt.subplots(figsize=(4, 3))", [300, 400]),
        # A blocking show ends its figures: plotting then starts a new one.
        ("plt.plot([0, 1]); plt.show(); plt.plot([1, 0]); plt.show()", [640, 640]),
        ("plt.plot([0, 1]); plt.show(block=False); plt.plot([1, 0]); plt.show()", [640]),
        ("plt.ion(); plt.plot([0, 1]); plt.show(); plt.plot([1, 0])", [640]),
        ("f, _ = plt.subplots(figsize=(3, 3)); f.show(); plt.show()", [300]),
        ("plt.figure(); plt.close(); plt.subplots(figsize=(4, 3))", [400]),
        ("plt.plot([0, 1]); plt.show(); plt.close('all')", [640]),
        ("plt.plot([0]); plt.show(block=False); plt.close(); plt.subplots(figsize=(4, 3))", [400]),
    ],
)
def test_show_and_close_boundaries(lab: Any, body: str, widths: list[int]) -> None:
    assert lab.execute(f"import matplotlib.pyplot as plt\n{body}\n") == len(widths)
    sizes = []
    for index in range(len(widths)):
        lab.select(index)
        sizes.append(lab._size(lab._current().figure())[0])
    assert sizes == widths


def test_deferred_figures_keep_their_settings_and_colormaps(
    lab: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = """
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
mpl.colormaps.register(ListedColormap(["red", "lime"]), name="lab_test")
plt.plot([0, 1])
plt.show()
with plt.rc_context({"savefig.dpi": 37}):
    plt.imshow([[0, 1]], cmap="lab_test")
    plt.show()
"""
    seen = []
    from lab_pyplot import FigureCanvas

    render = FigureCanvas.render

    def spy(canvas: Any) -> Any:
        seen.append((matplotlib.rcParams["savefig.dpi"], "lab_test" in matplotlib.colormaps))
        return render(canvas)

    monkeypatch.setattr(FigureCanvas, "render", spy)
    before = matplotlib.rcParams["savefig.dpi"]
    assert lab.execute(source) == 2
    lab.select(1)
    assert seen == [(before, True), (37, True)]
    assert matplotlib.rcParams["savefig.dpi"] == before
    assert "lab_test" not in matplotlib.colormaps


@pytest.mark.parametrize(
    ("source", "error"),
    [
        ("raise KeyError('editor')", KeyError),
        (TWO_FIGURES + "raise KeyError('editor')", KeyError),
        (TWO_FIGURES + "plt.plot([0, 1]); plt.gcf().canvas.draw(); 1 / 0", ZeroDivisionError),
        ("raise SystemExit(2)", SystemExit),
        ("x =", SyntaxError),
        ("", ValueError),
        ("import matplotlib.pyplot as plt\nplt.switch_backend('agg'); plt.figure()", ValueError),
    ],
)
def test_script_failures_release_everything(
    lab: Any, source: str, error: type[BaseException]
) -> None:
    with pytest.raises(error):
        lab.execute(source)
    assert not lab._plots and all(session._closed for session in lab.opened)
    with pytest.raises(RuntimeError, match="Run a script"):
        lab.frame(CAPABILITIES, 1.0)
    assert lab.execute(TWO_FIGURES) == 2


def test_unsupported_figure_keeps_the_active_one(lab: Any) -> None:
    source = """
import matplotlib.pyplot as plt
plt.plot([0, 1])
plt.figure()
plt.gca().callbacks.connect("xlim_changed", print)
"""
    assert lab.execute(source) == 2
    lab.frame(CAPABILITIES, 1.0)
    with pytest.raises(ValueError, match="limit callbacks"):
        lab.select(1)
    assert lab.frame(CAPABILITIES, 1.0)["SETUP"] == 0


@pytest.mark.parametrize("mode", ["vispy2", "gsp"])
def test_scene_templates_navigate_and_reset(lab: Any, mode: str) -> None:
    assert lab.execute(TEMPLATES[mode], mode) == 1
    assert lab.frame(CAPABILITIES, 2.0)["SETUP"] > 0
    home = _x_range(lab)
    _drag(lab)
    assert _x_range(lab) != home
    lab.navigate('{"kind": "reset"}')
    assert _x_range(lab) == pytest.approx(home)
    lab.navigate('{"kind": "zoom", "x": 0.5, "y": 0.5, "steps": 2}')
    low, high = _x_range(lab)
    assert high - low < home[1] - home[0]
    lab.navigate('{"kind": "zoom", "steps": -100}')
    limit = _x_range(lab)
    assert limit[1] - limit[0] == pytest.approx(10 * (home[1] - home[0]))
    lab.navigate('{"kind": "zoom", "steps": -10}')
    assert _x_range(lab) == pytest.approx(limit)
    lab.navigate('{"kind": "zoom", "steps": 1}')
    low, high = _x_range(lab)
    assert high - low < limit[1] - limit[0]
    lab.navigate('{"kind": "reset"}')
    assert _x_range(lab) == pytest.approx(home)
    assert lab.execute(TEMPLATES[mode] + "\nplot = [plot, plot]\n", mode) == 2
    lab.select(1)
    with pytest.raises(ValueError, match="'plot'"):
        lab.execute("plot = None", mode)


def test_datoviz_template_navigates_and_owns_its_scene(
    lab: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    destroyed: list[str] = []

    def record(name: str) -> None:
        function = getattr(dvz, name)

        def destroy(handle: Any) -> None:
            destroyed.append(name)
            function(handle)

        monkeypatch.setattr(dvz, name, destroy, raising=False)

    both = ["dvz_scene_destroy", "dvz_input_router_destroy"]
    for name in both:
        record(name)

    def state() -> list[float]:
        panzoom = dvz.dvz_controller_panzoom(lab._current()._namespace["panzoom"])
        extent = (ctypes.c_float * 4)()
        assert dvz.dvz_panzoom_extent(panzoom, extent)
        return list(extent)

    source = TEMPLATES["datoviz"]
    assert lab.execute(source, "datoviz") == 1
    assert lab.frame(CAPABILITIES, 1.0)["SETUP"] > 0
    home = state()
    _drag(lab, 0.25)
    moved = state()
    # A quarter of the width is half of the [-1, +1] extent.
    assert max(abs(a - b) for a, b in zip(moved, home)) == pytest.approx(0.5, abs=0.01)
    lab.navigate('{"kind": "zoom", "x": 0.5, "y": 0.5, "steps": 2}')
    assert state() != moved
    lab.navigate('{"kind": "reset"}')
    assert state() == pytest.approx(home)
    with pytest.raises(RuntimeError, match="again"):
        lab.select(0)
    assert lab.frame(CAPABILITIES, 1.0)["SETUP"] == 0

    with pytest.raises(ZeroDivisionError):
        lab.execute(source + "\n1 / 0\n", "datoviz")
    assert destroyed == both * 2
    with pytest.raises(ValueError, match="'scene'"):
        lab.execute("pass", "datoviz")


def test_view3d_receives_pointer_events(lab: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    source = """
import vispy2 as vp
plot, axes = vp.subplots(projection="3d")
axes.mesh([[0, 0, 0], [1, 0, 0], [0, 1, 1]], [[0, 1, 2]], color=[65, 105, 225, 255])
"""
    lab.execute(source, "vispy2")
    events: list[Any] = []
    monkeypatch.setattr(lab.opened[-1], "dispatch_scene_pointer", events.append)
    _drag(lab)
    lab.navigate('{"kind": "reset"}')
    names = ("PRESS", "DRAG_START", "DRAG", "DRAG_STOP", "RELEASE")
    expected = [int(getattr(dvz, f"DVZ_POINTER_EVENT_{name}")) for name in names]
    assert [event.type for event in events[:-1]] == expected and events[-1] is None


def test_unknown_mode_keeps_the_active_plot(lab: Any) -> None:
    lab.execute(TWO_FIGURES)
    with pytest.raises(ValueError, match="Unknown mode"):
        lab.execute("", "gallery")
    assert lab.frame(CAPABILITIES, 1.0)["SETUP"] > 0


def test_particle_motion_buffers(lab: Any) -> None:
    from types import SimpleNamespace

    points = SimpleNamespace(positions=[[1, 0, 0], [0, 1, 0]])
    origin = [0, 0, 0]
    axis = [0, 0, 1]
    shared = lab._particle_motion(points, origin, axis)
    assert shared["count"] == 2
    assert len(shared["axes"]) == len(shared["ends"]) == 24
    assert len(lab._particle_motion(points, [origin, origin], axis)["axes"]) == 48
    with pytest.raises(ValueError, match="finite"):
        lab._particle_motion(points, origin, [0, 0, float("nan")])


@pytest.mark.parametrize("dx,dy", [(0.15, 0), (0, -0.15), (0.15, -0.15)])
def test_right_drag_zooms_axes_independently(lab: Any, dx: float, dy: float) -> None:
    lab.execute(TEMPLATES["vispy2"], "vispy2")
    lab.frame(CAPABILITIES, 1.0)
    (home,) = lab.opened[-1].view2d_snapshot()
    for kind, x, y in (
        ("press", 0.5, 0.5),
        ("move", 0.5 + dx, 0.5 + dy),
        ("release", 0.5 + dx, 0.5 + dy),
    ):
        lab.navigate(json.dumps({"kind": kind, "right": True, "x": x, "y": y}))
    (view,) = lab.opened[-1].view2d_snapshot()
    for delta, before, after in (
        (dx, home.x_range, view.x_range),
        (dy, home.y_range, view.y_range),
    ):
        if delta:
            assert after[1] - after[0] < before[1] - before[0]
        else:
            assert after == pytest.approx(before)


def test_soft_highlights_are_opt_in_and_reset_between_runs(lab: Any) -> None:
    script = TEMPLATES["vispy2"]
    lab.execute(script + "\nsoft_highlights = True", "vispy2")
    assert lab.frame(CAPABILITIES, 1.0)["softHighlights"] is True
    lab.execute(script, "vispy2")
    assert "softHighlights" not in lab.frame(CAPABILITIES, 1.0)


def test_additive_light_follows_actual_camera_distance(lab: Any) -> None:
    lab.execute(
        """
import vispy2 as vp
plot, axes = vp.subplots(projection="3d")
points = axes.scatter([[0, 0, 0], [1, 1, 1]], color=[44, 99, 123, 80], blend="additive")
axes.set_camera(eye=(0.0, 0.0, 4.0), target=(0, 0, 0), up=(0, 1, 0))
axes.set_perspective(fov_y_degrees=34.0, near=0.1, far=12.0)
particle_orbits = points, [0, 0, 0], [0, 0, 1]
soft_highlights = True
""",
        "vispy2",
    )
    assert lab.frame(CAPABILITIES, 1.0)["lightScale"] == 1
    lab.navigate('{"kind": "zoom", "steps": -100}')
    assert lab.frame(CAPABILITIES, 1.0)["lightScale"] == pytest.approx(5**-1.8)
    lab.navigate('{"kind": "reset"}')
    assert lab.frame(CAPABILITIES, 1.0)["lightScale"] == 1
