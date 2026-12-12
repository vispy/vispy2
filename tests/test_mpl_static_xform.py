"""ARCH-XFORM-1 X5: the static producer fallback (``transform.producer_static.v1``).

Expected geometry is Matplotlib's own drawn path at import, in display pixels, compared with
the compiled projected positions mapped through the View2D onto the same plot box. No
fixture hashes, no foreign scripts: the gallery panels are re-authored here from their
public source lines.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass, replace
from types import SimpleNamespace

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")

from gsp.protocol import InverseStatus, TickSpecKind  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from vispy2.mpl_bridge import static_xform  # noqa: E402
from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure  # noqa: E402
from vispy2.mpl_bridge.static_xform import (  # noqa: E402
    STATIC_ADAPTATION,
    STATIC_FAMILY,
    STATIC_GUIDE,
    STATIC_NAVIGATION,
    STATIC_SYNC,
    STATIC_UNDEFINED,
)

HALF_PX = 0.5


def _figure(size=(4.0, 3.0), **kwargs):
    figure = Figure(figsize=size, dpi=100)
    return figure, figure.add_subplot(**kwargs)


def _visual(scene, visual_id):
    return next(v for v in scene.visuals if v.id == visual_id)


def _view_to_display(view, ax, positions):
    """View2D positions to source display pixels through Matplotlib's plot box."""
    box = ax.bbox
    p = np.asarray(positions, dtype=np.float64)
    (x0, x1), (y0, y1) = view.x_range, view.y_range
    return np.column_stack(
        [
            box.x0 + (p[:, 0] - x0) / (x1 - x0) * box.width,
            box.y0 + (p[:, 1] - y0) / (y1 - y0) * box.height,
        ]
    )


def _drawn_line(line):
    """The display vertices Matplotlib drew for ``line`` (its full transform, at import)."""
    path = line._get_transformed_path().get_fully_transformed_path()  # noqa: SLF001
    return np.asarray(path.vertices, dtype=np.float64)


def _refused(figure, code):
    with pytest.raises(SemanticImportError) as info:
        compile_figure(figure)
    assert code in str(info.value), str(info.value)
    return str(info.value)


# ---------------------------------------------------------------------------------------------
# Authored figures (gallery panels re-authored from their source lines)
# ---------------------------------------------------------------------------------------------


def scales_function_panel(title="function: $x^{1/2}$"):
    """scales/scales, panel axs[2, 1]: ``function`` y scale x**(1/2)."""
    figure, ax = _figure((3.0, 8.0 / 3.0))
    x = np.arange(400)
    y = np.linspace(0.002, 1, 400)
    ax.plot(x, y)
    ax.set_yscale("function", functions=(lambda v: v ** (1 / 2), lambda v: v**2))
    ax.set_title(title)
    ax.grid(True)
    ax.set_yticks(np.arange(0, 1.2, 0.2))
    return figure, ax


def hammer(points=((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0))):
    figure, ax = _figure((5.0, 3.0), projection="hammer")
    xy = np.asarray(points)
    ax.plot(*xy.T, "-")
    ax.scatter(*xy.T, s=60, color="r", edgecolors="none")
    ax.grid(True)
    return figure, ax


def curvilinear(xlim=(0.3, 9.7), ylim=(0.1, 9.9), tick_out=False):
    from mpl_toolkits.axisartist import Axes
    from mpl_toolkits.axisartist.grid_helper_curvelinear import GridHelperCurveLinear

    def tr(x, y):
        return x, y - x

    def inv(x, y):
        return x, y + x

    figure = Figure(figsize=(4.0, 4.0), dpi=100)
    ax = figure.add_subplot(axes_class=Axes, grid_helper=GridHelperCurveLinear((tr, inv)))
    if not tick_out:
        for name in ax.axis:
            ax.axis[name].major_ticks.set_tick_out(False)
    ax.plot([3, 6], [5, 5])
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.grid(True, zorder=0)
    return figure, ax


