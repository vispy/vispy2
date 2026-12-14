"""ARCH-AXES-2 stage 6: twin axes, axis sides and secondary-axis converters (CPU tests)."""

from __future__ import annotations

import importlib.util
import math

import numpy as np
import pytest

pytest.importorskip("matplotlib")

import gsp.protocol  # noqa: E402
from gsp.protocol import (  # noqa: E402
    AxisDimension,
    AxisSide,
    TickSpecKind,
    navigate_axis_domains,
    scene_uses_axes2,
)

from vispy2.mpl_bridge import axes2  # noqa: E402
from vispy2.mpl_bridge.extraction import LINEAR_SCALE, AxisScaleSnapshot  # noqa: E402
from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure  # noqa: E402

LOG = AxisScaleSnapshot("log", 10.0, "clip")
X = np.linspace(0.5, 10.0, 60)


def _figure(**kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100, **kwargs)
    return figure, figure.subplots()


def _refused(figure, code):
    with pytest.raises(SemanticImportError) as info:
        compile_figure(figure)
    assert getattr(info.value, "code", None) == code, str(info.value)
    assert str(info.value).startswith(code)
    return info.value


def _guide(scene, suffix):
    return next(g for g in scene.axis_guides if g.id.endswith(suffix))


def _attachment(scene, visual_id):
    return next(a for a in scene.attachments if a.visual_id == visual_id)


# ---------------------------------------------------------------------------------------------
# Twin grouping: one View2D, one AxisDomain, source coordinates unchanged
# ---------------------------------------------------------------------------------------------


def test_twinx_becomes_an_axis_domain_of_the_host_view_with_unmapped_data():
    figure, ax = _figure()
    ax.plot(X, np.exp(X), color="tab:red")
    ax.set_ylabel("exp")
    twin = ax.twinx()
    y2 = np.sin(X)
    twin.plot(X, y2, color="tab:blue")
    twin.set_ylabel("sin")
    scene = compile_figure(figure).scene
    (view,) = scene.views2d
    (domain,) = scene.axis_domains
    assert (domain.view_id, domain.dimension) == (view.id, AxisDimension.Y)
    assert domain.range == pytest.approx(twin.get_ylim(), rel=0, abs=0)
    assert view.y_range == pytest.approx(ax.get_ylim(), rel=0, abs=0)
    assert len(scene.panels) == 1
    host, bound = _attachment(scene, "mpl:artist:0:0"), _attachment(scene, "mpl:artist:1:0")
    assert (host.x_domain_id, host.y_domain_id) == (None, None)
    assert (bound.view_id, bound.x_domain_id, bound.y_domain_id) == (view.id, None, domain.id)
    # The twin line keeps its own DATA units: never pre-mapped onto the host range.
    line = next(v for v in scene.visuals if v.id == "mpl:artist:1:0")
    np.testing.assert_array_equal(np.asarray(line.positions)[:, 1], y2)
    guide = _guide(scene, ":1:y")
    assert (guide.side, guide.domain_id, guide.label_text) == (AxisSide.RIGHT, domain.id, "sin")
    assert _guide(scene, ":0:y").side is AxisSide.LEFT
    assert not any(g.id.endswith(":1:x") for g in scene.axis_guides)  # host draws shared x
    assert scene_uses_axes2(scene)


def test_twiny_and_twinx_bind_one_domain_per_dimension():
    figure, ax = _figure()
    ax.plot(X, X)
    ax.twinx().plot(X, -X)
    ax.twiny().plot(1000.0 + X, X)
    scene = compile_figure(figure).scene
    domains = {d.dimension: d for d in scene.axis_domains}
    assert set(domains) == {AxisDimension.X, AxisDimension.Y}
    assert _attachment(scene, "mpl:artist:2:0").x_domain_id == domains[AxisDimension.X].id
    assert _guide(scene, ":2:x").side is AxisSide.TOP
    assert _guide(scene, ":1:y").side is AxisSide.RIGHT


def test_log_twin_keeps_its_scale_and_log_ticks():
    figure, ax = _figure()
    ax.plot(X, X)
    twin = ax.twinx()
    twin.set_yscale("log")
    twin.plot(X, 10.0**X)
    twin.minorticks_off()
    scene = compile_figure(figure).scene
    (domain,) = scene.axis_domains
    assert domain.scale.kind.value == "log"
    assert _guide(scene, ":1:y").tick_spec.kind is TickSpecKind.AUTO_LOG_V1


def test_twin_data_text_binds_its_domain_in_its_own_units():
    figure, ax = _figure()
    ax.plot(X, X)
    twin = ax.twinx()
    twin.plot(X, 100.0 * X)
    twin.text(5.0, 500.0, "peak")
    scene = compile_figure(figure).scene
    text = next(v for v in scene.visuals if v.id == "mpl:artist:1:1")
    assert tuple(np.asarray(text.positions)[0]) == (5.0, 500.0)
    assert _attachment(scene, text.id).y_domain_id == scene.axis_domains[0].id


