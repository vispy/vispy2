"""Colorbars as GSP colour scales and colorbar guides: exact subset and refusals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _figure(build):
    from matplotlib.figure import Figure

    figure = Figure(figsize=(8, 4))
    build(figure, figure.subplots(1, 2))
    return figure


def _scatter_and_image(figure, axes, *, image_kw=None, scatter_kw=None):
    rng = np.random.default_rng(3)
    points = axes[0].scatter(
        *rng.normal(size=(2, 40)), c=np.linspace(0, 9, 40), cmap="plasma", **(scatter_kw or {})
    )
    figure.colorbar(points, ax=axes[0], label="Depth (m)")
    image = axes[1].imshow(
        rng.normal(size=(12, 18)),
        aspect="auto",
        interpolation="nearest",
        **({"cmap": "viridis", "vmin": -1, "vmax": 1} | (image_kw or {})),
    )
    figure.colorbar(image, ax=axes[1])
    return points, image


def test_scatter_and_image_keep_scalar_values_scales_and_guides():
    from gsp.protocol import ColorMapId, ImageVisual, PointVisual
    from gsp.protocol.color_mapping import map_scalar_values
    from vispy2.mpl_bridge import compile_figure

    held = {}
    figure = _figure(lambda f, a: held.update(zip(("points", "image"), _scatter_and_image(f, a))))
    compiled = compile_figure(figure)
    scene = compiled.scene
    points, image = scene.visuals
    assert isinstance(points, PointVisual) and points.colors is None
    assert isinstance(image, ImageVisual) and image.image.ndim == 2
    np.testing.assert_array_equal(points.color_encoding.values, held["points"].get_array())
    np.testing.assert_array_equal(image.image, held["image"].get_array())
    scales = {s.id: s for s in scene.color_scales}
    plasma = scales[points.color_encoding.color_scale_id]
    viridis = scales[image.color_scale_id]
    assert plasma.colormap.id is ColorMapId.PLASMA
    assert (plasma.normalize.vmin, plasma.normalize.vmax) == (0, 9)
    assert (viridis.normalize.vmin, viridis.normalize.vmax) == (-1, 1)
    # GSP's canonical mapping is Matplotlib's own lookup within one LUT unit.
    for artist, scale in ((held["points"], plasma), (held["image"], viridis)):
        values = np.asarray(artist.get_array())
        ours = np.rint(map_scalar_values(values, scale) * 255)
        reference = artist.to_rgba(values, bytes=True).astype(float)
        assert np.abs(ours - reference).max() <= 1
    first, second = scene.colorbar_guides
    assert first.panel_id != second.panel_id
    assert first.linked_visual_ids == (points.id,) and first.label == "Depth (m)"
    expected = [t for t in held["points"].colorbar.get_ticks() if 0 <= t <= 9]
    assert first.ticks == tuple(expected) and len(expected) >= 3
    assert second.tick_labels[0] == "−1.00" and second.ticks[-1] == 1.0
    assert len(scene.panels) == 2
    assert sum(d.code == "native-colorbar" for d in compiled.report) == 2


@pytest.mark.parametrize(
    ("image_kw", "reason"),
    [
        ({"cmap": "coolwarm"}, "colormap must be one of"),
        ({"cmap": "viridis_r"}, "colormap must be one of"),
        ({"alpha": 0.5}, "translucent"),
        # A log colorbar also has minor ticks; either refusal is correct.
        ({"vmin": None, "vmax": None, "norm": "log"}, "linear Normalize|minor ticks"),
    ],
)
def test_unsupported_colour_scales_are_refused(image_kw, reason):
    from vispy2.mpl_bridge import compile_figure

    if image_kw.get("norm") == "log":
        from matplotlib.colors import LogNorm

        image_kw = {"norm": LogNorm(0.1, 2), "vmin": None, "vmax": None}
    figure = _figure(lambda f, a: _scatter_and_image(f, a, image_kw=image_kw))
    with pytest.raises(Exception, match=reason):
        compile_figure(figure)


def test_custom_extremes_masked_values_and_square_markers_are_refused():
    import matplotlib
    from vispy2.mpl_bridge import compile_figure

    cmap = matplotlib.colormaps["viridis"].with_extremes(under="red")
    for image_kw, scatter_kw, reason in (
        ({"cmap": cmap}, None, "without custom extremes"),
        (None, {"marker": "s", "linewidths": 0}, "disc markers"),
    ):
        figure = _figure(
            lambda f, a, i=image_kw, s=scatter_kw: _scatter_and_image(
                f, a, image_kw=i, scatter_kw=s
            )
        )
        with pytest.raises(Exception, match=reason):
            compile_figure(figure)

    def masked(figure, axes):
        _scatter_and_image(figure, axes)
        values = np.ma.masked_less(np.asarray(axes[1].images[0].get_array()), 0)
        axes[1].images[0].set_data(values)

    with pytest.raises(Exception, match="masked colour-mapped values"):
        compile_figure(_figure(masked))


@pytest.mark.parametrize(
    ("colorbar_kw", "reason"),
    [
        ({"orientation": "horizontal"}, "vertical right-hand"),
        ({"location": "left"}, "vertical right-hand"),
        ({"extend": "both"}, "extensions"),
        ({"drawedges": True}, "edges"),
    ],
)
def test_unsupported_colorbar_forms_are_refused(colorbar_kw, reason):
    from vispy2.mpl_bridge import compile_figure

    def build(figure, axes):
        for ax in axes:
            points = ax.scatter([0, 1], [0, 1], c=[0, 1], cmap="viridis")
            figure.colorbar(points, ax=ax, **colorbar_kw)

    with pytest.raises(Exception, match=reason):
        compile_figure(_figure(build))


def test_colorbar_offsets_and_unsupported_mappables_are_refused():
    from vispy2.mpl_bridge import compile_figure

    def offset(figure, axes):
        for ax in axes:
            points = ax.scatter([0, 1], [0, 1], c=[1e6, 1e6 + 1], cmap="viridis")
            figure.colorbar(points, ax=ax)

    with pytest.raises(Exception, match="offsets/multipliers"):
        compile_figure(_figure(offset))

    def mesh(figure, axes):
        for ax in axes:
            figure.colorbar(ax.pcolormesh(np.arange(6.0).reshape(2, 3)), ax=ax)

    with pytest.raises(Exception, match="colorbars for mesh artists"):
        compile_figure(_figure(mesh))
