"""Semantic retention of stock Cartesian reference lines and spans."""

from __future__ import annotations

import pytest

matplotlib = pytest.importorskip("matplotlib")
matplotlib.use("Agg")


@pytest.mark.parametrize("scale", ["linear", "log", "symlog"])
@pytest.mark.parametrize("fraction_axis", [0, 1])
@pytest.mark.parametrize("span", [False, True])
def test_stock_mixed_artist(scale, fraction_axis, span):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.subplots()
    for axis in (ax.xaxis, ax.yaxis):
        axis.axes.set(**{f"{axis.axis_name}scale": scale, f"{axis.axis_name}lim": (10, 1)})
    if span:
        artist = (ax.axhspan if fraction_axis == 0 else ax.axvspan)(
            2, 5, 0, 0.75, facecolor="red", edgecolor="none"
        )
    else:
        artist = (ax.axhline if fraction_axis == 0 else ax.axvline)(2, 0, 0.75, color="red")
    scene = compile_figure(fig).scene
    (visual,) = scene.visuals
    assert visual.coordinate_mapping.fraction_axis == fraction_axis
    assert set(visual.positions[:, fraction_axis]) == {0, 0.75}
    assert set(visual.positions[:, 1 - fraction_axis]) == ({2, 5} if span else {2})
    assert artist.axes is ax
    assert not visual.positions.flags.writeable


def test_stock_mixed_span_does_not_batch_with_data_bars():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.bar([1, 2], [4, 2])
    ax.axhspan(1, 2, facecolor="red", edgecolor="none")
    ax.axvspan(2, 3, facecolor="blue", edgecolor="none")
    scene = compile_figure(fig).scene
    assert sorted(
        v.coordinate_mapping.fraction_axis for v in scene.visuals if v.coordinate_mapping
    ) == [0, 1]
    assert any(v.coordinate_mapping is None for v in scene.visuals)


@pytest.mark.parametrize("marker", [True, False])
def test_arbitrary_blend_and_marker_are_refused(marker):
    from matplotlib.figure import Figure
    from matplotlib.transforms import Affine2D
    from vispy2.mpl_bridge import compile_figure, SemanticImportError

    fig = Figure()
    ax = fig.subplots()
    if marker:
        ax.axhline(2, marker="o")
    else:
        ax.plot(
            [0.1, 0.9], [1, 1], transform=Affine2D().translate(0.1, 0) + ax.get_yaxis_transform()
        )
    with pytest.raises(
        SemanticImportError, match="mixed-coordinate markers|line is not in data coordinates"
    ):
        compile_figure(fig)


def test_fraction_channel_ignores_narrow_ordinary_domain_at_target_size():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    f = Figure()
    ax = f.subplots()
    ax.axhline(0.5, 0.2, 0.9)
    ax.axhspan(0.1, 0.2, 0, 0.7, edgecolor="none")
    ax.set(xlim=(0.0, 1e-5), ylim=(0.0, 1.0))
    scene = compile_figure(f).scene
    assert len(scene.visuals) == 2
    assert all(v.coordinate_mapping.fraction_axis == 0 for v in scene.visuals)


@pytest.mark.parametrize("scale", ["linear", "log", "symlog"])
@pytest.mark.parametrize("fraction_axis", [0, 1])
def test_mixed_line_collection_retains_two_ordered_runs(scale, fraction_axis):
    import numpy as np
    from gsp.protocol import PathVisual
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.set(xscale=scale, yscale=scale, xlim=(10, 1), ylim=(10, 1))
    fn = ax.hlines if fraction_axis == 0 else ax.vlines
    transform = ax.get_yaxis_transform() if fraction_axis == 0 else ax.get_xaxis_transform()
    collection = fn(
        [2, 5],
        [-0.2, 0.1],
        [1.25, 0.7],
        transform=transform,
        colors=["red", "blue"],
        linewidths=[1, 3],
    )
    ax.plot([2, 4], [2, 4])
    result = compile_figure(fig)
    (path,) = [v for v in result.scene.visuals if getattr(v, "coordinate_mapping", None)]
    assert type(path) is PathVisual
    assert path.coordinate_mapping.fraction_axis == fraction_axis
    assert path.path_lengths == (2, 2)
    assert np.array_equal(path.positions, np.concatenate(collection.get_segments()))
    np.testing.assert_array_equal(path.colors, [[255, 0, 0, 255], [0, 0, 255, 255]])
    np.testing.assert_allclose(path.widths, np.array([1.0, 3.0]) * fig.dpi / 72.0)
    assert not path.positions.flags.writeable
    assert any(d.code == "native-mixed-coordinates" for d in result.report)
    assert len(result.scene.visuals) == 2


