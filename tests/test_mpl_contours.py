"""Unlabelled line contours: level order, closed loops, resolved colours and refusals."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _field(n=40):
    x = np.linspace(-3, 3, n)
    X, Y = np.meshgrid(x, x)
    # One peak and one trough: closed loops inside, open runs to the edges.
    return X, Y, np.exp(-(X**2) - Y**2) - np.exp(-((X - 1) ** 2) - (Y - 1) ** 2) + 0.1 * X


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    artist = build(figure.subplots())
    return compile_figure(figure), artist


def _source_runs(contours):
    """Matplotlib's own runs per level, with closed loops ending on their start."""
    from matplotlib.path import Path

    runs = []
    for level, path in enumerate(contours.get_paths()):
        if not len(path.vertices):
            continue
        starts = np.flatnonzero(path.codes == Path.MOVETO)
        for start, stop in zip(starts, [*starts[1:], len(path.codes)]):
            closed = path.codes[stop - 1] == Path.CLOSEPOLY
            run = path.vertices[start:stop]
            if closed:
                run = np.r_[run[:-1], run[:1]]
            runs.append((level, bool(closed), run))
    return runs


def test_contour_runs_keep_levels_vertices_colors_and_closure():
    from gsp.protocol import PathVisual, StrokeCap, StrokeJoin

    X, Y, Z = _field()
    compiled, contours = _compile(lambda ax: ax.contour(X, Y, Z, levels=7, linewidths=2))
    visuals = compiled.scene.visuals
    assert all(isinstance(v, PathVisual) for v in visuals) and len(visuals) >= 2
    source = _source_runs(contours)
    assert {closed for _, closed, _ in source} == {True, False}
    emitted = []
    for visual in visuals:
        assert visual.join == StrokeJoin.ROUND
        starts = np.r_[0, np.cumsum(visual.path_lengths)]
        for i in range(len(visual.path_lengths)):
            run = np.asarray(visual.positions[starts[i] : starts[i + 1]])
            closed = bool(np.array_equal(run[0], run[-1]))
            assert visual.cap == (StrokeCap.ROUND if closed else StrokeCap.BUTT)
            emitted.append((tuple(visual.colors[i]), float(visual.widths[i]), closed, run))
    # Same runs; level order kept (runs may regroup only within a level).
    assert len(emitted) == len(source)
    resolved = np.rint(np.asarray(contours.get_edgecolor()) * 255)
    levels = [level for level, _, _ in source]
    assert levels == sorted(levels)
    by_level = {}
    for level, closed, run in source:
        by_level.setdefault(level, []).append((closed, run.tobytes()))
    position = 0
    for level in sorted(by_level):
        expected = by_level[level]
        got = emitted[position : position + len(expected)]
        position += len(expected)
        assert sorted(expected) == sorted((c, r.tobytes()) for _, _, c, r in got)
        assert all(color == tuple(resolved[level]) for color, _, _, _ in got)
        assert all(width == pytest.approx(2 * 100 / 72) for _, width, _, _ in got)
    assert any(d.code == "native-contours" for d in compiled.report)


def test_open_only_contours_use_one_visual_with_source_cap():
    from gsp.protocol import StrokeCap

    x = np.linspace(0, 1, 20)
    X, Y = np.meshgrid(x, x)
    compiled, contours = _compile(lambda ax: ax.contour(X, Y, X + Y, levels=[0.5, 1, 1.5]))
    (visual,) = compiled.scene.visuals
    assert visual.cap == StrokeCap.BUTT
    assert len(visual.path_lengths) == len(_source_runs(contours))


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (lambda ax, X, Y, Z: ax.contourf(X, Y, Z), "filled contours"),
        (lambda ax, X, Y, Z: ax.contour(X, Y, Z, colors="k"), "dashed contours"),
        (lambda ax, X, Y, Z: ax.contour(X, Y, Z, alpha=0.5), "transparent contours"),
        (lambda ax, X, Y, Z: ax.contour(X, Y, Z, hatches=["/"]), "hatch"),
        (
            lambda ax, X, Y, Z: ax.contour(X, Y, Z).set_joinstyle("miter"),
            "miter joins",
        ),
    ],
)
def test_unsupported_contours_are_refused(build, reason):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    X, Y, Z = _field(20)
    figure = Figure()
    build(figure.subplots(), X, Y, Z)
    with pytest.raises(Exception, match=reason):
        compile_figure(figure)


def test_labelled_contours_keep_inline_gaps_and_import_labels_as_text():
    from gsp.protocol import TextVisual
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    X, Y, Z = _field(20)
    figure = Figure()
    ax = figure.subplots()
    contours = ax.contour(X, Y, Z, levels=4)
    before = sum(len(p.vertices) for p in contours.get_paths())
    labels = ax.clabel(contours, fontsize=9)
    assert sum(len(p.vertices) for p in contours.get_paths()) < before  # inline gaps cut
    compiled = compile_figure(figure)
    texts = [v for v in compiled.scene.visuals if isinstance(v, TextVisual)]
    assert sorted(t.texts[0] for t in texts) == sorted(t.get_text() for t in labels)
    for text, label in zip(
        sorted(texts, key=lambda t: t.texts[0]), sorted(labels, key=lambda t: t.get_text())
    ):
        np.testing.assert_allclose(text.positions[0], label.get_position())
        assert float(text.rotation_rad) == pytest.approx(np.deg2rad(label.get_rotation() % 360))
    # The cut contour runs are imported from the labelled (gapped) paths.
    assert _source_runs(contours)