def test_plain_figures_do_not_use_axes2():
    figure, ax = _figure()
    ax.plot(X, X)
    scene = compile_figure(figure).scene
    assert scene.axis_domains == () and not scene_uses_axes2(scene)


# ---------------------------------------------------------------------------------------------
# Draw order and the background patch
# ---------------------------------------------------------------------------------------------


def _z(scene):
    return {a.visual_id: a.z_order for a in scene.attachments}


def test_draw_order_is_axes_zorder_then_insertion_then_artist_order():
    figure, ax = _figure()
    twin = ax.twinx()
    twin.fill_between(X, 0, np.cos(X) + 1, facecolor="C1")  # artist:1:0
    twin.plot(X, np.cos(X) + 1, color="C1")  # artist:1:1
    ax.scatter(X[::8], np.sin(X[::8]), zorder=3)  # artist:0:0
    ax.plot(X, np.sin(X))  # artist:0:1
    z = _z(compile_figure(figure).scene)
    # Equal axes zorder: the host (inserted first) paints below its twin.
    assert z["mpl:artist:0:1"] < z["mpl:artist:0:0"] < z["mpl:artist:1:0"] < z["mpl:artist:1:1"]


def test_delta_zorder_puts_the_twin_below_the_host():
    figure, ax = _figure()
    twin = ax.twinx(delta_zorder=-1)
    twin.fill_between(X, 0, np.cos(X) + 1, facecolor="C1")
    twin.plot(X, np.cos(X) + 1, color="C1")
    ax.scatter(X[::8], np.sin(X[::8]), zorder=3)
    ax.plot(X, np.sin(X))
    z = _z(compile_figure(figure).scene)
    assert sorted(z, key=z.get) == [
        "mpl:artist:1:0",
        "mpl:artist:1:1",
        "mpl:artist:0:1",
        "mpl:artist:0:0",
    ]
    assert sorted(z.values()) == [0, 1, 2, 3]


def test_host_zorder_above_the_twin_reorders_the_group():
    figure, ax = _figure()
    twin = ax.twinx()
    ax.plot(X, X)
    twin.plot(X, -X)
    ax.set_zorder(2)
    twin.patch.set_visible(False)
    ax.patch.set_visible(False)
    z = _z(compile_figure(figure).scene)
    assert z["mpl:artist:1:0"] < z["mpl:artist:0:0"]


def test_only_the_bottom_axes_patch_becomes_the_face():
    figure, ax = _figure()
    twin = ax.twinx(delta_zorder=-1)
    twin.set_facecolor("#ffeedd")
    ax.set_facecolor("#ddeeff")  # Hidden by Matplotlib: the twin is the bottom-most axes.
    ax.plot(X, X)
    twin.plot(X, -X)
    scene = compile_figure(figure).scene
    from matplotlib.colors import to_rgba

    assert len(scene.views2d) == 1
    assert scene.views2d[0].plot_background_rgba == pytest.approx(to_rgba("#ffeedd"))
    assert not any(v.id.startswith("mpl:face:") for v in scene.visuals)


def test_an_upper_visible_twin_patch_is_refused():
    figure, ax = _figure()
    twin = ax.twinx()
    ax.plot(X, X)
    twin.patch.set_visible(True)
    _refused(figure, axes2.TWIN_PATCH)


def test_twin_data_above_host_text_is_refused():
    figure, ax = _figure()
    ax.plot(X, X)
    ax.text(1.0, 1.0, "host note")
    ax.twinx().plot(X, -X)
    with pytest.raises(SemanticImportError, match="painted above axes text"):
        compile_figure(figure)


# ---------------------------------------------------------------------------------------------
# Sides
# ---------------------------------------------------------------------------------------------


def test_tick_right_and_tick_top_move_the_primary_guides():
    figure, ax = _figure()
    ax.plot(X, X)
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")
    ax.set_ylabel("right")
    ax.xaxis.tick_top()
    ax.xaxis.set_label_position("top")
    scene = compile_figure(figure).scene
    x, y = _guide(scene, ":0:x"), _guide(scene, ":0:y")
    assert (x.side, y.side) == (AxisSide.TOP, AxisSide.RIGHT)
    assert x.tick_marks_visible and y.tick_labels_visible and y.domain_id is None
    assert scene.axis_domains == ()


def test_tick_label_style_is_read_from_the_drawn_side():
    figure, ax = _figure()
    ax.plot(X, X)
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")
    ax.tick_params(axis="y", length=9.0, labelsize=13.0)
    style = _guide(compile_figure(figure).scene, ":0:y").style
    assert style.tick_length_px == pytest.approx(9.0 * 100 / 72)
    assert style.tick_label_font_size_px == pytest.approx(13.0 * 100 / 72)