def interp_secondary():
    """secondary_axis, fig 4: np.interp converters the registry cannot recognise."""
    figure, ax = _figure((6.4, 4.8))
    x1_vals = np.arange(2, 11, 0.4)
    ax.plot(x1_vals, 50.0 + 0.0 * x1_vals)
    ax.plot(x1_vals, x1_vals**2)
    x1n = np.linspace(0, 20, 201)
    x2n = x1n**2
    secax = ax.secondary_xaxis(
        "top", functions=(lambda x: np.interp(x, x1n, x2n), lambda x: np.interp(x, x2n, x1n))
    )
    secax.set_xticks([10, 20, 40, 60, 80, 100])
    return figure, ax, secax


_PROJECTIONS: dict[tuple[bool, bool], str] = {}


def custom_projection(pan: bool, zoom: bool) -> str:
    """A registered projection outside the registry, with Matplotlib's navigation flags."""
    from matplotlib.projections import register_projection
    from matplotlib.projections.geo import HammerAxes

    key = (pan, zoom)
    if key not in _PROJECTIONS:
        name = f"x5_test_hammer_{int(pan)}{int(zoom)}"

        class Projection(HammerAxes):
            def can_pan(self):
                return pan

            def can_zoom(self):
                return zoom

        Projection.name = name
        register_projection(Projection)
        _PROJECTIONS[key] = name
    return _PROJECTIONS[key]


# ---------------------------------------------------------------------------------------------
# Classification and outcome records
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "build, name",
    [
        (lambda ax: ax.set_yscale("function", functions=(np.sqrt, np.square)), "y:scale:function"),
        (
            lambda ax: ax.set_xscale("functionlog", functions=(np.square, np.sqrt)),
            "x:scale:functionlog",
        ),
        (
            lambda ax: (
                ax.set_xscale("function", functions=(np.sqrt, np.square)),
                ax.set_yscale("function", functions=(np.sqrt, np.square)),
            ),
            "x:scale:function+y:scale:function",
        ),
        (lambda ax: None, None),
        (lambda ax: ax.set_yscale("log"), None),
    ],
    ids=["function", "functionlog", "both", "linear", "log"],
)
def test_static_transform_names_of_rectilinear_axes(build, name):
    _, ax = _figure()
    ax.plot([1, 4], [1, 4])
    build(ax)
    assert static_xform.static_transform_name(ax) == name


def test_static_transform_names_of_projections():
    assert static_xform.static_transform_name(hammer()[1]) == "projection:hammer"
    name = custom_projection(True, False)
    assert static_xform.static_transform_name(_figure(projection=name)[1]) == f"projection:{name}"
    assert static_xform.static_transform_name(curvilinear()[1]) == "axisartist:curvilinear"
    polar = _figure(projection="polar")[1]
    assert static_xform.static_transform_name(polar) is None


def test_function_panel_outcome_is_a_labelled_adaptation_never_live_native():
    figure, _ = scales_function_panel()
    compiled = compile_figure(figure)
    (adaptation,) = compiled.adaptations
    assert adaptation.adaptation == STATIC_ADAPTATION == "transform.producer_static.v1"
    assert adaptation.transform == "y:scale:function"
    assert adaptation.view_id == compiled.scene.views2d[0].id
    assert adaptation.projected and not adaptation.live_native
    assert adaptation.readout == InverseStatus.UNSUPPORTED.value
    assert (adaptation.pan, adaptation.zoom) == (True, True)
    (record,) = [d for d in compiled.report if d.code == STATIC_ADAPTATION]
    assert "y:scale:function" in record.message and "never counted as live native" in record.message
    view = compiled.scene.views2d[0]
    assert view.x_scale.kind.value == view.y_scale.kind.value == "linear"


# ---------------------------------------------------------------------------------------------
# Geometry at import (<= 0.5 px against Matplotlib's drawn path)
# ---------------------------------------------------------------------------------------------


def test_scales_function_panel_matches_matplotlib_within_half_a_pixel():
    figure, ax = scales_function_panel()
    figure.draw_without_rendering()
    expected = _drawn_line(ax.lines[0])
    scene = compile_figure(figure).scene
    line = _visual(scene, "mpl:artist:0:0")
    found = _view_to_display(scene.views2d[0], ax, line.positions)
    assert found.shape == expected.shape
    assert np.abs(found - expected).max() <= HALF_PX


