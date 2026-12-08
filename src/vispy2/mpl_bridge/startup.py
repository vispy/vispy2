"""Initial layout resolution for the experimental figure bridge.

Extraction needs resolved limits, scalar mappings, positions and tick layout,
not the pixels of a first Agg frame. For qualified stock figures the public
``Figure.draw_without_rendering()`` runs the same artist traversal with the
renderer's output calls disabled. Anything unqualified gets the full Agg draw.

``layout_only`` does not mean that no data is processed. Matplotlib still maps
scalars and builds paths, and ``AxesImage.draw`` still resamples images to
display size before the disabled ``draw_image`` call. No artist is hidden or
patched to avoid that, so the saving is mainly for markers.

After ``layout_only`` the canvas buffer holds no rendered figure.
Importing this module does not import Matplotlib.
"""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal

# Exact types only: a subclass may override drawing or layout behavior.
_ARTIST_TYPES = frozenset(
    f"matplotlib.{name}"
    for name in (
        "axes._axes.Axes",
        "axis.XAxis",
        "axis.XTick",
        "axis.YAxis",
        "axis.YTick",
        "collections.LineCollection",
        "collections.PathCollection",
        "collections.QuadMesh",
        "colorbar._ColorbarSpine",
        "figure.Figure",
        "image.AxesImage",
        "legend.Legend",
        "lines.Line2D",
        "offsetbox.DrawingArea",
        "offsetbox.HPacker",
        "offsetbox.TextArea",
        "offsetbox.VPacker",
        "patches.FancyBboxPatch",
        "patches.PathPatch",
        "patches.Rectangle",
        "spines.Spine",
        "text.Text",
    )
)
_LAYOUT_ENGINE_TYPES = frozenset(
    f"matplotlib.layout_engine.{name}"
    for name in ("ConstrainedLayoutEngine", "PlaceHolderLayoutEngine", "TightLayoutEngine")
)
# Bound methods that stock Axes store on the instance (interactive view hooks).
_STOCK_INSTANCE_METHODS = frozenset(
    {"_get_view", "_set_view", "_set_view_from_bbox", "cla", "drag_pan"}
)


@dataclass(frozen=True, slots=True)
class StartupDraw:
    """How the initial layout was resolved, and why."""

    strategy: Literal["layout_only", "full_agg"]
    reason: str
    elapsed_s: float


def _type_name(value: object) -> str:
    return f"{type(value).__module__}.{type(value).__qualname__}"


