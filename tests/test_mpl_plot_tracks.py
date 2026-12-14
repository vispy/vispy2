"""Only authentic, fixed/scaled plot locators may take the measured layout route."""

import pytest

pytest.importorskip("matplotlib")
from gsp.protocol import ExplicitPanelLayoutV1, PlotTrackLayoutV1
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from mpl_toolkits.axes_grid1 import Divider, Size

from vispy2.mpl_bridge import SemanticImportError, compile_figure, plot_tracks


@pytest.fixture(autouse=True)
def active(monkeypatch):
    monkeypatch.setattr(plot_tracks, "_authority", None)
    plot_tracks.activate()


def fixture():
    f = Figure(figsize=(7, 5), dpi=110)
    FigureCanvasAgg(f)
    f.suptitle("Guide Test")
    rect = (0.12, 0.15, 0.77, 0.71)
    d = Divider(
        f,
        rect,
        [Size.Scaled(1), Size.Fixed(0.33), Size.Scaled(2), Size.Scaled(0.25)],
        [Size.Scaled(1.25), Size.Fixed(0.65), Size.Fixed(0.85)],
        aspect=False,
    )
    for i, cell in enumerate(((0, 2, 1, 3), (2, 2, 3, 3), (0, 0, 1, 1), (2, 0, 4, 1))):
        a = f.add_axes(rect, axes_locator=d.new_locator(*cell))
        a.tick_params(bottom=False, left=False, labelleft=False, labelbottom=False)
        a.text(0.5, 0.5, f"Item {i}", transform=a.transAxes, ha="center", va="center")
    return f, d, f.axes[0]


def test_fixed_and_scaled_boundary_does_not_invent_static_margins():
    f, d, a = fixture()
    compiled = compile_figure(f)
    layout = compiled.scene.panel_layout
    assert type(layout) is PlotTrackLayoutV1
    assert layout.cells[-1].col_stop == 4
    codes = {item.code for item in compiled.report}
    assert "plot-tracks" in codes and not {"native-divider-locator", "native-layout"} & codes
    assert len(compiled.scene.axis_guides) == 16
    assert (
        compiled.scene.figure_title_guides[0].style.font_size_px
        == f._suptitle.get_fontsize() * f.dpi / 72
    )


def test_missing_initial_authority_keeps_original_refusal(monkeypatch):
    f, d, a = fixture()
    monkeypatch.setattr(plot_tracks, "_authority", None)
    with pytest.raises(SemanticImportError, match="common grid-line partition"):
        compile_figure(f)


def trap(*args, **kwargs):
    raise AssertionError("source locator callback must not execute")


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda f, d, a: setattr(a, "get_axes_locator", trap), id="axis_getter"),
        pytest.param(lambda f, d, a: setattr(d, "_locate", trap), id="locate"),
        pytest.param(
            lambda f, d, a: setattr(a._axes_locator, "get_subplotspec", trap), id="locate-subplot"
        ),
        pytest.param(lambda f, d, a: setattr(d._horizontal[0], "get_size", trap), id="size-shadow"),
        pytest.param(lambda f, d, a: setattr(d, "_locator", a._axes_locator), id="cyclic"),
        pytest.param(lambda f, d, a: setattr(d, "_xrefindex", True), id="offset"),
        pytest.param(
            lambda f, d, a: setattr(a, "_axes_locator", f.axes[1]._axes_locator), id="overlap"
        ),
        pytest.param(
            lambda f, d, a: setattr(a, "_axes_locator", fixture()[-1]._axes_locator),
            id="wrong-owner",
        ),
        pytest.param(lambda f, d, a: a._axes_locator.keywords.update(extra=1), id="kwargs"),
        pytest.param(lambda f, d, a: a.spines["right"].set_visible(False), id="hidden-spine"),
        pytest.param(lambda f, d, a: a.spines["top"].set_bounds(0, 0.5), id="bounded-spine"),
        pytest.param(lambda f, d, a: a.spines["left"].set_linestyle("--"), id="dashed-spine"),
        pytest.param(
            lambda f, d, a: a.add_artist(Line2D([0], [1], visible=False)), id="extra-data"
        ),
        pytest.param(lambda f, d, a: a.set_xlabel("extra"), id="axis-label"),
        pytest.param(lambda f, d, a: a.tick_params(bottom=True), id="painted-marks"),
        pytest.param(lambda f, d, a: a.tick_params(labelbottom=True), id="painted-labels"),
        pytest.param(lambda f, d, a: a.spines["left"].set_antialiased(False), id="spine-aa"),
        pytest.param(lambda f, d, a: a.spines["bottom"].set_clip_path(a.patch), id="spine-clip"),
        pytest.param(lambda f, d, a: a.spines["right"].set_capstyle("round"), id="spine-cap"),
        pytest.param(lambda f, d, a: a.spines["top"].set_snap(False), id="spine-snap"),
        pytest.param(
            lambda f, d, a: a.spines["right"].set_sketch_params(2, 10, 3), id="spine-sketch"
        ),
        pytest.param(
            lambda f, d, a: a.spines["left"].set_transform(a.transData), id="spine-transform"
        ),
        pytest.param(lambda f, d, a: a.texts[0].set_antialiased(False), id="label-aa"),
        pytest.param(lambda f, d, a: f._suptitle.set_antialiased(False), id="title-aa"),
        pytest.param(lambda f, d, a: f.patch.set_width(0.75), id="figure-width"),
        pytest.param(lambda f, d, a: a.patch.set_y(0.1), id="axes-patch-location"),
        pytest.param(
            lambda f, d, a: a.patch.set(linewidth=12, edgecolor="red"), id="axes-patch-edge"
        ),
        pytest.param(
            lambda f, d, a: f.patch.set(linewidth=8, edgecolor="red"), id="figure-patch-edge"
        ),
        pytest.param(
            lambda f, d, a: setattr(a.spines["bottom"], "get_snap", trap), id="shadow-getter"
        ),
        pytest.param(lambda f, d, a: setattr(a.patch, "get_path", trap), id="shadow-patch"),
        pytest.param(
            lambda f, d, a: setattr(f._suptitle, "get_antialiased", trap), id="shadow-title"
        ),
        pytest.param(lambda f, d, a: a.grid(True), id="grid"),
        pytest.param(lambda f, d, a: a.texts[0].set_position((0.6, 0.5)), id="moved"),
        pytest.param(lambda f, d, a: a.texts[0].set_transform(a.transData), id="wrong-space"),
        pytest.param(lambda f, d, a: a.texts[0].set_rotation(40), id="rotated"),
        pytest.param(lambda f, d, a: a.texts[0].set_visible(False), id="invisible"),
        pytest.param(lambda f, d, a: f._suptitle.remove(), id="missing-title"),
        pytest.param(lambda f, d, a: f.text(0.4, 0.1, "hidden", visible=False), id="extra-artist"),
        pytest.param(lambda f, d, a: f.set_layout_engine("constrained"), id="layout-engine"),
    ],
)
def test_unqualified_panels_refused(damage):
    f, d, a = fixture()
    damage(f, d, a)
    with pytest.raises(SemanticImportError):
        compile_figure(f)