def test_scales_function_panel_ticks_are_matplotlibs_frozen_explicit_ticks():
    figure, ax = scales_function_panel()
    figure.draw_without_rendering()
    scene = compile_figure(figure).scene
    guide = next(g for g in scene.axis_guides if g.id.endswith(":y"))
    spec = guide.tick_spec
    assert spec.kind is TickSpecKind.EXPLICIT
    locs = np.arange(0, 1.2, 0.2)
    shown = locs[(locs >= ax.get_ylim()[0]) & (locs <= ax.get_ylim()[1])]
    # Positions are the projected values; labels are Matplotlib's drawn strings.
    np.testing.assert_allclose(spec.explicit_values, np.sqrt(shown), rtol=0, atol=1e-12)
    drawn = {t.get_loc(): t.label1.get_text() for t in ax.yaxis.get_major_ticks()}
    assert spec.explicit_labels == tuple(drawn[v] for v in shown)
    assert guide.grid_visible


@pytest.mark.parametrize("axis", ["x", "y"])
def test_functionlog_scale_matches_matplotlib_within_half_a_pixel(axis):
    figure, ax = _figure()
    x = np.linspace(1.0, 100.0, 50)
    ax.plot(x, x)
    getattr(ax, f"set_{axis}scale")(
        "functionlog", functions=(lambda v: v**2, lambda v: np.sqrt(np.maximum(v, 0)))
    )
    figure.draw_without_rendering()
    expected = _drawn_line(ax.lines[0])
    compiled = compile_figure(figure)
    assert compiled.adaptations[0].transform == f"{axis}:scale:functionlog"
    found = _view_to_display(compiled.scene.views2d[0], ax, compiled.scene.visuals[0].positions)
    assert np.abs(found - expected).max() <= HALF_PX


def test_function_scale_bars_keep_exact_rectangles():
    figure, ax = _figure()
    bars = ax.bar([1, 2, 3], [0.2, 0.5, 0.9])
    ax.set_yscale("function", functions=(np.sqrt, np.square))
    figure.draw_without_rendering()
    scene = compile_figure(figure).scene
    visual = scene.visuals[0]
    found = _view_to_display(scene.views2d[0], ax, visual.positions)
    for index, patch in enumerate(bars.patches):
        corners = patch.get_patch_transform().transform(patch.get_path().vertices[:4])
        expected = ax.transData.transform(corners)
        got = found[6 * index : 6 * index + 6]
        for corner in expected:
            assert np.min(np.hypot(*(got - corner).T)) <= HALF_PX


def test_hammer_geometry_follows_matplotlibs_interpolated_path():
    figure, ax = hammer()
    figure.draw_without_rendering()
    expected = _drawn_line(ax.lines[0])
    compiled = compile_figure(figure)
    (adaptation,) = compiled.adaptations
    assert (adaptation.transform, adaptation.pan, adaptation.zoom) == (
        "projection:hammer",
        False,
        False,
    )
    scene = compiled.scene
    line = _visual(scene, "mpl:artist:0:0")
    found = _view_to_display(scene.views2d[0], ax, line.positions)
    assert len(found) == len(expected) > 3  # Matplotlib's own curve interpolation
    assert np.abs(found - expected).max() <= HALF_PX


@pytest.mark.parametrize("projection", ["aitoff", "mollweide", "lambert"])
def test_stock_geographic_projections_match_matplotlib_within_half_a_pixel(projection):
    figure, ax = _figure((5.0, 3.0), projection=projection)
    ax.plot([-1.0, 1.0, 1.0], [-0.5, -0.5, 0.5])
    ax.grid(True)
    figure.draw_without_rendering()
    expected = _drawn_line(ax.lines[0])
    compiled = compile_figure(figure)
    assert compiled.adaptations[0].transform == f"projection:{projection}"
    scene = compiled.scene
    found = _view_to_display(scene.views2d[0], ax, _visual(scene, "mpl:artist:0:0").positions)
    assert found.shape == expected.shape
    assert np.abs(found - expected).max() <= HALF_PX