@pytest.mark.parametrize(
    "change", ["offsets", "array", "dash", "extra", "transform", "authority", "domain"]
)
def test_mixed_collection_rejects_unqualified_runs(change):
    import numpy as np
    from matplotlib.figure import Figure
    from matplotlib.transforms import Affine2D
    from vispy2.mpl_bridge import compile_figure, SemanticImportError

    f = Figure()
    ax = f.subplots()
    run = ax.vlines([2], 0, 1, transform=ax.get_xaxis_transform())
    if change == "offsets":
        run.set_offsets([[0, 0], [0, 0]])
    elif change == "array":
        run.set_array(np.array([1.0]))
    elif change == "dash":
        run.set_linestyle("--")
    elif change == "extra":
        run.set_segments([[(2, 0), (2, 0.4), (2, 1)]])
    elif change == "authority":
        transform = Affine2D().translate(1, 0) + ax.transData
        ax._xaxis_transform = transform
        run.set_transform(transform)
    elif change == "transform":
        run.set_transform(Affine2D().translate(1, 0) + ax.get_xaxis_transform())
    else:
        ax.set_xscale("log")
        run.set_segments([[(0, 0), (0, 1)]])
    ax.set(xlim=(1, 3), ylim=(0, 1))
    with pytest.raises(
        SemanticImportError, match="mixed path collections|not in data coordinates|scale domain"
    ):
        compile_figure(f)


@pytest.mark.parametrize(
    "name", ["frozen", "transform_path_non_affine", "offset", "matrix", "cached_affine"]
)
@pytest.mark.parametrize("fraction_axis", [0, 1])
@pytest.mark.parametrize("scale", ["linear", "log"])
def test_mixed_collection_rejects_altered_paint_transforms(name, fraction_axis, scale):
    from matplotlib.figure import Figure
    from matplotlib.transforms import Affine2D, IdentityTransform
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.set(xscale=scale, yscale=scale, xlim=(1, 100), ylim=(1, 100))
    blend = ax.get_xaxis_transform() if fraction_axis == 1 else ax.get_yaxis_transform()
    run = (ax.vlines if fraction_axis == 1 else ax.hlines)([2, 3], 0.2, 0.8, transform=blend)
    shift = Affine2D().translate(42, 0)

    class Shifted(IdentityTransform):
        def get_matrix(self):
            return shift.get_matrix()

    if name == "offset":
        run.set_offset_transform(Shifted())
    elif name == "matrix":
        offset = IdentityTransform()
        offset.get_matrix = shift.get_matrix
        run.set_offset_transform(offset)
    elif name == "frozen":
        original = blend.frozen
        blend.frozen = lambda: original() + shift
    elif name == "cached_affine":
        blend.get_affine().translate(42, 0)
    else:
        original = blend.transform_path_non_affine
        blend.transform_path_non_affine = lambda path: original(path).transformed(shift)
    with pytest.raises(SemanticImportError, match="mixed path collections|not in data coordinates"):
        compile_figure(fig)


def test_mixed_collection_check_precedes_draw(monkeypatch):
    from matplotlib.figure import Figure
    from matplotlib.transforms import BlendedGenericTransform
    from vispy2.mpl_bridge import SemanticImportError, compile_figure
    from vispy2.mpl_bridge.extraction import _pin_collection_transform_methods

    _pin_collection_transform_methods()
    fig = Figure()
    ax = fig.subplots()
    ax.vlines([2], 0, 1, transform=ax.get_xaxis_transform())

    def trap(*args):
        raise AssertionError("altered transform executed")

    monkeypatch.setattr(BlendedGenericTransform, "frozen", trap)
    with pytest.raises(SemanticImportError, match="mixed path collections"):
        compile_figure(fig)


