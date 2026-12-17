"""Construction, format and framing of the native 3D examples, without a GPU."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pytest
import vispy2 as vp
from gsp.protocol import CoordinateSpace, SphereVisual, VectorVisual
from gsp.protocol.view3d import project_view3d_data_point

DIRECTORY = Path(__file__).parents[1] / "examples/native/space"
EXAMPLES = sorted(DIRECTORY.glob("*.py"))


def _extent_points(visual: Any) -> npt.NDArray[np.float64]:
    if isinstance(visual, VectorVisual):
        return np.vstack(visual.endpoint_values())
    points = np.asarray(visual.positions, dtype=np.float64)
    if isinstance(visual, SphereVisual):
        offsets = np.vstack([np.eye(3), -np.eye(3)])
        radii = visual.radius_values()[:, None, None]
        return np.asarray((points[:, None] + radii * offsets).reshape(-1, 3))
    return points[:: max(1, len(points) // 4000)]


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_source_format(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    paragraphs = (ast.get_docstring(tree) or "").split("\n\n")
    assert len(paragraphs) == 2 and "\n" not in paragraphs[0]
    assert source.splitlines()[0] == '"""' + paragraphs[0]
    assert source.endswith("\nplot.show()\n") and source.count("plot.show()") == 1
    imported: set[str | None] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported <= {"numpy", "numpy.typing", "vispy2"}


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_scene_is_framed(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vp.Figure, "show", lambda self: None)
    namespace: dict[str, Any] = {"__name__": "__main__"}
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), namespace)
    plot = namespace["plot"]
    assert isinstance(plot, vp.Figure)
    scene = plot.to_scene()
    owners = {attachment.visual_id: attachment.view_id for attachment in scene.attachments}
    # Half-width panels of a 4:3 canvas, or a whole canvas from square to 4:3.
    aspects = (2 / 3,) if len(scene.views3d) == 2 else (1.0, 4 / 3)
    for view in scene.views3d:
        points = np.vstack(
            [
                _extent_points(visual)
                for visual in scene.visuals
                if visual.coordinate_space is CoordinateSpace.DATA and owners[visual.id] == view.id
            ]
        )
        for aspect in aspects:
            ndc = np.array(
                [project_view3d_data_point(view, tuple(p), aspect_ratio=aspect) for p in points]
            )
            report = f"aspect {aspect:.2f}: {ndc.min(axis=0)} to {ndc.max(axis=0)}"
            print(report)
            assert np.abs(ndc[:, :2]).max() < 0.96, report
            assert np.ptp(ndc[:, :2], axis=0).max() > 1.1, report
            assert np.abs(ndc[:, 2]).max() <= 1, report
