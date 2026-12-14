"""String category axes become explicit native ticks at category positions."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def test_category_bars_and_lines_use_explicit_category_ticks():
    from gsp.protocol import TickSpecKind
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    left, right = figure.subplots(1, 2)
    left.bar(["apple", "banana", "cherry"], [3, 5, 2])
    right.plot([1, 4, 2], ["low", "mid", "high"], marker="o")
    compiled = compile_figure(figure)
    guides = {g.id: g.tick_spec for g in compiled.scene.axis_guides}
    x = guides["mpl:guide:0:x"]
    assert x.kind is TickSpecKind.EXPLICIT
    assert x.explicit_values == (0.0, 1.0, 2.0)
    assert x.explicit_labels == ("apple", "banana", "cherry")
    y = guides["mpl:guide:1:y"]
    assert y.explicit_labels == ("low", "mid", "high")
    # Data stay at the category positions Matplotlib assigned.
    line = [v for v in compiled.scene.visuals if v.id.startswith("mpl:artist:1")][0]
    np.testing.assert_array_equal(np.asarray(line.positions)[:, 1], [0, 1, 2])
    assert sum(d.code == "native-category-ticks" for d in compiled.report) == 2


@pytest.mark.filterwarnings("ignore:FixedFormatter should only be used")
def test_custom_category_and_date_formatting_are_refused():
    import datetime

    from matplotlib.figure import Figure
    from matplotlib.ticker import FixedFormatter
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    ax.bar(["a", "b"], [1, 2])
    ax.xaxis.set_major_formatter(FixedFormatter(["A", "B"]))
    with pytest.raises(Exception, match="unit converters"):
        compile_figure(figure)
    figure = Figure()
    ax = figure.subplots()
    ax.plot([datetime.date(2026, 1, d) for d in (1, 2, 3)], [1, 2, 3])
    scene = compile_figure(figure).scene
    x = next(guide for guide in scene.axis_guides if guide.dimension.value == "x")
    assert x.tick_spec.calendar.formatter.kind == "auto-date"
    ax.xaxis.set_major_formatter(FixedFormatter(["A", "B", "C"]))
    with pytest.raises(Exception, match="unit converters"):
        compile_figure(figure)