def test_mixed_collection_rejects_collapsed_runs():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.vlines([2, 3], [0.5, 0.2], [0.5, 0.8], transform=ax.get_xaxis_transform())
    with pytest.raises(SemanticImportError, match="distinct endpoints"):
        compile_figure(fig)


@pytest.mark.parametrize("fraction_axis", [0, 1])
@pytest.mark.parametrize("scale", ["linear", "log", "symlog"])
@pytest.mark.parametrize(
    "case", ["detached", "child", "wrapper", "child_affine", "getter", "offset"]
)
def test_mixed_collection_authenticates_nested_graph_before_draw(case, fraction_axis, scale):
    from matplotlib.figure import Figure
    from matplotlib.transforms import BlendedGenericTransform, IdentityTransform
    from vispy2.mpl_bridge import SemanticImportError, compile_figure

    fig = Figure()
    ax = fig.subplots()
    ax.set(xscale=scale, yscale=scale, xlim=(1, 100), ylim=(1, 100))
    blend = ax.get_xaxis_transform() if fraction_axis else ax.get_yaxis_transform()
    run = (ax.vlines if fraction_axis else ax.hlines)([2, 3], 0.1, 0.9, transform=blend)
    calls = []

    def trap(*args):
        calls.append(True)
        raise AssertionError("altered transform executed")

    if case == "getter":
        setattr(ax, "get_xaxis_transform" if fraction_axis else "get_yaxis_transform", trap)
    elif case == "detached":
        other = BlendedGenericTransform(blend._x, blend._y)
        other.frozen = trap
        run.set_transform(other)
    elif case == "child":
        ax.transData._b.frozen = trap
    elif case == "wrapper":
        ax.transData._a.transform_path_non_affine = trap
    elif case == "child_affine":
        ax.transData._a._child._x.get_matrix = trap
    else:
        offset = IdentityTransform()
        offset.get_matrix = trap
        run.set_offset_transform(offset)
    with pytest.raises(SemanticImportError, match="mixed path collections|instance override"):
        compile_figure(fig)
    assert not calls


@pytest.mark.parametrize("method", ["axhline", "axvline"])
def test_transparent_reference_strokes_keep_fraction_mapping(method):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    import numpy as np

    fig = Figure()
    getattr(fig.subplots(), method)(0.5, alpha=0.25)
    (line,) = compile_figure(fig).scene.visuals
    assert line.coordinate_mapping is not None
    np.testing.assert_allclose(line.colors[..., 3], 64)


@pytest.mark.parametrize("vertical", [True, False])
def test_conditional_bands_keep_independent_spans(vertical):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure, SemanticImportError

    fig = Figure()
    ax = fig.subplots()
    fill = ax.fill_between if vertical else ax.fill_betweenx
    transform = ax.get_xaxis_transform() if vertical else ax.get_yaxis_transform()
    fill(
        range(6), 0, 1, where=[True, True, False, True, True, True], transform=transform, alpha=0.5
    )
    spans = compile_figure(fig).scene.visuals
    assert len(spans) == 2
    assert all(v.positions.shape == (6, 2) and v.coordinate_mapping is not None for v in spans)
    fill(range(3), 0, [0, 1, 0], transform=transform)
    with pytest.raises(SemanticImportError, match="rectangular spans"):
        compile_figure(fig)


def test_mixed_band_outline_keeps_fill_mapping_and_paint_order():
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure
    from gsp.protocol import PathVisual, PrimitiveVisual

    fig = Figure()
    ax = fig.subplots()
    ax.fill_between(
        range(6),
        0,
        1,
        where=[True, True, False, True, True, True],
        transform=ax.get_xaxis_transform(),
        alpha=0.5,
        color="green",
    )
    spans = compile_figure(fig).scene.visuals
    assert [type(v) for v in spans] == [PrimitiveVisual, PathVisual] * 2
    assert all(v.coordinate_mapping == spans[0].coordinate_mapping for v in spans)
