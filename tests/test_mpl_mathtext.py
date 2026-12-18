"""PLAN-MATH-1 M5: Matplotlib mathtext becomes GSP MATHTEXT markup next to unchanged strings."""

from __future__ import annotations

import importlib.util
from types import SimpleNamespace

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")

from gsp.protocol import (  # noqa: E402
    TEXT_MARKUP_MATHTEXT_CAPABILITY,
    TextMarkup,
    TextVisual,
    scene_markup_items,
)

from vispy2.mpl_bridge import mathtext  # noqa: E402
from vispy2.mpl_bridge.mathtext import MathTextImportError  # noqa: E402
from vispy2.mpl_bridge.semantic import compile_figure  # noqa: E402

HAS_REFERENCE = importlib.util.find_spec("gsp_matplotlib") is not None
HAS_DATOVIZ = importlib.util.find_spec("gsp_datoviz") is not None
MATH, PLAIN = TextMarkup.MATHTEXT, TextMarkup.PLAIN

# Shared GSP corpus (gsp 2c54ecc conformance/fixtures/math/markup_cases.json): one string per
# approved v1 line, which every MATHTEXT renderer must draw. W1 "Cost \\$5" is not here: holding
# no math, Matplotlib draws it as plain text, so VisPy2 sends it PLAIN as "Cost $5".
ACCEPTED = (
    r"$\sum_{i=1}^{n} x_i^2$",
    r"$E = \frac{1}{2} m v^2$",
    r"$\sqrt[3]{x} + \sqrt{y}$",
    r"$\hat{x} \bar{y} \vec{v}$",
    r"$\mathrm{d}\mathbf{x} \mathit{y} \mathsf{z} \mathtt{w}$",
    r"$\lim_{x \to 0} \frac{\sin x}{x}$",
    r"$\operatorname{erf}(x)$",
    r"$\text{rate}\ (\mathrm{s}^{-1})$",
    r"$\oint_C \vec{F}\cdot d\vec{r}$",
    r"$\mathring{A}$",
    r"$\mathbb{R}^n$",
    r"$\boldsymbol{\mu}$",
    r"$\left( a \middle| b \right)$",
    r"Phase $\phi$ (rad)",
    r"$a$ and $b$",
    r"$\left. \frac{df}{dx} \right|_{x=0}$",
    r"$\binom{N}{k} p^k (1-p)^{N-k}$",
    r"$\genfrac{}{}{0}{}{3}{4}$",
    r"$\overset{!}{=}$",
    r"$\underset{x}{\arg\min}$",
)
# Drawn by Matplotlib, refused by the v1 renderers (N4/N5 deferred): the provider names them.
DEFERRED = (
    (r"$\substack{a\\b}$", "substack"),
    (r"$\widehat{xyz}$", "widehat"),
    (r"$\widetilde{xyz}$", "widetilde"),
    (r"x = $\widebar{ab}$", "widebar"),
)


def _figure(**kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100, **kwargs)
    return figure, figure.subplots()


def _text(value, **kwargs):
    from matplotlib.text import Text

    return Text(0, 0, value, **kwargs)


def _items(scene):
    return {(item.kind, item.owner_id): item for item in scene_markup_items(scene)}


# ---------------------------------------------------------------------------------------------
# Matplotlib's reading of one Text
# ---------------------------------------------------------------------------------------------


def _matplotlib_drawn(text):
    """The oracle: what Matplotlib 3.11 draws for each line of a ``Text`` (``Text.draw``)."""
    return [text._preprocess_math(line) for line in text.get_text().split("\n")]  # noqa: SLF001


@pytest.mark.parametrize(
    ("value", "kwargs", "expected"),
    [
        ("", {}, PLAIN),
        ("no math at all", {}, PLAIN),
        (r"$\alpha$", {}, MATH),
        (r"Phase $\phi$ (rad)", {}, MATH),  # mixed plain and math
        (r"$a$ and $b$", {}, MATH),
        ("Price: $5", {}, PLAIN),  # odd count: Matplotlib draws it literally
        ("$a$ costs $", {}, PLAIN),
        (r"$\alpha$", {"parse_math": False}, PLAIN),  # source opt-out keeps the dollars
    ],
)
def test_markup_follows_how_matplotlib_reads_the_source_text(value, kwargs, expected):
    text = _text(value, **kwargs)
    assert mathtext.source_text(text, "ctx") == (value, expected)  # string unchanged
    assert text.get_text() == value
    assert all(bool(math) is (expected is MATH) for _, math in _matplotlib_drawn(text))


