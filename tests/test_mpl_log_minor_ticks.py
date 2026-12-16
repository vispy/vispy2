"""Small-range log axes: hidden minor labels import, drawn ones stay refused."""

from __future__ import annotations

import pytest

pytest.importorskip("matplotlib")


def _compile(limits, *, hide):
    from matplotlib.figure import Figure
    from vispy2.mpl_bridge import compile_figure

    figure = Figure(figsize=(6.4, 4.8), dpi=100)
    ax = figure.subplots()
    ax.semilogy([0, 1], limits)
    ax.set_ylim(limits)
    if hide:
        ax.tick_params("y", which="minor", labelleft=False)
    return compile_figure(figure), ax


@pytest.mark.parametrize("limits", [(1, 5), (100, 1000), (8, 40)])
def test_hidden_minor_labels_keep_live_log_ticks(limits):
    from gsp.protocol import TickSpecKind, resolve_ticks

    compiled, ax = _compile(limits, hide=True)
    (view,) = compiled.scene.views2d
    guide = next(g for g in compiled.scene.axis_guides if g.dimension.value == "y")
    assert guide.tick_spec.kind is TickSpecKind.AUTO_LOG_V1 and guide.tick_spec.minor_visible
    resolved = resolve_ticks(guide.tick_spec, view.y_range, scale=view.y_scale)
    lo, hi = ax.get_ylim()
    expected = tuple(float(v) for v in ax.yaxis.get_minorticklocs() if lo <= v <= hi)
    assert expected and resolved.minor_values == expected


@pytest.mark.parametrize("limits", [(1, 5), (8, 40)])
def test_drawn_minor_labels_are_refused(limits):
    from vispy2.mpl_bridge import SemanticImportError

    with pytest.raises(SemanticImportError, match="labelled log minor ticks"):
        _compile(limits, hide=False)
