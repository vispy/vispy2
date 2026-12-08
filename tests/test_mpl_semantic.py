"""Independent acceptance contracts for the one-shot native semantic importer.

These tests deliberately use the public scene protocol, not importer helpers or
Agg pixel parity. Native presentation/input acceptance lives in check_mpl_semantic.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
import gc
import importlib.util
import json
from pathlib import Path
import weakref

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")


@pytest.fixture(autouse=True)
def isolated_rcparams():
    import matplotlib

    with matplotlib.rc_context():
        yield


def _example(name):
    path = Path(__file__).resolve().parents[1] / "examples" / f"matplotlib_{name}.py"
    spec = importlib.util.spec_from_file_location(f"semantic_example_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if name == "controller":
        return module.make_figure()
    import matplotlib.pyplot as plt

    return module.make_figure(plt)[0]


def _walk(value, seen=None):
    """Walk only owned protocol state; never traverse interpreter/class globals."""
    seen = set() if seen is None else seen
    if id(value) in seen:
        return
    seen.add(id(value))
    yield value
    if is_dataclass(value) and not isinstance(value, type):
        children = (getattr(value, f.name) for f in fields(value))
    elif isinstance(value, dict):
        children = (*value.keys(), *value.values())
    elif isinstance(value, (tuple, list)):
        children = value
    else:
        children = ()
    for child in children:
        yield from _walk(child, seen)


@pytest.mark.parametrize("example", ["controller", "backend"])
def test_examples_compile_to_detached_native_scene(example):
    import gsp
    from vispy2.mpl_bridge import CompiledFigure, compile_figure
    from gsp.protocol import ImageVisual, MarkerVisual, PointVisual
    import matplotlib.pyplot as plt

    figure = _example(example)
    source_limits = [(tuple(a.get_xlim()), tuple(a.get_ylim())) for a in figure.axes]
    result = compile_figure(figure)
    assert isinstance(result, CompiledFigure)
    assert isinstance(result.scene, gsp.Scene)
    assert len(result.scene.panels) == 2
    assert len(result.scene.views2d) == 2
    assert len(result.scene.axis_guides) == 4
    assert len(result.scene.panel_text_guides) == 2
    assert not result.scene.figure_layers
    assert sum(isinstance(v, ImageVisual) for v in result.scene.visuals) == 1
    assert sum(isinstance(v, (MarkerVisual, PointVisual)) for v in result.scene.visuals) == 1
    assert [(v.x_range, v.y_range) for v in result.scene.views2d] == source_limits
    assert all(not type(v).__module__.startswith("matplotlib") for v in _walk(result))
    arrays = [v for v in _walk(result) if isinstance(v, np.ndarray)]
    assert arrays, "positive control: protocol must own actual data"
    originals = [v.copy() for v in arrays]
    for array in arrays:
        assert not array.flags.writeable
        with pytest.raises(ValueError):
            array.setflags(write=True)
    figure.axes[0].collections[0].set_offsets(np.zeros((3, 2)))
    figure.axes[1].images[0].set_data(np.zeros((2, 2)))
    for array, original in zip(arrays, originals, strict=True):
        np.testing.assert_array_equal(array, original)
    reference = weakref.ref(figure)
    plt.close(figure)
    del figure
    gc.collect()
    assert reference() is None, "compiled result retained the source Figure"
    # Diagnostics must contain only serializable detached values.
    from dataclasses import asdict

    json.dumps([asdict(d) for d in result.report])


def test_native_guides_preserve_inversion_labels_and_explicit_ticks():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.scatter([0, 1], [1, 0], edgecolors="none")
    ax.set(xlim=(4, -2), ylim=(8, -3), xlabel="Horizontal", ylabel="Vertical", title="Native title")
    from matplotlib.ticker import FixedFormatter

    ax.set_xticks([-2, 1, 4])
    ax.xaxis.set_major_formatter(FixedFormatter(["low", "middle", "high"]))
    scene = compile_figure(figure).scene
    view = scene.views2d[0]
    assert view.x_range == (4, -2)
    assert view.y_range == (8, -3)
    guides = {g.dimension.value: g for g in scene.axis_guides}
    assert guides["x"].label_text == "Horizontal"
    assert guides["y"].label_text == "Vertical"
    assert guides["x"].tick_spec.explicit_values == (-2, 1, 4)
    assert guides["x"].tick_spec.explicit_labels == ("low", "middle", "high")
    assert guides["y"].tick_spec.kind.value == "auto-linear-nice-v0"
    assert scene.panel_text_guides[0].text == "Native title"


@pytest.mark.parametrize(
    "unsupported", ["line", "projection", "log", "function", "formatter", "painter"]
)
def test_unsupported_content_fails_without_raster_fallback(unsupported):
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    ax = figure.add_subplot(projection="polar" if unsupported == "projection" else None)
    ax.scatter([1, 2], [1, 2], edgecolors="none")
    if unsupported == "line":
        ax.plot([1, 2], [1, 2])
    elif unsupported == "log":
        ax.set_xscale("log")
    elif unsupported == "function":
        ax.set_xscale("function", functions=(lambda x: x, lambda x: x))
    elif unsupported == "formatter":
        ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: str(value)))
    elif unsupported == "painter":
        ax.imshow(np.zeros((2, 2, 4)), aspect="auto", zorder=3)
    with pytest.raises(SemanticImportError):
        compile_figure(figure)


@pytest.mark.parametrize(
    "feature", ["hidden_axis", "hidden_spine", "no_ticks", "empty_ticks", "one_grid"]
)
def test_unsupported_guide_profiles_are_rejected(feature):
    from matplotlib.figure import Figure
    from matplotlib.ticker import NullLocator
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.scatter([0, 1], [1, 0], edgecolors="none")
    if feature == "hidden_axis":
        ax.xaxis.set_visible(False)
    elif feature == "hidden_spine":
        ax.spines["bottom"].set_visible(False)
    elif feature == "no_ticks":
        ax.xaxis.set_major_locator(NullLocator())
    elif feature == "empty_ticks":
        ax.set_xticks([])
    else:
        ax.grid(True, axis="x")
    with pytest.raises(SemanticImportError):
        compile_figure(figure)