@pytest.mark.parametrize(
    "build, code",
    [
        (
            lambda ax: (ax.set_yscale("log"), ax.yaxis.tick_right(), ax.set_ylabel("y")),
            axes2.SIDE_MIXED,
        ),
        (lambda ax: ax.tick_params(right=True), axes2.SIDE_MIXED),
        (lambda ax: ax.twinx().yaxis.tick_left(), axes2.SIDE_DUPLICATE),
        (lambda ax: ax.secondary_xaxis("bottom"), axes2.SIDE_DUPLICATE),
        (lambda ax: ax.twinx().xaxis.set_visible(True), axes2.TWIN_DECORATION),
    ],
    ids=[
        "label-other-side-log",
        "both-sides",
        "twin-on-primary-side",
        "secondary-on-primary-side",
        "twin-shared-axis-shown",
    ],
)
def test_side_refusals(build, code):
    figure, ax = _figure()
    ax.plot(X, X)
    build(ax)
    _refused(figure, code)


# ---------------------------------------------------------------------------------------------
# Converter recognition (section D) and its outcome record
# ---------------------------------------------------------------------------------------------


def _one_over(x):
    x = np.array(x, float)
    near = np.isclose(x, 0)
    x[near] = np.inf
    x[~near] = 1 / x[~near]
    return x


RECOGNISED = [
    ("deg-rad", np.deg2rad, np.rad2deg, (0.0, 360.0), LINEAR_SCALE, "affine", 1),
    ("one-over", _one_over, _one_over, (0.5, 4.0), LINEAR_SCALE, "reciprocal", 1),
    ("one-over-log", _one_over, _one_over, (0.02, 1.0), LOG, "reciprocal", 1),
    (
        "c-to-f",
        lambda c: c * 1.8 + 32,
        lambda f: (f - 32) / 1.8,
        (-5.0, 20.0),
        LINEAR_SCALE,
        "affine",
        1,
    ),
    (
        "day-of-year",
        lambda d: d - 17532.0,
        lambda y: y + 17532.0,
        (17532.0, 17592.0),
        LINEAR_SCALE,
        "affine",
        1,
    ),
    ("log10", np.log10, lambda y: 10.0**y, (1.0, 1000.0), LOG, "log10 then affine", 1),
    ("exp10", lambda x: 10.0**x, np.log10, (0.0, 3.0), LINEAR_SCALE, "affine then exp10", 1),
    (
        "decibel",
        lambda x: 20 * np.log10(x),
        lambda y: 10 ** (y / 20),
        (1e-3, 1e3),
        LOG,
        "log10 then affine",
        2,
    ),
    (
        "shifted-pole",
        lambda x: 2 + 3 / (x - 1),
        lambda y: 1 + 3 / (y - 2),
        (2.0, 5.0),
        LINEAR_SCALE,
        "affine, reciprocal, affine",
        3,
    ),
    (
        "offset-1e9",
        lambda x: 2.5 * x + 1e9,
        lambda y: (y - 1e9) / 2.5,
        (1e9, 1e9 + 10.0),
        LINEAR_SCALE,
        "affine",
        1,
    ),
    (
        "tiny-range",
        lambda x: -4.0 * x,
        lambda y: y / -4.0,
        (1e-12, 3e-12),
        LINEAR_SCALE,
        "affine",
        1,
    ),
    (
        "huge-values",
        lambda x: x / 1e12,
        lambda y: y * 1e12,
        (1e14, 5e15),
        LINEAR_SCALE,
        "affine",
        1,
    ),
    ("reversed-limits", np.deg2rad, np.rad2deg, (360.0, 0.0), LINEAR_SCALE, "affine", 1),
    # The widened sampling window crosses the log zero boundary: samples <= 0 are dropped.
    (
        "log10-zero-boundary",
        lambda x: np.log10(x),
        lambda y: 10.0**y,
        (0.5, 10.0),
        LINEAR_SCALE,
        "log10 then affine",
        1,
    ),
]


@pytest.mark.parametrize(
    "f, g, limits, scale, candidate, steps",
    [case[1:] for case in RECOGNISED],
    ids=[case[0] for case in RECOGNISED],
)
def test_registry_converters_are_recognised_with_both_tolerances(
    f, g, limits, scale, candidate, steps
):
    record = axes2.recognise_converter(f, g, limits, scale)
    assert record.recognised, record.tried
    assert (record.candidate, len(record.converter.steps)) == (candidate, steps)
    assert record.max_forward_error <= axes2.TOLERANCE
    assert record.max_inverse_error <= axes2.TOLERANCE
    assert record.samples_kept >= 3 and record.chain in record.message()
    # The GSP converter is f on the whole visible range (float64 oracle, 1001 points).
    lo, hi = (min(limits), max(limits))
    if scale.linear:
        xs = np.linspace(lo, hi, 1001)
    else:
        xs = np.logspace(math.log10(lo), math.log10(hi), 1001)
    expected = np.asarray(f(xs), dtype=np.float64)
    got = record.converter.forward(xs)
    np.testing.assert_allclose(got, expected, rtol=1e-9, atol=1e-9)
    np.testing.assert_allclose(record.converter.inverse(got), xs, rtol=1e-9, atol=1e-12)


