"""Source contract, CPU rendering and native scene compilation of the 2D examples."""

from __future__ import annotations

import ast
import runpy
from importlib.metadata import entry_points
from pathlib import Path

import numpy as np
import pytest
from gsp.backends import SessionRequest

import vispy2 as vp

PLANE = Path(__file__).parents[1] / "examples" / "native" / "plane"
EXAMPLES = sorted(PLANE.glob("*.py"))


def _run(path: Path, monkeypatch: pytest.MonkeyPatch) -> vp.Figure:
    shown: list[vp.Figure] = []
    monkeypatch.setattr(vp.Figure, "show", lambda figure: shown.append(figure))
    plot = runpy.run_path(str(path), run_name="__main__")["plot"]
    assert isinstance(plot, vp.Figure) and len(shown) == 1 and shown[0] is plot
    return plot


def test_collection() -> None:
    names = [path.name for path in EXAMPLES]
    assert sum(name.startswith("show_") for name in names) == 8
    assert sum(name.startswith("learn_") for name in names) == 8
    assert len(names) == 16


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_source_contract(path: Path) -> None:
    source = path.read_text()
    tree = ast.parse(source)
    title, blank, body = (ast.get_docstring(tree, clean=False) or "").split("\n", 2)
    assert source.startswith(f'"""{title}\n') and title and not blank and body.strip()
    assert source.endswith("\nplot.show()\n") and source.count("plot.show()") == 1
    assert not any(isinstance(node, ast.FunctionDef | ast.ClassDef) for node in ast.walk(tree))
    assert not any(isinstance(node, ast.ImportFrom) for node in ast.walk(tree))
    modules = {
        a.name for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names
    }
    assert "vispy2" in modules and modules <= {"numpy", "vispy2"}


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_render_on_cpu(path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("gsp_matplotlib")
    image = pytest.importorskip("PIL.Image")
    target = tmp_path / f"{path.stem}.png"
    _run(path, monkeypatch).savefig(target, backend="matplotlib")
    with image.open(target) as png:
        assert np.asarray(png.convert("RGB")).std() > 10


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_compile_datoviz_scene(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The browser uses this scene-only session, which needs neither a window nor a GPU."""
    pytest.importorskip("datoviz")
    pytest.importorskip("gsp_datoviz")
    provider = entry_points(group="gsp.backends")["datoviz"].load()()
    session = provider.open_scene_session(SessionRequest())
    try:
        session.render(_run(path, monkeypatch).to_scene())
        assert session.scene_figure(interactive=True)
    finally:
        session.close()