def test_reference_session_realizes_the_static_geometry_on_matplotlibs_plot_box():
    pytest.importorskip("gsp_matplotlib")
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    for build in (scales_function_panel, hammer):
        figure, ax = build()
        figure.draw_without_rendering()
        expected = _drawn_line(ax.lines[0])
        scene = compile_figure(figure).scene
        session = MatplotlibSession(request=SessionRequest())
        try:
            out = session.render(scene).figure
            FigureCanvasAgg(out)
            out.canvas.draw()
            ref_ax = out.axes[0]
            # The reference lays out its own guide bands (within a pixel of Matplotlib's);
            # the geometry is compared within each plot box, in reference pixels.
            np.testing.assert_allclose(ref_ax.bbox.extents, ax.bbox.extents, atol=1.0)
            (artist,) = [a for a in ref_ax.get_children() if a.get_gid() == "mpl:artist:0:0"]
            if hasattr(artist, "get_xydata"):
                drawn = ref_ax.transData.transform(artist.get_xydata())
            else:
                drawn = artist.get_transform().transform(artist.get_path().vertices)
            src, ref = ax.bbox, ref_ax.bbox
            fraction = (expected - (src.x0, src.y0)) / (src.width, src.height)
            want = fraction * (ref.width, ref.height) + (ref.x0, ref.y0)
            assert np.abs(drawn - want).max() <= HALF_PX
        finally:
            session.close()


# ---------------------------------------------------------------------------------------------
# Item ids, detached immutable source
# ---------------------------------------------------------------------------------------------


def test_static_item_ids_are_exact_source_rows():
    points = ((-2.0, 0.5), (0.3, -0.7), (1.9, 1.1), (-0.4, 0.0))
    figure, ax = hammer(points)
    compiled = compile_figure(figure)
    markers = _visual(compiled.scene, "mpl:artist:0:1")
    assert len(markers.positions) == len(points)
    projected = ax.transData.transform_non_affine(np.asarray(points))
    np.testing.assert_allclose(markers.positions, projected, rtol=0, atol=1e-12)
    # Row i of the source collection is item i of the visual (picking reports it).
    for row, point in enumerate(points):
        own = ax.transData.transform_non_affine(np.asarray([point]))[0]
        assert np.allclose(markers.positions[row], own, rtol=0, atol=1e-12)


def test_compile_detaches_the_scene_and_leaves_the_source_unchanged():
    figure, ax = scales_function_panel()
    line = ax.lines[0]
    ydata = np.array(line.get_ydata(), copy=True)
    limits = (ax.get_xlim(), ax.get_ylim())
    probe = ax.transData.transform((100.0, 0.25))
    compiled = compile_figure(figure)
    assert ax.get_yscale() == "function" and (ax.get_xlim(), ax.get_ylim()) == limits
    np.testing.assert_array_equal(line.get_ydata(), ydata)
    np.testing.assert_allclose(ax.transData.transform((100.0, 0.25)), probe, rtol=0, atol=0)
    positions = _visual(compiled.scene, "mpl:artist:0:0").positions
    before = np.array(positions, copy=True)
    assert not positions.flags.writeable
    line.set_ydata(np.zeros_like(ydata))
    ax.set_ylim(0.5, 0.6)
    np.testing.assert_array_equal(positions, before)
    frame = next(iter(compiled.adaptations))
    assert all(isinstance(getattr(frame, f.name), (str, bool)) for f in fields(frame))


def test_static_frame_holds_no_matplotlib_references():
    figure, ax = hammer()
    figure.draw_without_rendering()
    frame = static_xform.static_frame(ax)

    def plain(value):
        if isinstance(value, tuple):
            return all(plain(v) for v in value)
        return value is None or isinstance(value, (str, bool, int, float))

    assert is_dataclass(frame)
    assert all(plain(getattr(frame, f.name)) for f in fields(frame))


# ---------------------------------------------------------------------------------------------
# Read-out: never fabricated
# ---------------------------------------------------------------------------------------------


def test_static_readout_is_unsupported_and_never_fabricated():
    figure, _ = hammer()
    (adaptation,) = compile_figure(figure).adaptations
    readout = static_xform.static_readout(adaptation, (0.25, -0.5))
    assert readout.status == InverseStatus.UNSUPPORTED.value
    assert readout.source is None and readout.view == (0.25, -0.5)
    assert readout.transform == "projection:hammer"
    plain = static_xform.static_readout(None, (1.0, 2.0))
    assert plain.status == InverseStatus.EXACT.value and plain.source == (1.0, 2.0)
    with pytest.raises(ValueError):
        static_xform.static_readout(adaptation, (float("nan"), 0.0))