@pytest.mark.parametrize(
    ("value", "kwargs", "drawn"),
    [
        # Escape-only price: plain, no formula engine needed.
        (r"Cost \$5", {}, "Cost $5"),
        (r"Price \$5 $", {}, "Price $5 $"),  # odd + escaped: two dollars once drawn, still plain
        (r"\$5 or $x", {}, "$5 or $x"),
        (r"\\$5 \$ $", {}, r"\$5 $ $"),  # multiple backslashes: Matplotlib's str.replace
        (r"a \\\$ b", {}, r"a \\$ b"),  # three backslashes: only the last pair is an escape
        ("two \\$\nlines \\$ $", {}, "two $\nlines $ $"),  # multiline plain, per line
        ("a $x\ny$ b", {}, "a $x\ny$ b"),  # each line has one dollar: plain, not math
        (r"Cost \$5", {"parse_math": False}, r"Cost \$5"),  # opt-out keeps backslashes
        (r"$x$ \$", {"parse_math": False}, r"$x$ \$"),
    ],
)
def test_plain_readings_carry_matplotlibs_drawn_string(value, kwargs, drawn):
    text = _text(value, **kwargs)
    assert mathtext.source_text(text, "ctx") == (drawn, PLAIN)
    assert text.get_text() == value  # the source artist is untouched
    lines = _matplotlib_drawn(text)
    assert not any(math for _, math in lines)
    assert "\n".join(line for line, _ in lines) == drawn


@pytest.mark.parametrize(
    ("value", "kwargs", "code"),
    [
        (r"$\alpha$", {"usetex": True}, mathtext.USETEX),
        ("plain", {"usetex": True}, mathtext.USETEX),
        (r"Cost \$5", {"usetex": True}, mathtext.USETEX),
        ("$a$\n$b$", {}, mathtext.MULTILINE),
        ("cost $x$\nprice \\$5", {}, mathtext.MULTILINE),  # one math line among several
        (r"$\alpha$", {"math_fontfamily": "cm"}, mathtext.FONTSET),
        (r"$\alpha$", {"math_fontfamily": "stix"}, mathtext.FONTSET),
    ],
)
def test_unportable_readings_are_refused_with_stable_codes(value, kwargs, code):
    with pytest.raises(MathTextImportError) as info:
        mathtext.source_markup(_text(value, **kwargs), "ctx")
    assert info.value.code == code and str(info.value).startswith(f"{code}: ctx:")


def test_plain_text_ignores_math_fonts_it_never_uses():
    text = _text(r"Cost \$5", math_fontfamily="cm")
    assert mathtext.source_text(text, "ctx") == ("Cost $5", PLAIN)


def test_a_non_default_math_style_is_refused_but_plain_text_ignores_it():
    with matplotlib.rc_context({"mathtext.default": "rm"}):
        with pytest.raises(MathTextImportError) as info:
            mathtext.source_markup(_text(r"$x$"), "ctx")
        assert info.value.code == mathtext.DEFAULT_STYLE
        assert mathtext.source_text(_text(r"Cost \$5"), "ctx") == ("Cost $5", PLAIN)
        assert mathtext.source_markup(_text("plain"), "ctx") is PLAIN


# ---------------------------------------------------------------------------------------------
# Every text-bearing record
# ---------------------------------------------------------------------------------------------


def _all_sites():
    figure, ax = _figure()
    image = ax.imshow(np.arange(12.0).reshape(3, 4), extent=(0, 4, 0, 3), aspect="auto")
    colorbar = figure.colorbar(image, ax=ax)
    colorbar.set_label(r"$\rho$ (kg m$^{-3}$)")
    ax.plot([0.5, 3.5], [0.5, 2.5], label=r"$\alpha^2$")
    ax.plot([0.5, 3.5], [2.5, 0.5], label="plain $5")
    ax.legend(title=r"$\beta$")
    ax.set_xlabel(r"time $t$ (s)")
    ax.set_ylabel(r"$\frac{a}{b}$")
    ax.set_title(r"$\sqrt{x}$ and \$5")
    ax.set_title(r"$\omega$", loc="left")
    ax.text(1.0, 1.5, r"$\int_0^1 x\,dx$")
    ax.text(0.1, 0.1, r"$\mu$", transform=ax.transAxes)
    figure.suptitle(r"Sup $\gamma$")
    return figure, ax