def test_reciprocal_across_zero_is_recognised_on_its_defined_branches():
    # ARCH-AXES-2 section I and native AX2-04: the guide keeps its valid parts on each side of
    # the pole; recognition checks monotonicity per defined branch, never across the pole.
    record = axes2.recognise_converter(_one_over, _one_over, (-2.0, 3.0), LINEAR_SCALE)
    assert record.recognised and record.candidate == "reciprocal" and record.branches == 2
    assert "2 separate intervals" in record.message() and "AX2-04" in record.message()
    shifted = axes2.recognise_converter(
        lambda x: 2 + 3 / (x - 1), lambda y: 1 + 3 / (y - 2), (-1.0, 4.0), LINEAR_SCALE
    )
    assert shifted.recognised and shifted.branches == 2
    assert (
        axes2.recognise_converter(np.deg2rad, np.rad2deg, (-1.0, 1.0), LINEAR_SCALE).branches == 1
    )


# Matplotlib itself warns while ticking its own source secondary axis across the pole.
@pytest.mark.filterwarnings("ignore:One of rtol or atol is not valid:RuntimeWarning")
def test_secondary_axis_across_a_pole_keeps_its_guide_and_source():
    figure, ax = _figure()
    x = np.linspace(-2.0, 3.0, 50)
    ax.plot(x, x)
    sec = ax.secondary_xaxis("top", functions=(_one_over, _one_over))
    sec.set_xlabel("1/x")
    limits = ax.get_xlim()
    compiled = compile_figure(figure)
    guide = _guide(compiled.scene, ":secondary:0")
    assert guide.converter.to_dict()["steps"] == [{"kind": "reciprocal", "params": [1.0]}]
    assert (guide.side, guide.label_text, guide.visible) == (AxisSide.TOP, "1/x", True)
    (record,) = [d for d in compiled.report if d.code == axes2.CONVERTER_RECOGNISED]
    assert "2 separate intervals" in record.message
    assert compiled.scene.views2d[0].x_range == pytest.approx(limits, rel=0, abs=0)


def _x1n_interp():
    x1n = np.linspace(0, 20, 201)
    return (lambda x: np.interp(x, x1n, x1n**2)), (lambda x: np.interp(x, x1n**2, x1n))


def _raises(x):
    raise RuntimeError("no")


UNRECOGNISED = [
    ("np-interp", *_x1n_interp(), (2.0, 11.0)),
    ("square", lambda x: x**2, np.sqrt, (1.0, 3.0)),
    ("near-affine", lambda x: 2 * x + 1 + 1e-6 * np.sin(x), lambda y: (y - 1) / 2, (0.0, 10.0)),
    ("wrong-inverse", np.deg2rad, np.deg2rad, (0.0, 360.0)),
    ("raises", _raises, _raises, (0.0, 1.0)),
    ("all-nan", lambda x: np.full_like(x, np.nan), lambda y: y, (0.0, 1.0)),
]


@pytest.mark.parametrize(
    "f, g, limits", [case[1:] for case in UNRECOGNISED], ids=[case[0] for case in UNRECOGNISED]
)
def test_other_functions_are_not_guessed(f, g, limits):
    record = axes2.recognise_converter(f, g, limits, LINEAR_SCALE)
    assert not record.recognised and record.converter is None
    assert "X5" in record.message() and record.tried


def test_recognition_samples_257_points_over_four_times_the_view():
    seen = []

    def forward(x):
        seen.append(np.array(x))
        return 2.0 * np.asarray(x)

    axes2.recognise_converter(forward, lambda y: np.asarray(y) / 2.0, (10.0, 20.0), LINEAR_SCALE)
    first = seen[0]
    assert first.size == 257
    assert (first.min(), first.max()) == pytest.approx((-5.0, 35.0))


# ---------------------------------------------------------------------------------------------
# Secondary axes in figures
# ---------------------------------------------------------------------------------------------


def test_secondary_xaxis_becomes_a_converter_guide_with_an_outcome_record():
    figure, ax = _figure()
    ax.plot(np.arange(360.0), np.sin(np.arange(360.0) / 57))
    sec = ax.secondary_xaxis("top", functions=(np.deg2rad, np.rad2deg))
    sec.set_xlabel("angle [rad]")
    compiled = compile_figure(figure)
    guide = _guide(compiled.scene, ":secondary:0")
    assert (guide.side, guide.domain_id, guide.label_text) == (AxisSide.TOP, None, "angle [rad]")
    assert guide.converter.to_dict()["steps"] == [
        {"kind": "affine", "params": [math.pi / 180.0, 0.0]}
    ]
    assert guide.tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0 and not guide.grid_visible
    (record,) = [d for d in compiled.report if d.code == axes2.CONVERTER_RECOGNISED]
    assert record.source_id == guide.id and "affine(0.0174532925199, 0)" in record.message
    assert compiled.scene.axis_domains == ()


