"""Repeated scatter recompilation: fast array helpers keep exact semantics.

The authored redraw path recompiles static scatter data on every limit change.
Its per-marker helpers must equal the NumPy reference expressions they replace,
and every redraw must still follow artist mutations, removals and limits.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from gsp.protocol import PathVisual  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from vispy2.mpl_bridge import _arrays, compile_figure, extraction, markers  # noqa: E402
from vispy2.mpl_bridge import visual_compiler  # noqa: E402
from vispy2.mpl_bridge._arrays import (  # noqa: E402
    _frozen,
    cycled,
    finite_rows,
    frozen_rows,
)
from vispy2.mpl_bridge.semantic import SemanticImportError  # noqa: E402

RESIZE_CASES = [
    (np.array([0.5]), 7),
    (np.array([1.0, 2.0, 3.0]), 8),
    (np.array([1.0, 2.0, 3.0, 4.0, 5.0]), 2),
    (np.array([[0.1, 0.2, 0.3, 1.0]]), (5, 4)),
    (np.arange(12.0).reshape(3, 4), (7, 4)),
    (np.arange(8.0).reshape(2, 4), (1, 4)),
    (np.array([[1, 2], [3, 4]]), (2, 3)),
    (np.array([], dtype=np.float64), 4),
    (np.empty((0, 4)), (3, 4)),
    (np.array([1.0, 2.0]), 0),
    (np.asfortranarray(np.arange(8.0).reshape(2, 4)), (5, 4)),
    ([0.0, 1.5], np.int64(5)),
]


@pytest.mark.parametrize(("array", "shape"), RESIZE_CASES)
def test_cycled_equals_numpy_resize(array, shape):
    expected = np.resize(array, shape)
    result = cycled(array, shape)
    assert result.dtype == expected.dtype and result.shape == expected.shape
    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize("keep", ["all", "some", "none"])
def test_cycled_rows_are_fresh_and_exact(keep):
    source = np.array([[0.1, 0.2, 0.3, 1.0], [0.4, 0.5, 0.6, 0.5]])
    rows = {
        "all": np.ones(5, bool),
        "some": np.array([1, 0, 1, 1, 0], bool),
        "none": np.zeros(5, bool),
    }[keep]
    result = cycled(source, (5, 4), rows)
    np.testing.assert_array_equal(result, np.resize(source, (5, 4))[rows])
    assert not np.shares_memory(result, source)
    result[...] = -1.0  # Owned by the caller; never a view of the source.
    np.testing.assert_array_equal(source[0], [0.1, 0.2, 0.3, 1.0])


def test_cycled_keeps_numpy_errors_and_masked_path():
    with pytest.raises(ValueError):
        cycled(np.ones(2), (-1,))
    masked = np.ma.array([1.0, 2.0], mask=[0, 1])
    result = cycled(masked, 5)
    np.testing.assert_array_equal(np.ma.getdata(result), np.resize(masked, 5).data)


@pytest.mark.parametrize("columns", [2, 3])
def test_finite_rows_equals_axis_reduction(columns):
    rng = np.random.default_rng(1)
    data = rng.normal(size=(64, columns))
    data[3, 0], data[7, columns - 1], data[11, 1] = np.nan, np.inf, -np.inf
    mask = np.zeros_like(data, dtype=bool)
    mask[5, 1] = mask[9, 0] = True
    for values in (data, np.ma.array(data), np.ma.array(data, mask=mask)):
        expected = ~np.ma.getmaskarray(values).any(axis=1) & np.all(
            np.isfinite(np.ma.getdata(values)), axis=1
        )
        result = finite_rows(values)
        assert result.dtype == np.bool_
        np.testing.assert_array_equal(result, expected)


def test_frozen_rows_copy_once_and_detach():
    source = np.arange(10.0).reshape(5, 2)
    every = frozen_rows(source, np.ones(5, bool), np.float64)
    some = frozen_rows(source, np.array([0, 1, 1, 0, 1], bool), np.float64)
    np.testing.assert_array_equal(every, source)
    np.testing.assert_array_equal(some, source[[1, 2, 4]])
    for result in (every, some):
        assert not result.flags.writeable and not np.shares_memory(result, source)
    source[:] = -1.0
    assert every[0, 1] == 1.0 and some[0, 0] == 2.0


def test_frozen_reuses_only_immutable_bytes():
    frozen = _frozen(np.arange(6.0).reshape(2, 3), np.float64)
    snapshot = _frozen(frozen, np.float64)
    assert np.shares_memory(snapshot, frozen)
    assert snapshot is not frozen  # Shape and dtype metadata belong to each header.
    # Another dtype, a strided view and a merely read-only array are still copied.
    assert _frozen(frozen, np.float32).dtype == np.float32
    strided = _frozen(frozen[:, ::2], np.float64)
    assert strided.flags.c_contiguous and not np.shares_memory(strided, frozen)
    writable = np.arange(4.0)
    readonly = writable.view()
    readonly.flags.writeable = False
    copied = _frozen(readonly, np.float64)
    assert copied is not readonly and not np.shares_memory(copied, writable)
    writable[0] = 9.0
    assert copied[0] == 0.0
    with pytest.raises(ValueError):
        frozen[0, 0] = 1.0


# Scene equality against the pre-optimisation helper expressions.


def _reference_frozen(array, dtype):
    data = np.asarray(array, dtype=dtype)
    return np.frombuffer(data.tobytes(), dtype=dtype).reshape(data.shape)


def _reference_helpers(monkeypatch):
    def reference_cycled(array, shape, rows=None):
        resized = np.resize(array, shape)
        return resized if rows is None else resized[rows]

    def reference_finite_rows(values):
        return ~np.ma.getmaskarray(values).any(axis=1) & np.all(
            np.isfinite(np.ma.getdata(values)), axis=1
        )

    def reference_frozen_rows(array, rows, dtype):
        return _reference_frozen(np.asarray(array)[rows], dtype)

    for module in (_arrays, extraction, markers, visual_compiler):
        for name, value in (
            ("_frozen", _reference_frozen),
            ("cycled", reference_cycled),
            ("finite_rows", reference_finite_rows),
            ("frozen_rows", reference_frozen_rows),
        ):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, value)


def _scene_values(figure):
    try:
        scene = compile_figure(figure).scene
    except SemanticImportError as error:
        return ("refused", str(error))
    values = []
    for visual in scene.visuals:
        for field in dataclasses.fields(visual):
            value = getattr(visual, field.name)
            if isinstance(value, np.ndarray):
                array = (value.dtype.str, value.shape, value.tobytes())
                values.append((visual.id, field.name, *array))
            else:
                values.append((visual.id, field.name, repr(value)))
    return (type(scene).__name__, tuple(values), repr(scene.views2d))


def _cycle(artist, sizes, colors):
    artist.set_sizes(sizes)
    artist.set_color(colors)


N = 257
RNG = np.random.default_rng(7)
XY = RNG.normal(size=(2, N))
COLORS = RNG.random((N, 3))
MASKED_Y = np.ma.array(XY[1].copy(), mask=np.arange(N) % 17 == 0)
MASKED_Y[5] = np.nan
SCATTERS = {
    "uniform": lambda ax: ax.scatter(*XY, s=4, c="#2878c8", linewidths=0),
    "per-point": lambda ax: ax.scatter(*XY, s=4, c=COLORS, linewidths=0),
    # Collections cycle shorter property sequences set after construction.
    "cycled": lambda ax: _cycle(ax.scatter(*XY), [4, 9, 16], ["r", "g", "b", "k"]),
    "masked": lambda ax: ax.scatter(XY[0], MASKED_Y, s=np.arange(1.0, N + 1), c="C1"),
    "edge": lambda ax: ax.scatter(*XY, s=30, facecolor="w", edgecolor="k", linewidths=1.5),
    "translucent": lambda ax: ax.scatter(*XY, s=20, c="C2", alpha=0.4, edgecolor="none"),
    "square": lambda ax: ax.scatter(*XY, s=12, marker="s", linewidths=0),
    "open": lambda ax: _cycle(ax.scatter(XY[0], MASKED_Y, marker="x"), [25.0], ["C0", "C3"]),
    "star": lambda ax: ax.scatter(*XY, s=25, marker="*", c="C4"),
    "mapped": lambda ax: ax.scatter(*XY, s=9, c=XY[0], cmap="viridis"),
}


@pytest.mark.parametrize("name", sorted(SCATTERS))
def test_scatter_scene_equals_reference_helpers(name, monkeypatch):
    def figure():
        fig = Figure(figsize=(4, 3), dpi=100)
        ax = fig.add_subplot()
        SCATTERS[name](ax)
        ax.set(xlim=(-1.0, 1.5), ylim=(-2.0, 1.0))
        return fig

    fast = _scene_values(figure())
    _reference_helpers(monkeypatch)
    assert fast == _scene_values(figure())


# Repeated redraws of one live figure still follow every authored change.


def _points(figure):
    return [v for v in compile_figure(figure).scene.visuals if not isinstance(v, PathVisual)]


def test_repeated_redraws_follow_limits_mutations_and_removal():
    figure = Figure(figsize=(4, 3), dpi=100)
    ax = figure.add_subplot()
    artist = ax.scatter(*XY, s=4, c="#2878c8", linewidths=0)
    ax.set(xlim=(0, 1), ylim=(0, 1))
    (first,) = _points(figure)
    for low in (0.1, 0.2, 0.3):
        ax.set_xlim(low, 1.0)
        ax.set_ylim(-low, 1.0)
        compiled = compile_figure(figure)
        assert compiled.scene.views2d[0].x_range == pytest.approx((low, 1.0))
        assert compiled.scene.views2d[0].y_range == pytest.approx((-low, 1.0))
        (again,) = [v for v in compiled.scene.visuals if not isinstance(v, PathVisual)]
        np.testing.assert_array_equal(again.positions, first.positions)
        np.testing.assert_array_equal(again.colors, first.colors)

    moved = np.column_stack([XY[0] + 1.0, XY[1]])
    moved[4] = np.nan
    artist.set_offsets(moved)
    artist.set_sizes([9.0, 25.0])
    artist.set_facecolor(["r", "b"])
    (changed,) = _points(figure)
    painted = np.flatnonzero(np.arange(N) != 4)
    np.testing.assert_array_equal(changed.positions, moved[painted])
    np.testing.assert_array_equal(changed.source_indices, painted)
    np.testing.assert_array_equal(changed.colors[:2], [[255, 0, 0, 255], [0, 0, 255, 255]])
    assert changed.sizes[0] < changed.sizes[1] and changed.sizes[1] == changed.sizes[3]

    artist.remove()
    assert _points(figure) == []


def test_compiled_scatter_is_detached_from_source_arrays():
    figure = Figure(figsize=(4, 3), dpi=100)
    ax = figure.add_subplot()
    offsets = np.column_stack(XY)
    artist = ax.scatter(*XY, s=4, linewidths=0)
    (visual,) = _points(figure)
    source = artist.get_offsets()
    assert not np.shares_memory(visual.positions, np.ma.getdata(source))
    np.ma.getdata(source)[:] = 0.0  # In-place mutation after compilation.
    np.testing.assert_array_equal(visual.positions, offsets)
    with pytest.raises(ValueError):
        visual.positions[0, 0] = 1.0


@pytest.mark.parametrize("shape", [(17,), (17, 4), (0, 4)])
def test_immutable_broadcast_rows_preserve_values_and_shape(shape):
    source = np.arange(np.prod(shape[1:], dtype=int), dtype=np.float32).reshape((1, *shape[1:]))
    rows = np.broadcast_to(source, shape)
    result = _frozen(rows, np.float32)
    np.testing.assert_array_equal(result, rows)
    assert not result.flags.writeable and result.flags.c_contiguous
    assert not np.shares_memory(result, source)


def test_uniform_scatter_snapshot_and_compiled_marker_styles():
    fig = Figure(figsize=(4, 3), dpi=100)
    ax = fig.add_subplot()
    points = ax.scatter(XY[0], MASKED_Y, s=9, color="#2878c8", linewidths=0)
    snap = extraction.extract_figure(fig)
    artist = next(a for a in snap.axes[0].artists if a.sizes is not None)
    assert artist.colors.strides[0] == artist.sizes.strides[0] == 0
    assert not artist.colors.flags.writeable and not artist.sizes.flags.writeable
    (compiled,) = _points(fig)
    assert len(compiled.positions) == len(XY[0]) - np.ma.getmaskarray(MASKED_Y).sum()
    assert np.all(compiled.colors == [40, 120, 200, 255])
    np.testing.assert_allclose(compiled.sizes, 3 * 100 / 72)
    points.set_facecolor("red")
    assert np.all(compiled.colors == [40, 120, 200, 255])
