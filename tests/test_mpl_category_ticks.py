"""Category mappings, shared guides and fixed tick selections."""

import numpy as np
import pytest

from gsp.protocol import TickSpecKind
from vispy2.mpl_bridge import SemanticImportError, compile_figure

category = pytest.importorskip("matplotlib.category")
Figure = pytest.importorskip("matplotlib.figure").Figure


@pytest.mark.parametrize("dimension", ["x", "y"])
def test_shared_category_ticks_keep_unseen_categories_and_repeated_positions(dimension):
    figure = Figure()
    first, second = figure.subplots(2, **{"share" + dimension: True})
    coords = (["pear", "apple", "pear", "lime"], [3, 5, 2, 4])
    first.plot(*(coords if dimension == "x" else coords[::-1]))
    getattr(second, f"set_{dimension}lim")(1.25, -0.25)
    scene = compile_figure(figure).scene
    guides = [g for g in scene.axis_guides if g.id.endswith(":" + dimension)]
    assert len(guides) == 2
    for guide in guides:
        ticks = guide.tick_spec
        assert ticks.kind is TickSpecKind.EXPLICIT
        assert ticks.explicit_values == (0.0, 1.0, 2.0)
        assert ticks.explicit_labels == ("pear", "apple", "lime")
    for view in scene.views2d:
        assert getattr(view, dimension + "_range") == (1.25, -0.25)
    line = next(v for v in scene.visuals if v.id.startswith("mpl:artist:0"))
    np.testing.assert_array_equal(
        np.asarray(line.positions)[:, "xy".index(dimension)], [0, 1, 0, 2]
    )


@pytest.mark.parametrize("labels", [None, ["Third", "First"]])
def test_category_tick_selection(labels):
    figure = Figure()
    ax = figure.subplots()
    ax.bar(["pear", "apple", "lime"], [1, 3, 2])
    ax.set_xticks(["lime", "pear"], labels=labels)
    scene = compile_figure(figure).scene
    ticks = next(g.tick_spec for g in scene.axis_guides if g.id.endswith(":x"))
    assert ticks.explicit_values == (2.0, 0.0)
    assert ticks.explicit_labels == tuple(labels or ["lime", "pear"])


@pytest.mark.parametrize("override", ["mapping", "formatter", "units", "converter"])
def test_category_override_rejected_before_capture(override, monkeypatch):
    figure = Figure()
    ax = figure.subplots()
    ax.plot(["pear", "apple"], [1, 2])
    axis = ax.xaxis

    def unexpected(*args):
        pytest.fail("overridden behavior ran during capture")

    if override == "mapping":
        axis.set_major_locator(category.StrCategoryLocator({"pear": 2}))
    elif override == "formatter":
        monkeypatch.setattr(axis.get_major_formatter(), "format_ticks", unexpected)
    elif override == "units":
        monkeypatch.setattr(axis.get_units(), "update", unexpected)
    else:
        # The registry shares this converter. Restore the absence of an instance
        # override instead of leaving a bound copy of the class method behind.
        monkeypatch.setitem(vars(axis.get_converter()), "convert", unexpected)
    with pytest.raises(SemanticImportError, match="unit converters|instance-overridden"):
        compile_figure(figure)
