"""Matplotlib minor ticks and symlog axes imported as GSP-SCENE-034 tick specs."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build, figsize=(6.4, 4.8)):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=figsize, dpi=100.0)
    ax = figure.subplots()
    build(ax)
    return compile_figure(figure), ax


def _guide(compiled, dimension):
    return next(g for g in compiled.scene.axis_guides if g.dimension.value == dimension)


def _refused(build, match):
    from vispy2.mpl_bridge.semantic import SemanticImportError

    with pytest.raises(SemanticImportError, match=match):
        _compile(build)


def _codes(compiled):
    return {d.code for d in compiled.report}


def test_auto_minor_locator_stays_automatic():
    from gsp.protocol import MinorTickKind
    from matplotlib.ticker import AutoMinorLocator

    compiled, _ = _compile(
        lambda ax: (ax.plot([0, 100]), ax.xaxis.set_minor_locator(AutoMinorLocator()))
    )
    minor = _guide(compiled, "x").tick_spec.minor
    assert minor.kind is MinorTickKind.AUTO_LINEAR_V1 and minor.divisions is None
    assert _guide(compiled, "y").tick_spec.minor is None  # Default: no minor ticks.
    assert "native-auto-minor-ticks" in _codes(compiled)
    compiled, _ = _compile(
        lambda ax: (ax.plot([0, 1]), ax.yaxis.set_minor_locator(AutoMinorLocator(3)))
    )
    assert _guide(compiled, "y").tick_spec.minor.divisions == 3


def test_minorticks_on_and_fixed_minor_ticks():
    from gsp.protocol import MinorTickKind
    from matplotlib.ticker import FixedLocator

    compiled, _ = _compile(lambda ax: (ax.plot([0, 1]), ax.xaxis.minorticks_on()))
    assert _guide(compiled, "x").tick_spec.minor.kind is MinorTickKind.AUTO_LINEAR_V1
    compiled, _ = _compile(
        lambda ax: (ax.plot([0, 1]), ax.xaxis.set_minor_locator(FixedLocator([0.1, 0.3, 2.0])))
    )
    minor = _guide(compiled, "x").tick_spec.minor
    assert minor.kind is MinorTickKind.EXPLICIT and minor.values == (0.1, 0.3, 2.0)


def test_multiple_locator_minors_keep_the_whole_lattice_and_one_view_span_beyond():
    """Minor ticks under Matplotlib majors stay (native majors may sit elsewhere), and the
    lattice continues one view span past each edge so panning keeps the source positions."""
    from gsp.protocol import MinorTickKind
    from matplotlib.ticker import MultipleLocator

    compiled, ax = _compile(
        lambda ax: (
            ax.plot([0, 7]),
            ax.set_ylim(0, 7),
            ax.yaxis.set_minor_locator(MultipleLocator(0.5)),
        )
    )
    minor = _guide(compiled, "y").tick_spec.minor
    assert minor.kind is MinorTickKind.EXPLICIT
    assert minor.values == pytest.approx(np.arange(-7.0, 14.01, 0.5))
    assert "native-fixed-minor-ticks" in _codes(compiled)


def test_multiple_locator_minor_extension_stays_within_the_native_cap():
    from gsp.protocol import MAX_EXPLICIT_MINOR_TICKS
    from matplotlib.ticker import MultipleLocator

    compiled, ax = _compile(
        lambda ax: (
            ax.plot([0, 10]),
            ax.set_xlim(0, 10),
            ax.xaxis.set_minor_locator(MultipleLocator(0.1)),
        )
    )
    values = _guide(compiled, "x").tick_spec.minor.values
    assert len(values) <= MAX_EXPLICIT_MINOR_TICKS
    assert min(values) < 0.0 and max(values) > 10.0
    in_view = [v for v in values if -1e-9 <= v <= 10.0 + 1e-9]
    assert in_view == pytest.approx(np.arange(0.0, 10.01, 0.1))


@pytest.mark.parametrize(
    ("build", "match"),
    [
        (
            lambda ax: (
                ax.plot([0, 1]),
                ax.minorticks_on(),
                ax.tick_params(which="minor", bottom=False, left=False),
                ax.grid(which="minor"),
            ),
            "minor grid lines without minor tick marks",
        ),
        (
            lambda ax: (
                ax.plot([0, 1]),
                ax.xaxis.set_minor_locator(__import__("matplotlib.ticker").ticker.LinearLocator(7)),
            ),
            "unsupported minor locator LinearLocator",
        ),
        (
            lambda ax: (
                ax.plot([0, 1]),
                ax.xaxis.set_minor_locator(
                    __import__("matplotlib.ticker").ticker.MultipleLocator(0.001)
                ),
            ),
            "exceed the 128",
        ),
        (
            lambda ax: (
                ax.plot([0, 1]),
                ax.set_xticks([]),
                ax.xaxis.set_minor_locator(
                    __import__("matplotlib.ticker").ticker.FixedLocator([0.5])
                ),
            ),
            "minor ticks without major ticks",
        ),
        (
            lambda ax: (
                ax.plot([0, 1]),
                ax.xaxis.set_minor_locator(
                    __import__("matplotlib.ticker").ticker.AutoMinorLocator()
                ),
                ax.xaxis.set_minor_formatter("{x:.2f}"),
            ),
            "minor",
        ),
    ],
)
def test_unsupported_minor_ticks_are_refused(build, match):
    _refused(build, match)


def test_symlog_axes_import_with_automatic_symlog_ticks():
    from gsp.protocol import AxisScale, MinorTickKind, TickSpecKind

    def build(ax):
        x = np.linspace(-60, 60, 201)
        ax.plot(x, x + 60)
        ax.set_xscale("symlog", linthresh=1, linscale=0.5)

    compiled, _ = _compile(build)
    view = compiled.scene.views2d[0]
    assert view.x_scale == AxisScale.symlog(10.0, 1.0, 0.5)
    spec = _guide(compiled, "x").tick_spec
    assert spec.kind is TickSpecKind.AUTO_SYMLOG_V1 and spec.minor is None
    assert "native-auto-symlog-ticks" in _codes(compiled)

    def with_subs(ax):
        build(ax)
        ax.xaxis.get_minor_locator().set_params(subs=[2, 3, 4, 5, 6, 7, 8, 9])

    compiled, _ = _compile(with_subs)
    minor = _guide(compiled, "x").tick_spec.minor
    assert minor.kind is MinorTickKind.AUTO_SYMLOG_V1 and minor.subs == tuple(range(2, 10))


def test_symlog_views_inside_the_linear_region_are_refused():
    """Matplotlib labels vmin and vmax as c×b^e there: outside the v1 import."""
    _refused(
        lambda ax: (
            ax.plot([-1, 1], [0, 1]),
            ax.set_xscale("symlog", linthresh=5),
            ax.set_xlim(-3, 4),
        ),
        "symlog tick labels other than 0 and plain decades",
    )


def test_symlog_scene_renders_through_the_matplotlib_reference():
    import matplotlib.pyplot as plt
    from gsp.backends import SessionRequest

    gsp_matplotlib = pytest.importorskip("gsp_matplotlib.session")

    def build(ax):
        x = np.linspace(-60, 60, 201)
        ax.plot(x, x + 60)
        ax.set_xscale("symlog")

    compiled, source = _compile(build)
    session = gsp_matplotlib.MatplotlibSession(request=SessionRequest())
    try:
        result = session.render(compiled.scene)
        result.figure.canvas.draw()
        (ax,) = result.figure.axes
        assert ax.get_xscale() == "symlog"
        low, high = source.get_xlim()
        expected = [v for v in source.get_xticks() if low <= v <= high]
        assert list(ax.get_xticks()) == expected and len(expected) >= 5
        plt.close(result.figure)
    finally:
        session.close()


def test_minor_grid_is_carried_with_its_style():
    """GSP-SCENE-036: minor grid lines follow the drawn minor ticks."""
    from matplotlib.colors import to_rgba

    compiled, _ = _compile(
        lambda ax: (
            ax.plot([0, 1]),
            ax.minorticks_on(),
            ax.grid(which="minor", color="0.5", alpha=0.3, linewidth=0.5, linestyle=":"),
        )
    )
    for guide in compiled.scene.axis_guides:
        assert guide.minor_grid_visible and not guide.grid_visible
        assert guide.style.minor_grid_rgba == pytest.approx(to_rgba("0.5", 0.3))
        assert guide.style.minor_grid_width_px == pytest.approx(0.5 * 100 / 72)
        assert guide.style.minor_grid_dash is not None