def _full_agg_reason(figure: Any, canvas: Any) -> str | None:
    """Return why the figure is unqualified, or None if it qualifies."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    if not callable(getattr(figure, "draw_without_rendering", None)):
        return "Figure.draw_without_rendering is unavailable"
    if getattr(figure.draw_without_rendering, "__module__", "") != "matplotlib.figure":
        return "Figure.draw_without_rendering has been overridden"
    if type(canvas) is not FigureCanvasAgg or figure.canvas is not canvas:
        return "canvas is not the figure's stock Agg canvas"
    # draw_without_rendering picks its renderer from savefig.format.
    if canvas.get_default_filetype() != "png":
        return "savefig.format is not png, so layout would use another renderer"
    # A draw_event handler may read back pixels, which layout_only does not produce.
    if canvas.callbacks.callbacks.get("draw_event"):
        return "draw_event callbacks require a rendered frame"
    engine = figure.get_layout_engine()
    if engine is not None and _type_name(engine) not in _LAYOUT_ENGINE_TYPES:
        return f"unqualified layout engine: {_type_name(engine)}"

    for artist in figure.findobj():
        name = _type_name(artist)
        if name not in _ARTIST_TYPES:
            return f"unqualified artist type: {name}"
        if not type(artist).draw.__module__.startswith("matplotlib."):
            return f"overridden draw method on type: {name}"
        for attribute, value in vars(artist).items():
            if (
                attribute not in _STOCK_INSTANCE_METHODS
                and callable(value)
                and callable(getattr(type(artist), attribute, None))
            ):
                return f"instance override of {name}.{attribute}"
        if artist.get_path_effects():
            return f"path effects on {name}"
        if artist.get_agg_filter() is not None:
            return f"agg filter on {name}"

    for axes in figure.axes:
        if axes.name != "rectilinear":
            return f"unqualified projection: {axes.name}"
        if axes.get_xscale() != "linear" or axes.get_yscale() != "linear":
            return f"nonlinear scale: {axes.get_xscale()}/{axes.get_yscale()}"
        # Matplotlib draws these into a separate renderer that stays enabled.
        if axes.get_rasterization_zorder() is not None:
            return "axes rasterization_zorder rasterizes despite disabled output"
    return None


def initial_draw(figure: Any, canvas: Any, *, fast_layout: bool = True) -> StartupDraw:
    """Resolve a figure's draw-time state before extraction.

    Call on the figure's owning thread, inside ``source_transaction``, with the
    canvas it yields. Draw errors propagate without a retry, so the transaction
    restores the source. ``elapsed_s`` covers qualification and drawing.
    """
    start = perf_counter()
    reason = _full_agg_reason(figure, canvas) if fast_layout else "fast layout disabled by caller"
    if reason is None:
        figure.draw_without_rendering()
        return StartupDraw(
            "layout_only", "qualified stock 2D linear figure", perf_counter() - start
        )
    canvas.draw()
    return StartupDraw("full_agg", reason, perf_counter() - start)


def prepare_layout(
    figure: Any,
    canvas: Any,
    *,
    fast_layout: bool = True,
    unchanged: frozenset[int] = frozenset(),
) -> StartupDraw:
    """Resolve stock frame geometry without traversing data artist draws.

    This is a frame-only optimization; initial export keeps the established
    layout-only draw. Public scalar, layout-engine and tight-bbox APIs resolve
    the state needed by extraction and decoration capture. No artist visibility,
    drawing method or renderer is replaced. Unqualified figures use initial_draw.
    """
    from matplotlib.cm import ScalarMappable
    from matplotlib.collections import Collection
    from matplotlib.colors import ListedColormap, Normalize

    start = perf_counter()
    if not fast_layout or _full_agg_reason(figure, canvas) is not None:
        return initial_draw(figure, canvas, fast_layout=fast_layout)
    from matplotlib.ticker import (
        AutoLocator,
        AutoMinorLocator,
        FixedFormatter,
        FixedLocator,
        FormatStrFormatter,
        LinearLocator,
        MaxNLocator,
        MultipleLocator,
        NullFormatter,
        NullLocator,
        ScalarFormatter,
        StrMethodFormatter,
    )

    formatters = (
        FixedFormatter,
        FormatStrFormatter,
        NullFormatter,
        ScalarFormatter,
        StrMethodFormatter,
    )
    locators = (
        AutoLocator,
        AutoMinorLocator,
        FixedLocator,
        LinearLocator,
        MaxNLocator,
        MultipleLocator,
        NullLocator,
    )
    if any(
        type(axis.get_major_formatter()) not in formatters
        or type(axis.get_minor_formatter()) not in formatters
        or type(axis.get_major_locator()) not in locators
        or type(axis.get_minor_locator()) not in locators
        for ax in figure.axes
        for axis in (ax.xaxis, ax.yaxis)
    ):
        return initial_draw(figure, canvas, fast_layout=fast_layout)
    engine = figure.get_layout_engine()
    if (
        engine is not None
        and getattr(engine.execute, "__module__", "") != "matplotlib.layout_engine"
    ):
        return initial_draw(figure, canvas, fast_layout=fast_layout)
    artists = tuple(figure.findobj())
    if any(
        artist._callbacks.callbacks
        or (
            artist.stale_callback is not None
            and not getattr(artist.stale_callback, "__module__", "").startswith("matplotlib.")
        )
        for artist in artists
    ):
        return initial_draw(figure, canvas, fast_layout=fast_layout)
    mappables = [artist for artist in artists if isinstance(artist, ScalarMappable)]
    if any(ax.get_axes_locator() is not None for ax in figure.axes) or any(
        type(artist.norm) is not Normalize
        or artist.norm.vmin is None
        or artist.norm.vmax is None
        or type(artist.get_cmap()) is not ListedColormap
        for artist in mappables
        if (array := artist.get_array()) is not None and array.ndim != 3
    ):
        return initial_draw(figure, canvas, fast_layout=fast_layout)
    # Collections resolve mapped colors during draw; extraction consumes those
    # colors. Resolved stock norms do not autoscale or invoke changed callbacks.
    for ax in sorted(figure.axes, key=lambda a: a.get_zorder()):
        for artist in sorted(ax.get_children(), key=lambda a: a.get_zorder()):
            if (
                isinstance(artist, Collection)
                and artist.get_visible()
                and id(artist) not in unchanged
                and (artist.stale or artist.get_array() is not None)
            ):
                artist.update_scalarmappable()
        ax.apply_aspect()
    engine = figure.get_layout_engine()
    if engine is not None:
        try:
            engine.execute(figure)
        except ValueError:
            # Figure.draw tolerates layout failure while a window is resizing.
            pass
    # This applies final aspect adjustments and updates titles, ticks, offset
    # text and label positions through Matplotlib's ordinary geometry APIs.
    figure.get_tightbbox(canvas.get_renderer())
    return StartupDraw(
        "layout_only", "qualified stock geometry preparation", perf_counter() - start
    )