def test_every_text_record_carries_mathtext_with_its_string_unchanged():
    figure, ax = _all_sites()
    scene = compile_figure(figure).scene
    items = list(scene_markup_items(scene))
    assert sorted((item.kind, item.text) for item in items) == sorted(
        [
            ("axis_label", r"time $t$ (s)"),
            ("axis_label", r"$\frac{a}{b}$"),
            ("panel_text", r"$\sqrt{x}$ and \$5"),
            ("panel_text", r"$\omega$"),
            ("figure_title", r"Sup $\gamma$"),
            ("legend_title", r"$\beta$"),
            ("legend_entry", r"$\alpha^2$"),
            ("colorbar_label", r"$\rho$ (kg m$^{-3}$)"),
            ("text_visual", r"$\int_0^1 x\,dx$"),
            ("text_visual", r"$\mu$"),
        ]
    )
    owners = {item.owner_id for item in items if item.kind != "text_visual"}
    assert owners == {
        "mpl:guide:0:x",
        "mpl:guide:0:y",
        "mpl:title:0",
        "mpl:title:0:left",
        "mpl:figure-title",
        "mpl:legend:0",
        "mpl:legend:0[0]",
        "mpl:colorbar:0",
    }
    assert all(item.markup is MATH for item in items)
    (legend,) = scene.legend_guides
    assert [(e.label, e.markup) for e in legend.entries] == [
        (r"$\alpha^2$", MATH),
        ("plain $5", PLAIN),  # one dollar: Matplotlib draws it as typed
    ]


def test_plain_and_opted_out_strings_stay_plain_and_compile_as_before():
    figure, ax = _figure()
    ax.plot([0, 1], [0, 1])
    ax.set_xlabel(r"cost in $ and $\alpha$", parse_math=False)
    ax.set_ylabel("Price: $5")
    ax.set_title("title")
    scene = compile_figure(figure).scene
    assert list(scene_markup_items(scene)) == []
    x, y = sorted(scene.axis_guides, key=lambda g: g.id)
    assert (x.label_text, x.label_markup) == (r"cost in $ and $\alpha$", PLAIN)
    assert (y.label_text, y.label_markup) == ("Price: $5", PLAIN)


def test_source_texts_are_left_unchanged():
    figure, ax = _all_sites()
    from matplotlib.text import Text

    def state():
        return [
            (t.get_text(), t.get_parse_math(), t.get_usetex(), t.get_visible())
            for t in figure.findobj(Text)
        ]

    figure.draw_without_rendering()
    before = state()
    compile_figure(figure)
    assert state() == before


def test_tick_labels_keep_the_plain_unicode_path():
    figure, ax = _figure()
    ax.semilogy([1, 2, 3], [1, 100, 10000])
    ax.set_ylabel(r"$\sigma$")
    plain_figure, plain_ax = _figure()
    plain_ax.semilogy([1, 2, 3], [1, 100, 10000])
    plain_ax.set_ylabel("sigma")

    def y_guide(f):
        return next(g for g in compile_figure(f).scene.axis_guides if g.id.endswith(":y"))

    guide, plain = y_guide(figure), y_guide(plain_figure)
    assert guide.label_markup is MATH and plain.label_markup is PLAIN
    # Matplotlib's decade labels ('$\mathdefault{10^{2}}$') still travel as the log tick kind.
    assert guide.tick_spec == plain.tick_spec


def test_math_colorbar_tick_labels_preserve_markup():
    figure, ax = _figure()
    image = ax.imshow(np.arange(4.0).reshape(2, 2))
    figure.colorbar(image, ax=ax).set_ticks([0, 3], labels=["$a$", "$b$"])
    from gsp.protocol import TextMarkup

    (guide,) = compile_figure(figure).scene.colorbar_guides
    assert guide.tick_labels == ("$a$", "$b$")
    assert guide.tick_label_markups == (TextMarkup.MATHTEXT, TextMarkup.MATHTEXT)