def test_secondary_yaxis_with_fixed_ticks_keeps_them_in_secondary_units():
    figure, ax = _figure()
    ax.plot(X, X)
    sec = ax.secondary_yaxis("right", functions=(lambda c: c * 1.8 + 32, lambda f: (f - 32) / 1.8))
    sec.set_yticks([35.0, 40.0, 45.0])
    guide = _guide(compile_figure(figure).scene, ":secondary:0")
    assert guide.side is AxisSide.RIGHT
    assert guide.tick_spec.kind is TickSpecKind.EXPLICIT
    assert guide.tick_spec.explicit_values == (35.0, 40.0, 45.0)


@pytest.mark.parametrize(
    "build, code",
    [
        (lambda ax: ax.secondary_xaxis(0, transform=ax.transData), axes2.SECONDARY_LOCATION),
        (
            lambda ax: ax.secondary_yaxis(1.2, functions=(np.negative, np.negative)),
            axes2.SECONDARY_LOCATION,
        ),
        (
            # Matplotlib's log secondary draws minor ticks; converter guides carry none.
            lambda ax: (
                ax.set_xscale("log"),
                ax.secondary_xaxis("top", functions=(_one_over, _one_over)),
            ),
            axes2.EXTRA_MINOR,
        ),
        (
            lambda ax: (
                ax.set_xscale("symlog"),
                ax.secondary_xaxis("top", functions=(lambda v: 2 * v, lambda v: v / 2)),
            ),
            axes2.SECONDARY_PARENT_SCALE,
        ),
        (
            lambda ax: (
                ax.set_xscale("log"),
                ax.secondary_xaxis("top", functions=(np.negative, np.negative)).minorticks_off(),
            ),
            axes2.SECONDARY_PARENT_SCALE,
        ),
        (
            lambda ax: (
                ax.set_xscale("log"),
                sec := ax.secondary_xaxis("top", functions=(_one_over, _one_over)),
                sec.minorticks_off(),
                sec.xaxis.get_major_locator().set_params(subs=(1.0, 2.0)),
            ),
            axes2.SECONDARY_TICKS,
        ),
        (lambda ax: ax.twinx().secondary_yaxis("left"), axes2.SECONDARY_PARENT),
        (lambda ax: (ax.twinx().plot(X, X), ax.secondary_yaxis("right")), axes2.TWIN_COUNT),
        (lambda ax: ax.secondary_xaxis("top").xaxis.grid(True), axes2.EXTRA_GRID),
        (lambda ax: ax.secondary_xaxis("top").minorticks_on(), axes2.EXTRA_MINOR),
    ],
    ids=[
        "location-transform",
        "location-float",
        "log-parent-minor",
        "symlog-parent",
        "log-parent-negative-range",
        "log-parent-custom-locator",
        "twin-parent",
        "twin-plus-secondary",
        "secondary-grid",
        "secondary-minor",
    ],
)
def test_secondary_refusals(build, code):
    figure, ax = _figure()
    ax.plot(X, X)
    build(ax)
    _refused(figure, code)


def test_secondary_over_a_log_parent_takes_automatic_decades():
    """secondary_axis#fig02 with minorticks_off (GSP e92c4c0 / native AX2-02)."""
    from gsp.protocol import ConverterStepKind

    figure, ax = _figure()
    f = np.arange(0.02, 1, 0.02)
    ax.loglog(f, f**2)
    sec = ax.secondary_xaxis("top", functions=(_one_over, _one_over))
    sec.minorticks_off()
    sec.set_xlabel("period [s]")
    scene = compile_figure(figure).scene
    guide = _guide(scene, "secondary:0")
    assert (
        guide.tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0 and guide.tick_spec.minor is None
    )
    assert [s.kind for s in guide.converter.steps] == [ConverterStepKind.RECIPROCAL]
    assert guide.label_text == "period [s]" and guide.side is AxisSide.TOP


@pytest.mark.skipif(
    importlib.util.find_spec("gsp_matplotlib") is None, reason="gsp-matplotlib not installed"
)
@pytest.mark.skipif(
    not hasattr(gsp.protocol, "secondary_guide_tick_piece"),
    reason="needs the GSP reference that ticks secondary guides over log parents",
)
def test_reference_secondary_over_a_log_parent_ticks_matplotlibs_decades():
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession

    figure, ax = _figure()
    f = np.arange(0.02, 1, 0.02)
    ax.loglog(f, f**2)
    sec = ax.secondary_xaxis("top", functions=(_one_over, _one_over))
    sec.minorticks_off()
    figure.draw_without_rendering()
    lo, hi = sorted(sec.get_xlim())
    expected = [t for t in sec.get_xticks() if lo <= t <= hi]
    session = MatplotlibSession(request=SessionRequest())
    try:
        drawn = session.render(compile_figure(figure).scene).figure
        drawn.canvas.draw()
        host = drawn.axes[0]
        top = {c.get_gid(): c for c in host.child_axes}["mpl:guide:0:secondary:0:secondary-axis"]
        rlo, rhi = sorted(top.get_xlim())
        got = [t for t in top.get_xticks() if rlo <= t <= rhi]
    finally:
        session.close()
    assert got == pytest.approx(expected) and len(expected) >= 2


