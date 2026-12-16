"""Compile-time source transactions, independent of hybrid raster/runtime code.

Moved without semantic changes from src/vispy2/mpl_bridge/raster.py at VisPy2
fa5bb32ba12fcb603391ba0e8fbb69951362eb1b,
blob fc82f60f07d65ff68919b350b793b9e36c165e0f.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import copy
from dataclasses import dataclass
from typing import Any, Iterator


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
    axis_labels: list[tuple[Any, Any]]
    mappables: list[Any]
    norms: dict[int, Any]
    collections: list[Any]

    @classmethod
    def capture(cls, figure: Any) -> SourceState:
        from matplotlib.axis import Axis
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
            [(a.label, a.label.get_position()) for a in artists if isinstance(a, Axis)],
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
            from matplotlib.quiver import Quiver
            from .quiver import restore_quiver

            for collection, saved in self.collections:
                if (
                    collection.get_facecolor() is not saved.get_facecolor()
                    or collection.get_edgecolor() is not saved.get_edgecolor()
                ):
                    collection.update_from(saved)
                if type(collection) is Quiver:
                    restore_quiver(collection, saved)
            figure.set_dpi(self.dpi)
            figure.set_size_inches(self.size, forward=False)
            figure.subplotpars.update(**self.subplot_parameters)
            for ax, xlim, ylim, autox, autoy, original, active, in_layout in self.axes:
                # Unchanged limits are not re-set: geographic projections refuse any
                # set_xlim/set_ylim call (static panels, ARCH-XFORM-1 X5).
                if tuple(ax.get_xlim()) != tuple(xlim) or ax.get_autoscalex_on() != autox:
                    ax.set_xlim(xlim, emit=False, auto=autox)
                if tuple(ax.get_ylim()) != tuple(ylim) or ax.get_autoscaley_on() != autoy:
                    ax.set_ylim(ylim, emit=False, auto=autoy)
                ax.set_position(original, which="original")
                ax.set_position(active, which="active")
                ax.set_in_layout(in_layout)
            # A layout draw rewrites the perpendicular component of axis and
            # colorbar label positions. Leave the caller's original values intact.
            for label, position in self.axis_labels:
                if label.get_position() != position:
                    label.set_position(position)
            figure.set_layout_engine(self.engine)
            for artist, visibility, stale in self.visible:
                artist.set_visible(visibility)
                artist.stale = stale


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
