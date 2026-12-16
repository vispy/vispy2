"""Compiler isolation and source ownership survive retirement of the hybrid runtime."""

import ast
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest


# Matplotlib backend modules, entered only through matplotlib.use("module://..."):
# their canvas and manager classes subclass Matplotlib's, so they import it eagerly.
# ``import vispy2`` loads neither (see the lazy-import test below).
_MATPLOTLIB_BACKEND_MODULES = frozenset({"mpl_native.py", "mpl_native_inline.py"})


def test_production_imports_preserve_producer_boundary():
    root = Path(__file__).resolve().parents[1] / "src/vispy2"
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text())
        top_level = {id(node) for node in tree.body}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                assert name.split(".")[0] not in {"gsp_matplotlib", "gsp_datoviz"}, path
                if id(node) in top_level and path.name not in _MATPLOTLIB_BACKEND_MODULES:
                    assert name.split(".")[0] != "matplotlib", path


def test_compiler_import_is_lazy_and_retired_entry_points_are_absent():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import importlib.util
import sys
import vispy2
from vispy2 import mpl_bridge
assert callable(mpl_bridge.compile_figure)
assert not any(n.split('.')[0] in ('matplotlib', 'gsp_datoviz', 'gsp_matplotlib') for n in sys.modules)
assert importlib.util.find_spec('vispy2.mpl_backend') is None
for name in ('bridge', 'controller', 'emission', 'layout', 'payloads', 'raster'):
    assert importlib.util.find_spec('vispy2.mpl_bridge.' + name) is None
for name in ('bridge_figure', 'MatplotlibBridge', 'MatplotlibController'):
    assert not hasattr(mpl_bridge, name)
""",
        ],
        check=True,
    )


@pytest.mark.parametrize("fail", [False, True])
def test_compile_time_transaction_restores_unresolved_source(fail):
    pytest.importorskip("matplotlib")
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge.source import source_transaction
    from vispy2.mpl_bridge.startup import initial_draw

    figure = Figure(layout="tight")
    axes = figure.subplots()
    points = axes.scatter([1, 3], [2, 4], c=[10, 20], edgecolors="none")
    image = axes.imshow([[2, 4], [6, 8]], interpolation="nearest")
    canvas, engine = figure.canvas, figure.get_layout_engine()
    position = axes.get_position().frozen()
    limits = axes.get_xlim(), axes.get_ylim()
    colors = points.get_facecolors().copy()
    norms = [(a.norm, a.norm.vmin, a.norm.vmax) for a in (points, image)]

    def compile_phase():
        with source_transaction(figure) as temporary:
            initial_draw(figure, temporary)
            if fail:
                raise RuntimeError("injected compile failure")

    if fail:
        with pytest.raises(RuntimeError, match="injected compile failure"):
            compile_phase()
    else:
        compile_phase()
    assert figure.canvas is canvas and figure.get_layout_engine() is engine
    np.testing.assert_array_equal(axes.get_position().bounds, position.bounds)
    assert (axes.get_xlim(), axes.get_ylim()) == limits
    np.testing.assert_array_equal(points.get_facecolors(), colors)
    for norm, vmin, vmax in norms:
        assert (norm.vmin, norm.vmax) == (vmin, vmax)


def test_extraction_failure_restores_source_after_layout(monkeypatch):
    pytest.importorskip("matplotlib")
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import semantic

    fig = Figure(layout="constrained")
    ax = fig.subplots()
    ax.plot([2, 4], [3, 5])
    canvas, engine = fig.canvas, fig.get_layout_engine()
    limits = ax.get_xlim(), ax.get_ylim()
    position = ax.get_position().frozen()

    def tick_state():
        return tuple(
            (ticks.locator, ticks.formatter)
            for axis in (ax.xaxis, ax.yaxis)
            for ticks in (axis.major, axis.minor)
        )

    original = tick_state()

    def fail(source):
        assert source.canvas is not canvas
        raise semantic.SemanticImportError("extraction failed")

    monkeypatch.setattr(semantic, "extract_figure", fail)
    with pytest.raises(semantic.SemanticImportError, match="extraction failed"):
        semantic.compile_figure(fig)
    assert fig.canvas is canvas and fig.get_layout_engine() is engine
    assert (ax.get_xlim(), ax.get_ylim()) == limits
    np.testing.assert_array_equal(ax.get_position().bounds, position.bounds)
    assert tick_state() == original