# ---------------------------------------------------------------------------------------------
# Navigation policy: exactly what can_pan()/can_zoom() allow
# ---------------------------------------------------------------------------------------------


class _Session:
    """GPU-free retained session double (as in test_mpl_native)."""

    backend_name = "datoviz"

    def __init__(self):
        self.capabilities = SimpleNamespace(supports_extension=lambda name: True)
        self.diagnostics = ()
        self.scene = None
        self.revision = 0
        self.shows = 0

    def render(self, scene):
        self.scene = scene

    def show(self, **kw):
        self.shows += 1

    def scene_revision(self, scene_id=None):
        return self.revision

    def view2d_snapshot(self, **kw):
        return self.scene.views2d

    def update_scene_2d(self, scene, *, expected_revision, **kw):
        from gsp.retained import prepare_retained_2d_update

        assert expected_revision == self.revision
        self.scene = prepare_retained_2d_update(self.scene, scene)
        self.revision += 1
        return self.revision

    def process_events(self):
        return True

    def close(self):
        pass


@pytest.fixture
def host():
    from vispy2 import mpl_native

    sessions: list[_Session] = []

    def factory():
        sessions.append(_Session())
        return sessions[-1]

    mpl_native.configure(session_factory=factory, warn_dense_lines=False)
    canvases = []

    def start(figure):
        canvas = mpl_native.FigureCanvasNative(figure)
        canvases.append(canvas)
        canvas.draw()
        return canvas, sessions[-1]

    yield SimpleNamespace(start=start)
    for canvas in canvases:
        canvas.close()
    mpl_native.configure()


@pytest.mark.parametrize("pan", [False, True])
@pytest.mark.parametrize("zoom", [False, True])
def test_custom_projection_navigates_exactly_as_matplotlib_allows(host, pan, zoom):
    figure, ax = _figure((5.0, 3.0), projection=custom_projection(pan, zoom))
    ax.plot([-1.0, 1.0], [-0.5, 0.5])
    ax.grid(True)
    assert (ax.can_pan(), ax.can_zoom()) == (pan, zoom)
    canvas, session = host.start(figure)
    (adaptation,) = canvas.adaptations
    assert (adaptation.pan, adaptation.zoom) == (pan, zoom)
    assert adaptation.transform == f"projection:{ax.name}"
    if pan and zoom:
        canvas._show()  # noqa: SLF001 - both gestures allowed: the window may open
        assert session.shows == 1
        return
    with pytest.raises(SemanticImportError) as info:
        canvas._show()  # noqa: SLF001
    message = str(info.value)
    assert message.startswith(STATIC_NAVIGATION)
    assert f"pan {'allowed' if pan else 'forbidden'}" in message
    assert f"zoom {'allowed' if zoom else 'forbidden'}" in message
    assert "per-View2D navigation policy" in message
    assert session.shows == 0  # no controller Matplotlib forbids
    assert canvas.capture_png_bytes is not None  # offscreen paths stay available


def test_static_panels_refuse_limit_sync_and_read_out_unsupported(host):
    figure, ax = scales_function_panel(title="function")
    canvas, _ = host.start(figure)
    with pytest.raises(SemanticImportError, match=STATIC_SYNC):
        canvas.sync_native_limits()
    readout = canvas.source_readout(0, (100.0, 0.5))
    assert readout.status == InverseStatus.UNSUPPORTED.value and readout.source is None
    assert ax.get_yscale() == "function"


def test_navigation_then_authored_update_keeps_projected_ranges_and_frozen_ticks(host):
    figure, ax = scales_function_panel(title="function")
    canvas, session = host.start(figure)
    view = session.scene.views2d[0]
    guide = next(g for g in session.scene.axis_guides if g.id.endswith(":y"))
    # A native pan in the projected plane (what the adapter's controller would do).
    moved = replace(view, x_range=(view.x_range[0] + 40, view.x_range[1] + 40))
    moved = replace(moved, y_range=(view.y_range[0] + 0.1, view.y_range[1] + 0.1))
    session.scene = replace(session.scene, views2d=(moved,))
    ax.lines[0].set_color("k")  # an authored change unrelated to limits
    canvas.draw()
    (after,) = session.scene.views2d
    assert (after.x_range, after.y_range) == (moved.x_range, moved.y_range)
    again = next(g for g in session.scene.axis_guides if g.id.endswith(":y"))
    assert again.tick_spec == guide.tick_spec  # frozen: nothing regenerates


