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
        ({"alpha": 0.5}, "translucent"),
    ],
)
def test_unsupported_colour_scales_are_refused(image_kw, reason):
    from vispy2.mpl_bridge import compile_figure

    figure = _figure(lambda f, a: _scatter_and_image(f, a, image_kw=image_kw))
    with pytest.raises(Exception, match=reason):
        compile_figure(figure)


@pytest.mark.parametrize("name", ["coolwarm", "viridis_r", "viridis"])
def test_palette_and_extremes_are_detached(name):
    import matplotlib
    from gsp.protocol import ListedPalette
    from gsp.protocol.color_mapping import map_scalar_values
    from vispy2.mpl_bridge import compile_figure

    cmap = matplotlib.colormaps[name].resampled(7).with_extremes(under="red", over="lime")
    figure = _figure(lambda f, a: _scatter_and_image(f, a, image_kw={"cmap": cmap}))
    scene = compile_figure(figure).scene
    scale = scene.color_scales[1]
    assert isinstance(scale.colormap, ListedPalette)
    assert not scale.normalize.clip
    assert scale.colormap.rgba8.shape == (7, 4)
    values = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    reference = figure.axes[1].images[0].to_rgba(values)
    figure.axes[1].images[0].set_cmap("gray")
    np.testing.assert_allclose(map_scalar_values(values, scale), reference, atol=1 / 255)


def test_masked_image_values_retained_and_square_markers_refused():
    from vispy2.mpl_bridge import compile_figure

    figure = _figure(
        lambda f, a: _scatter_and_image(f, a, scatter_kw={"marker": "s", "linewidths": 0})
    )
    with pytest.raises(Exception, match="disc markers"):
        compile_figure(figure)

    def masked(figure, axes):
        _scatter_and_image(figure, axes)
        values = np.ma.masked_less(np.asarray(axes[1].images[0].get_array()), 0)
        axes[1].images[0].set_data(values)

    image = compile_figure(_figure(masked)).scene.visuals[1]
    np.testing.assert_array_equal(image.valid, image.image >= 0)
    np.testing.assert_array_equal(image.invalid_reasons, (image.image < 0).astype(np.uint8))


@pytest.mark.parametrize(
    ("colorbar_kw", "reason"),
    [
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


def test_colorbar_offsets_and_gouraud_quad_centres_are_refused():
    from vispy2.mpl_bridge import compile_figure

    def offset(figure, axes):
        for ax in axes:
            points = ax.scatter([0, 1], [0, 1], c=[1e6, 1e6 + 1], cmap="viridis")
            figure.colorbar(points, ax=ax)

    with pytest.raises(Exception, match="offsets/multipliers"):
        compile_figure(_figure(offset))

    def mesh(figure, axes):
        for ax in axes:
            figure.colorbar(ax.pcolormesh(np.arange(6.0).reshape(2, 3), shading="gouraud"), ax=ax)

    with pytest.raises(Exception, match="Gouraud quad mesh colorbars"):
        compile_figure(_figure(mesh))


@pytest.mark.parametrize(
    ("kwargs", "orientation", "side"),
    [
        ({"orientation": "horizontal"}, "horizontal", "bottom"),
        ({"location": "top"}, "horizontal", "top"),
        ({"location": "left"}, "vertical", "left"),
        ({}, "vertical", "right"),
    ],
)
def test_colorbar_side_and_long_axis_readings(kwargs, orientation, side):
    from gsp.protocol import ColorbarOrientation, ColorbarPlacement, TextMarkup
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    image = ax.imshow([[0, 1], [2, 3]], cmap="viridis", interpolation="nearest")
    bar = figure.colorbar(image, ax=ax, label=r"$T^2$", **kwargs)
    bar.set_ticks([-1, 0, 2, 3], labels=["outside", "low", "middle", "high"])

    scene = compile_figure(figure).scene
    (guide,) = scene.colorbar_guides
    (visual,) = scene.visuals
    (scale,) = scene.color_scales
    assert guide.orientation is ColorbarOrientation(orientation)
    assert guide.placement is ColorbarPlacement(side)
    assert guide.ticks == (0, 2, 3)
    assert guide.tick_labels == ("low", "middle", "high")
    assert guide.label == r"$T^2$" and guide.label_markup is TextMarkup.MATHTEXT
    assert guide.linked_visual_ids == (visual.id,)
    assert guide.color_scale_id == visual.color_scale_id == scale.id
    np.testing.assert_array_equal(visual.image, image.get_array())


@pytest.mark.parametrize("side", ["bottom", "left"])
@pytest.mark.parametrize("shared", [True, False])
def test_colorbar_must_belong_only_to_its_mappable_axes(side, shared):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure = Figure()
    axes = figure.subplots(2, 1) if side == "bottom" else figure.subplots(1, 2)
    points = axes[1].scatter([0, 1], [0, 1], c=[0, 1], cmap="viridis")
    figure.colorbar(points, ax=axes if shared else axes[0], location=side)
    with pytest.raises(SemanticImportError, match="shared colorbar" if shared else "host differs"):
        compile_figure(figure)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda bar: bar.ax.set_xscale("symlog"), "linear Normalize"),
        (lambda bar: bar.ax.set_ylabel("other"), "titles and texts"),
        (lambda bar: bar.ax.xaxis.tick_top(), "placement side"),
    ],
)
def test_horizontal_colorbar_refusals(change, reason):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from vispy2.mpl_bridge.semantic import SemanticImportError

    figure = Figure()
    ax = figure.subplots()
    points = ax.scatter([0, 1], [0, 1], c=[0, 1], cmap="viridis")
    change(figure.colorbar(points, ax=ax, orientation="horizontal"))
    with pytest.raises(SemanticImportError, match=reason):
        compile_figure(figure)


