"""PowerNorm, SymLogNorm and TwoSlopeNorm colorbars against Matplotlib's resolved guide."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import ColorbarAxisTransform, ColorbarBodyKind  # noqa: E402
from gsp.protocol.color import (  # noqa: E402
    PowerNormalize,
    SymLogNormalize,
    TwoSlopeNormalize,
)
from gsp.protocol.color_mapping import guide_plan, map_scalar_values  # noqa: E402
from matplotlib import colormaps  # noqa: E402
from matplotlib import colors as mcolors  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from vispy2.mpl_bridge import SemanticImportError, compile_figure  # noqa: E402

NORMS = {
    "power": (lambda **kw: mcolors.PowerNorm(0.5, 0.5, 8.0, **kw), PowerNormalize),
    "power2": (lambda **kw: mcolors.PowerNorm(2.2, -3.0, 8.0, **kw), PowerNormalize),
    "symlog": (
        lambda **kw: mcolors.SymLogNorm(0.03, 0.7, -5.0, 10.0, base=10, **kw),
        SymLogNormalize,
    ),
    "symlog2": (lambda **kw: mcolors.SymLogNorm(0.5, 1, -4.0, 16.0, base=2, **kw), SymLogNormalize),
    "two_slope": (lambda **kw: mcolors.TwoSlopeNorm(1.0, -4.0, 8.0), TwoSlopeNormalize),
}
DATA = np.linspace(-6.0, 20.0, 180).reshape(12, 15)
CMAP = colormaps["RdBu_r"].with_extremes(under="lime", over="magenta")


def _image(norm, data=DATA, **kwargs):
    figure = Figure()
    ax = figure.subplots()
    image = ax.imshow(data, norm=norm, cmap=CMAP, interpolation="nearest", aspect="auto")
    return figure, image, figure.colorbar(image, **kwargs)


def _plan(figure):
    scene = compile_figure(figure).scene
    (guide,), (scale,) = scene.colorbar_guides, scene.color_scales
    bands = next(iter(scene.contour_bands), None)
    return scene, scale, guide, guide_plan(scale, guide, bands=bands)


def _drawn_fraction(bar, values):
    """Position along the body in Matplotlib's own axes coordinates, before inversion."""
    axis = bar.long_axis
    transform = axis.get_transform()
    low, high = transform.transform(np.sort(axis.get_view_interval()))
    return (np.asarray(transform.transform(np.asarray(values, dtype=float))) - low) / (high - low)


@pytest.mark.parametrize("name", NORMS)
@pytest.mark.parametrize("inverted", [False, True])
@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_image_ramp_ticks_and_extensions_match_matplotlib(name, inverted, orientation):
    make, record = NORMS[name]
    figure, image, bar = _image(make(), extend="both", orientation=orientation)
    if inverted:
        bar.long_axis.set_inverted(True)
    scene, scale, guide, plan = _plan(figure)
    assert type(scale.normalize) is record and not scale.normalize.clip
    assert guide.axis_transform is ColorbarAxisTransform.NORM
    assert guide.inverted is plan.inverted is inverted
    np.testing.assert_allclose(
        map_scalar_values(DATA, scale), image.to_rgba(DATA), rtol=0, atol=1 / 255
    )
    # The ramp: one palette row per cell, evenly spaced on the normalized axis.
    np.testing.assert_allclose(plan.edges, _drawn_fraction(bar, bar._y), atol=1e-9)
    np.testing.assert_allclose(plan.edges, np.linspace(0, 1, 257), atol=1e-9)
    np.testing.assert_allclose(
        plan.colors / 255, bar.cmap(bar.norm(bar._values[bar._inside])), atol=1 / 255
    )
    vmin, vmax = image.norm.vmin, image.norm.vmax
    expected = [t for t in bar.get_ticks() if vmin <= t <= vmax]
    assert len(expected) >= 3 and guide.ticks == tuple(expected)
    np.testing.assert_allclose(plan.positions, _drawn_fraction(bar, expected), atol=1e-9)
    assert plan.low_fraction == plan.high_fraction == 0.05
    assert plan.low_color == (0, 255, 0, 255) and plan.high_color == (255, 0, 255, 255)


@pytest.mark.parametrize("name", NORMS)
def test_linear_axis_keeps_nonuniform_cells(name):
    figure, image, bar = _image(NORMS[name][0](), extend="both", extendfrac="auto")
    bar.ax.set_yscale("linear")
    _, scale, guide, plan = _plan(figure)
    assert guide.axis_transform is ColorbarAxisTransform.LINEAR
    np.testing.assert_allclose(plan.edges, _drawn_fraction(bar, bar._y), atol=1e-9)
    assert np.ptp(np.diff(plan.edges)) > 1e-4
    np.testing.assert_allclose(plan.positions, _drawn_fraction(bar, plan.ticks), atol=1e-9)
    # Extension lengths remain the normalized cell length measured by Matplotlib.
    np.testing.assert_allclose((plan.low_fraction, plan.high_fraction), 1 / 256, rtol=1e-6)


@pytest.mark.parametrize("name", ["power", "symlog"])
def test_clipping_norm_uses_end_rows(name):
    figure, image, _ = _image(NORMS[name][0](clip=True))
    _, scale, _, plan = _plan(figure)
    assert scale.normalize.clip
    np.testing.assert_allclose(map_scalar_values(DATA, scale), image.to_rgba(DATA), atol=1 / 255)
    assert plan.low_color == tuple(plan.colors[0]) and plan.high_color == tuple(plan.colors[-1])