def test_reference_session_draws_frozen_ticks_after_navigation():
    pytest.importorskip("gsp_matplotlib")
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    figure, _ = scales_function_panel()
    scene = compile_figure(figure).scene
    view = scene.views2d[0]
    spec = next(g for g in scene.axis_guides if g.id.endswith(":y")).tick_spec
    shift = 0.3
    moved = replace(view, y_range=(view.y_range[0] + shift, view.y_range[1] + shift))
    session = MatplotlibSession(request=SessionRequest())
    try:
        out = session.render(replace(scene, views2d=(moved,))).figure
        FigureCanvasAgg(out)
        out.canvas.draw()
        ref_ax = out.axes[0]
        lo, hi = moved.y_range
        shown = [
            (v, s) for v, s in zip(spec.explicit_values, spec.explicit_labels) if lo <= v <= hi
        ]
        ticks = [
            (t.get_loc(), t.label1.get_text())
            for t in ref_ax.yaxis.get_major_ticks()
            if lo <= t.get_loc() <= hi
        ]
        assert ticks == shown and len(shown) >= 2
    finally:
        session.close()


# ---------------------------------------------------------------------------------------------
# F-21: secondary axes with unrecognised functions
# ---------------------------------------------------------------------------------------------


def test_unrecognised_secondary_functions_become_matplotlibs_static_ticks():
    from vispy2.mpl_bridge.static_xform import STATIC_SECONDARY_CARRIER

    figure, ax, secax = interp_secondary()
    figure.draw_without_rendering()
    drawn = [(t.get_loc(), t.label2.get_text()) for t in secax.xaxis.get_major_ticks()]
    lo, hi = sorted(secax.get_xlim())
    drawn = [(v, s) for v, s in drawn if lo <= v <= hi]
    compiled = compile_figure(figure)
    (adaptation,) = compiled.adaptations
    assert adaptation.transform == "secondary:function"
    assert not adaptation.projected and not adaptation.live_native
    assert adaptation.readout == InverseStatus.EXACT.value  # the parent panel stays linear
    guide = next(g for g in compiled.scene.axis_guides if g.id.endswith(":secondary:0"))
    assert guide.converter == STATIC_SECONDARY_CARRIER  # identity: tick t at parent t
    spec = guide.tick_spec
    assert spec.kind is TickSpecKind.EXPLICIT and spec.minor is None
    assert spec.explicit_labels == tuple(s for _, s in drawn)
    # Each tick sits where Matplotlib drew it, in parent pixels.
    view = compiled.scene.views2d[0]
    xs = _view_to_display(view, ax, np.column_stack([spec.explicit_values, [0.0] * len(drawn)]))
    expected = secax.transData.transform(
        np.column_stack([[v for v, _ in drawn], [0.5] * len(drawn)])
    )
    assert np.abs(xs[:, 0] - expected[:, 0]).max() <= HALF_PX
    view_live = compiled.scene.views2d[0]
    assert view_live.x_range == ax.get_xlim()  # the parent itself is not projected


def test_unrecognised_secondary_with_minor_ticks_keeps_the_extra_guide_refusal():
    from vispy2.mpl_bridge import axes2

    figure, ax, secax = interp_secondary()
    secax.minorticks_on()
    _refused(figure, axes2.EXTRA_MINOR)


def test_reference_session_draws_the_static_secondary_ticks():
    pytest.importorskip("gsp_matplotlib")
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    figure, ax, secax = interp_secondary()
    figure.draw_without_rendering()
    drawn = {
        t.label2.get_text(): secax.transData.transform((t.get_loc(), 0.5))[0]
        for t in secax.xaxis.get_major_ticks()
        if t.label2.get_visible()
    }
    scene = compile_figure(figure).scene
    session = MatplotlibSession(request=SessionRequest())
    try:
        out = session.render(scene).figure
        FigureCanvasAgg(out)
        out.canvas.draw()
        renderer = out.canvas.get_renderer()
        labels = {}
        for other in out.axes[0].child_axes:
            axis = other.xaxis
            for tick in axis.get_major_ticks():
                if tick.label2.get_visible() and tick.label2.get_text():
                    box = tick.label2.get_window_extent(renderer)
                    labels[tick.label2.get_text()] = (box.x0 + box.x1) / 2
        assert set(labels) >= {k for k in drawn if k}
        for text, x in labels.items():
            assert x == pytest.approx(drawn[text], abs=1.0)
    finally:
        session.close()