def test_horizontal_scatter_default_ticks_and_linkage():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    ax = figure.subplots()
    points = ax.scatter([0, 1], [0, 1], c=[0, 9], cmap="plasma")
    bar = figure.colorbar(points, ax=ax, orientation="horizontal", label="Depth (m)")
    scene = compile_figure(figure).scene
    (guide,) = scene.colorbar_guides
    (visual,) = scene.visuals
    expected = tuple(t for t in bar.ax.get_xticks() if 0 <= t <= 9)
    assert guide.ticks == expected and len(expected) >= 3
    assert guide.label == "Depth (m)"
    assert guide.linked_visual_ids == (visual.id,)
    assert guide.color_scale_id == visual.color_encoding.color_scale_id
    np.testing.assert_array_equal(visual.color_encoding.values, points.get_array())


@pytest.mark.parametrize("extend", ["min", "max", "both"])
@pytest.mark.parametrize("rect", [True, False])
@pytest.mark.parametrize("kind", ["contour", "image"])
def test_extension_geometry_and_semantics(extend, rect, kind):
    from matplotlib.figure import Figure
    import matplotlib
    from vispy2.mpl_bridge import compile_figure, SemanticImportError
    from gsp.protocol.color_mapping import guide_plan

    f = Figure()
    ax = f.subplots()
    cm = matplotlib.colormaps["Blues"].with_extremes(under="red", over="lime")
    if kind == "image":
        artist = ax.imshow([[-1, 0], [1, 5]], cmap=cm, interpolation="nearest", vmin=0, vmax=3)
    else:
        artist = ax.contourf([[-1, 5], [-1, 5]], levels=[0, 1, 3], cmap=cm, extend=extend)
    bar = f.colorbar(
        artist, extend=extend, extendrect=rect, extendfrac=(0.1, 0.2), shrink=0.6, anchor=(0, 0.7)
    )
    scene = compile_figure(f).scene
    (guide,) = scene.colorbar_guides
    assert guide.anchor_fraction == 0.7 and guide.style.length_fraction == 0.6
    bands = next(iter(scene.contour_bands), None)
    plan = guide_plan(scene.color_scales[0], guide, bands=bands)
    assert plan.rectangular == rect
    assert plan.low_fraction == (0.1 if extend != "max" else 0)
    assert plan.high_fraction == (0.2 if extend != "min" else 0)
    if bands:
        np.testing.assert_array_equal(bands.edges, [0, 1, 3])
        assert set(scene.visuals[0].color_encoding.band_ordinals) == set(
            range(-int(extend != "max"), 2 + int(extend != "min"))
        )
    if extend != "max":
        assert tuple(plan.low_color) == (255, 0, 0, 255)
    if extend != "min":
        assert tuple(plan.high_color) == (0, 255, 0, 255)
    from matplotlib.patches import PathPatch

    bar.ax.add_patch(PathPatch(bar._extend_patches[0].get_path()))
    with pytest.raises(SemanticImportError, match="extra artists"):
        compile_figure(f)


@pytest.mark.parametrize("clip", [True, False])
def test_log_source_ticks_extremes_and_nonpositive_values(clip):
    from matplotlib.figure import Figure
    import matplotlib
    from matplotlib.colors import LogNorm
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol.color_mapping import guide_plan, map_scalar_values
    from gsp.protocol import TextMarkup

    f = Figure()
    ax = f.subplots()
    cm = matplotlib.colormaps["Blues"].with_extremes(under="red", over="lime", bad="magenta")
    data = np.array([[-1.0, 0.0, 0.01, 0.1], [1.0, 10.0, 100.0, 200.0]])
    image = ax.imshow(data, interpolation="nearest", norm=LogNorm(0.1, 100, clip=clip), cmap=cm)
    f.colorbar(image)
    scene = compile_figure(f).scene
    (scale,) = scene.color_scales
    (bar,) = scene.colorbar_guides
    np.testing.assert_allclose(map_scalar_values(data, scale), image.to_rgba(data), atol=1 / 255)
    assert bar.axis_transform.value == "log" and bar.minor_ticks
    assert all(m == TextMarkup.MATHTEXT for m in bar.tick_label_markups)
    plan = guide_plan(scale, bar)
    np.testing.assert_allclose(plan.positions, np.linspace(0, 1, 4), atol=1e-14)
    np.testing.assert_allclose(plan.minor_positions, (np.log10(bar.minor_ticks) + 1) / 3)