# ---------------------------------------------------------------------------------------------
# Twin refusals
# ---------------------------------------------------------------------------------------------


def _three_y(ax):
    ax.twinx().plot(X, -X)
    ax.twinx().plot(X, 2 * X)


def _linked_twin(ax):
    other = ax.figure.add_axes((0.7, 0.7, 0.2, 0.2))
    twin = ax.twinx()
    twin.sharey(other)


def _anchored_twin(ax):
    twin = ax.twinx()
    twin.plot(X, -X)
    twin.set_box_aspect(0.5)
    twin.set_anchor("N")


def _offset_spine(ax):
    twin = ax.twinx()
    twin.plot(X, -X)
    twin.spines.right.set_position(("axes", 1.2))


@pytest.mark.parametrize(
    "build, code",
    [
        (_three_y, axes2.TWIN_COUNT),
        (_linked_twin, axes2.TWIN_LINK),
        (_offset_spine, axes2.SPINE_OFFSET),
        (_anchored_twin, axes2.TWIN_POSITION),
        (lambda ax: (ax.set_aspect("equal"), ax.twinx()), axes2.TWIN_ASPECT),
        (lambda ax: (t := ax.twinx(), t.set_yscale("log"), t.plot(X, X)), axes2.EXTRA_MINOR),
        (lambda ax: ax.twinx().set_title("twin"), axes2.TWIN_DECORATION),
    ],
    ids=[
        "three-y-axes",
        "twin-linked",
        "offset-spine",
        "twin-own-anchor",
        "equal-aspect",
        "log-twin-minor",
        "twin-title",
    ],
)
def test_twin_refusals(build, code):
    figure, ax = _figure()
    ax.plot(X, X + 1)
    build(ax)
    _refused(figure, code)


def test_parasite_axes_are_refused_by_name():
    from matplotlib.figure import Figure
    from mpl_toolkits.axes_grid1 import host_subplot

    figure = Figure()
    host = host_subplot(111, figure=figure)
    host.plot(X, X)
    host.twinx().plot(X, -X)
    _refused(figure, axes2.PARASITE)


# ---------------------------------------------------------------------------------------------
# Layout: shared grids, aligned columns
# ---------------------------------------------------------------------------------------------


def test_twin_in_a_shared_x_column_keeps_one_link_between_the_two_views():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    top, bottom = figure.subplots(2, 1, sharex=True)
    top.plot(X, X)
    bottom.plot(X, -X)
    top.twinx().plot(X, np.sin(X))
    scene = compile_figure(figure).scene
    (link,) = scene.view2d_links
    assert set(link.view_ids) == {v.id for v in scene.views2d} and len(link.view_ids) == 2
    assert len(scene.panels) == 2 and len(scene.axis_domains) == 1


def test_aligned_grid_with_one_twin_keeps_four_panels():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(8, 6), dpi=100)
    axs = figure.subplots(2, 2)
    for ax in axs.flat:
        ax.plot(X, X)
    axs[0, 1].twinx().plot(X, np.sin(X))
    scene = compile_figure(figure).scene
    assert len(scene.panels) == 4 and len(scene.axis_domains) == 1
    (grid,) = scene.panel_layout.aligned_grids
    assert (grid.rows, grid.cols) == (2, 2)


# ---------------------------------------------------------------------------------------------
# Navigation (F6) against Matplotlib's own pan and zoom
# ---------------------------------------------------------------------------------------------


def _pan_both(axes, start, stop, button):
    for one in axes:
        one.start_pan(start[0], start[1], button)
        one.drag_pan(button, None, stop[0], stop[1])
        one.end_pan()


@pytest.mark.parametrize("twin_scale", ["linear", "log"])
@pytest.mark.parametrize("button", [1, 3], ids=["pan", "zoom"])
def test_twin_domain_follows_matplotlib_toolbar_navigation(twin_scale, button):
    figure, ax = _figure()
    ax.plot(X, X)
    twin = ax.twinx()
    twin.set_yscale(twin_scale)
    twin.plot(X, 10.0 ** (X / 3.0))
    twin.minorticks_off()
    figure.draw_without_rendering()
    scene = compile_figure(figure).scene
    (before,) = scene.views2d
    start = ax.transData.transform((4.0, 5.0))
    stop = start + np.array([37.0, -23.0])
    _pan_both((ax, twin), start, stop, button)
    from dataclasses import replace

    after = replace(before, x_range=ax.get_xlim(), y_range=ax.get_ylim())
    (moved,) = navigate_axis_domains(before, after, scene.axis_domains)
    np.testing.assert_allclose(moved.range, twin.get_ylim(), rtol=1e-12, atol=0)


# ---------------------------------------------------------------------------------------------
# Source immutability
# ---------------------------------------------------------------------------------------------


