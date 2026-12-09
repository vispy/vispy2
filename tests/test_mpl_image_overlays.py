"""Opaque images composited with other opaque artists in painter order."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure(image_zorder=0, **image_kw):
    from matplotlib.figure import Figure

    figure = Figure()
    ax = figure.subplots()
    ax.imshow(
        np.arange(12.0).reshape(3, 4),
        extent=(0, 4, 0, 3),
        interpolation="nearest",
        aspect="auto",
        zorder=image_zorder,
        **({"cmap": "viridis"} | image_kw),
    )
    ax.plot([0, 4], [1, 2], color="red", zorder=2)
    ax.bar([1], [2], color="green", zorder=1)
    return figure


@pytest.mark.parametrize(("image_zorder", "expected"), [(0, 0), (3, 2)])
def test_opaque_image_keeps_painter_order_with_lines_and_bars(image_zorder, expected):
    from gsp.protocol import ImageVisual
    from vispy2.mpl_bridge import compile_figure

    scene = compile_figure(_figure(image_zorder)).scene
    order = {a.visual_id: a.z_order for a in scene.attachments}
    (image,) = [v for v in scene.visuals if isinstance(v, ImageVisual)]
    assert order[image.id] == expected


def test_colour_scaled_image_with_contours_and_colorbar():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    x = np.linspace(-2, 2, 30)
    field = np.exp(-(x[None, :] ** 2) - x[:, None] ** 2)
    image = ax.imshow(
        field,
        extent=(-2, 2, -2, 2),
        origin="lower",
        interpolation="nearest",
        aspect="auto",
        cmap="magma",
        vmin=0,
        vmax=1,
    )
    ax.contour(x, x, field, levels=4, colors="white")
    figure.colorbar(image, ax=ax)
    scene = compile_figure(figure).scene
    assert [type(v).__name__ for v in scene.visuals][0] == "ImageVisual"
    assert len(scene.colorbar_guides) == 1


@pytest.mark.parametrize(
    ("image_kw", "reason"),
    [
        ({"alpha": 0.5}, "translucent or masked images"),
        ({"cmap": "viridis", "vmin": 5, "vmax": 20}, None),
    ],
)
def test_translucent_or_masked_images_with_other_artists_are_refused(image_kw, reason):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    if reason is None:  # Masked texels resolve to the transparent bad colour.
        figure = Figure()
        ax = figure.subplots()
        values = np.ma.masked_less(np.arange(12.0).reshape(3, 4), 3)
        ax.imshow(values, interpolation="nearest", aspect="auto")
        ax.plot([0, 3], [0, 2])
        reason = "translucent or masked images"
    else:
        figure = _figure(**image_kw)
    with pytest.raises(Exception, match=reason):
        compile_figure(figure)


def test_two_images_with_other_artists_are_refused():
    from vispy2.mpl_bridge import compile_figure

    figure = _figure()
    figure.axes[0].imshow(
        np.zeros((2, 2)), extent=(0, 1, 0, 1), interpolation="nearest", aspect="auto"
    )
    with pytest.raises(Exception, match="more than one image"):
        compile_figure(figure)
