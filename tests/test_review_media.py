from __future__ import annotations

from pathlib import Path
import io
import os
import subprocess
import sys

import pytest

from tools import review_media as media
from tools.review_cases import get_case


@pytest.mark.parametrize(
    "name",
    (
        "steps",
        "gaps",
        "stacked",
        "grid",
        "images",
        "scatter",
        "bars",
        "histograms",
        "errorbars",
        "segments",
    ),
)
def test_gallery_reference_capture_uses_catalog_scenario_and_dimensions(name, tmp_path):
    import json

    case = get_case(f"mpl-gallery-{name}")
    media.capture(case, "matplotlib", tmp_path, frames=0, fps=12)
    evidence = json.loads((tmp_path / "evidence.json").read_text())
    assert evidence["case_id"] == case.id
    assert evidence["backend"] == "matplotlib"
    assert evidence["artifacts"]["image.png"]["bytes"] > 1000
    assert evidence["states"] == {"initial": "image.png", "pan": "pan.png", "update": "update.png"}
    for name in ("pan.png", "update.png"):
        assert evidence["artifacts"][name]["bytes"] > 1000
    assert (
        evidence["artifacts"]["pan.png"]["sha256"] != evidence["artifacts"]["update.png"]["sha256"]
    )


def test_approximate_depth_is_explicit_and_matplotlib_only():
    for case_id in ("geometry3d", "camera-motion"):
        assert media.review_render_options(get_case(case_id), "matplotlib") == {
            "depth_order": "approximate"
        }
        assert media.review_render_options(get_case(case_id), "datoviz") == {}
    assert media.review_render_options(get_case("measurements"), "matplotlib") == {}


def test_cli_preserves_virtual_environment_executable(tmp_path, monkeypatch):
    executable = tmp_path / "venv-python"
    executable.symlink_to(sys.executable)
    calls = []
    monkeypatch.setattr(media, "prepare", lambda *args: calls.append(args))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "review_media.py",
            "prepare",
            "--python",
            str(executable),
            "--output-dir",
            str(tmp_path / "media"),
        ],
    )
    media.main()
    assert calls[0][0] == executable
    assert calls[0][0] != executable.resolve()


@pytest.mark.parametrize("timeout", (False, True))
def test_failed_capture_preserves_manifest_and_reaps_timed_out_child(
    tmp_path, monkeypatch, timeout
):
    output = tmp_path / "media"
    output.mkdir()
    manifest = output / "manifest.json"
    manifest.write_text('{"previous": true}')
    monkeypatch.setattr(media, "probe", lambda _: {"fingerprint": "test"})
    monkeypatch.setattr(media, "source_inputs", lambda: {"source": "test"})
    monkeypatch.setattr(media, "CASES", (get_case("measurements"),))
    monkeypatch.setattr(media.shutil, "which", lambda _: "available")
    signals = []

    class Process:
        pid = 123456
        calls = 0

        def wait(self, timeout=None):
            self.calls += 1
            if self.calls == 1 and timeout and should_timeout:
                raise subprocess.TimeoutExpired("capture", timeout)
            return 1

        def kill(self):
            signals.append("kill")

    should_timeout = timeout
    monkeypatch.setattr(media.subprocess, "Popen", lambda *a, **k: Process())
    monkeypatch.setattr(media.os, "killpg", lambda *args: signals.append(args))
    with pytest.raises(RuntimeError, match="capture (timed out|failed)"):
        media.prepare(Path(sys.executable), output, 3, 12)
    assert manifest.read_text() == '{"previous": true}'
    assert bool(signals) is should_timeout
    assert list(output.glob("bundles/*/measurements/matplotlib/capture.log"))


def test_child_environment_disables_runtime_overrides(monkeypatch):
    for key in ("PYTHONPATH", "DATOVIZ_LIBRARY", "DVZ_WHEEL_RUNTIME_DIRS", "LD_LIBRARY_PATH"):
        monkeypatch.setenv(key, "unrelated-source")
    monkeypatch.setenv("GSP_DATOVIZ_SOURCE", "unrelated-source")
    environment = media.clean_environment()
    assert environment["GSP_DATOVIZ_SOURCE"] == "none"
    assert environment["MPLBACKEND"] == "Agg"
    assert all(
        key not in environment
        for key in ("PYTHONPATH", "DATOVIZ_LIBRARY", "DVZ_WHEEL_RUNTIME_DIRS", "LD_LIBRARY_PATH")
    )


