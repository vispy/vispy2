"""Determinism, bounded size and scene content of the four showcase additions."""

from __future__ import annotations

import runpy
from collections import Counter
from importlib.metadata import entry_points
from pathlib import Path

import numpy as np
import pytest
from gsp.backends import SessionRequest

import vispy2 as vp

NATIVE = Path(__file__).parents[1] / "examples" / "native"
CONTENT = {
    "plane/show_genome_ribbons.py": {"PrimitiveVisual": 3, "PathVisual": 1, "TextVisual": 2},
    "plane/show_rain_shadow.py": {
        "ImageVisual": 2,
        "PixelVisual": 1,
        "TextVisual": 3,
        "VectorVisual": 1,
    },
    "plane/show_vortex_street.py": {"PrimitiveVisual": 1, "PathVisual": 2},
    "space/show_nucleosome.py": {"MeshVisual": 3, "SphereVisual": 1},
}


def _run(name: str, monkeypatch: pytest.MonkeyPatch) -> vp.Figure:
    monkeypatch.setattr(vp.Figure, "show", lambda figure: None)
    plot = runpy.run_path(str(NATIVE / name), run_name="__main__")["plot"]
    assert isinstance(plot, vp.Figure)
    return plot


@pytest.mark.parametrize(
    ("name", "background"),
    [
        ("plane/show_genome_ribbons.py", (8, 11, 30)),
        ("plane/show_vortex_street.py", (7, 10, 28)),
    ],
)
def test_background_belongs_to_view(
    name: str, background: tuple[int, int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    view = _run(name, monkeypatch).to_scene().views2d[0]
    assert view.plot_background_rgba == (*[channel / 255 for channel in background], 1)


@pytest.mark.parametrize("name", CONTENT)
def test_scene_is_deterministic_and_bounded(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = (_run(name, monkeypatch).to_scene().visuals for _ in range(2))
    assert Counter(type(visual).__name__ for visual in first) == CONTENT[name]
    vertices = 0
    for one, two in zip(first, second, strict=True):
        for field in ("positions", "colors", "color", "image", "faces", "radii"):
            value = getattr(one, field, None)
            if value is not None:
                np.testing.assert_array_equal(value, getattr(two, field))
        vertices += len(getattr(one, "positions", ()))
    assert vertices < 500_000


@pytest.mark.parametrize("name", CONTENT)
def test_compiles_for_datoviz_without_gpu(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("datoviz")
    pytest.importorskip("gsp_datoviz")
    provider = entry_points(group="gsp.backends")["datoviz"].load()()
    session = provider.open_scene_session(SessionRequest())
    try:
        session.render(_run(name, monkeypatch).to_scene())
        assert session.scene_figure(interactive=True)
    finally:
        session.close()