@pytest.mark.parametrize("name", ["_calc_k", "_calc_offsets"])
def test_replaced_arithmetic_never_runs(name, monkeypatch):
    f, d, a = fixture()
    monkeypatch.setattr(Divider, name, staticmethod(trap))
    with pytest.raises(SemanticImportError):
        compile_figure(f)


@pytest.mark.parametrize("weighted", [True, False])
def test_legacy_allocation_preserved(weighted):
    f = Figure()
    rect = (0, 0, 1, 1)
    sizes = [Size.Fixed(0.4), Size.Scaled(1) if weighted else Size.Fixed(2.0)]
    d = Divider(f, rect, sizes, sizes, aspect=False)
    a = f.add_axes(rect, axes_locator=d.new_locator(1, 1))
    a.plot([0, 1], [1, 0])
    assert type(compile_figure(f).scene.panel_layout) is ExplicitPanelLayoutV1


@pytest.mark.parametrize("side", ["top", "right", "bottom", "left"])
def test_displaced_frame_on_both_axes(side):
    f, _, a = fixture()
    f.canvas.draw()
    a.spines[side].get_path().vertices[:, int(side in ("bottom", "top"))] = 0.55
    with pytest.raises(SemanticImportError):
        compile_figure(f)


@pytest.mark.parametrize("weight", ["normal", "bold"])
def test_stock_title_role(weight):
    f, _, _ = fixture()
    f._suptitle.set_fontweight(weight)
    (title,) = compile_figure(f).scene.figure_title_guides
    assert title.style.bold is (weight == "bold")


@pytest.mark.parametrize(
    "case", ["stretch", "variant", "filename", "family", "selected-family", "getter"]
)
def test_refuse_nonstock_title_face(case):
    from matplotlib import font_manager, rc_context

    with rc_context():
        f, _, _ = fixture()
        title = f._suptitle
        if case == "stretch":
            title.set_fontstretch("condensed")
        elif case == "variant":
            title.set_fontvariant("small-caps")
        elif case == "filename":
            title.set_fontproperties(
                font_manager.FontProperties(
                    fname=font_manager.findfont(font_manager.FontProperties(family="monospace")),
                    size=title.get_fontsize(),
                )
            )
        elif case == "family":
            import matplotlib as mpl

            mpl.rcParams["font.family"] = ["monospace"]
            title.set_fontfamily("monospace")
        elif case == "selected-family":
            import matplotlib as mpl

            mpl.rcParams["font.sans-serif"] = ["DejaVu Sans Mono"]
        else:
            title._fontproperties.get_file = trap
        with pytest.raises(SemanticImportError):
            compile_figure(f)
