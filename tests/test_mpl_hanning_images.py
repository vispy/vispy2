"""Matplotlib Hanning images import as GSP-VIS-021 HANNING at the rgba stage."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _image(width_px, interpolation="auto", alpha=None, stage="auto", columns=40):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(width_px / 100, width_px / 100), dpi=100)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_axis_off()  # The axes fill the figure: tick labels would fall off the canvas.
    data = np.random.default_rng(0).random((columns, columns))
    ax.imshow(data, interpolation=interpolation, alpha=alpha, interpolation_stage=stage)
    return figure


def _interpolation(figure):
    from vispy2.mpl_bridge import compile_figure

    (image,) = [v for v in compile_figure(figure).scene.visuals if v.id.startswith("mpl:")]
    return image.interpolation.value


def test_auto_below_3x_upsampling_becomes_hanning():
    assert _interpolation(_image(92)) == "hanning"  # 2.3 px per texel
    assert _interpolation(_image(40 * 4)) == "nearest"  # 4x: Matplotlib uses nearest


def test_downsampled_auto_becomes_hanning_down_to_4x():
    assert _interpolation(_image(100, columns=200)) == "hanning"  # 0.5 px per texel


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"alpha": 0.5}, "translucent"),
        ({"columns": 500}, "more than 4x"),
        ({"interpolation": "hanning", "stage": "data"}, "scalar data"),
    ],
)
def test_other_hanning_images_are_refused(kwargs, reason):
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(_image(100, **kwargs))