def test_compile_leaves_twins_and_secondaries_unchanged():
    figure, ax = _figure()
    ax.plot(X, X)
    twin = ax.twinx(delta_zorder=-1)
    y = np.cos(X)
    line = twin.plot(X, y)[0]
    sec = ax.secondary_xaxis("top", functions=(np.deg2rad, np.rad2deg))
    functions = sec._functions
    state = [
        (a.get_xlim(), a.get_ylim(), a.get_zorder(), a.patch.get_visible(), a.get_position().bounds)
        for a in (ax, twin)
    ]
    data = line.get_ydata().copy()
    compile_figure(figure)
    assert state == [
        (a.get_xlim(), a.get_ylim(), a.get_zorder(), a.patch.get_visible(), a.get_position().bounds)
        for a in (ax, twin)
    ]
    assert sec._functions is functions
    np.testing.assert_array_equal(line.get_ydata(), data)
    np.testing.assert_array_equal(y, np.cos(X))


# ---------------------------------------------------------------------------------------------
# Native negotiation (F7) and authored updates
# ---------------------------------------------------------------------------------------------


class _Host:
    def __init__(self, advertised):
        from types import SimpleNamespace

        layout = SimpleNamespace(view2d_axes=tuple(advertised))
        self.capabilities = SimpleNamespace(layout_capability=layout)


def _twin_scene():
    figure, ax = _figure()
    ax.plot(X, X)
    ax.twinx().plot(X, -X)
    return compile_figure(figure).scene


def test_sessions_without_axes2_capabilities_refuse_by_gsp_code():
    from gsp.protocol import AXES2_CAPABILITIES

    scene = _twin_scene()
    with pytest.raises(SemanticImportError) as info:
        axes2.require_axes2_capabilities(_Host(()), scene)
    assert info.value.code == axes2.CAPABILITY_MISSING
    assert "GSP_VIEW2D_MULTI_AXIS_NOT_SUPPORTED" in str(info.value)
    assert "GSP_GUIDE_AXIS_SIDE_NOT_SUPPORTED" in str(info.value)
    axes2.require_axes2_capabilities(_Host(AXES2_CAPABILITIES), scene)


def test_authored_twin_changes_after_show_are_refused_and_navigation_moves_domains():
    from dataclasses import replace

    scene = _twin_scene()
    (domain,) = scene.axis_domains
    changed = replace(scene, axis_domains=(replace(domain, range=(0.0, 1.0)),))
    with pytest.raises(SemanticImportError) as info:
        axes2.refuse_axes2_update(scene, changed)
    assert info.value.code == axes2.UPDATE_UNSUPPORTED
    axes2.refuse_axes2_update(scene, scene)
    (view,) = scene.views2d
    lo, hi = view.y_range
    live = replace(view, y_range=(lo + 0.5 * (hi - lo), hi + 0.5 * (hi - lo)))
    (moved,) = axes2.navigated_domains((view,), (live,), scene.axis_domains)
    a, b = domain.range
    assert moved.range == pytest.approx((a + 0.5 * (b - a), b + 0.5 * (b - a)), rel=1e-12)


# ---------------------------------------------------------------------------------------------
# GSP Matplotlib reference against the original figure
# ---------------------------------------------------------------------------------------------


def _axes_fraction_of_line(ax, line):
    xy = line.get_xydata()
    return ax.transAxes.inverted().transform(line.get_transform().transform(xy))


def test_reference_adapter_draws_twin_data_where_matplotlib_draws_it():
    from matplotlib.figure import Figure

    gsp_matplotlib = pytest.importorskip("gsp_matplotlib.session")
    from gsp.backends import SessionRequest

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.plot(X, np.exp(X / 3.0))
    twin = ax.twinx()
    twin.set_yscale("log")
    twin.minorticks_off()
    source = twin.plot(X, 1.0 + X**2)[0]
    sec = ax.secondary_xaxis("top", functions=(lambda v: 60.0 * v, lambda v: v / 60.0))
    figure.draw_without_rendering()
    expected = _axes_fraction_of_line(twin, source)
    scene = compile_figure(figure).scene
    session = gsp_matplotlib.MatplotlibSession(request=SessionRequest())
    try:
        result = session.render(scene)
        result.figure.canvas.draw()
        host = result.figure.axes[0]
        drawn = next(a for a in host.get_children() if a.get_gid() == "mpl:artist:1:0")
        vertices = drawn.get_path().vertices
        got = host.transAxes.inverted().transform(drawn.get_transform().transform(vertices))
        # The reference draws the twin path in the host axes: compare in plot-box fractions.
        np.testing.assert_allclose(got[: len(expected)], expected, atol=1e-9)
        # Both extra guides are realized as secondary axes keyed by the GSP guide id.
        by_gid = {c.get_gid(): c for c in host.child_axes}
        top = by_gid["mpl:guide:0:secondary:0:secondary-axis"]
        right = by_gid["mpl:guide:1:y:secondary-axis"]
        np.testing.assert_allclose(top.get_xlim(), sec.get_xlim(), rtol=1e-12)
        np.testing.assert_allclose(right.get_ylim(), twin.get_ylim(), rtol=1e-12)
        lo, hi = twin.get_ylim()
        visible = [[t for t in a.get_yticks() if lo <= t <= hi] for a in (right, twin)]
        assert visible[0] == pytest.approx(visible[1]) and len(visible[0]) == 2
    finally:
        session.close()


