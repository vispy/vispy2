"""Review scenes face their useful side, and reference stand-ins stay honest."""

from __future__ import annotations

import importlib
from pathlib import Path
import runpy
from typing import Any

import numpy as np
import pytest

import vispy2 as vp

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.fixture
def review(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLES))
    return importlib.import_module("review_live")


def _face_normals(mesh: Any) -> tuple[np.ndarray, np.ndarray]:
    positions = np.asarray(mesh.positions, dtype=np.float64)
    corners = positions[np.asarray(mesh.faces)]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    return normals, corners.mean(axis=1)


def _assert_explicit_front_lighting(scene: Any) -> None:
    mesh = scene.visuals[0]
    view = scene.views3d[0]
    assert mesh.shading.value == "flat_lambert"
    assert mesh.normal_generation.value == "face_flat"
    assert view.directional_light is not None
    assert view.ambient_light_intensity > 0
    light = np.asarray(view.directional_light.direction_to_light, dtype=np.float64)
    eye = np.asarray(view.camera.eye, dtype=np.float64)
    normals, centers = _face_normals(mesh)
    visible = ((eye - centers) * normals).sum(axis=1) > 0
    lit = normals @ light > 0
    assert (visible & lit).any(), "no face is both seen by the camera and lit by the light"


def test_gallery_02_mesh_faces_camera_with_explicit_light() -> None:
    figure = runpy.run_path(str(EXAMPLES / "gallery_02_perspective_3d.py"))["make_figure"]()
    scene = figure.to_scene()
    _assert_explicit_front_lighting(scene)
    normals, _ = _face_normals(scene.visuals[0])
    np.testing.assert_allclose(normals[0], (0, -1, 0), atol=1e-9)


def test_gallery_04_tetrahedron_is_outward_wound_and_front_lit() -> None:
    figure, _ = runpy.run_path(str(EXAMPLES / "gallery_04_camera_sequence.py"))["make_figure"]()
    scene = figure.to_scene()
    _assert_explicit_front_lighting(scene)
    mesh = scene.visuals[0]
    normals, centers = _face_normals(mesh)
    interior = np.asarray(mesh.positions, dtype=np.float64).mean(axis=0)
    assert (((centers - interior) * normals).sum(axis=1) > 0).all()


def test_texture_reference_uses_authored_uv_orientation(review) -> None:
    figure = review.make_figure("textures")
    mesh = figure.to_scene().visuals[0]
    # UV (0, 0) is the bottom-left vertex and addresses the last image row (v=0 is bottom).
    np.testing.assert_array_equal(mesh.uvs[0], (0, 0))
    np.testing.assert_allclose(mesh.positions[0], (-0.8, -0.8), atol=1e-7)
    reference, _ = review.texture_source_reference(figure)
    image = reference.to_scene().visuals[0]
    assert image.origin.value == "upper"
    assert image.extent == (-0.8, 0.8, -0.8, 0.8)


def test_matplotlib_references_are_labelled_and_never_claim_native_parity(review) -> None:
    pick = review.make_figure("mesh-pick")
    labelled, notes = review.matplotlib_reference_figure("mesh-pick", pick)
    assert labelled.axes[0].panel_text_guides  # title is authored on the 3D panel
    assert any("not native query parity" in note for note in notes)
    _, notes = review.matplotlib_reference_figure("textures", review.make_figure("textures"))
    assert any("UNSUPPORTED" in note for note in notes)
    assert review.matplotlib_reference_figure("strokes", review.make_figure("strokes"))[1] == ()


def test_mesh_pick_has_visible_context_without_invalidating_single_mesh_query(review) -> None:
    scene = review.make_figure("mesh-pick").to_scene()
    # Native mesh picking rejects additional visuals, including text overlays.
    assert len(scene.visuals) == 1
    assert scene.visuals[0].id == "review:pick-triangle"
    assert len(scene.panel_text_guides) == 1
    title = scene.panel_text_guides[0]
    assert title.panel_id == scene.panels[0].id
    assert "Mesh-face picking" in title.text
    assert "face 0" in title.text


def test_mesh_pick_reference_is_analytic_and_picks_nearest_face(review) -> None:
    assert review.mesh_face_center_reference(review.make_figure("mesh-pick")) == 0
    figure, axes = vp.subplots(projection="3d")
    axes.mesh(
        [[-1, -1, 0], [1, -1, 0], [0, 1, 0], [-1, -1, 1], [1, -1, 1], [0, 1, 1]],
        [[0, 1, 2], [3, 4, 5]],
        color=(255, 0, 0, 255),
    )
    axes.set_camera(eye=[0, 0, 4], target=[0, 0, 0], up=[0, 1, 0])
    assert review.mesh_face_center_reference(figure) == 1  # z=1 is nearer the eye
    axes.set_camera(eye=[10, 10, 4], target=[10, 10, 0], up=[0, 1, 0])
    assert review.mesh_face_center_reference(figure) is None


def test_review_cases_share_reference_helpers() -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
    try:
        cases = importlib.import_module("review_cases")
    finally:
        sys.path.pop(0)
    pick = next(case for case in cases.CASES if case.id == "mesh-pick")
    assert "matplotlib" in pick.backends and "datoviz" in pick.backends
    assert any("not a native FACE query" in text for text in pick.limitations)