def test_mplot3d_axis_labels_and_title_carry_mathtext():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(5, 4), dpi=100)
    ax = figure.add_subplot(projection="3d")
    ax.plot([0, 1], [0, 1], [0, 1])
    ax.set_xlabel(r"$x_1$")
    ax.set_zlabel("height")
    ax.set_title(r"$\phi$ surface")
    scene = compile_figure(figure).scene
    kinds = sorted((item.kind, item.text) for item in scene_markup_items(scene))
    assert kinds == [("axis3d_label", r"$x_1$"), ("text_visual", r"$\phi$ surface")]
    (guide,) = scene.axes3d_guides
    assert [axis.label_markup for axis in guide.axes] == [MATH, PLAIN, PLAIN]


def test_a_too_tall_figure_title_formula_widens_its_band():
    def band(title):
        figure, ax = _figure()
        ax.plot([0, 1])
        figure.suptitle(title)
        (guide,) = compile_figure(figure).scene.figure_title_guides
        return guide.rect.height

    assert band(r"Sup $x$") == pytest.approx(band("Sup x"))
    assert band(r"$\frac{\frac{a}{b}}{\frac{c}{d}}$") > band("Sup x")


# ---------------------------------------------------------------------------------------------
# Plain readings: Matplotlib's drawn string on every record, without the formula capability
# ---------------------------------------------------------------------------------------------


def _plain_sites():
    figure, ax = _figure()
    image = ax.imshow(np.arange(12.0).reshape(3, 4), extent=(0, 4, 0, 3), aspect="auto")
    colorbar = figure.colorbar(image, ax=ax)
    colorbar.set_label(r"cost \$ per m")
    colorbar.set_ticks([0, 10], labels=[r"\$0", r"\$10"])
    ax.plot([0.5, 3.5], [0.5, 2.5], label=r"Price \$5 $")
    ax.legend(title=r"\$ legend")
    ax.set_xlabel(r"Price \$5")
    ax.set_ylabel(r"raw \$", parse_math=False)
    ax.set_title("a $x\ny$ \\$b")
    ax.set_title(r"left \\$", loc="left")
    ax.text(1.0, 1.5, "two \\$\nlines \\\\$ $")
    ax.set_xticks([1, 2], [r"\$1", r"\$2"])
    figure.suptitle(r"Sup \$9 $")
    return figure, ax


def _drawn(text):
    return "\n".join(line for line, _ in _matplotlib_drawn(text))


def test_every_record_carries_matplotlibs_plain_drawn_string():
    figure, ax = _plain_sites()
    figure.draw_without_rendering()
    scene = compile_figure(figure).scene
    assert list(scene_markup_items(scene)) == []  # nothing needs the formula capability
    x, y = (next(g for g in scene.axis_guides if g.id.endswith(s)) for s in (":x", ":y"))
    assert (x.label_text, x.label_markup) == (_drawn(ax.xaxis.label), PLAIN) == ("Price $5", PLAIN)
    assert y.label_text == _drawn(ax.yaxis.label) == r"raw \$"  # parse_math=False: literal
    assert x.tick_spec.explicit_labels == ("$1", "$2")
    titles = {t.id: t.text for t in scene.panel_text_guides}
    assert titles == {"mpl:title:0": _drawn(ax.title), "mpl:title:0:left": _drawn(ax._left_title)}
    assert titles["mpl:title:0"] == "a $x\ny$ $b"
    (suptitle,) = scene.figure_title_guides
    assert suptitle.text == _drawn(figure._suptitle) == "Sup $9 $"
    (legend,) = scene.legend_guides
    texts = ax.get_legend().get_texts()
    assert legend.title == _drawn(ax.get_legend().get_title()) == "$ legend"
    assert [e.label for e in legend.entries] == [_drawn(t) for t in texts] == ["Price $5 $"]
    (colorbar,) = scene.colorbar_guides
    cax = figure.axes[1]
    assert colorbar.label == _drawn(cax.yaxis.label) == "cost $ per m"
    assert colorbar.tick_labels == ("$0", "$10")
    (text,) = [v for v in scene.visuals if isinstance(v, TextVisual)]
    assert text.markup is PLAIN and "\n".join(text.texts) == _drawn(ax.texts[0])
    assert text.texts == ("two $", r"lines \$ $")


def test_plain_readings_leave_every_source_string_unchanged():
    from matplotlib.text import Text

    figure, _ = _plain_sites()
    figure.draw_without_rendering()

    def state():
        return [(t.get_text(), t.get_parse_math(), t.get_usetex()) for t in figure.findobj(Text)]

    before = state()
    compile_figure(figure)
    assert state() == before
    assert any(r"\$" in value for value, _, _ in before)