@pytest.mark.parametrize("side", ["top", "right", "bottom", "left"])
def test_split_axis_label_uses_a_tickless_identity_guide(side):
    from gsp.protocol import AxisConverter, ConverterStep, TickSpecKind

    figure, ax = _figure()
    ax.plot(X, X)
    horizontal = side in ("top", "bottom")
    axis = ax.xaxis if horizontal else ax.yaxis
    if side == "bottom":
        axis.tick_top()
    if side == "left":
        axis.tick_right()
    axis.set_label_position(side)
    axis.set_label_text("Measure", color="red", size=14)
    ax.spines[side].set_linewidth(2.0)
    axis.grid(True)
    axis.set_inverted(True)
    compiled = compile_figure(figure)
    guides = [g for g in compiled.scene.axis_guides if g.dimension.value == axis.axis_name]
    primary, extra = guides
    assert primary.label_text is None and primary.converter is None
    assert primary.tick_marks_visible and primary.tick_labels_visible and primary.grid_visible
    assert extra.label_text == "Measure" and extra.side.value == side
    assert extra.view_id == primary.view_id and extra.side != primary.side
    assert extra.converter == AxisConverter((ConverterStep.affine(1.0),))
    assert extra.tick_spec.kind is TickSpecKind.NONE
    assert not (extra.tick_marks_visible or extra.tick_labels_visible or extra.grid_visible)
    assert extra.style.spine_width_px == pytest.approx(2 * figure.dpi / 72)
    assert extra.style.axis_label_font_size_px == pytest.approx(14 * figure.dpi / 72)
    assert extra.style.axis_label_rgba == (1.0, 0.0, 0.0, 1.0)
    assert any(d.code == "native-opposite-axis-label" for d in compiled.report)


def test_separate_label_requires_free_side_and_safe_title():
    figure, ax = _figure()
    ax.plot(X, X)
    ax.set_xlabel("Scale")
    ax.xaxis.set_label_position("top")
    other = ax.secondary_xaxis("top")
    _refused(figure, axes2.TWIN_COUNT)
    other.remove()
    ax.set_title("inside", y=1.0, pad=-14)
    with pytest.raises(SemanticImportError, match="manual title placement"):
        compile_figure(figure)


@pytest.mark.parametrize("top_ticks", [True, False])
def test_split_or_relocated_x_axis_preserves_each_painted_spine_once(top_ticks):
    fig, ax = _figure()
    ax.plot(X, X)
    ax.set_xlabel("distance")
    ax.xaxis.set_label_position("top")
    if top_ticks:
        ax.xaxis.tick_top()
    ax.spines["right"].set_color("red")
    ax.spines["right"].set_linewidth(2)
    ax.spines["right"].set_linestyle("--")
    guides = compile_figure(fig).scene.axis_guides
    assert len(guides) == 4
    assert {g.side for g in guides} == set(AxisSide)
    frame = [g for g in guides if g.id.endswith(":spine")]
    assert len(frame) == 1 + top_ticks
    for g in frame:
        assert g.converter is not None and g.spine_visible and g.label_text is None
        assert (
            not g.grid_visible
            and not g.minor_grid_visible
            and not g.tick_labels_visible
            and not g.tick_marks_visible
        )
        assert g.tick_spec.kind is TickSpecKind.NONE
    right = next(g for g in frame if g.side is AxisSide.RIGHT)
    assert right.style.spine_dash is not None
    assert right.style.spine_width_px == pytest.approx(2 * fig.dpi / 72)
    assert tuple(right.style.spine_rgba) == (1, 0, 0, 1)


@pytest.mark.parametrize(
    "kwargs", [{"visible": False}, {"linewidth": 0}, {"alpha": 0}, {"linestyle": "none"}]
)
def test_unpainted_spine_is_never_added(kwargs):
    fig, ax = _figure()
    ax.plot(X, X)
    ax.xaxis.tick_top()
    ax.spines["right"].set(**kwargs)
    guides = compile_figure(fig).scene.axis_guides
    assert AxisSide.RIGHT not in {g.side for g in guides}
    assert AxisSide.BOTTOM in {g.side for g in guides}


def test_spine_only_guide_does_not_replace_a_bounded_edge():
    fig, ax = _figure()
    ax.plot(X, X)
    ax.xaxis.tick_top()
    ax.spines["right"].set_bounds(1, 2)
    with pytest.raises(SemanticImportError, match="right spine bounds"):
        compile_figure(fig)


def test_relocated_guide_refuses_custom_transformed_spines():
    from matplotlib.transforms import Affine2D

    fig, ax = _figure()
    ax.plot(X, X)
    ax.xaxis.tick_top()
    s = ax.spines["right"]
    s.set_transform(s.get_transform() + Affine2D().translate(1, 2))
    with pytest.raises(SemanticImportError, match="custom right spine"):
        compile_figure(fig)
