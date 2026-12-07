"""Transactional Agg decoration capture for the experimental figure bridge.

Independent implementation informed by the hybrid study at vispy2 commit
670b2874a03897ad4f9fd0d056b90860bdf44951, path
experiments/matplotlib_compat/strategies/hybrid/hybrid.py,
blob 52a0b2ba72ed4f3004ab07d1370c41f421178436. No prototype code imported.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from copy import copy
from typing import Any, Iterator

import numpy as np


@dataclass(slots=True)
class SourceState:
    """Reversible source state; arrays are shallow style references, never copied data."""

    canvas: Any
    engine: Any
    size: Any
    dpi: float
    subplot_parameters: dict[str, Any]
    visible: list[Any]
    axes: list[Any]
    mappables: list[Any]
    norms: dict[int, Any]
    collections: list[Any]

    @classmethod
    def capture(cls, figure: Any) -> SourceState:
        from matplotlib.cm import ScalarMappable
        from matplotlib.collections import Collection

        artists = tuple(figure.findobj())
        mappables = [a for a in artists if isinstance(a, ScalarMappable)]
        return cls(
            figure.canvas,
            figure.get_layout_engine(),
            figure.get_size_inches().copy(),
            float(figure.dpi),
            {
                name: getattr(figure.subplotpars, name)
                for name in ("left", "right", "bottom", "top", "wspace", "hspace")
            },
            [(a, a.get_visible(), a.stale) for a in artists],
            [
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
            ],
            mappables,
            {id(a.norm): (a.norm, a.norm.vmin, a.norm.vmax) for a in mappables},
            [
                (a, copy(a))
                for a in mappables
                if isinstance(a, Collection) and type(a).__module__.startswith("matplotlib.")
            ],
        )

    def apply(self, figure: Any) -> None:
        """Restore/publish one complete state without intermediate property notifications."""
        with ExitStack() as callbacks:
            # Artist exposes registration but no public notification-blocking API.
            # This isolated compatibility read uses its CallbackRegistry; no artist
            # drawing method or renderer is replaced. Qualified on MPL 3.10/3.11.
            for artist, _, _ in self.visible:
                registry = getattr(artist, "_callbacks", None)
                if registry is not None:
                    callbacks.enter_context(registry.blocked())
            for norm, _, _ in self.norms.values():
                callbacks.enter_context(norm.callbacks.blocked())
            for mappable in self.mappables:
                callbacks.enter_context(mappable.callbacks.blocked())
            figure.set_canvas(self.canvas)
            for norm, vmin, vmax in self.norms.values():
                if norm.vmin != vmin:
                    setattr(norm, "vmin", vmin)
                if norm.vmax != vmax:
                    setattr(norm, "vmax", vmax)
            for collection, saved in self.collections:
                if (
                    collection.get_facecolor() is not saved.get_facecolor()
                    or collection.get_edgecolor() is not saved.get_edgecolor()
                ):
                    collection.update_from(saved)
            figure.set_dpi(self.dpi)
            figure.set_size_inches(self.size, forward=False)
            figure.subplotpars.update(**self.subplot_parameters)
            for ax, xlim, ylim, autox, autoy, original, active, in_layout in self.axes:
                ax.set_xlim(xlim, emit=False, auto=autox)
                ax.set_ylim(ylim, emit=False, auto=autoy)
                ax.set_position(original, which="original")
                ax.set_position(active, which="active")
                ax.set_in_layout(in_layout)
            figure.set_layout_engine(self.engine)
            for artist, visibility, stale in self.visible:
                artist.set_visible(visibility)
                artist.stale = stale


@dataclass(slots=True)
class LayoutSeed:
    """Stable layout inputs without retaining artist data or styles."""

    engine: Any
    subplot_parameters: dict[str, Any]
    axes: list[Any]

    @classmethod
    def capture(cls, figure: Any) -> LayoutSeed:
        return cls(
            figure.get_layout_engine(),
            {
                name: getattr(figure.subplotpars, name)
                for name in ("left", "right", "bottom", "top", "wspace", "hspace")
            },
            [
                (
                    ax,
                    ax.get_position(original=True).frozen(),
                    ax.get_position().frozen(),
                    ax.get_in_layout(),
                )
                for ax in figure.axes
            ],
        )

    def apply(self, figure: Any) -> None:
        figure.subplotpars.update(**self.subplot_parameters)
        for ax, original, active, in_layout in self.axes:
            ax.set_position(original, which="original")
            ax.set_position(active, which="active")
            ax.set_in_layout(in_layout)
        figure.set_layout_engine(self.engine)


@dataclass(slots=True)
class SourcePublication:
    """Accepted geometry/limits, plus newly resolved SOURCE normalization only."""

    canvas: Any
    dpi: float
    size: Any
    layout: LayoutSeed
    axes: list[Any]
    norms: list[Any]

    @classmethod
    def capture(cls, figure: Any, *, resolve_norms: bool = False) -> SourcePublication:
        norms = []
        if resolve_norms:
            from matplotlib.cm import ScalarMappable

            unique = {id(a.norm): a.norm for a in figure.findobj() if isinstance(a, ScalarMappable)}
            norms = [(norm, norm.vmin, norm.vmax) for norm in unique.values()]
        return cls(
            figure.canvas,
            float(figure.dpi),
            figure.get_size_inches().copy(),
            LayoutSeed.capture(figure),
            [
                (ax, ax.get_xlim(), ax.get_ylim(), ax.get_autoscalex_on(), ax.get_autoscaley_on())
                for ax in figure.axes
            ],
            norms,
        )

    def apply(self, figure: Any) -> None:
        stale_callback = figure.stale_callback
        figure.stale_callback = None
        try:
            figure.set_canvas(self.canvas)
            figure.set_dpi(self.dpi)
            figure.set_size_inches(self.size, forward=False)
            self.layout.apply(figure)
            for ax, xlim, ylim, autox, autoy in self.axes:
                ax.set_xlim(xlim, emit=False, auto=autox)
                ax.set_ylim(ylim, emit=False, auto=autoy)
            for norm, vmin, vmax in self.norms:
                with norm.callbacks.blocked():
                    if norm.vmin != vmin:
                        setattr(norm, "vmin", vmin)
                    if norm.vmax != vmax:
                        setattr(norm, "vmax", vmax)
            # Clear before limit listeners run: their edits must remain dirty.
            for artist in figure.findobj():
                artist.stale = False
        finally:
            figure.stale_callback = stale_callback


@contextmanager
def source_transaction(figure: Any) -> Iterator[Any]:
    """Temporarily resolve/rasterize a source without taking ownership of its state."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    original = SourceState.capture(figure)
    try:
        # Temporary decoration/layout draws are not accepted source-canvas draws.
        with original.canvas.callbacks.blocked(signal="draw_event"):
            yield FigureCanvasAgg(figure)
    finally:
        original.apply(figure)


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
