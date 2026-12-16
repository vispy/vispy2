"""Matplotlib bilinear images imported as GSP LINEAR only where rgba-stage sampling matches."""

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")


def _figure(data, *, size=(4.0, 4.0), dpi=100, **kwargs):
    from matplotlib.figure import Figure

    figure = Figure(figsize=size, dpi=dpi)
    ax = figure.add_axes((0.1, 0.1, 0.8, 0.8))
    image = ax.imshow(data, interpolation="bilinear", **kwargs)
    return figure, image


def _images(figure):
    from gsp.protocol import ImageVisual
    from vispy2.mpl_bridge import compile_figure

    return [v for v in compile_figure(figure).scene.visuals if isinstance(v, ImageVisual)]


def test_opaque_rgb_upsampled_image_becomes_linear():
    from gsp.protocol import ImageInterpolation

    rgb = (np.random.default_rng(0).random((8, 8, 3)) * 255).astype(np.uint8)
    figure, _ = _figure(rgb)
    (image,) = _images(figure)
    assert image.interpolation is ImageInterpolation.LINEAR


def test_scalar_image_below_3x_uses_the_rgba_stage_and_becomes_linear():
    from gsp.protocol import ImageInterpolation

    # 320 display px over 160 texels: 2x upsampling, so the auto stage is 'rgba'.
    figure, _ = _figure(np.random.default_rng(1).random((160, 160)), vmin=0, vmax=1)
    (image,) = _images(figure)
    assert image.interpolation is ImageInterpolation.LINEAR


def test_scalar_image_at_3x_or_more_uses_the_data_stage_and_is_refused():
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, _ = _figure(np.random.default_rng(2).random((20, 20)), vmin=0, vmax=1)
    with pytest.raises(SemanticImportError, match="interpolation_stage 'data'"):
        compile_figure(figure)
    figure, _ = _figure(
        np.random.default_rng(2).random((20, 20)), vmin=0, vmax=1, interpolation_stage="rgba"
    )
    assert len(_images(figure)) == 1


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (lambda: _figure(np.zeros((8, 8, 4), dtype=np.uint8) + 128), "translucent"),
        (lambda: _figure(np.zeros((800, 800, 3), dtype=np.uint8)), "upsampled"),
    ],
)
def test_translucent_or_downsampled_bilinear_images_are_refused(build, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    figure, _ = build()
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


def test_scalar_rgba_stage_preserves_uniform_artist_opacity():
    from gsp.protocol import ImageInterpolation

    data = np.linspace(0, 1, 160**2).reshape(160, 160)
    figure, source = _figure(data, alpha=0.9)
    (image,) = _images(figure)
    assert image.interpolation is ImageInterpolation.LINEAR
    expected = source.to_rgba(data, bytes=True)
    expected[..., 3] = 229
    np.testing.assert_array_equal(image.image, expected)


@pytest.mark.parametrize("masked", [True, False])
def test_uniform_opacity_does_not_override_bilinear_refusals(masked):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    data = np.arange(16.0).reshape(4, 4)
    if masked:
        data[0, 0] = np.nan
    figure, _ = _figure(data, alpha=0.9, interpolation_stage="rgba" if masked else "data")
    with pytest.raises(SemanticImportError, match="translucent" if masked else "before colour"):
        compile_figure(figure)