# ---------------------------------------------------------------------------------------------
# Curved guides (projections, axisartist): recorded from Matplotlib's draw
# ---------------------------------------------------------------------------------------------


def test_curvilinear_axisartist_imports_with_recorded_frozen_guides():
    figure, ax = curvilinear()
    figure.draw_without_rendering()
    expected_line = _drawn_line(ax.lines[0])
    compiled = compile_figure(figure)
    (adaptation,) = compiled.adaptations
    assert adaptation.transform == "axisartist:curvilinear"
    scene = compiled.scene
    (line,) = [v for v in scene.visuals if v.id.startswith("mpl:artist:0:")]
    found = _view_to_display(scene.views2d[0], ax, line.positions)
    assert np.abs(found - expected_line).max() <= HALF_PX
    texts = sorted(v.texts[0] for v in scene.visuals if type(v).__name__ == "TextVisual")
    assert texts == sorted(["1.5", "3.0", "4.5", "6.0", "7.5", "9.0", "2.5", "5.0", "7.5", "10.0"])
    # Matplotlib's \mathdefault digits arrive as the plain text they render as.
    assert all(v.markup.value == "plain" for v in scene.visuals if type(v).__name__ == "TextVisual")
    guides = [g for g in scene.axis_guides]
    assert all(not g.visible for g in guides)  # recorded guides replace native axis guides
    margins = scene.panel_layout.aligned_grids[0].min_plot_margins
    width, height = figure.bbox.width, figure.bbox.height
    assert margins.left == pytest.approx(ax.bbox.x0 / width)
    assert margins.bottom == pytest.approx(ax.bbox.y0 / height)


