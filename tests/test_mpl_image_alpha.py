"""Per-texel image opacity follows the source Matplotlib sampler."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")

import matplotlib
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import ListedColormap
from matplotlib.figure import Figure

from vispy2.mpl_bridge import SemanticImportError, compile_figure


def _figure(values, alpha, stage="auto", interpolation="nearest", **kwargs):
    fig = Figure(figsize=(3, 2), dpi=80)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    image = ax.imshow(
        values,
        alpha=alpha,
        origin="lower",
        interpolation=interpolation,
        interpolation_stage=stage,
        **kwargs,
    )
    return fig, image


def _check_texels(fig, image):
    # Compare one texel centre per source cell with Matplotlib's image artist
    # before background compositing. No reference pixels enter the scene.
    renderer = FigureCanvasAgg(fig).get_renderer()
    rgba = image.make_image(renderer)[0]
    assert rgba.shape == (160, 240, 4)
    expected = rgba[40::80, 40::80]
    original = image.get_alpha().copy()
    (visual,) = compile_figure(fig).scene.visuals
    assert visual.image.shape == (2, 3, 4)
    np.testing.assert_array_equal(visual.image, expected)
    np.testing.assert_array_equal(image.get_alpha(), original)
    assert not np.shares_memory(visual.image, image.get_alpha())
    return visual.image


@pytest.mark.parametrize("stage", ["auto", "data", "rgba"])
@pytest.mark.parametrize("interpolation", ["nearest", "none"])
def test_scalar_alpha_applies_at_the_source_stage_including_mask(stage, interpolation):
    cmap = ListedColormap([(1, 0, 0, 0.5), (0, 0, 1, 1)]).with_extremes(bad=(0, 1, 0, 0.5))
    values = np.ma.array([[0, 1, 0], [1, 0, 1]], mask=[[0, 0, 1], [1, 0, 0]])
    alpha = np.array([[0.8, 0.25, 0.8], [0, 0.5, 1]])
    fig, image = _figure(values, alpha, stage, interpolation, cmap=cmap)
    rgba = _check_texels(fig, image)
    if stage == "rgba":
        # 3.10 replaces existing opacity, 3.11 multiplies before byte conversion.
        expected = 204 if matplotlib.__version_info__[:2] < (3, 11) else 102
    else:
        expected = 101  # uint8(0.5 * 255) * 0.8
    assert rgba[0, 0, 3] == rgba[0, 2, 3] == expected


@pytest.mark.parametrize("stage", ["data", "rgba"])
@pytest.mark.parametrize("channels", [3, 4])
@pytest.mark.parametrize("dtype", [np.uint8, np.float32, np.float64])
def test_rgb_and_rgba_array_alpha_match_source(stage, channels, dtype):
    values = np.full((2, 3, channels), [128, 64, 255, 128][:channels], dtype=dtype)
    if dtype != np.uint8:
        values /= 255
    alpha = np.array([[0.8, 0.25, 0.8], [0, 0.5, 1]], dtype=np.float32)
    _check_texels(*_figure(values, alpha, stage))


def test_transparent_bad_color_and_sibling_images_keep_source_order():
    values = np.ma.masked_equal([[0, 1, 0], [1, 0, 1]], 0)
    fig, image = _figure(values, np.full((2, 3), 0.75), "data")
    image.axes.imshow(np.ones((2, 3, 3)), alpha=np.full((2, 3), 0.5), interpolation="nearest")
    scene = compile_figure(fig).scene
    first, second = scene.visuals_for_panel(scene.panels[0].id)
    np.testing.assert_array_equal(first.image[..., 3], np.where(values.mask, 0, 191))
    np.testing.assert_array_equal(second.image[..., 3], 127)


@pytest.mark.parametrize("interpolation", ["bilinear", "hanning"])
def test_array_alpha_does_not_enable_translucent_filtered_images(interpolation):
    fig, _ = _figure(np.ones((2, 3, 3)), np.full((2, 3), 0.5), interpolation=interpolation)
    with pytest.raises(SemanticImportError, match="translucent images"):
        compile_figure(fig)


@pytest.mark.parametrize("case", ["shape", "nan", "range", "masked_rgb", "colorbar"])
def test_array_alpha_refusals(case):
    values = np.arange(6.0).reshape(2, 3)
    alpha = np.ones((2, 3))
    if case == "shape":
        alpha = alpha.T
    if case == "masked_rgb":
        values = np.ma.masked_equal(np.zeros((2, 3, 3)), 0)
    fig, image = _figure(values, alpha)
    if case in ("nan", "range"):
        image.get_alpha()[0, 0] = np.nan if case == "nan" else 2.0
    if case == "colorbar":
        fig.colorbar(image, ax=image.axes)
    with pytest.raises(
        SemanticImportError, match="per-pixel alpha|masked or nonfinite RGB|translucent"
    ):
        compile_figure(fig)


def test_data_stage_keeps_matplotlib_scalar_precision_before_normalizing():
    # Matplotlib samples narrow integer ranges through float32 even at a
    # large offset. Mapping the original int64 data would invent colours.
    values = 10**9 + np.arange(6).reshape(2, 3)
    _check_texels(*_figure(values, np.full((2, 3), 0.5), "data"))


def test_auto_stage_below_three_pixels_per_texel_uses_rgba():
    cmap = ListedColormap([(1, 0, 0, 0.5)])
    fig, image = _figure(np.zeros((80, 120)), np.full((80, 120), 0.8), cmap=cmap)
    reference = image.make_image(FigureCanvasAgg(fig).get_renderer())[0]
    (visual,) = compile_figure(fig).scene.visuals
    np.testing.assert_array_equal(visual.image, reference[1::2, 1::2])