def test_tick_labels_with_parse_math_off_stay_literal():
    figure, ax = _figure()
    ax.plot([0, 3], [0, 1])
    ax.set_xticks([1, 2], [r"\$1", r"\$2"])
    for label in ax.get_xticklabels():
        label.set_parse_math(False)
    x = next(g for g in compile_figure(figure).scene.axis_guides if g.id.endswith(":x"))
    assert x.tick_spec.explicit_labels == (r"\$1", r"\$2")


def test_mplot3d_plain_labels_title_and_ticks_take_the_drawn_string():
    from matplotlib.figure import Figure

    figure = Figure(figsize=(5, 4), dpi=100)
    ax = figure.add_subplot(projection="3d")
    ax.plot([0, 1], [0, 1], [0, 1])
    ax.set_xlabel(r"cost \$")
    ax.set_xticks([0, 1], [r"\$0", r"\$1"])
    ax.set_title(r"Price \$5 $")
    scene = compile_figure(figure).scene
    assert list(scene_markup_items(scene)) == []
    (guide,) = scene.axes3d_guides
    assert guide.axes[0].label_text == "cost $"
    assert guide.axes[0].tick_spec.explicit_labels == ("$0", "$1")
    (title,) = [v for v in scene.visuals if isinstance(v, TextVisual)]
    assert title.texts == ("Price $5 $",)
    assert ax.get_title() == r"Price \$5 $"


@pytest.mark.skipif(not HAS_REFERENCE, reason="gsp-matplotlib not installed")
def test_reference_draws_plain_text_at_matplotlib_extent():
    from matplotlib.text import Text

    figure, ax = _plain_sites()
    scene = compile_figure(figure).scene
    figure.draw_without_rendering()
    renderer = figure._get_renderer()  # noqa: SLF001
    single = [
        t
        for t in (ax.xaxis.label, ax.yaxis.label, figure._suptitle, *ax.get_legend().get_texts())
        if t.get_text()
    ]
    source = {_drawn(t): t.get_window_extent(renderer) for t in single}
    source_size = {_drawn(t): t.get_fontsize() for t in single}
    matched = set()
    drawn = {t.get_text(): t for t in _reference_render(scene).findobj(Text) if t.get_text()}
    for value, box in source.items():
        text = drawn[value]  # the reference shows exactly Matplotlib's drawn string
        assert not text.get_parse_math() and not text.get_usetex(), value
        if text.get_fontsize() == pytest.approx(source_size[value]):
            # Same font and size: the reference lays the drawn string out as Matplotlib does.
            got = text.get_window_extent()
            assert (got.width, got.height) == pytest.approx((box.width, box.height)), value
            matched.add(value)
    assert {"Price $5", r"raw \$", "Price $5 $"} <= matched


# ---------------------------------------------------------------------------------------------
# The GSP Matplotlib reference behind the native backend's generic session seam
# ---------------------------------------------------------------------------------------------


class _ReferenceSession:
    """The GSP reference renderer's capability and formula check at the native backend's
    generic session seam (test harness only).

    Capability advertisement and refusals are the reference adapter's own; the retained-update
    plumbing is stubbed. Its drawing is checked outside the native backend
    (``test_reference_draws_each_formula_at_matplotlib_extent``), as the reference opens its
    figures through pyplot.
    """

    backend_name = "gsp-matplotlib-reference-probe"

    def __init__(self):
        from gsp.backends import SessionRequest
        from gsp_matplotlib.session import MatplotlibSession

        probe = MatplotlibSession(request=SessionRequest())
        font = probe.capabilities.font_layout_capability
        probe.close()
        self.capabilities = SimpleNamespace(
            supports_extension=lambda name: True, font_layout_capability=font
        )
        self.scene, self.revision, self.closed = None, 0, False

    def _draw(self, scene):
        from gsp_matplotlib._text_markup import refuse_unrealized_text_markup

        refuse_unrealized_text_markup(scene)

    def render(self, scene):
        self._draw(scene)
        self.scene = scene

    def show(self, **kw):
        pass

    def scene_revision(self, scene_id=None):
        return self.revision

    def view2d_snapshot(self, **kw):
        return self.scene.views2d

    def update_scene_2d(self, scene, *, expected_revision, **kw):
        self._draw(scene)
        self.scene, self.revision = scene, self.revision + 1
        return self.revision

    def process_events(self):
        return not self.closed

    def close(self):
        self.closed = True


