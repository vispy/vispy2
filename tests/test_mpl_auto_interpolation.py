"""Matplotlib 'auto' image interpolation resolved exactly from the drawn geometry."""

from __future__ import annotations

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")

from gsp.protocol import ImageInterpolation  # noqa: E402

from vispy2.mpl_bridge.image_extraction import _resolved_auto_interpolation  # noqa: E402
from vispy2.mpl_bridge.semantic import compile_figure  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_rcparams():
    with matplotlib.rc_context():
        yield


def _figure(shape, interpolation="auto", figsize=(4, 4)):
    import matplotlib.pyplot as plt

    figure, ax = plt.subplots(figsize=figsize, dpi=100)
    image = ax.imshow(
        np.arange(np.prod(shape), dtype=float).reshape(shape), interpolation=interpolation
    )
    figure.canvas.draw()
    return figure, image


def test_strong_upsampling_resolves_to_nearest_and_imports() -> None:
    figure, image = _figure((8, 8))
    assert _resolved_auto_interpolation(image) == "nearest"
    compiled = compile_figure(figure)
    (visual,) = [v for v in compiled.scene.visuals if type(v).__name__ == "ImageVisual"]
    assert visual.interpolation is ImageInterpolation.NEAREST


@pytest.mark.parametrize("interpolation", ["auto", "antialiased"])
def test_weak_upsampling_or_downsampling_resolves_to_hanning_and_imports(interpolation) -> None:
    figure, image = _figure((150, 150), interpolation)  # about 1.6x: Agg applies Hanning.
    assert _resolved_auto_interpolation(image) == "hanning"
    compiled = compile_figure(figure)  # GSP-VIS-021 at the rgba stage
    (visual,) = [v for v in compiled.scene.visuals if type(v).__name__ == "ImageVisual"]
    assert visual.interpolation is ImageInterpolation.HANNING


def test_resolution_matches_matplotlib_rule() -> None:
    # Matplotlib itself: compare against an explicit 'nearest' render pixel for pixel.
    for shape in ((8, 8), (40, 40), (300, 300)):
        figure, image = _figure(shape)
        auto = np.asarray(figure.canvas.buffer_rgba()).copy()
        image.set_interpolation(_resolved_auto_interpolation(image))
        figure.canvas.draw()
        assert np.array_equal(auto, np.asarray(figure.canvas.buffer_rgba()))
