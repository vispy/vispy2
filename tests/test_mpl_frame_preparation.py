"""Independent checks of frame geometry preparation and immutable data reuse."""

from typing import Any

import numpy as np
import pytest
from test_mpl_bridge_controller import OutcomeSession, open_matplotlib_session
from test_mpl_bridge_mutation import (
    attach,
    build_mutable,
    image_of,
    mutate_data,
    scatter_of,
)


@pytest.fixture
def proxy() -> Any:
    for session in open_matplotlib_session():
        yield OutcomeSession(session)


def test_geometry_preparation_omits_image_pixels_without_visibility_changes(monkeypatch):
    from matplotlib.image import AxesImage
    from vispy2.mpl_bridge.raster import source_transaction
    from vispy2.mpl_bridge.startup import initial_draw, prepare_layout

    fig = build_mutable()
    image = image_of(fig)
    calls = {"pixels": 0, "visibility": 0}
    make_image, set_visible = AxesImage.make_image, AxesImage.set_visible

    def pixels(self, *args, **kwargs):
        if self is image:
            calls["pixels"] += 1
        return make_image(self, *args, **kwargs)

    def visibility(self, *args, **kwargs):
        if self is image:
            calls["visibility"] += 1
        return set_visible(self, *args, **kwargs)

    monkeypatch.setattr(AxesImage, "make_image", pixels)
    monkeypatch.setattr(AxesImage, "set_visible", visibility)
    with source_transaction(fig) as agg:
        report = prepare_layout(fig, agg)
        assert report.reason == "qualified stock geometry preparation"
        assert calls == {"pixels": 0, "visibility": 0}
        fast_box = fig.axes[0].bbox.bounds
        initial_draw(fig, agg, fast_layout=False)
        assert calls["pixels"] > 0, "positive control must process the source image"
        np.testing.assert_allclose(fig.axes[0].bbox.bounds, fast_box, rtol=0, atol=0.01)


@pytest.mark.parametrize(
    "fallback", ["unresolved_norm", "custom_locator", "nonlinear", "custom_formatter"]
)
def test_unqualified_geometry_uses_existing_draw(monkeypatch, fallback):
    from matplotlib.colors import Normalize
    from matplotlib.image import AxesImage
    from vispy2.mpl_bridge.raster import source_transaction
    from vispy2.mpl_bridge.startup import prepare_layout

    fig = build_mutable()
    image = image_of(fig)
    if fallback == "unresolved_norm":
        image.set_norm(Normalize())
    elif fallback == "custom_locator":
        fig.axes[0].set_axes_locator(lambda ax, renderer: ax.get_position(original=True))
    elif fallback == "custom_formatter":
        from matplotlib.ticker import FuncFormatter

        fig.axes[0].xaxis.set_major_formatter(FuncFormatter(lambda value, _: str(value)))
    else:
        fig.axes[0].set_xscale("symlog")
    calls = []
    original = AxesImage.make_image

    def pixels(self, *args, **kwargs):
        if self is image:
            calls.append(True)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(AxesImage, "make_image", pixels)
    with source_transaction(fig) as agg:
        report = prepare_layout(fig, agg)
        assert report.reason != "qualified stock geometry preparation"
        assert calls, "fallback must traverse the ordinary image draw"


def readers(monkeypatch, fig):
    from matplotlib.collections import PathCollection
    from matplotlib.image import AxesImage

    counts = {"points": 0, "image": 0}
    offsets, rgba = PathCollection.get_offsets, AxesImage.to_rgba

    def point_read(self, *args, **kwargs):
        if self is scatter_of(fig):
            counts["points"] += 1
        return offsets(self, *args, **kwargs)

    def image_read(self, *args, **kwargs):
        if self is image_of(fig):
            counts["image"] += 1
        return rgba(self, *args, **kwargs)

    monkeypatch.setattr(PathCollection, "get_offsets", point_read)
    monkeypatch.setattr(AxesImage, "to_rgba", image_read)
    return counts


def test_source_limit_changes_do_not_read_or_copy_unchanged_payloads(proxy, monkeypatch):
    fig = build_mutable()
    bridge, _ = attach(proxy, fig)
    try:
        old = bridge.accepted_scene.visuals
        old_payloads = bridge._source_snapshot
        counts = readers(monkeypatch, fig)
        fig.axes[0].set_xlim(1, 9)
        bridge.refresh_source()
        assert counts["image"] == 0
        for before_axis, after_axis in zip(old_payloads.axes, bridge._source_snapshot.axes):
            for before, after in zip(before_axis.artists, after_axis.artists):
                for name in ("positions", "colors", "sizes", "image"):
                    assert getattr(after, name) is getattr(before, name)
        assert all(new is prior for new, prior in zip(bridge.accepted_scene.visuals, old))
        mutate_data(fig)
        counts.update(points=0, image=0)
        bridge.refresh_source()
        assert counts["points"] > 0 and counts["image"] > 0
        assert any(new is not prior for new, prior in zip(bridge.accepted_scene.visuals, old))
    finally:
        bridge.close()