def test_two_slope_ignores_the_source_clip_flag():
    norm = mcolors.TwoSlopeNorm(1.0, -4.0, 8.0)
    norm.clip = True
    figure, image, _ = _image(norm)
    _, scale, _, _ = _plan(figure)
    np.testing.assert_allclose(map_scalar_values(DATA, scale), image.to_rgba(DATA), atol=1 / 255)


@pytest.mark.parametrize("name", NORMS)
@pytest.mark.parametrize("spacing", ["uniform", "proportional"])
def test_explicit_boundaries_stay_independent_of_the_norm(name, spacing):
    boundaries = [0.5, 1.0, 3.0, 8.0]
    figure, _, bar = _image(NORMS[name][0](), boundaries=boundaries, spacing=spacing)
    _, _, guide, plan = _plan(figure)
    assert guide.body.kind is ColorbarBodyKind.BANDS
    assert guide.axis_transform is ColorbarAxisTransform.LINEAR
    np.testing.assert_allclose(plan.edges, _drawn_fraction(bar, boundaries), atol=1e-9)
    np.testing.assert_allclose(plan.colors / 255, bar.cmap(bar.norm(bar._values)), atol=1 / 255)


def _gallery_mesh(kind):
    """The stock normalization example's data shapes, norms and colorbar options."""
    n = 100
    if kind == "power":
        x, y = np.mgrid[0 : 3 : complex(0, n), 0 : 2 : complex(0, n)]
        z = (1 + np.sin(y * 10)) * x**2
        options = ({}, {"norm": mcolors.PowerNorm(gamma=0.5)})
        return x, y, z, "PuBu_r", options, "max"
    x, y = np.mgrid[-3 : 3 : complex(0, n), -2 : 2 : complex(0, n)]
    z = (5 * np.exp(-(x**2) - y**2) - np.exp(-((x - 1) ** 2) - (y - 1) ** 2)) * 2
    norm = (
        mcolors.SymLogNorm(linthresh=0.015, vmin=-10.0, vmax=10.0, base=10)
        if kind == "symlog"
        else mcolors.TwoSlopeNorm(0)
    )
    return x, y, z, "RdBu_r", ({"vmin": -np.max(z)}, {"norm": norm}), "both"


@pytest.mark.parametrize("kind", ["power", "symlog", "two_slope"])
def test_meshes_beside_linear_colorbars_compile(kind):
    x, y, z, cmap, options, extend = _gallery_mesh(kind)
    figure = Figure()
    meshes = []
    for ax, kwargs in zip(figure.subplots(2, 1), options):
        meshes.append(ax.pcolormesh(x, y, z, cmap=cmap, shading="nearest", **kwargs))
        figure.colorbar(meshes[-1], ax=ax, extend=extend, label="value")
    scene = compile_figure(figure).scene
    assert [g.axis_transform.value for g in scene.colorbar_guides] == ["linear", "norm"]
    for mesh, scale, guide in zip(meshes, scene.color_scales, scene.colorbar_guides):
        plan = guide_plan(scale, guide)
        np.testing.assert_allclose(map_scalar_values(z, scale), mesh.to_rgba(z), atol=1 / 255)
        np.testing.assert_allclose(
            plan.positions, _drawn_fraction(mesh.colorbar, guide.ticks), atol=1e-9
        )
        assert len(guide.ticks) >= 3 and bool(plan.low_fraction) is (extend == "both")
    if kind == "symlog":
        assert guide.ticks[0] == -10 and guide.ticks[-1] == 10 and 0 in guide.ticks


def test_contour_fill_uses_transformed_colors_on_its_own_axis():
    figure = Figure()
    ax = figure.subplots()
    norm = mcolors.TwoSlopeNorm(1, -4, 8)
    contours = ax.contourf([[-4, 8], [-4, 8]], levels=[-4, -1, 1, 8], norm=norm)
    figure.colorbar(contours)
    _, scale, guide, plan = _plan(figure)
    assert type(scale.normalize) is TwoSlopeNormalize
    assert guide.body.kind is ColorbarBodyKind.BANDS
    np.testing.assert_allclose(plan.colors / 255, contours.get_facecolor(), atol=1 / 255)


class _CustomPower(mcolors.PowerNorm):
    def __call__(self, value, clip=None):
        return super().__call__(value, clip) ** 2


@pytest.mark.parametrize(
    ("norm", "change", "reason"),
    [
        (lambda: _CustomPower(0.5, 0, 8), None, "only linear Normalize"),
        (lambda: mcolors.AsinhNorm(1, -5, 5), None, "only linear Normalize"),
        (
            lambda: mcolors.SymLogNorm(0.1, 1, -5, 5),
            lambda bar: bar.ax.set_yscale("symlog", linthresh=2),
            "axis scale differs",
        ),
        (
            lambda: mcolors.PowerNorm(0.5, 1, 8),
            lambda bar: bar.ax.set_yscale("log"),
            "axis scale differs",
        ),
        (
            lambda: mcolors.TwoSlopeNorm(1, -4, 8),
            lambda bar: bar.ax.set_ylim(-2, 8),
            "limits differ",
        ),
        (lambda: mcolors.PowerNorm(0.02, 1, 8), None, "collapses adjacent"),
    ],
)
def test_unrepresented_transformed_guides_are_refused(norm, change, reason):
    figure, _, bar = _image(norm())
    if change is not None:
        change(bar)
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


def test_lossy_source_endpoint_is_refused():
    # float32(0.1) exceeds vmax, but Matplotlib normalizes it in float32 to exactly 1.
    data = np.array([[0.0, 0.1], [0.05, 0.02]], dtype=np.float32)
    figure, _, _ = _image(mcolors.PowerNorm(0.5, 0, 0.1), data)
    with pytest.raises(SemanticImportError, match="domain endpoint"):
        compile_figure(figure)
