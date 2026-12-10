"""Line2D completeness: the 'steps' alias, invisible lines and triplot edges."""

import numpy as np
import pytest

pytest.importorskip("matplotlib")


def _compile(build):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    result = build(figure.subplots())
    return compile_figure(figure), result


def test_steps_alias_matches_steps_pre():
    x, y = np.arange(5.0), np.array([0, 2, 1, 3, 2.0])
    alias, _ = _compile(lambda ax: ax.plot(x, y, drawstyle="steps"))
    pre, _ = _compile(lambda ax: ax.plot(x, y, drawstyle="steps-pre"))
    np.testing.assert_array_equal(alias.scene.visuals[0].positions, pre.scene.visuals[0].positions)
    assert len(alias.scene.visuals[0].positions) == 2 * len(x) - 1


def test_triplot_edges_are_emitted_once_and_marker_line_is_skipped():
    import matplotlib.tri as mtri

    rng = np.random.default_rng(4)
    triangulation = mtri.Triangulation(rng.uniform(size=25), rng.uniform(size=25))
    compiled, _ = _compile(lambda ax: ax.triplot(triangulation, color="#2878c8"))
    (visual,) = compiled.scene.visuals
    assert set(visual.path_lengths) == {2}
    segments = np.asarray(visual.positions).reshape(-1, 2, 2)
    points = np.c_[triangulation.x, triangulation.y]
    emitted = {
        tuple(sorted(int(np.flatnonzero(np.all(points == end, axis=1))[0]) for end in segment))
        for segment in segments
    }
    assert len(emitted) == len(segments)
    assert emitted == {tuple(sorted(edge)) for edge in triangulation.edges.tolist()}
    assert any(d.code == "native-invisible" for d in compiled.report)


def test_axes_with_only_invisible_lines_import_empty_and_dashed_triplot_keeps_dashes():
    import matplotlib.tri as mtri
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure()
    figure.subplots().plot([0, 1], [0, 1], linestyle="none")
    compiled = compile_figure(figure)
    assert not compiled.scene.visuals
    assert any(d.code == "native-empty-axes" for d in compiled.report)
    figure = Figure()
    triangulation = mtri.Triangulation([0, 1, 0, 1], [0, 0, 1, 1])
    figure.subplots().triplot(triangulation, "--")
    paths = [v for v in compile_figure(figure).scene.visuals if getattr(v, "dash", None)]
    assert paths  # GSP-VIS-022 dashes, never drawn solid.
