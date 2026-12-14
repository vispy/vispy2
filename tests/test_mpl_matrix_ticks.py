"""Matrix guides (DESIGN-r2): matshow/spy integer ticks (V2) and mirrored marks (V1)."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import AxisSide, TickSpecKind  # noqa: E402

from vispy2.mpl_bridge import axes2  # noqa: E402
from vispy2.mpl_bridge.matrix_ticks import (  # noqa: E402
    MAXN_DIAGNOSTIC,
    MIRROR_DIAGNOSTIC,
    MIRROR_SPINE_UNREPRESENTED,
    is_maxn_profile,
)
from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure  # noqa: E402

MINUS = "−"


def _matshow(build=None, shape=(20, 20), *, draw=True):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(5, 5), dpi=100)
    ax = figure.subplots()
    ax.matshow(np.arange(shape[0] * shape[1], dtype=float).reshape(shape))
    if build is not None:
        build(ax)
    if draw:
        figure.canvas.draw()
    return figure, ax


def _guides(result):
    scene = getattr(result, "scene", result)
    return {g.id.rsplit(":", 1)[-1] if g.id.count(":") == 3 else g.id: g for g in scene.axis_guides}


def _codes(result):
    return {d.code for d in result.report}


def test_matshow_compiles_to_native_integer_ticks_with_mirrored_marks():
    figure, _ = _matshow()
    result = compile_figure(figure)
    guides = _guides(result)
    x, y = guides["x"], guides["y"]
    assert x.side is AxisSide.TOP and y.side is AxisSide.LEFT
    for guide in (x, y):
        assert guide.tick_spec.kind is TickSpecKind.AUTO_MAXN_INTEGER_V1
        assert guide.tick_spec.source_values == (-5.0, 0.0, 5.0, 10.0, 15.0, 20.0)
        assert guide.tick_spec.source_labels == (f"{MINUS}5", "0", "5", "10", "15", "20")
    assert x.mirror_tick_marks and x.mirror_spine_visible
    assert not y.mirror_tick_marks and not y.mirror_spine_visible
    # The bottom spine belongs to the mirror; only the right side gets a frame spine.
    scene = getattr(result, "scene", result)
    assert {g.side for g in scene.axis_guides if g.id.endswith(":spine")} == {AxisSide.RIGHT}
    assert {MAXN_DIAGNOSTIC, MIRROR_DIAGNOSTIC} <= _codes(result)


@pytest.mark.parametrize("image", [True, False], ids=["image-branch", "marker-branch"])
def test_spy_branches_compile(image):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(5, 5), dpi=100)
    ax = figure.subplots()
    data = np.eye(12)
    data[3, 7] = 1.0
    if image:
        ax.spy(data)
    else:
        ax.spy(data, markersize=4)
    figure.canvas.draw()
    guides = _guides(compile_figure(figure))
    assert guides["x"].tick_spec.kind is TickSpecKind.AUTO_MAXN_INTEGER_V1
    assert guides["x"].mirror_tick_marks


def test_profile_is_exact():
    from matplotlib.ticker import AutoLocator, MaxNLocator

    good = MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True)
    assert is_maxn_profile(good)
    for other in (
        MaxNLocator(nbins=8, steps=[1, 2, 5, 10], integer=True),
        MaxNLocator(nbins=9, steps=[1, 2, 2.5, 5, 10], integer=True),
        MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=False),
        MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True, prune="lower"),
        MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True, symmetric=True),
        MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True, min_n_ticks=3),
        AutoLocator(),
    ):
        assert not is_maxn_profile(other)
    shadowed = MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True)
    shadowed.tick_values = lambda vmin, vmax: [0.0]
    assert not is_maxn_profile(shadowed)
    extra = MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True)
    extra.custom = 1
    assert not is_maxn_profile(extra)


def _refused(build, match, **kwargs):
    figure, _ = _matshow(build, **kwargs)
    with pytest.raises(SemanticImportError, match=match):
        compile_figure(figure)


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax: ax.xaxis.get_major_formatter().set_useMathText(True), "math text"),
        (lambda ax: ax.set_xlim(1.0e5, 1.0e5 + 20), "domain"),
        (lambda ax: ax.set_xlim(1000.0, 1000.00001), "narrow"),
        (lambda ax: ax.set_xlim(1000.0, 1001.0), "narrow"),
        (lambda ax: ax.minorticks_on(), "minor"),
    ],
    ids=["mathtext", "outside-domain", "span", "center", "minors"],
)
def test_ticks_outside_the_profile_are_refused(build, match):
    _refused(build, match)


def test_other_locators_keep_their_refusal():
    from matplotlib.ticker import MaxNLocator

    _refused(
        lambda ax: ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True)),
        "unsupported locator or formatter|both",
    )


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (lambda ax: ax.tick_params(axis="x", labelbottom=True), "labels on both sides"),
        (
            lambda ax: [t.tick2line.set_color("red") for t in ax.xaxis.get_major_ticks()],
            "differ in style",
        ),
        (
            lambda ax: [t.tick1line.set_markersize(9) for t in ax.xaxis.get_major_ticks()],
            "differ in style",
        ),
        (
            lambda ax: ax.xaxis.get_major_ticks()[2].tick1line.set_visible(False),
            "only some ticks",
        ),
        (
            lambda ax: ax.spines["bottom"].set_color("red"),
            MIRROR_SPINE_UNREPRESENTED,
        ),
        (
            lambda ax: ax.spines["top"].set_visible(False),
            MIRROR_SPINE_UNREPRESENTED,
        ),
        (lambda ax: ax.spines["bottom"].set_bounds(0, 5), "bounded|spine bounds"),
        (lambda ax: ax.spines["bottom"].set_position(("outward", 5)), "moved|spine position"),
    ],
    ids=[
        "labels-both",
        "mark-colour",
        "mark-size",
        "mixed-mask",
        "spine-colour",
        "primary-spine-hidden",
        "spine-bounds",
        "spine-moved",
    ],
)
def test_mirror_outside_the_contract_is_refused(build, match):
    _refused(build, match)


def test_mark_path_effects_are_refused():
    from matplotlib import patheffects

    def build(ax):
        for tick in ax.xaxis.get_major_ticks():
            tick.tick2line.set_path_effects([patheffects.withStroke(linewidth=3)])

    _refused(build, "custom tick mark")


def test_hidden_opposite_spine_needs_no_mirror_spine():
    figure, _ = _matshow(lambda ax: ax.spines["bottom"].set_visible(False))
    x = _guides(compile_figure(figure))["x"]
    assert x.mirror_tick_marks and not x.mirror_spine_visible


def test_inward_and_inout_marks_mirror():
    for direction in ("in", "inout"):
        figure, _ = _matshow(lambda ax: ax.tick_params(axis="x", direction=direction))
        assert _guides(compile_figure(figure))["x"].mirror_tick_marks


def test_two_sided_auto_ticks_keep_the_side_refusal():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(5, 4), dpi=100)
    ax = figure.subplots()
    ax.plot([0, 1], [0, 1])
    ax.tick_params(top=True)
    figure.canvas.draw()
    with pytest.raises(SemanticImportError) as info:
        compile_figure(figure)
    assert getattr(info.value, "code", None) == axes2.SIDE_MIXED


def test_twin_host_with_mirror_is_refused():
    _refused(lambda ax: ax.twinx(), "single plain host|both|twin|SIDE")