class _PlainSession(_ReferenceSession):
    """A session advertising no text markup, as a runtime without the formula engine."""

    def __init__(self):
        self.capabilities = SimpleNamespace(supports_extension=lambda name: True)
        self.scene, self.revision, self.closed = None, 0, False

    def _draw(self, scene):
        pass


@pytest.fixture
def backend():
    previous = matplotlib.get_backend()
    matplotlib.use("module://vispy2.mpl_native", force=True)
    import matplotlib.pyplot as plt
    from vispy2 import mpl_native

    plt.ioff()
    sessions = []
    kind = {"factory": _ReferenceSession}

    def factory():
        session = kind["factory"]()
        sessions.append(session)
        return session

    mpl_native.configure(session_factory=factory, warn_dense_lines=False)
    with matplotlib.rc_context():
        yield SimpleNamespace(plt=plt, sessions=sessions, kind=kind)
    plt.close("all")
    for canvas in list(mpl_native._live):
        canvas.close()
    mpl_native.configure()
    plt.switch_backend(previous)


def _reference_render(scene):
    """Draw a compiled scene with the GSP Matplotlib reference; return its figure."""
    from gsp.backends import SessionRequest
    from gsp_matplotlib.session import MatplotlibSession

    session = MatplotlibSession(request=SessionRequest())
    try:
        figure = session.render(scene).figure
        figure.canvas.draw()
        return figure
    finally:
        session.close()


@pytest.mark.skipif(not HAS_REFERENCE, reason="gsp-matplotlib not installed")
def test_reference_draws_each_formula_at_matplotlib_extent():
    from matplotlib.text import Text

    figure, ax = _figure()
    ax.plot([0, 1, 2], [1, 4, 9], label=r"$\alpha^2$")
    ax.set_xlabel(r"time $t$ (s)")
    ax.set_ylabel(r"$\frac{a}{b}$")
    ax.set_title(r"$\sqrt{x}$ and \$5")
    ax.text(0.5, 5, r"$\int_0^1 x\,dx$")
    ax.legend(title=r"$\beta$")
    figure.suptitle(r"Sup $\gamma$")
    scene = compile_figure(figure).scene
    figure.draw_without_rendering()
    renderer = figure._get_renderer()  # noqa: SLF001 - Matplotlib's own layout of the source
    source = {
        text.get_text(): text.get_window_extent(renderer)
        for text in figure.findobj(Text)
        if "$" in text.get_text()
    }
    drawn = _reference_render(scene)
    texts = {t.get_text(): t for t in drawn.findobj(Text) if "$" in t.get_text()}
    assert set(texts) == set(source) and len(source) == 7
    for value, box in source.items():
        text = texts[value]
        assert text.get_parse_math() and not text.get_usetex(), value
        got = text.get_window_extent()
        # Same mathtext layout and size: the panel geometry may differ, the formula may not.
        assert (got.width, got.height) == pytest.approx((box.width, box.height), abs=1e-6), value


@pytest.mark.skipif(not HAS_REFERENCE, reason="gsp-matplotlib not installed")
@pytest.mark.parametrize("value", ACCEPTED)
def test_reference_accepts_the_approved_v1_corpus(backend, value):
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_xlabel(value)
    backend.plt.show(block=False)
    (session,) = backend.sessions
    (guide,) = [g for g in session.scene.axis_guides if g.id.endswith(":x")]
    assert (guide.label_text, guide.label_markup) == (value, MATH)


@pytest.mark.skipif(not HAS_REFERENCE, reason="gsp-matplotlib not installed")
def test_reference_draws_the_corpus_as_matplotlib_does():
    from matplotlib.text import Text

    for value in ACCEPTED:
        figure, ax = _figure()
        ax.plot([0, 1])
        ax.set_xlabel(value)
        scene = compile_figure(figure).scene
        figure.draw_without_rendering()
        width = ax.xaxis.label.get_window_extent(figure._get_renderer()).width  # noqa: SLF001
        (text,) = [t for t in _reference_render(scene).findobj(Text) if t.get_text() == value]
        assert text.get_parse_math() and text.get_window_extent().width == pytest.approx(width)


