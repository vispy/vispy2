"""Transactional Agg decoration capture for the experimental figure bridge.

Independent implementation informed by the hybrid study at vispy2 commit
670b2874a03897ad4f9fd0d056b90860bdf44951, path
experiments/matplotlib_compat/strategies/hybrid/hybrid.py,
blob 52a0b2ba72ed4f3004ab07d1370c41f421178436. No prototype code imported.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import copy
from typing import Any, Iterator

import numpy as np


@contextmanager
def source_transaction(figure: Any) -> Iterator[Any]:
    """Keep the caller's canvas, layout policy, visibility and view ownership."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.cm import ScalarMappable
    from matplotlib.collections import Collection

    canvas = figure.canvas
    engine = figure.get_layout_engine()
    size = figure.get_size_inches().copy()
    dpi = figure.dpi
    subplot_parameters = {
        name: getattr(figure.subplotpars, name)
        for name in ("left", "right", "bottom", "top", "wspace", "hspace")
    }
    artists = tuple(figure.findobj())
    mappables = [a for a in artists if isinstance(a, ScalarMappable)]
    norms = {id(a.norm): (a.norm, a.norm.vmin, a.norm.vmax) for a in mappables}
    # A shallow style snapshot retains the original declared edge/face mapping
    # as well as the pre-draw caches, without copying large data arrays. Public
    # update_from restores both; set_facecolor alone changes the declared style.
    collections = [
        (a, copy(a))
        for a in mappables
        if isinstance(a, Collection) and type(a).__module__.startswith("matplotlib.")
    ]
    visible = [(a, a.get_visible(), a.stale) for a in artists]
    axes = [
        (
            ax,
            ax.get_xlim(),
            ax.get_ylim(),
            ax.get_autoscalex_on(),
            ax.get_autoscaley_on(),
            ax.get_position(original=True).frozen(),
            ax.get_position().frozen(),
            ax.get_in_layout(),
        )
        for ax in figure.axes
    ]
    try:
        yield FigureCanvasAgg(figure)
    finally:
        # Restore even when extraction or an artist draw raises. Restore the
        # canvas first: no backend event or presentation is owned by this bridge.
        figure.set_canvas(canvas)
        with ExitStack() as callbacks:
            for norm, _, _ in norms.values():
                callbacks.enter_context(norm.callbacks.blocked())
            for mappable in mappables:
                callbacks.enter_context(mappable.callbacks.blocked())
            for norm, vmin, vmax in norms.values():
                # Some newer Norm implementations expose immutable limits.
                # They need no setter unless drawing actually changed them.
                if norm.vmin != vmin:
                    setattr(norm, "vmin", vmin)
                if norm.vmax != vmax:
                    setattr(norm, "vmax", vmax)
            for collection, saved in collections:
                if (
                    collection.get_facecolor() is not saved.get_facecolor()
                    or collection.get_edgecolor() is not saved.get_edgecolor()
                ):
                    collection.update_from(saved)
        figure.set_dpi(dpi)
        figure.set_size_inches(size, forward=False)
        # Tight layout changes the figure's defaults for future subplots too.
        # Restore those public parameters without executing layout again.
        figure.subplotpars.update(**subplot_parameters)
        for ax, xlim, ylim, autox, autoy, original, active, in_layout in axes:
            ax.set_xlim(xlim, emit=False, auto=autox)
            ax.set_ylim(ylim, emit=False, auto=autoy)
            ax.set_position(original, which="original")
            ax.set_position(active, which="active")
            ax.set_in_layout(in_layout)
        figure.set_layout_engine(engine)
        for artist, visibility, stale in visible:
            artist.set_visible(visibility)
            artist.stale = stale


def artist_map(figure: Any) -> dict[str, Any]:
    return {
        f"artist:{i}:{j}": artist
        for i, ax in enumerate(figure.axes)
        for j, artist in enumerate(ax.get_children())
    }


def raster_layers(figure: Any, canvas: Any, gpu_ids: frozenset[str]) -> tuple[Any, ...]:
    """Capture two full-target straight-alpha layers around one GPU block.

    The caller has proved that the painter order fits this sandwich. Axes
    infrastructure is sorted as Matplotlib sorts it; an Axis is indivisible.
    """
    from gsp.protocol import FigureImageLayer, FigureLayerPhase

    if not gpu_ids:
        canvas.draw()
        image = np.asarray(canvas.buffer_rgba()).copy()
        return (
            FigureImageLayer("mpl:underlay", image, FigureLayerPhase.UNDERLAY),
            FigureImageLayer("mpl:overlay", np.zeros_like(image), FigureLayerPhase.OVERLAY),
        )
    saved = [(a, a.get_visible()) for a in figure.findobj()]
    original = {id(a): visibility for a, visibility in saved}
    sources = artist_map(figure)
    gpu = {id(sources[key]) for key in gpu_ids}
    figure.set_layout_engine("none")
    layers = []
    try:
        for phase in (FigureLayerPhase.UNDERLAY, FigureLayerPhase.OVERLAY):
            under = phase is FigureLayerPhase.UNDERLAY
            for artist, visibility in saved:
                artist.set_visible(visibility)
            figure.patch.set_visible(original[id(figure.patch)] and under)
            for ax in figure.axes:
                children = ax.get_children()
                keys = [(a.get_zorder(), j) for j, a in enumerate(children) if id(a) in gpu]
                if not keys:
                    ax.set_visible(ax.get_visible() and under)
                    continue
                low = min(keys)
                for j, artist in enumerate(children):
                    before = artist is ax.patch or (artist.get_zorder(), j) < low
                    artist.set_visible(
                        original[id(artist)] and id(artist) not in gpu and before == under
                    )
            for artist in figure.get_children():
                if artist is not figure.patch and artist not in figure.axes:
                    artist.set_visible(original[id(artist)] and not under)
            canvas.draw()
            layers.append(
                FigureImageLayer(
                    "mpl:underlay" if under else "mpl:overlay",
                    np.asarray(canvas.buffer_rgba()).copy(),
                    phase,
                )
            )
    finally:
        for artist, visibility in saved:
            artist.set_visible(visibility)
    return tuple(layers)