def test_log_contour_axis_overrides_uniform_spacing():
    from matplotlib.figure import Figure
    from matplotlib.colors import LogNorm
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol.color_mapping import guide_plan

    f = Figure()
    ax = f.subplots()
    obj = ax.contourf([[1, 100], [1, 100]], levels=[1, 2, 10, 100], norm=LogNorm(1, 100))
    f.colorbar(obj, spacing="uniform")
    scene = compile_figure(f).scene
    (guide,) = scene.colorbar_guides
    plan = guide_plan(scene.color_scales[0], guide, bands=scene.contour_bands[0])
    np.testing.assert_allclose(plan.edges, np.log10(obj.levels) / 2)


def test_explicit_empty_ticks_do_not_enable_autoticks():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol.color_mapping import guide_plan

    f = Figure()
    ax = f.subplots()
    bar = f.colorbar(ax.imshow([[0.0, 1.0], [2.0, 3.0]], interpolation="nearest"))
    bar.set_ticks([])
    scene = compile_figure(f).scene
    assert not len(guide_plan(scene.color_scales[0], scene.colorbar_guides[0]).ticks)


@pytest.mark.parametrize("spacing", ["uniform", "proportional"])
@pytest.mark.parametrize("extend", ["neither", "both"])
def test_explicit_guide_bands_do_not_quantize_a_log_image(spacing, extend):
    from matplotlib.colors import LogNorm
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol import ColorbarAxisTransform, ColorbarBodyKind
    from gsp.protocol.color_mapping import guide_plan, inspect_scalar_color

    f = Figure()
    ax = f.subplots()
    im = ax.imshow([[1.0, 10.0], [55.0, 100.0]], norm=LogNorm(1.0, 100.0), interpolation="nearest")
    f.colorbar(im, boundaries=[1.0, 2.0, 10.0, 100.0], spacing=spacing, extend=extend)
    scene = compile_figure(f).scene
    (guide,) = scene.colorbar_guides
    (bands,) = scene.contour_bands
    (scale,) = scene.color_scales
    assert guide.body.kind is ColorbarBodyKind.BANDS
    assert guide.axis_transform is ColorbarAxisTransform.LINEAR
    np.testing.assert_array_equal(bands.representatives, [1.5, 6.0, 55.0])
    plan = guide_plan(scale, guide, bands=bands)
    np.testing.assert_allclose(
        plan.edges, np.linspace(0, 1, 4) if spacing == "uniform" else np.array([0, 1, 9, 99]) / 99
    )
    hit = inspect_scalar_color(scene.visuals[0], {scale.id: scale}, index=(0, 1))
    assert hit.source_value == 10 and hit.band_ordinal is None
    if extend == "both":
        assert bands.low.representative == 0.5 and bands.high.representative == 100.5


def test_mesh_rounded_log_endpoint_is_refused_even_when_colors_match():
    from vispy2.mpl_bridge import SemanticImportError
    from matplotlib.colors import LogNorm
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    f = Figure()
    ax = f.subplots()
    mesh = ax.pcolormesh([[np.nextafter(0.1, 0.0), 10.0], [55.0, 100.0]], norm=LogNorm(0.1, 100))
    f.colorbar(mesh)
    with pytest.raises(SemanticImportError, match="exterior sample"):
        compile_figure(f)


@pytest.mark.parametrize("show_labels", [False, True])
def test_manual_top_colorbar_uses_drawn_ticks(show_labels):
    from gsp.protocol import ColorbarPlacement
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.add_axes((0.2, 0.15, 0.6, 0.55))
    cax = fig.add_axes((0.2, 0.75, 0.6, 0.04))
    image = ax.imshow([[0, 1]], aspect="auto")
    bar = fig.colorbar(image, cax=cax, orientation="horizontal", ticks=[0, 1])
    cax.xaxis.set_ticks_position("top")
    cax.tick_params(labeltop=show_labels)
    (guide,) = compile_figure(fig).scene.colorbar_guides
    assert guide.placement is ColorbarPlacement.TOP
    assert guide.ticks == (0, 1)
    assert guide.tick_labels == (("0", "1") if show_labels else ("", ""))
    assert bar.ticklocation == "bottom"


def test_colorbar_rejects_split_tick_sides():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    fig = Figure()
    bar = fig.colorbar(fig.subplots().imshow([[0, 1]]))
    bar.ax.tick_params(axis="y", left=True)
    with pytest.raises(SemanticImportError, match="placement side"):
        compile_figure(fig)