def test_recorded_guide_labels_sit_on_matplotlibs_baselines(monkeypatch):
    from matplotlib.backends.backend_agg import FigureCanvasAgg, RendererAgg

    figure, ax = curvilinear()
    FigureCanvasAgg(figure)
    calls = []
    draw_text = RendererAgg.draw_text

    def spy(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        # Text.draw hands Agg a top-origin baseline-left point.
        calls.append((s, float(x), float(self.height - y)))
        return draw_text(self, gc, x, y, s, prop, angle, ismath, mtext)

    monkeypatch.setattr(RendererAgg, "draw_text", spy)
    figure.canvas.draw()
    monkeypatch.undo()
    expected = sorted((static_xform.plain_number_label(s) or s, x, y) for s, x, y in calls)
    scene = compile_figure(figure).scene
    texts = [v for v in scene.visuals if type(v).__name__ == "TextVisual"]
    found = _view_to_display(scene.views2d[0], ax, np.vstack([v.positions for v in texts]))
    got = sorted((v.texts[0], float(x), float(y)) for v, (x, y) in zip(texts, found))
    assert [g[0] for g in got] == [e[0] for e in expected]
    for (_, gx, gy), (_, ex, ey) in zip(got, expected):
        assert abs(gx - ex) <= HALF_PX and abs(gy - ey) <= HALF_PX


def test_curved_guides_past_the_plot_box_need_a_gsp_panel_clip_for_paths():
    figure, _ = curvilinear(xlim=(0, 10), ylim=(0, 10), tick_out=True)
    message = _refused(figure, STATIC_GUIDE)
    assert "GSP-SCENE-026" in message and "px past the plot box" in message


def test_plain_number_labels_and_other_math_stay_apart():
    assert static_xform.plain_number_label(r"$\mathdefault{-1.5}$") == "−1.5"
    assert static_xform.plain_number_label(r"$\mathdefault{30^{\circ}}$") == "30°"
    assert static_xform.plain_number_label(r"$\mathdefault{10^{3}}$") is None
    assert static_xform.plain_number_label("1.5") is None


# ---------------------------------------------------------------------------------------------
# Explicit independent refusals
# ---------------------------------------------------------------------------------------------


def test_polar_is_the_named_p7_entry_not_a_static_fallback():
    from gsp.protocol import ViewKind

    figure, ax = _figure(projection="polar")
    ax.plot([0, 1], [1, 2])
    compiled = compile_figure(figure)
    # ARCH-POLAR-1 P7: a live polar projected view, never a static panel.
    assert compiled.adaptations == ()
    assert compiled.scene.views2d[0].kind is ViewKind.VIEW2D_PROJECTED
    assert compiled.scene.polar_axis_guides


@pytest.mark.parametrize("scale", ["logit", "asinh"])
def test_scales_without_an_approved_static_path_keep_their_refusal(scale):
    figure, ax = _figure()
    ax.plot([0.1, 0.9], [0.1, 0.9])
    ax.set_yscale(scale)
    message = _refused(figure, scale)
    assert "unsupported" in message


def test_the_scales_gallery_figure_stays_refused_by_its_logit_panel():
    figure = Figure(figsize=(6, 8), dpi=100, layout="constrained")
    axs = figure.subplots(3, 2)
    x, y = np.arange(400), np.linspace(0.002, 1, 400)
    for ax, scale in zip(axs.flat, ["linear", "log", "symlog", "logit", "asinh", "function"]):
        ax.plot(x, y if scale not in ("symlog", "asinh") else y - y.mean())
        kwargs = {
            "symlog": {"linthresh": 0.02},
            "asinh": {"linear_width": 0.01},
            "function": {"functions": (lambda v: v ** (1 / 2), lambda v: v**2)},
        }.get(scale, {})
        ax.set_yscale(scale, **kwargs)
    _refused(figure, "logit")


@pytest.mark.parametrize(
    "build, code",
    [
        (lambda ax: ax.imshow(np.zeros((3, 3)), extent=(1, 2, 1, 4)), STATIC_FAMILY),
        (lambda ax: ax.fill([1, 2, 2], [1, 1, 2]), STATIC_FAMILY),
        (lambda ax: ax.set_box_aspect(1), "box aspect on a static"),
    ],
    ids=["image", "patch", "box-aspect"],
)
def test_function_panel_refusals_name_their_family(build, code):
    figure, ax = _figure()
    ax.plot([1, 2], [1, 4])
    build(ax)
    ax.set_yscale("function", functions=(np.sqrt, np.square))
    _refused(figure, code)


def test_shared_static_axes_are_refused():
    figure = Figure()
    a, b = figure.subplots(2, sharex=True)
    a.plot([1, 2])
    b.plot([1, 2])
    a.set_yscale("function", functions=(np.sqrt, np.square))
    _refused(figure, "shared axes on a static")


def test_geometry_past_a_non_rectangular_boundary_is_refused():
    figure, ax = _figure(projection="hammer")
    ax.plot([0.0, 0.5], [0.0, 1.7])  # latitude past pi/2: outside the clipping ellipse
    _refused(figure, static_xform.STATIC_CLIP)


def test_undefined_projected_vertices_are_refused():
    figure, ax = _figure()
    ax.plot([-1.0, 4.0], [1.0, 2.0])  # sqrt is undefined at x = -1
    ax.set_xscale("function", functions=(np.sqrt, np.square))
    ax.set_xlim(0.5, 4.5)
    _refused(figure, STATIC_UNDEFINED)


def test_rotating_affine_part_is_refused():
    from matplotlib.projections.geo import HammerAxes
    from matplotlib.transforms import Affine2D

    class Rotated(HammerAxes):
        name = "x5_test_rotated"

        def _set_lim_and_transforms(self):
            super()._set_lim_and_transforms()
            self.transAffine = self._get_affine_transform() + Affine2D().rotate_deg(10)
            self.transData = self.transProjection + self.transAffine + self.transAxes

    from matplotlib.projections import register_projection

    register_projection(Rotated)
    figure, ax = _figure(projection="x5_test_rotated")
    ax.plot([0.0, 0.5], [0.0, 0.5])
    _refused(figure, static_xform.STATIC_AFFINE)


def test_data_artists_on_static_panels_keep_the_stock_startup_checks():
    from matplotlib import patheffects

    figure, ax = hammer()
    ax.lines[0].set_path_effects([patheffects.withStroke(linewidth=3, foreground="w")])
    _refused(figure, "path effects on matplotlib.lines.Line2D")