@pytest.mark.parametrize("backend", ("matplotlib", "datoviz"))
@pytest.mark.parametrize("case_id", ("geometry3d", "orthographic", "flat-lambert", "mesh-pick"))
def test_guide_free_3d_capture_consumes_reference_layout(tmp_path, monkeypatch, case_id, backend):
    if backend == "datoviz" and os.environ.get("REVIEW_NATIVE_LAYOUT_TESTS") != "1":
        pytest.skip("set REVIEW_NATIVE_LAYOUT_TESTS=1 with a working native graphics runtime")
    pytest.importorskip(f"gsp_{backend}")
    layouts = []
    resolve = media.comparison_layout

    def record(figure):
        before = figure.to_scene()
        layout = resolve(figure)
        assert figure.to_scene() == before
        assert layout is not None
        assert layout.render_target.logical_width_px == 800
        assert layout.render_target.logical_height_px == 600
        layouts.append(layout)
        return layout

    monkeypatch.setattr(media, "comparison_layout", record)
    case = get_case(case_id)
    media.capture(case, backend, tmp_path, 5, 3)
    assert len(layouts) == 1


@pytest.mark.parametrize("scenario", ("image",))
def test_layout_comparison_leaves_unsupported_guides_on_existing_path(scenario):
    figure = media.motion_figure(scenario, 0.4)
    assert media.comparison_layout(figure) is None


@pytest.mark.parametrize("backend", ("matplotlib", "datoviz"))
def test_camera_motion_raster_matches_shared_projection(tmp_path, monkeypatch, backend):
    """Exercise the recording path, including real native rasterization when enabled."""
    if backend == "datoviz" and os.environ.get("REVIEW_NATIVE_LAYOUT_TESTS") != "1":
        pytest.skip("set REVIEW_NATIVE_LAYOUT_TESTS=1 with a working native graphics runtime")
    pytest.importorskip(f"gsp_{backend}")
    import numpy as np
    from PIL import Image
    from gsp.protocol import (
        plot_ndc_to_plot_logical_px,
        project_view3d_data_point,
        resolve_view3d_projection_snapshot,
    )

    expected = []
    observed = []
    resolve = media.comparison_layout
    png = media.renderer_png

    def record_layout(figure):
        layout = resolve(figure)
        scene = figure.to_scene()
        view = scene.views3d[0]
        aspect = resolve_view3d_projection_snapshot(view, layout_snapshot=layout).aspect_ratio
        points = np.asarray(
            [
                plot_ndc_to_plot_logical_px(
                    layout, project_view3d_data_point(view, tuple(point), aspect_ratio=aspect)[:2]
                )
                for point in scene.visuals[0].positions
            ]
        )
        bounds = np.r_[points.min(axis=0), points.max(axis=0)]
        expected.append((layout, bounds))
        return layout

    def check_raster(renderer, name):
        data = png(renderer, name)
        layout = (
            renderer.layout_snapshot
            if name == "matplotlib"
            else renderer.authoritative_layout_snapshot()
        )
        reference, bounds = expected[len(observed)]
        assert layout.only_panel().plot_rect_px == reference.only_panel().plot_rect_px
        pixels = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype("int16")
        colored = (pixels[..., 2] > pixels[..., 0] + 25) & (pixels[..., 2] > pixels[..., 1] + 15)
        y, x = np.where(colored)
        actual = np.asarray([x.min(), y.min(), x.max(), y.max()])
        # Triangle tips and antialias coverage differ by at most three raster pixels.
        np.testing.assert_allclose(actual, bounds, atol=3, rtol=0)
        observed.append(actual)
        return data

    monkeypatch.setattr(media, "comparison_layout", record_layout)
    monkeypatch.setattr(media, "renderer_png", check_raster)
    result = media.capture_motion(get_case("camera-motion"), backend, tmp_path, 5, 3)
    assert len(observed) == 5
    assert result["distinct_frames"] >= 3


@pytest.mark.parametrize("scenario", ("mixed", "resize"))
def test_mixed_comparison_preserves_axes_and_resolves_each_panel(scenario):
    figure = media.motion_figure(scenario, 0.4)
    scene = figure.to_scene()
    layout = media.comparison_layout(figure)
    assert scene.axis_guides
    assert {p.panel_id for p in layout.panels} == {p.id for p in scene.panels}
    for panel in layout.panels:
        assert panel.plot_rect_px.width > 0
        assert panel.plot_rect_px.height > 0
        assert panel.plot_rect_px.x >= panel.panel_rect_px.x
        assert panel.plot_rect_px.y >= panel.panel_rect_px.y


def test_geometry_review_explicitly_opts_in_without_changing_rc3_gallery_default():
    from gsp.protocol import SphereVisual, SphereShading

    legacy = media.example_module("gallery_02_perspective_3d").make_figure()
    review, _ = media.build_figure(media.get_case("geometry3d"), "matplotlib")
    for figure, expected in ((legacy, SphereShading.LEGACY), (review, SphereShading.LAMBERT)):
        spheres = [v for v in figure.to_scene().visuals if isinstance(v, SphereVisual)]
        assert spheres and all(v.shading is expected for v in spheres)