@pytest.mark.skipif(not HAS_REFERENCE, reason="gsp-matplotlib not installed")
@pytest.mark.parametrize(("value", "construct"), DEFERRED)
def test_provider_formula_refusals_name_the_construct_and_source(backend, value, construct):
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_xlabel(value)
    figure.draw_without_rendering()  # Matplotlib itself draws the formula
    with pytest.raises(MathTextImportError) as info:
        backend.plt.show(block=False)
    code = f"mpl.text.mathtext.{construct}.unsupported"
    assert info.value.code == code
    message = str(info.value)
    assert message.startswith(f"{code}: axis_label mpl:guide:0:x: ")
    assert "GSP_TEXT_MARKUP_FORMULA_REFUSED" in message and f"construct '{construct}'" in message
    assert (session := backend.sessions[0]).closed and session.scene is None
    assert ax.get_xlabel() == value


@pytest.mark.skipif(not HAS_REFERENCE, reason="gsp-matplotlib not installed")
def test_provider_refusal_on_update_keeps_the_last_scene(backend):
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_xlabel(r"$x$")
    backend.plt.show(block=False)
    (session,) = backend.sessions
    before = session.scene
    ax.set_xlabel(r"$\widehat{x}$")
    with pytest.raises(MathTextImportError, match=r"^mpl\.text\.mathtext\.widehat\.unsupported"):
        figure.canvas.draw()
    assert session.scene is before and not session.closed
    ax.set_xlabel(r"$\hat{x}$")
    figure.canvas.draw()
    assert session.scene.axis_guides[0].label_text == r"$\hat{x}$"


def test_formulas_matplotlib_cannot_parse_fail_in_the_source_first():
    figure, ax = _figure()
    ax.set_xlabel(r"$\displaystyle\sum_i x_i$")
    with pytest.raises(ValueError, match="Unknown symbol"):
        compile_figure(figure)


def test_sessions_without_the_capability_refuse_by_name_and_never_draw(backend):
    backend.kind["factory"] = _PlainSession
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_title(r"Cost $x$")
    with pytest.raises(MathTextImportError) as info:
        backend.plt.show(block=False)
    assert info.value.code == mathtext.CAPABILITY_MISSING
    assert TEXT_MARKUP_MATHTEXT_CAPABILITY in str(info.value)
    assert "panel_text 'mpl:title:0'" in str(info.value)
    (session,) = backend.sessions
    assert session.closed and session.scene is None


def test_escaped_dollar_text_needs_no_formula_capability(backend):
    backend.kind["factory"] = _PlainSession
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_title(r"Cost \$5")
    ax.set_xlabel(r"Price \$5 $")
    backend.plt.show(block=False)
    (session,) = backend.sessions
    assert list(scene_markup_items(session.scene)) == []
    (title,) = session.scene.panel_text_guides
    x = next(g for g in session.scene.axis_guides if g.id.endswith(":x"))
    assert (title.text, x.label_text) == ("Cost $5", "Price $5 $")
    assert (ax.get_title(), ax.get_xlabel()) == (r"Cost \$5", r"Price \$5 $")


def test_sessions_without_the_capability_refuse_a_formula_added_after_show(backend):
    backend.kind["factory"] = _PlainSession
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_xlabel(r"cost $5", parse_math=False)
    backend.plt.show(block=False)
    (session,) = backend.sessions
    before = session.scene
    ax.set_xlabel(r"$x$")  # the label keeps its source opt-out: still plain
    figure.canvas.draw()
    assert session.revision == 1
    before = session.scene
    ax.set_title(r"$x$")
    with pytest.raises(MathTextImportError, match=mathtext.CAPABILITY_MISSING):
        figure.canvas.draw()
    assert session.scene is before and not session.closed


# ---------------------------------------------------------------------------------------------
# Datoviz provider diagnostics, read by message (no adapter import in the producer)
# ---------------------------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_DATOVIZ, reason="gsp-datoviz not installed")
@pytest.mark.parametrize(
    ("build", "code", "where"),
    [
        (
            lambda ax: (ax.set_yscale("log"), ax.plot([1, 2], [1, 10]), ax.text(1.5, 3, "$x$")),
            mathtext.DATA_ANCHOR,
            "DATA formula",
        ),
        (
            lambda ax: (ax.plot([1, 2]), ax.twinx().text(0.5, 0.5, r"$\beta$")),
            mathtext.DATA_ANCHOR,
            "log, symlog or twin panel",
        ),
    ],
)
def test_datoviz_data_anchor_refusals_map_to_a_source_code(build, code, where):
    from gsp_datoviz._text_markup import refuse_unrealized_text_markup

    figure, ax = _figure()
    build(ax)
    scene = compile_figure(figure).scene
    # The provider's own pre-render check; its DATA-anchor rule runs before any native call.
    with pytest.raises(Exception) as info:
        refuse_unrealized_text_markup(None, scene, (TEXT_MARKUP_MATHTEXT_CAPABILITY,))
    refusal = mathtext.provider_refusal(info.value)
    assert refusal is not None and refusal.code == code and where in str(refusal)