@pytest.mark.parametrize("force", [False, True])
def test_in_place_data_edits_force_fresh_payloads(proxy, monkeypatch, force):
    fig = build_mutable()
    bridge, _ = attach(proxy, fig)
    try:
        old = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "positions"))
        original_positions = np.array(old.positions)
        expected = original_positions + (0.25, 0)
        scatter_of(fig).get_offsets()[:] = expected
        counts = readers(monkeypatch, fig)
        if not force:
            bridge.invalidate_source()
        bridge.refresh_source(force=force)
        assert counts["points"] > 0
        new = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "positions"))
        np.testing.assert_array_equal(new.positions, expected)
        np.testing.assert_array_equal(old.positions, original_positions)
    finally:
        bridge.close()


def test_failed_prepare_does_not_accept_cached_data(proxy, monkeypatch):
    fig = build_mutable()
    bridge, _ = attach(proxy, fig)
    try:
        prior = bridge.accepted_scene
        mutate_data(fig)
        counts = readers(monkeypatch, fig)

        def fail(*args):
            raise RuntimeError("rejected preparation")

        proxy.after_prepare = fail
        with pytest.raises(RuntimeError, match="rejected preparation"):
            bridge.refresh_source()
        assert bridge.accepted_scene is prior
        counts.update(points=0, image=0)
        proxy.after_prepare = None
        bridge.refresh_source()
        assert counts["points"] > 0 and counts["image"] > 0
        assert bridge.accepted_generation == 1
    finally:
        bridge.close()


def test_scalar_set_array_without_stale_flag_is_published(proxy):
    from matplotlib.colors import Normalize
    from vispy2.mpl_bridge.extraction import extract_figure

    fig = build_mutable()
    points = scatter_of(fig)
    count = len(points.get_offsets())
    points.set_array(np.linspace(0, 1, count))
    points.set_norm(Normalize(0, 1))
    bridge, _ = attach(proxy, fig)
    try:
        points.set_array(np.linspace(1, 0, count))
        assert not points.stale, "Matplotlib's setter does not notify redraw"
        assert bridge.source_dirty
        bridge.refresh_source()
        from vispy2.mpl_bridge.raster import source_transaction

        with source_transaction(fig) as agg:
            agg.draw()
            expected = extract_figure(fig).axes[0].artists[0].colors
        current = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "positions"))
        np.testing.assert_array_equal(current.colors, np.rint(expected * 255).astype(np.uint8))
        assert not bridge.source_dirty
    finally:
        bridge.close()


@pytest.mark.parametrize("kind", ["scatter", "image", "same_size_buffer"])
def test_foreign_draw_cannot_hide_data_revisions(proxy, kind):
    from io import BytesIO
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = build_mutable()
    sizes = np.full(len(scatter_of(fig).get_offsets()), 40.0)
    scatter_of(fig).set_sizes(sizes)
    bridge, _ = attach(proxy, fig)
    try:
        if kind == "scatter":
            target = np.array(scatter_of(fig).get_offsets()) + (0.25, 0)
            scatter_of(fig).set_offsets(target)
        elif kind == "image":
            image_of(fig).set_data(np.full((3, 4), 10.0))
        else:
            sizes[:] = 100.0
            scatter_of(fig).set_sizes(sizes)
        if kind == "image":
            fig.savefig(BytesIO(), format="png")
        else:
            FigureCanvasAgg(fig).draw()
        assert bridge.source_dirty
        bridge.refresh_source()
        if kind == "scatter":
            visual = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "positions"))
            np.testing.assert_array_equal(visual.positions, target)
        elif kind == "image":
            visual = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "image"))
            assert np.unique(visual.image.reshape(-1, 4), axis=0).shape[0] == 1
        else:
            visual = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "positions"))
            np.testing.assert_allclose(visual.sizes, np.sqrt(sizes) * fig.dpi / 72)
        assert not bridge.source_dirty
    finally:
        bridge.close()


def test_colormap_extremes_change_without_artist_stale_is_published(proxy):
    fig = build_mutable()
    image = image_of(fig)
    image.set_cmap(image.get_cmap().copy())
    image.set_clim(2, 8)
    bridge, _ = attach(proxy, fig)
    try:
        image.get_cmap().set_under("red")
        assert bridge.source_dirty
        bridge.refresh_source()
        current = next(v for v in bridge.accepted_scene.visuals if hasattr(v, "image"))
        np.testing.assert_array_equal(current.image[0, 0], (255, 0, 0, 255))
        assert not bridge.source_dirty
    finally:
        bridge.close()
