"""Compile-time layout resolution for detached semantic import.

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

from .extraction import _stock_collection_transforms, axis_scale

# Exact types only: a subclass may override drawing or layout behavior.
_ARTIST_TYPES = frozenset(
    f"matplotlib.{name}"
    for name in (
        "axes._axes.Axes",
        "axes._secondary_axes.SecondaryAxis",  # ARCH-AXES-2 guides (qualified by plan_axes2)
        "axis.XAxis",
        "axis.XTick",
        "axis.YAxis",
        "axis.YTick",
        "collections.EventCollection",
        "collections.FillBetweenPolyCollection",
        "collections.LineCollection",
        "collections.PatchCollection",
        "collections.PathCollection",
        "collections.PolyCollection",
        "quiver.Quiver",
        "collections.PolyQuadMesh",
        "collections.QuadMesh",
        "collections.TriMesh",
        "colorbar._ColorbarSpine",
        "contour.QuadContourSet",
        "figure.Figure",
        "image.AxesImage",
        "legend.Legend",
        "lines.AxLine",  # Linear Cartesian AxLine; profile checked at extraction.
        "lines.Line2D",
        "offsetbox.DrawingArea",
        "offsetbox.HPacker",
        "offsetbox.TextArea",
        "offsetbox.VPacker",
        "patches.Arrow",
        "patches.Circle",
        "patches.Ellipse",
        "patches.FancyArrow",
        "patches.FancyBboxPatch",
        "patches.PathPatch",
        "patches.Polygon",
        "patches.Rectangle",
        "patches.RegularPolygon",
        "patches.StepPatch",
        "patches.Wedge",
        # ARCH-POLAR-1 P7: stock polar axes, axes and ticks (qualified by polar.polar_frame).
        "projections.polar.PolarAxes",
        "projections.polar.RadialAxis",
        "projections.polar.RadialTick",
        "projections.polar.ThetaAxis",
        "projections.polar.ThetaTick",
        "spines.Spine",
        "text.Annotation",
        "text.Text",
        "tri._tricontour.TriContourSet",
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


def _full_agg_reason(figure: Any, canvas: Any, static_axes: tuple[Any, ...] = ()) -> str | None:
    """Return why the figure is unqualified, or None if it qualifies.

    ``static_axes`` (ARCH-XFORM-1 X5): the axes object itself and, for curved guides,
    its guide artists are exempt from the stock-type checks. Their transforms and guides
    are Python code that the static fallback evaluates by design, with a full Agg draw
    (see ``compile_figure``). Data artists on those axes are still checked.
    """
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

    from .static_xform import _guide_artists, static_transform_name

    exempt: set[int] = set()
    for ax in static_axes:
        exempt.add(id(ax))
        if not (static_transform_name(ax) or "").startswith(("x:", "y:")):
            exempt |= {id(a) for g in _guide_artists(ax, visible_only=False) for a in g.findobj()}
    for artist in figure.findobj():
        if id(artist) in exempt:
            continue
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
        if name == "matplotlib.collections.LineCollection":
            from matplotlib.transforms import BlendedGenericTransform, BlendedAffine2D

            ax = artist.axes
            transform = vars(artist).get("_transform")
            if (
                ax is not None
                and _type_name(ax) == "matplotlib.axes._axes.Axes"
                and transform is not None
                and (
                    isinstance(transform, (BlendedGenericTransform, BlendedAffine2D))
                    or transform is vars(ax).get("_xaxis_transform")
                    or transform is vars(ax).get("_yaxis_transform")
                )
                and not _stock_collection_transforms(artist, ax)
            ):
                return "mixed path collections require stock offset and path transforms"
        if artist.get_path_effects():
            return f"path effects on {name}"
        if artist.get_agg_filter() is not None:
            return f"agg filter on {name}"

    for axes in figure.axes:
        if any(axes is ax for ax in static_axes):
            continue
        if (
            axes.name != "rectilinear"
            and _type_name(axes) != "matplotlib.projections.polar.PolarAxes"
        ):
            return f"unqualified projection: {axes.name}"
        # Stock log scales (GSP-SCENE-029) lay out like linear ones; others stay full Agg.
        if axis_scale(axes.xaxis) is None or axis_scale(axes.yaxis) is None:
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