def test_provider_messages_map_generically_and_others_pass_through():
    refused = mathtext.provider_refusal(
        RuntimeError(
            "GSP_TEXT_MARKUP_FORMULA_REFUSED: axis_label 'mpl:guide:0:x': "
            "text.mathtext.unsupported construct 'matrix' at byte 1"
        )
    )
    assert refused.code == "mpl.text.mathtext.matrix.unsupported"
    assert str(refused).startswith(
        "mpl.text.mathtext.matrix.unsupported: axis_label mpl:guide:0:x: GSP_TEXT_MARKUP"
    )
    measured = mathtext.provider_refusal(
        RuntimeError(
            "GSP_TEXT_MARKUP_FORMULA_REFUSED: axis_label 'mpl:guide:0:x': "
            "dvz_text_measure refused the formula at 10.0 (status -3)"
        )
    )
    assert measured.code == "mpl.text.mathtext.formula.unsupported"
    assert "axis_label mpl:guide:0:x" in str(measured)
    assert mathtext.provider_refusal(ValueError("unrelated")) is None


# ---------------------------------------------------------------------------------------------
# Native runtime (GPU: run under the shared GPU lock)
# ---------------------------------------------------------------------------------------------


@pytest.fixture
def native_without_formulas(monkeypatch):
    pytest.importorskip("datoviz")
    from gsp_datoviz import _text_markup

    # The installed native runtime may now qualify; explicitly exercise the refusal gate.
    monkeypatch.setattr(_text_markup, "NATIVE_MATHTEXT_QUALIFIED", False)


@pytest.mark.skipif(not HAS_DATOVIZ, reason="gsp-datoviz not installed")
def test_native_runtime_without_qualified_formulas_refuses_before_drawing(
    backend, native_without_formulas
):
    from vispy2.session import require_session

    sessions = []

    def factory():
        session = require_session("datoviz", extra="datoviz")
        session.show = lambda **kw: pytest.fail("a refused figure opened a window")
        sessions.append(session)
        return session

    backend.kind["factory"] = factory
    figure, ax = backend.plt.subplots()
    ax.plot([0, 1])
    ax.set_xlabel(r"$\alpha$")
    with pytest.raises(MathTextImportError) as info:
        backend.plt.show(block=False)
    assert info.value.code == mathtext.CAPABILITY_MISSING
    assert TEXT_MARKUP_MATHTEXT_CAPABILITY in str(info.value)
    advertised = sessions[0].capabilities.font_layout_capability.text_markups
    assert TEXT_MARKUP_MATHTEXT_CAPABILITY not in advertised


@pytest.mark.skipif(not HAS_DATOVIZ, reason="gsp-datoviz not installed")
def test_native_runtime_without_formulas_draws_plain_escaped_text(backend, native_without_formulas):
    from vispy2.session import require_session

    sessions = []

    def factory():
        session = require_session("datoviz", extra="datoviz")
        session.show = lambda **kw: None  # offscreen: capture only, no window
        sessions.append(session)
        return session

    backend.kind["factory"] = factory
    figure, ax = backend.plt.subplots(figsize=(4, 3), dpi=100)
    ax.plot([0, 1], [0, 1])
    ax.set_xlabel(r"Price \$5 $")
    ax.set_title(r"Cost \$5")
    figure.canvas.draw()
    (session,) = sessions
    advertised = session.capabilities.font_layout_capability.text_markups
    assert TEXT_MARKUP_MATHTEXT_CAPABILITY not in advertised  # gate off: no formulas
    scene = figure.canvas._compiled.scene  # noqa: SLF001
    assert list(scene_markup_items(scene)) == []
    assert scene.panel_text_guides[0].text == "Cost $5"
    png = figure.canvas.capture_png_bytes()
    assert png.startswith(b"\x89PNG")
    assert ax.get_xlabel() == r"Price \$5 $"
