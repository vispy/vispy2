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
    if name == "semantic":
        return module.make_source()
    import matplotlib.pyplot as plt

    return module.make_figure(plt)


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


@pytest.mark.parametrize("example", ["semantic", "native"])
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


# Function scales import as static panels (ARCH-XFORM-1 X5): tests/test_mpl_static_xform.py.
@pytest.mark.parametrize("unsupported", ["projection", "log", "formatter"])
def test_unsupported_content_fails_without_raster_fallback(unsupported):
    from matplotlib.figure import Figure
    from matplotlib.ticker import FuncFormatter
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure = Figure()
    ax = figure.add_subplot(projection="polar" if unsupported == "projection" else None)
    ax.scatter([1, 2], [1, 2], edgecolors="none")
    if unsupported == "projection":
        ax.set_rlim(3, 0)  # A reversed radius stays outside the polar registry entry (P7).
    if unsupported == "log":
        ax.set_xscale("log")
    elif unsupported == "formatter":
        ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: str(value)))
    with pytest.raises(SemanticImportError):
        compile_figure(figure)


@pytest.mark.parametrize("feature", ["hidden_axis", "labelled_no_ticks", "labelled_empty_ticks"])
def test_hidden_axis_drops_label_but_empty_ticks_keep_it(feature):
    from matplotlib.figure import Figure
    from matplotlib.ticker import NullLocator
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.scatter([0, 1], [1, 0], edgecolors="none")
    ax.set_xlabel("x")
    if feature == "hidden_axis":
        ax.xaxis.set_visible(False)
    elif feature == "labelled_no_ticks":
        ax.xaxis.set_major_locator(NullLocator())
    else:
        ax.set_xticks([])
    guide = compile_figure(figure).scene.axis_guides[0]
    assert guide.visible and guide.spine_visible
    assert guide.label_text == (None if feature == "hidden_axis" else "x")
    assert guide.tick_spec.kind.value == "none"


def test_solid_line_preserves_gaps_width_caps_and_detached_data():
    from matplotlib.figure import Figure
    from gsp.protocol import PathVisual, StrokeCap, StrokeJoin
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(dpi=144)
    axes = figure.subplots()
    (line,) = axes.plot(
        [0, 1, 2, 3, 4, 5],
        [0, 1, np.nan, 2, 3, np.inf],
        color="#e04020",
        linewidth=2,
        solid_capstyle="projecting",
        solid_joinstyle="round",
    )
    result = compile_figure(figure)
    visual = result.scene.visuals[0]
    assert isinstance(visual, PathVisual)
    assert visual.path_lengths == (2, 2)
    assert visual.widths == 4.0
    assert visual.cap is StrokeCap.SQUARE and visual.join is StrokeJoin.ROUND
    np.testing.assert_array_equal(visual.positions, [[0, 0], [1, 1], [3, 2], [4, 3]])
    np.testing.assert_array_equal(visual.colors, [[224, 64, 32, 255]] * 2)
    line.set_ydata(np.zeros(6))
    np.testing.assert_array_equal(visual.positions[:, 1], [0, 1, 2, 3])
    with pytest.raises(ValueError):
        visual.positions.setflags(write=True)


def test_mixed_lines_and_scatter_preserve_stable_painter_order():
    from matplotlib.figure import Figure
    from gsp.protocol import PathVisual, PointVisual
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    axes = figure.subplots()
    axes.plot([0, 1], [0, 1], color="red", zorder=4)
    axes.scatter([0.5], [0.5], color="blue", edgecolors="none", zorder=2)
    axes.plot([0, 1], [1, 0], color="green", zorder=4)
    scene = compile_figure(figure).scene
    visuals = scene.visuals_for_panel(scene.panels[0].id)
    assert [type(v) for v in visuals] == [PointVisual, PathVisual, PathVisual]
    assert [a.z_order for a in scene.attachments] == [0, 1, 2]
    assert tuple(visuals[1].colors[0]) == (255, 0, 0, 255)
    assert tuple(visuals[2].colors[0]) == (0, 128, 0, 255)


def test_ordinary_triangle_line_retains_join_and_source_ids():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol import StockMarkerBatchV1, StockMarkerProfile

    figure = Figure()
    figure.subplots().plot([0, 1], [0, 1], marker="^")
    _, marker = compile_figure(figure).scene.visuals
    assert type(marker) is StockMarkerBatchV1
    assert marker.style.profile is StockMarkerProfile.TRIANGLE_MITER
    assert marker.source_indices.tolist() == [0, 1]


@pytest.mark.parametrize(
    "options",
    [
        {"marker": "*", "fillstyle": "right"},
        {"marker": "^", "markevery": 0.1},
        {"marker": "s", "markeredgecolor": (0, 0, 0, 0.5)},
        {"marker": "o", "fillstyle": "left"},
        {"marker": "o", "markevery": (0, 0.2)},
        {"marker": "o", "drawstyle": "steps-pre"},
        {"alpha": 0.0},
        {"linewidth": 0},
        {"antialiased": False},
    ],
)
def test_unsupported_line_semantics_fail_explicitly(options):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure, SemanticImportError

    figure = Figure()
    figure.subplots().plot([0, 1], [0, 1], **options)
    with pytest.raises(SemanticImportError):
        compile_figure(figure)


def test_masked_line_gaps_and_empty_lines():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure, SemanticImportError

    figure = Figure()
    ax = figure.subplots()
    ax.plot(np.arange(5), np.ma.array(np.arange(5), mask=[False, False, True, False, False]))
    assert compile_figure(figure).scene.visuals[0].path_lengths == (2, 2)
    ax.clear()
    ax.plot([0, 1], [np.nan, np.nan])
    with pytest.raises(SemanticImportError, match="finite run"):
        compile_figure(figure)
    ax.clear()
    ax.plot([0, 1], [0, 1])
    ax.plot([], [], "o")  # No vertices at all: Matplotlib paints nothing.
    assert len(compile_figure(figure).scene.visuals) == 1
