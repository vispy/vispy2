"""Bounded one-shot Matplotlib import into an ordinary detached GSP scene.

This importer deliberately has no raster fallback. Native guides own their
layout and styling after import; source artist geometry is never a live link.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any, TYPE_CHECKING
from collections.abc import Sequence

if TYPE_CHECKING:
    from gsp.protocol import StockMarkerBatchV1
    from gsp.protocol.plot_tracks import PlotTrackLayoutV1
    from matplotlib.ticker import Formatter, Locator

import numpy as np
from gsp import Scene
from gsp.protocol import (
    AspectAdjustable,
    AspectPolicy,
    AxisDimension,
    AxisGuide,
    AxisGuideStyle,
    AxisSide,
    CanvasSize,
    BoundaryNormalize,
    ColorbarBody,
    ColorbarBodyKind,
    ColorbarSpacing,
    ContourBands,
    ContourBandEnd,
    ColorbarExtend,
    ColorbarGuide,
    ColorbarOrientation,
    ColorbarPlacement,
    CoordinateSpace,
    GuideLabelPosition,
    ExplicitPanelLayoutV1,
    PanelTextGuideStyle,
    FontRole,
    Interpolation,
    ImageVisual,
    MarkerVisual,
    SegmentVisual,
    NormalizedRenderTargetRect,
    Panel,
    PanelPlacement,
    PanelTextGuide,
    PanelTextRole,
    TitleAlignment,
    PointVisual,
    PathVisual,
    PrimitiveTopology,
    PrimitiveVisual,
    StrokeCap,
    StrokeDash,
    StrokeJoin,
    TextAnchorX,
    TextAnchorY,
    TextMarkup,
    TextVisual,
    TickSpec,
    TickSpecKind,
    View2D,
    VisualAttachment,
    ClipScope,
)

from .visual_compiler import (
    _FILLED,
    _agg_miter_limit,
    _bar_groups,
    _color_scale,
    _compile_bars,
    _compile_visuals,
    _gsp_scale,
    _mixed_precision,
    _panel_clipped_texts,
    _scale_id,
    _snapshot_axes_error_px,
    _stroke_dash,
)
from .guide_ticks import (
    _blank_major_labels,
    _check_tick_callbacks,
    _font_px,
    _is_category_axis,
    _label_position,
    _markup,
    _text,
    _tick_label_rotation,
    _ticks,
)
from .extraction import (
    MAX_PROJECTION_ERROR_PX,
    ArtistSnapshot,
    axis_scale,
    extract_figure,
)
from ._arrays import _frozen
from .image_extraction import image_alpha_refusal
from .style_fidelity import (
    axes_face_rgba,
    axis_label_rgba,
    axis_style_sizes,
    title_rgba,
    axis_tick_direction,
    figure_background_rgba,
)
from .figure_title import figure_title_artist
from .diagnostics import (
    SemanticImportError as SemanticImportError,
    SemanticDiagnostic as SemanticDiagnostic,
    _reject,
)
from .panel_layout import (
    plan_layout,
    align_layout,
    _view_box,
    _aspect_anchor,
    _fixed_aspect,
    _located_box,
    _labels_off_canvas,
    _view_links,
    SHARED_BOX_DIAGNOSTIC as SHARED_BOX_DIAGNOSTIC,
    ZERO_GAP_DIAGNOSTIC as ZERO_GAP_DIAGNOSTIC,
)
from .legends import legend_guide
from .source import source_transaction
from .startup import _full_agg_reason, initial_draw


if TYPE_CHECKING:
    _Visual = (
        PointVisual
        | MarkerVisual
        | SegmentVisual
        | ImageVisual
        | PathVisual
        | TextVisual
        | PrimitiveVisual
        | StockMarkerBatchV1
    )


@dataclass(frozen=True, slots=True)
class CompiledFigure:
    """A detached ordinary scene and immutable import diagnostics."""

    scene: Scene
    report: tuple[SemanticDiagnostic, ...]
    # ARCH-XFORM-1 X5: transform.producer_static.v1 outcome records (never live native).
    adaptations: tuple[Any, ...] = ()


def _static_locator(ax: Any) -> bool:
    """An axes_grid1 divider locator: its drawn box is imported as a static allocation."""
    import functools

    from importlib import import_module

    divider = import_module("mpl_toolkits.axes_grid1.axes_divider")
    sizes_module = import_module("mpl_toolkits.axes_grid1.axes_size")

    locator = ax.get_axes_locator()
    from types import MethodType

    if type(locator) is not functools.partial or type(locator.func) is not MethodType:
        return False
    owner: Any = locator.func.__self__
    locate = locator.func.__func__
    if not any(
        type(owner) is cls
        for cls in (
            divider.Divider,
            divider.AxesDivider,
            divider.SubplotDivider,
            divider.HBoxDivider,
            divider.VBoxDivider,
        )
    ):
        return False

    # Stock automatic margins measure neighbouring decorations plus fixed
    # padding. Like other dividers, the source allocation is resolved once.
    # Native axis guides reserve their own tick and label space on navigation.
    def supported(size: Any) -> bool:
        if type(size) in (
            sizes_module.AxesX,
            sizes_module.AxesY,
            sizes_module.Fixed,
            sizes_module.Scaled,
        ):
            return True
        if type(size) is sizes_module.Fraction:
            return (
                type(owner) is divider.AxesDivider
                and locate is divider.Divider._locate
                and type(size._fraction_ref) in (sizes_module.AxesX, sizes_module.AxesY)
                and vars(size).keys() == {"_fraction_ref", "_fraction"}
                and type(size._fraction) in (float, int)
                and 0 < size._fraction < float("inf")
                and (size._fraction_ref is owner._xref or size._fraction_ref is owner._yref)
            )
        if (
            type(owner) is not divider.AxesDivider
            or locate is not divider.Divider._locate
            or type(size) is not sizes_module.Add
            or vars(size).keys() != {"_a", "_b"}
            or type(size._a) is not sizes_module._AxesDecorationsSize
            or type(size._b) is not sizes_module.Fixed
            or vars(size._b).keys() != {"fixed_size"}
            or type(size._b.fixed_size) not in (int, float)
            or not 0 <= size._b.fixed_size < float("inf")
        ):
            return False
        from matplotlib.axes import Axes

        decorations = size._a
        return (
            vars(decorations).keys() == {"_direction", "_ax_list"}
            and type(decorations._direction) is str
            and decorations._direction in ("left", "bottom", "top", "right")
            and type(decorations._ax_list) in (list, tuple)
            and bool(decorations._ax_list)
            and all(
                type(peer) is Axes and peer in ax.figure.axes and peer.get_visible()
                for peer in decorations._ax_list
            )
        )

    sizes = [*getattr(owner, "get_horizontal")(), *getattr(owner, "get_vertical")()]
    # Equal-height/width image strips use the drawn divider slots as
    # track weights and retain each view's live fixed data aspect.
    box_strip = (
        type(owner) in (divider.HBoxDivider, divider.VBoxDivider)
        and locate is getattr(type(owner), "_locate")
        and ax.get_adjustable() == "box"
        and ax.get_box_aspect() is None
        and ax.get_xscale() == ax.get_yscale() == "linear"
        and all(
            size._axes in ax.figure.axes
            for size in sizes
            if type(size) in (sizes_module.AxesX, sizes_module.AxesY)
        )
    )
    return (ax.get_aspect() == "auto" or box_strip) and all(supported(size) for size in sizes)


def _resolved_divider_bounds(source: Any, axis: Any) -> Any:
    """Measuring a peer's tight bbox can reset an earlier Axes to its original box."""
    from importlib import import_module

    ax = source.axes[axis.source_index]
    locator = ax.get_axes_locator()
    if locator is None or not _static_locator(ax):
        return axis
    owner = locator.func.__self__
    sizes = import_module("mpl_toolkits.axes_grid1.axes_size")
    if ax.get_aspect() == "auto" and not any(
        type(s) is sizes.Add for s in (*owner.get_horizontal(), *owner.get_vertical())
    ):
        return axis
    box = _located_box(ax)
    if ax.get_aspect() != "auto" and not np.allclose(
        box.transformed(source.transFigure).extents, ax.bbox.extents, rtol=0, atol=0.01
    ):
        _reject(f"{axis.id}: fixed aspect does not fill the divider slot")
    if not np.all(np.isfinite(box.extents)) or min(box.width, box.height) <= 0:
        _reject(f"{axis.id}: invalid automatic divider margins")
    if ax.get_aspect() != "auto":
        # The divider replaces the original subplot grid. A VBoxDivider
        # numbers rows from the bottom. Partition by the actual rectangles
        # and run the ordinary gap, span and overlap checks on those.
        axis = replace(axis, grid=None, grid_levels=None)
    return replace(
        axis, bounds=(float(box.x0), 1.0 - float(box.y1), float(box.width), float(box.height))
    )


# Producer limits for ordinary grids targeting RC4 (scene/core/_scene.h).
# Budget two panel decorations (background, border) and two axes with marks,
# grid and batched text each. This is tighter than the 64 native panel slots.
_GRID_VISUAL_BUDGET = 256
_FIGURE_BACKGROUND = 1
_PANEL_DECORATIONS = 2
_AXIS_VISUALS = 3
_MAX_GRID_PANELS = (_GRID_VISUAL_BUDGET - _FIGURE_BACKGROUND) // (
    _PANEL_DECORATIONS + 2 * _AXIS_VISUALS
)


def _preflight(source: Any) -> Any:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    from matplotlib.collections import (
        EventCollection,
        FillBetweenPolyCollection,
        LineCollection,
        PathCollection,
        PatchCollection,
        PolyCollection,
        PolyQuadMesh,
        QuadMesh,
        TriMesh,
    )
    from matplotlib.contour import QuadContourSet
    from matplotlib.tri import TriContourSet
    from matplotlib.image import AxesImage
    from matplotlib.lines import AxLine, Line2D
    from matplotlib.patches import (
        Arrow,
        Circle,
        Ellipse,
        FancyArrow,
        FancyBboxPatch,
        PathPatch,
        Polygon,
        Rectangle,
        RegularPolygon,
        StepPatch,
        Wedge,
    )
    import matplotlib
    from matplotlib.text import Annotation, Text

    if type(source) is not Figure:
        _reject("compile_figure requires a stock top-level matplotlib Figure")
    if source.subfigs:
        _reject("Matplotlib subfigures are unsupported")
    from .colorbars import colorbar_axes, colorbar_reasons
    from .date_ticks import is_date_axis

    colorbars = colorbar_axes(source)
    from .polar import polar_link_reasons

    for reason in polar_link_reasons(source):
        # ARCH-POLAR-1 P7, F-20: twin, shared and secondary axes on a polar axes.
        _reject(reason)
    from .axes2 import plan_axes2, secondary_axis_ids

    # ARCH-AXES-2: twin axes join their host's panel; secondary axes are guides.
    axes2 = plan_axes2(source, colorbars)
    panel_count = sum(id(ax) not in colorbars and not axes2.is_twin(ax) for ax in source.axes)
    if not panel_count:
        _reject("the figure requires at least one data panel")
    if panel_count > _MAX_GRID_PANELS:
        _reject(f"{panel_count} data panels exceed the grid budget of {_MAX_GRID_PANELS}")
    from .style_fidelity import axes_style_reasons, figure_style_reasons

    for reason in figure_style_reasons(source):
        _reject(reason)
    suptitle = figure_title_artist(source)
    for child in source.get_children():
        if child is not source.patch and child not in source.axes and child is not suptitle:
            _reject("figure-level artists are unsupported (including invisible artists)")
    for index, ax in enumerate(source.axes):
        context = f"axes:{index}"
        if id(ax) in colorbars:
            # A colorbar axes becomes a native guide of its mappable's panel.
            reasons = colorbar_reasons(colorbars[id(ax)])
            if reasons:
                _reject(f"{context}: colorbar: {'; '.join(reasons)}")
            continue
        from .polar import is_polar, polar_axes_reasons
        from .static_xform import static_transform_name

        static = static_transform_name(ax)
        # ARCH-XFORM-1 X5: function scales, registered non-polar projections and curvilinear
        # axisartist grids are static panels; polar is its own registry entry (P7).
        curved = static is not None and not static.startswith(("x:", "y:"))
        if is_polar(ax):
            # ARCH-POLAR-1 P7: a live polar projected view with a PolarAxisGuide.
            for reason in polar_axes_reasons(ax):
                _reject(f"{context}: {reason}")
            _preflight_polar(ax, context)
            continue
        if static is None and (type(ax) is not Axes or ax.name != "rectilinear"):
            _reject(f"{context}: unsupported projection or custom axes")
        if static is None and (axis_scale(ax.xaxis) is None or axis_scale(ax.yaxis) is None):
            _reject(
                f"{context}: nonlinear scales other than log, symlog and function scales are "
                f"unsupported ({ax.get_xscale()}/{ax.get_yscale()})"
            )
        if not curved:
            for reason in axes_style_reasons(ax):
                _reject(f"{context}: {reason}")
        if static is None:
            aspect = _fixed_aspect(ax, context)  # Refuses unsupported aspect forms.
            _view_box(ax, context)  # Also refuses unsupported box-aspect combinations.
        else:
            aspect = None if ax.get_aspect() == "auto" else {"static": True}
            if ax.get_box_aspect() is not None:
                _reject(f"{context}: a box aspect on a static ({static}) panel is unsupported")
        for group in (ax.get_shared_x_axes(), ax.get_shared_y_axes()):
            siblings = axes2.panel_siblings(ax, group.get_siblings(ax))
            if len(siblings) < 2:
                continue
            if static is not None:
                _reject(
                    f"{context}: shared axes on a static ({static}) panel are unsupported: "
                    "projected limits are per panel"
                )
            # Shared grid axes become GSP-SCENE-021 view links; twin axes overlap
            # their host and are refused by the layout and right-axis checks.
            if aspect is not None and aspect.get("aspect_adjustable") is not AspectAdjustable.BOX:
                _reject(f"{context}: shared axes with a fixed aspect require box adjustment")
            # A shared box aspect is checked against the resolved grid below.
            if any(id(s) in colorbars or s not in source.axes for s in siblings):
                _reject(f"{context}: axes shared with a colorbar or foreign axes are unsupported")
        if ax.get_axes_locator() is not None and not _static_locator(ax):
            _reject(f"{context}: custom axes locator is unsupported")
        if not ax.get_visible():
            _reject(f"{context}: hidden axes are unsupported")
        if (
            static is not None
            and not curved
            and ax.axison
            and not all(
                axis.get_visible() or axes2.hidden_axis_allowed(ax, axis)
                for axis in (ax.xaxis, ax.yaxis)
            )
        ):
            _reject(f"{context}: independently hidden axes on static scales are unsupported")
        infrastructure = {id(a) for a in (ax.patch, ax.xaxis, ax.yaxis, *ax.spines.values())}
        infrastructure |= {
            id(t) for t in (ax.title, getattr(ax, "_left_title"), getattr(ax, "_right_title"))
        }
        infrastructure.add(id(ax.get_legend()))  # Checked by legend_record at extraction.
        infrastructure |= secondary_axis_ids(ax)  # Resolved by plan_axes2.
        if curved:
            from .static_xform import _guide_artists

            # Recorded from Matplotlib's own draw at compile time (static_xform.record_guides).
            infrastructure |= {id(a) for a in _guide_artists(ax, visible_only=False)}
        for child in ax.get_children():
            if type(child) is AxesImage and child.get_visible():
                if alpha_reason := image_alpha_refusal(child):
                    _reject(f"{context}: {alpha_reason}")
            if id(child) not in infrastructure and type(child) not in (
                PathCollection,
                AxesImage,
                Line2D,
                AxLine,  # Linear Cartesian only; checked at extraction.
                Rectangle,
                PathPatch,  # Rectangles, else the qualified general patch subset.
                Wedge,
                Circle,
                Ellipse,
                RegularPolygon,
                Arrow,
                FancyArrow,
                FancyBboxPatch,
                LineCollection,
                EventCollection,
                Polygon,
                StepPatch,
                QuadMesh,
                PolyQuadMesh,
                TriMesh,
                FillBetweenPolyCollection,
                QuadContourSet,
                TriContourSet,
                PatchCollection,
                PolyCollection,
                Text,  # Axes text and arrowless annotations; checked at extraction.
                Annotation,
            ):
                _reject(
                    f"{context}: unsupported artist type {type(child).__name__} (including invisible artists)"
                )
        for artist, x in ((getattr(ax, "_left_title"), 0.0), (getattr(ax, "_right_title"), 1.0)):
            if _text(artist, context) and (
                tuple(artist.get_position()) != (x, 1.0)
                or not getattr(ax, "_autotitlepos", True)
                or not np.isclose(
                    getattr(ax, "titleOffsetTrans").get_matrix()[1, 2],
                    matplotlib.rcParams["axes.titlepad"] * ax.figure.dpi / 72,
                )
            ):
                _reject(
                    f"{context}: left/right titles with a custom position or pad are unsupported"
                )
        for axis in (ax.xaxis, ax.yaxis):
            if axis.get_converter() is not None and not (
                _is_category_axis(axis) or (static is None and is_date_axis(axis))
            ):
                _reject(f"{context}: unit converters are unsupported")
            if curved:
                continue  # Guides recorded from Matplotlib's draw (static_xform).
            if not axes2.hidden_axis_allowed(ax, axis):
                # One side per guide: bottom/left, or top/right (tick_top/tick_right).
                _guide_side(axis, context)
            _tick_visibility(axis, context)  # Uniform per axis (GSP-SCENE-020).
            if static is None:
                # Custom formatter/locator classes must fail before compile-time draw.
                _ticks(axis, context, [], resolved=False)
        if not all(type(t) is Text for t in (ax.title, ax.xaxis.label, ax.yaxis.label)):
            _reject(f"{context}: custom guide text is unsupported")
    from .axes2 import check_axes2_sides

    if _labels_off_canvas(source, colorbars):
        # Matplotlib clips tick labels at the canvas; native reserves would show them.
        _reject("axes at the figure edge with tick labels outside the canvas are unsupported")
    check_axes2_sides(source, colorbars, axes2)
    return axes2


def _preflight_polar(ax: Any, context: str) -> None:
    """Class checks of one polar axes before the compile-time draw (ARCH-POLAR-1 P7)."""
    from matplotlib.collections import PathCollection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle
    from matplotlib.text import Annotation, Text

    from .polar import POLAR_FAMILY

    if ax.get_axes_locator() is not None:
        _reject(f"{context}: custom axes locator is unsupported")
    if not ax.get_visible():
        _reject(f"{context}: hidden axes are unsupported")
    if ax.get_box_aspect() is not None:
        _reject(f"{context}: a box aspect on a polar axes is unsupported")
    infrastructure = {id(a) for a in (ax.patch, ax.xaxis, ax.yaxis, *ax.spines.values())}
    infrastructure |= {
        id(t) for t in (ax.title, getattr(ax, "_left_title"), getattr(ax, "_right_title"))
    }
    infrastructure.add(id(ax.get_legend()))  # Checked by legend_record at extraction.
    for child in ax.get_children():
        if id(child) not in infrastructure and type(child) not in (
            PathCollection,
            Line2D,
            Rectangle,
            Text,
            Annotation,
        ):
            _reject(
                f"{context}: {POLAR_FAMILY}: {type(child).__name__} on a polar axes is "
                "unsupported (lines, scatters, bars and plain text are imported)"
            )
    for artist in (getattr(ax, "_left_title"), getattr(ax, "_right_title")):
        if _text(artist, context):
            _reject(f"{context}: left/right titles on a polar axes are unsupported")
    for axis in (ax.xaxis, ax.yaxis):
        if axis.get_converter() is not None:
            _reject(f"{context}: unit converters are unsupported")
    if not all(type(t) is Text for t in (ax.title, ax.xaxis.label, ax.yaxis.label)):
        _reject(f"{context}: custom guide text is unsupported")
    for label in (ax.xaxis.label, ax.yaxis.label):
        if label.get_visible() and label.get_text():
            _reject(f"{context}: axis labels on a polar axes are unsupported")


def _secondary_guide(
    record: Any,
    number: int,
    view_id: str,
    axis: Any,
    report: list[SemanticDiagnostic],
    *,
    adaptations: list[Any] | None = None,
) -> AxisGuide:
    """A recognised secondary axis as a GSP converter guide (ARCH-AXES-2, GSP-SCENE-054)."""
    from .axes2 import SECONDARY_TICKS, SIDE_MIXED, Axes2ImportError, spine_name

    from .style_fidelity import axes_style_reasons

    sec, side = record.sec, record.side
    name = "x" if record.dimension is AxisDimension.X else "y"
    source_id = f"{axis.id}:secondary:{number}"
    for reason in axes_style_reasons(sec):
        _reject(f"{source_id}: {reason}")
    mpl_axis = sec.xaxis if name == "x" else sec.yaxis
    drawn_side, tick_marks, tick_labels = _guide_side(mpl_axis, source_id)
    if drawn_side is not side:
        raise Axes2ImportError(
            SIDE_MIXED,
            f"{source_id}: ticks aligned to the {drawn_side.value} of a {side.value} secondary axis",
        )
    from .axes2 import secondary_log_ticks

    converter = record.recognition.converter
    if not record.recognition.recognised:
        # ARCH-XFORM-1 X5, F-21: functions outside the converter registry. Matplotlib's
        # drawn ticks are frozen at their parent positions with its labels. GSP e92 has no
        # converter-less extra guide (adapters draw one primary guide per dimension), so
        # the explicit positions ride on the identity converter: a tick t sits at parent
        # value t, and the guide never evaluates the source function.
        from .static_xform import (
            STATIC_SECONDARY_CARRIER,
            StaticTransformAdaptation,
            static_secondary_ticks,
        )

        tick_spec = static_secondary_ticks(
            record.parent, sec, record.dimension is AxisDimension.X, source_id
        )
        converter = STATIC_SECONDARY_CARRIER
        parent = record.parent
        adaptation = StaticTransformAdaptation(
            source_id,
            view_id,
            "secondary:function",
            bool(parent.can_pan()),
            bool(parent.can_zoom()),
            projected=False,
        )
        if adaptations is not None:
            adaptations.append(adaptation)
        report.append(SemanticDiagnostic(adaptation.adaptation, adaptation.message(), source_id))
    else:
        tick_spec = secondary_log_ticks(record, mpl_axis, source_id)
    if tick_spec is None:
        tick_spec = _ticks(mpl_axis, source_id, report)
    if tick_spec.kind not in (
        TickSpecKind.AUTO_LINEAR_NICE_V0,
        TickSpecKind.EXPLICIT,
        TickSpecKind.NONE,
    ):
        raise Axes2ImportError(SECONDARY_TICKS, f"{source_id}: {tick_spec.kind.value} ticks")
    rotation, centered = _tick_label_rotation(mpl_axis, source_id) if name == "x" else (0.0, False)
    if rotation and side is AxisSide.TOP:
        _reject(f"{source_id}: rotated top tick labels are unsupported")
    grid = [tick.gridline.get_visible() for tick in mpl_axis.get_major_ticks()]
    spine, dpi = spine_name(side), float(sec.figure.dpi)
    style = replace(
        _guide_dashes(sec, mpl_axis, spine, source_id, dpi, any(grid)),
        **axis_style_sizes(sec, name, dpi, spine=spine),
        tick_direction=axis_tick_direction(sec, name, source_id),
        axis_label_font_size_px=_font_px(mpl_axis.label, "axes.labelsize", dpi),
    )
    return AxisGuide(
        f"mpl:guide:{axis.source_index}:secondary:{number}",
        view_id,
        record.dimension,
        side,
        visible=bool(sec.get_visible() and sec.axison and mpl_axis.get_visible()),
        label_text=_text(
            mpl_axis.label,
            f"{source_id}:label",
            rotation=0 if name == "x" else 90,
            size_key="axes.labelsize",
        )
        or None,
        label_markup=_markup(mpl_axis.label, f"{source_id}:label"),
        label_position=_label_position(mpl_axis, f"{source_id}:label"),
        spine_visible=sec.get_frame_on() and sec.spines[spine].get_visible(),
        grid_visible=any(grid),
        tick_spec=tick_spec,
        tick_marks_visible=tick_marks,
        tick_labels_visible=tick_labels and not _blank_major_labels(mpl_axis),
        tick_label_rotation_rad=rotation,
        tick_label_rotation_centered=centered,
        style=style,
        converter=converter,
    )


def _opposite_label_guide(
    ax: Any, axis: Any, guide: AxisGuide, side: AxisSide, dpi: float, *, spine_only: bool = False
) -> AxisGuide:
    """A second reading of the same range, with a label but no ticks."""
    from gsp.protocol import AxisConverter, ConverterStep
    from .axes2 import spine_name
    from .style_fidelity import axis_style_sizes

    spine = spine_name(side)
    if (
        not spine_only
        and ax.title.get_visible()
        and ax.title.get_text()
        and (
            not getattr(ax, "_autotitlepos", True)
            or getattr(ax, "titleOffsetTrans").get_matrix()[1, 2] < 0
        )
    ):
        _reject(f"{guide.id}: split axis labels with manual title placement are unsupported")
    sizes = axis_style_sizes(ax, axis.axis_name, dpi, spine=spine)
    style = replace(
        _guide_dashes(ax, axis, spine, guide.id, dpi, False),
        spine_rgba=sizes.get("spine_rgba"),
        spine_width_px=sizes.get("spine_width_px"),
        axis_label_font_size_px=guide.style.axis_label_font_size_px,
        axis_label_rgba=guide.style.axis_label_rgba,
    )
    return AxisGuide(
        f"{guide.id}:spine" if spine_only else f"{guide.id}:label",
        guide.view_id,
        guide.dimension,
        side,
        label_text=None if spine_only else guide.label_text,
        label_markup=TextMarkup.PLAIN if spine_only else guide.label_markup,
        label_position=GuideLabelPosition.CENTER if spine_only else guide.label_position,
        spine_visible=ax.get_frame_on() and ax.spines[spine].get_visible(),
        tick_spec=TickSpec(TickSpecKind.NONE, target_count=None),
        tick_marks_visible=False,
        tick_labels_visible=False,
        style=style,
        converter=AxisConverter((ConverterStep.affine(1.0),)),
    )


def _no_rotation(axis: Any, source_id: str) -> tuple[float, bool]:
    """Reject rotated labels outside the supported primary x guide cases."""
    if axis.axis_name == "x" and _tick_label_rotation(axis, source_id)[0]:
        _reject(f"{source_id}: rotated top tick labels are unsupported")
    return 0.0, False


def _guide_side(axis: Any, context: str) -> tuple[AxisSide, bool, bool]:
    """(side, tick marks visible, tick labels visible) of one axis guide (ARCH-AXES-2)."""
    from .axes2 import axis_side

    dimension = AxisDimension.X if axis.axis_name == "x" else AxisDimension.Y
    return axis_side(axis, dimension, f"{context}:{axis.axis_name}")


def _tick_visibility(axis: Any, context: str) -> tuple[bool, bool]:
    """(tick marks visible, tick labels visible) of one axis' bottom/left major ticks.

    Shared axes and ``label_outer`` hide inner tick labels while the marks stay;
    ``tick_params`` can hide either. Per-tick mixtures have no GSP equivalent.
    """
    ticks = axis.get_major_ticks()
    marks = {bool(t.tick1line.get_visible()) for t in ticks} or {True}
    labels = {bool(t.label1.get_visible()) for t in ticks} or {True}
    if len(marks) > 1 or len(labels) > 1:
        _reject(f"{context}: tick marks or labels hidden on only some ticks are unsupported")
    return marks.pop(), labels.pop()


def _marks_under_later_face(ax: Any, name: str) -> bool:
    """Whether the outward bottom/left tick marks of ``ax`` lie under a later opaque face.

    Matplotlib paints axes in z order, then creation order; a later axes' opaque face
    covers tick marks that point into it (ganged_plots: stacked axes with hspace=0).
    """
    from matplotlib.colors import to_rgba

    axis = ax.xaxis if name == "x" else ax.yaxis
    ticks = axis.get_major_ticks()
    if not ticks or getattr(ticks[0], "_tickdir", "out") != "out":
        return False
    length = float(ticks[0].tick1line.get_markersize()) * ax.figure.dpi / 72.0
    box = ax.bbox
    if name == "x":
        band = (box.x0, box.y0 - length, box.x1, box.y0)
    else:
        band = (box.x0 - length, box.y0, box.x0, box.y1)
    order = sorted(ax.figure.axes, key=lambda a: a.get_zorder())
    later = order[order.index(ax) + 1 :]
    tolerance = 0.5
    for other in later:
        if not (other.get_visible() and other.patch.get_visible() and other.axison):
            continue
        if not other.get_frame_on() or to_rgba(other.patch.get_facecolor())[3] < 1.0:
            continue
        o = other.bbox
        if (
            o.x0 <= band[0] + tolerance
            and o.y0 <= band[1] + tolerance
            and o.x1 >= band[2] - tolerance
            and o.y1 >= band[3] - tolerance
        ):
            return True
    return False


OUTLINED_SCATTER_DIAGNOSTIC = "native-scatter-disc-outline"


def _guide_line_dash(
    pattern: Any, context: str, cap: str, width: float, dpi: float
) -> StrokeDash | None:
    """One guide line's resolved Matplotlib dash as a GSP-SCENE-028 butt-ended dash."""
    from . import dashes

    found, dash = dashes.resolve(*pattern)
    if found:
        _reject(f"{context}: {found[0]}")
    if dash == dashes.INVISIBLE:
        _reject(f"{context} with only zero-length dashes is unsupported")
    if dash is not None and cap == "projecting":
        # Guides are straight, so projecting ends fold exactly into butt dashes.
        found, dash = dashes.project(dash, width)
        if found:
            _reject(f"{context}: {found[0]}")
    return _stroke_dash(dash, dpi)


def _draw_span(group: list[Any]) -> tuple[int, int]:
    """Lowest and highest source ``draw_index`` of a compiled artist group."""
    ranks = [artist.draw_index for artist in group]
    return min(ranks), max(ranks)


def _grid_z_order(
    axis: Any, name: str, draw_spans: list[tuple[int, int]], grid_visible: bool, context: str
) -> int | None:
    """GSP-SCENE-037 rank of a visible grid: the last native visual drawn before its axis.

    Matplotlib draws grid lines with their axis at the axis zorder (``axisbelow``), so
    data with a lower zorder lies under the grid. ``None`` when nothing is drawn before
    the axis: the default grid below every visual is then the same picture.
    """
    ranks = axis.guide_draw_index or {}
    rank = ranks.get(name)
    if not grid_visible or rank is None:
        return None
    legend = ranks.get("legend")
    if axis.legend is not None and legend is not None and rank > legend:
        _reject(f"{context}: grid lines drawn above the legend are unsupported")
    if any(low < rank < high for low, high in draw_spans):
        _reject(
            f"{context}: grid lines drawn between merged painter-adjacent shapes are unsupported"
        )
    before = sum(1 for _low, high in draw_spans if high < rank)
    return before - 1 if before else None


def _minor_grid(mpl_axis: Any, context: str, dpi: float) -> dict[str, Any]:
    """GSP-SCENE-036 minor grid fields of one Matplotlib axis ({} without a minor grid).

    Colour (with alpha), width and dash are always carried: the native theme's minor
    grid is not Matplotlib's.
    """
    from matplotlib.colors import to_rgba

    ticks = mpl_axis.get_minor_ticks(len(mpl_axis.get_minorticklocs()))
    shown = [t.gridline for t in ticks if t.gridline.get_visible()]
    if not shown:
        return {}
    if len(shown) != len(ticks):
        _reject(f"{context}: nonuniform minor grid visibility is unsupported")
    first = shown[0]
    keys = {
        (
            to_rgba(line.get_color(), line.get_alpha()),
            float(line.get_linewidth()),
            tuple(line._dash_pattern[1] or ()) + (line._dash_pattern[0],),  # noqa: SLF001
        )
        for line in shown
    }
    if len(keys) > 1:
        _reject(f"{context}: minor grid lines with different styles are unsupported")
    visible = [t.tick1line.get_visible() or t.tick2line.get_visible() for t in ticks]
    if any(visible) and not all(visible):
        _reject(f"{context}: nonuniform minor tick visibility is unsupported")
    # Keep tick locations as the grid authority. Zero length suppresses the
    # minor marks independently of the major ticks and the grid stroke.
    return {
        **({} if any(visible) else {"minor_tick_length_px": 0.0}),
        "minor_grid_visible": True,
        "minor_grid_rgba": tuple(float(v) for v in to_rgba(first.get_color(), first.get_alpha())),
        "minor_grid_width_px": float(first.get_linewidth()) * float(dpi) / 72.0,
        "minor_grid_dash": _guide_line_dash(
            first._dash_pattern,  # noqa: SLF001 - resolved pattern
            f"{context}: minor grid",
            first.get_dash_capstyle(),
            first.get_linewidth(),
            dpi,
        ),
    }


def _guide_dashes(
    ax: Any, mpl_axis: Any, side: str, context: str, dpi: float, grid_visible: bool
) -> AxisGuideStyle:
    """GSP-SCENE-028 grid and spine dashes of one Matplotlib axis (tick marks never dash).

    Matplotlib grid lines start at the plot's bottom (vertical) or left (horizontal)
    edge and spines at the left (bottom spine) or bottom (left spine) end, which is
    the GSP-SCENE-028 subpath start. GSP guide dashes have butt ends; projecting
    ends (the Matplotlib spine default) are folded into the pattern.
    """

    def one(pattern: Any, what: str, cap: str, width: float) -> StrokeDash | None:
        return _guide_line_dash(pattern, f"{context}: {what}", cap, width, dpi)

    grid_dash = None
    if grid_visible:
        patterns = {
            tuple(tick.gridline._dash_pattern[1] or ()) + (tick.gridline._dash_pattern[0],)  # noqa: SLF001
            for tick in mpl_axis.get_major_ticks()
        }
        if len(patterns) > 1:
            _reject(f"{context}: grid lines with different dash patterns are unsupported")
        first = mpl_axis.get_major_ticks()[0].gridline
        grid_dash = one(
            first._dash_pattern,  # noqa: SLF001 - resolved pattern
            "grid",
            first.get_dash_capstyle(),
            first.get_linewidth(),
        )
    spine = ax.spines[side]
    spine_dash = (
        one(
            spine._dash_pattern,  # noqa: SLF001 - resolved pattern
            f"{side} spine",
            spine.get_capstyle(),
            spine.get_linewidth(),
        )
        if spine.get_visible()
        else None
    )
    return AxisGuideStyle(grid_dash=grid_dash, spine_dash=spine_dash)


def _static_view_fields(ax: Any, axis: Any) -> dict[str, Any] | None:
    """View2D aspect of a static panel: the projected plane keeps Matplotlib's drawn ratio."""
    frame = axis.static
    if frame.fixed_aspect is None:
        return None
    return {
        "aspect_policy": AspectPolicy.EQUAL,
        "data_aspect": float(frame.fixed_aspect),
        "aspect_adjustable": AspectAdjustable.BOX,
        "aspect_anchor": _aspect_anchor(ax, axis.id),
    }


_STATIC_CAPS = {"butt": StrokeCap.BUTT, "projecting": StrokeCap.SQUARE, "round": StrokeCap.ROUND}


def _static_guide_visuals(
    ax: Any, axis: Any, dpi: float, report: list[SemanticDiagnostic]
) -> tuple[tuple[float, _Visual, ClipScope], ...]:
    """Curved guides recorded from Matplotlib's own draw, with their painter zorder."""
    from .patches import fill_triangles
    from .static_xform import STATIC_GUIDE, GuidePath, GuideText, record_guides

    frame = axis.static
    items, reasons = record_guides(ax, frame, dpi)
    if reasons:
        _reject(f"{STATIC_GUIDE}: {axis.id}: {'; '.join(reasons)}")
    out: list[tuple[float, _Visual, ClipScope]] = []
    counts = {"paths": 0, "fills": 0, "texts": 0}
    for index, (zorder, item) in enumerate(items):
        base = f"mpl:static:{axis.source_index}:{index}"
        if isinstance(item, GuideText):
            counts["texts"] += 1
            rgba = _frozen(np.rint(np.clip([item.rgba], 0, 1) * 255), np.uint8)
            out.append(
                (
                    zorder,
                    TextVisual(
                        base,
                        (item.text,),
                        _frozen(np.asarray([item.position]), np.float64),
                        CoordinateSpace.DATA,
                        rgba=rgba,
                        font_size_px=item.size_pt * dpi / 72.0,
                        anchor_x=TextAnchorX.LEFT,
                        anchor_y=TextAnchorY.BASELINE,
                        rotation_rad=float(np.deg2rad(item.rotation_deg)),
                        font_role=FontRole.DEFAULT,
                        markup=TextMarkup.MATHTEXT if item.math else TextMarkup.PLAIN,
                    ),
                    ClipScope.PLOT if item.inside_plot else ClipScope.PANEL,
                )
            )
            continue
        assert isinstance(item, GuidePath)
        clip = ClipScope.PLOT if item.clip_plot else ClipScope.PANEL
        if item.fill_rgba is not None:
            closed = [r for r, c in zip(item.rings, item.closed) if len(r) >= 3]
            found, triangles = fill_triangles(list(closed))
            if found:
                _reject(f"{STATIC_GUIDE}: {axis.id}: guide fill: {'; '.join(found)}")
            if len(triangles):
                counts["fills"] += 1
                color = np.rint(np.clip(item.fill_rgba, 0, 1) * 255).astype(np.uint8)
                out.append(
                    (
                        zorder,
                        PrimitiveVisual(
                            f"{base}:fill",
                            PrimitiveTopology.TRIANGLE_LIST,
                            _frozen(triangles, np.float64),
                            _frozen(np.tile(color, (len(triangles), 1)), np.uint8),
                            coordinate_space=CoordinateSpace.DATA,
                        ),
                        clip,
                    )
                )
        if item.stroke_rgba is not None and item.rings:
            counts["paths"] += 1
            runs = [np.vstack([r, r[:1]]) if c else r for r, c in zip(item.rings, item.closed)]
            color = np.rint(np.clip(item.stroke_rgba, 0, 1) * 255).astype(np.uint8)
            width = item.width_pt * dpi / 72.0
            join = StrokeJoin(item.join)
            out.append(
                (
                    zorder,
                    PathVisual(
                        f"{base}:stroke",
                        _frozen(np.concatenate(runs), np.float64),
                        tuple(len(r) for r in runs),
                        _frozen(np.tile(color, (len(runs), 1)), np.uint8),
                        width,
                        cap=_STATIC_CAPS[item.cap],
                        join=join,
                        miter_limit=_agg_miter_limit(np.array([width]), join),
                        coordinate_space=CoordinateSpace.DATA,
                        dash=_stroke_dash(item.dash, dpi),
                    ),
                    clip,
                )
            )
    edges = sum(1 for _, item in items if isinstance(item, GuidePath) and item.edge_clipped)
    report.append(
        SemanticDiagnostic(
            "native-static-guides",
            f"The {frame.transform} guides (axes boundary, grid, ticks and tick labels) were "
            f"recorded from Matplotlib's own draw at import: {counts['paths']} stroked paths, "
            f"{counts['fills']} fills and {counts['texts']} text lines in the projected plane "
            "(DATA geometry; text anchored at Matplotlib's baseline-left point). They are frozen: "
            "nothing regenerates, and tick marks are DATA segments that scale with zoom."
            + (
                f" {edges} strokes touch the plot-box edge; the plot clip removes any part of "
                "their line width past the box, which Matplotlib draws unclipped (GSP-SCENE-026 "
                "grants the panel clip scope to DATA text only)."
                if edges
                else ""
            ),
            axis.id,
        )
    )
    return tuple(out)


def _polar_view_diagnostic(axis: Any) -> SemanticDiagnostic:
    frame = axis.polar
    t0, t1 = (math.degrees(v) for v in frame.theta_range)
    parts = [
        f"angle {t0:g}..{t1:g} degrees" + (" (full circle)" if frame.full else " (sector)"),
        f"radius {frame.r_range[0]:g}..{frame.r_range[1]:g}"
        + ("" if frame.r_scale.linear else f" on a {frame.r_scale.kind} scale"),
        f"theta offset {math.degrees(frame.theta_offset):g} degrees",
        "clockwise" if frame.theta_direction < 0 else "counter-clockwise",
    ]
    if frame.r_origin is not None:
        parts.append(f"radius origin {frame.r_origin:g} (inner hole)")
    return SemanticDiagnostic(
        "native-polar-view",
        "PolarAxes became a GSP polar projected View2D (CoordinateTransform.polar: "
        + ", ".join(parts)
        + "). Positions stay in DATA (theta, r); points inside the radius origin are hidden "
        "and break lines, as in Matplotlib. The plot box keeps equal aspect over the tight "
        "projected box (Matplotlib pads a sector to a square). GSP v1 has no live navigation "
        "on projected views, so the panel is static in interactive windows.",
        axis.id,
    )


def _polar_data_strokes(
    group: Sequence[ArtistSnapshot], produced: Sequence[_Visual], report: list[SemanticDiagnostic]
) -> set[str]:
    """Ids of the strokes Matplotlib curves between vertices (``interpolation=DATA``)."""
    curved = [a for a in group if a.interpolation_steps > 1]
    if not curved:
        return set()
    strokes = {v.id for v in produced if isinstance(v, PathVisual)}
    fills = [v for v in produced if isinstance(v, PrimitiveVisual)]
    report.append(
        SemanticDiagnostic(
            "native-polar-interpolation",
            f"{len(curved)} artist(s) that Matplotlib curves between vertices "
            f"(_interpolation_steps {curved[0].interpolation_steps}): "
            + (f"{len(strokes)} stroke(s) attached with interpolation=DATA" if strokes else "")
            + ("; " if strokes and fills else "")
            + (
                "fills subdivided along the angle in DATA (theta, r) at 0.25 degree steps "
                "and attached CHORD, because GSP v1 follows the projection on both adapters "
                "only for paths and segments"
                if fills
                else ""
            )
            + ".",
            curved[0].id,
        )
    )
    return strokes


def _polar_grid_order(axis: Any, drawn: list[Any], guide: Any) -> list[SemanticDiagnostic]:
    """GSP draws the polar grid below every data visual; report artists Matplotlib puts under it."""
    ranks = axis.guide_draw_index or {}
    grid_rank = max(
        (
            ranks[name]
            for name, visible in (("x", guide.theta_grid_visible), ("y", guide.r_grid_visible))
            if visible and name in ranks
        ),
        default=None,
    )
    below = [a for a in drawn if grid_rank is not None and a.draw_index < grid_rank]
    if not below:
        return []
    return [
        SemanticDiagnostic(
            "native-polar-grid-order",
            f"Matplotlib draws the polar grid above {len(below)} artist(s) (zorder below the "
            "axis); the GSP polar guide draws its grid below all data, so those artists cover "
            "the grid instead.",
            axis.id,
        )
    ]


def _static_paint_order(
    compiled: Sequence[_Visual],
    drawn: Sequence[ArtistSnapshot],
    guides: tuple[tuple[float, _Visual, ClipScope], ...],
) -> list[tuple[_Visual, ClipScope | None]]:
    """Merge recorded guides into the data painter order as Matplotlib sorts them.

    Axes.draw sorts its children by zorder, stably, with data artists before the axis
    artists that draw guides; the background patch (zorder -inf here) comes first.
    """
    zorders = {f"mpl:{a.id}": float(a.zorder) for a in drawn}

    def data_z(visual: _Visual) -> float:
        for prefix, z in zorders.items():
            if visual.id == prefix or visual.id.startswith(prefix + ":"):
                return z
        return math.inf  # pragma: no cover - every compiled visual comes from a drawn artist

    entries: list[tuple[tuple[float, int, int], _Visual, ClipScope | None]] = [
        ((data_z(v), 0, i), v, None) for i, v in enumerate(compiled)
    ]
    entries += [((z, 1, i), v, clip) for i, (z, v, clip) in enumerate(guides)]
    return [(v, clip) for _, v, clip in sorted(entries, key=lambda e: e[0])]


def compile_figure(source: Any) -> CompiledFigure:
    """Compile one stock linear line/scatter/image figure without retaining its source.

    Supports nonoverlapping grids (regular, GridSpec spans, subplot_mosaic) within layout budgets,
    solid/step lines, exact disc/square/diamond/thin diamond/triangle
    markers on scatters and lines, bars and segments,
    nearest images with per-texel opacity, native automatic or explicit major ticks, grids and
    plain titles/labels. Unsupported semantics raise ``SemanticImportError``.
    Call on the source's owning thread. Compilation temporarily resolves layout
    inside a compile-time source transaction; it installs no event subscriptions.
    """
    # Enter the transaction before getters that can resolve autoscale state.
    from matplotlib.figure import Figure

    if type(source) is not Figure:
        _reject("compile_figure requires a stock top-level matplotlib Figure")
    from . import plot_tracks as capture_shape
    from .extraction import _collection_transform_preflight

    if not _collection_transform_preflight(source):
        _reject("mixed path collections require stock offset and path transforms")

    try:
        trusted_shape = capture_shape.before_getters(source)
    except ValueError as exc:
        _reject(f"unsupported divider locator: {exc}")
    from .mplot3d import compile_mplot3d_figure, is_mplot3d_figure

    if is_mplot3d_figure(source):
        # ARCH-3D-1 stage 3D-6: native View3D/DataBox3D/Axes3DGuide import (leaf module).
        return compile_mplot3d_figure(source)
    from matplotlib.axes import Axes

    from .axes2 import secondary_axis_ids
    from .colorbars import colorbar_axes
    from .date_ticks import is_date_axis, preserve_date_formatters

    date_formatters: list[Formatter | Locator] = []
    colorbars = colorbar_axes(source)
    for index, ax in enumerate(source.axes):
        if type(ax) is not Axes or id(ax) in colorbars:
            continue
        secondary = secondary_axis_ids(ax)
        for owner in [ax, *(child for child in ax.child_axes if id(child) in secondary)]:
            for mpl_axis in (owner.xaxis, owner.yaxis):
                _check_tick_callbacks(mpl_axis, f"axes:{index}:{mpl_axis.axis_name}")
                if is_date_axis(mpl_axis):
                    date_formatters.extend(
                        (mpl_axis.get_major_formatter(), mpl_axis.get_major_locator())
                    )
    with preserve_date_formatters(date_formatters), source_transaction(source) as canvas:
        axes2 = _preflight(source)
        from .static_xform import static_transform_name

        statics = tuple(ax for ax in source.axes if static_transform_name(ax) is not None)
        reason = _full_agg_reason(source, canvas, statics)
        if reason is not None:
            _reject(f"unqualified compile-time draw: {reason}")
        # ARCH-XFORM-1 X5: static panels evaluate Matplotlib's Python transforms with a
        # full Agg draw (never the layout-only fast path).
        startup = initial_draw(source, canvas, fast_layout=not statics)
        snapshot = extract_figure(source)
        background = figure_background_rgba(source)
        # Twins share the host allocation, including script-set single-panel margins.
        snapshot = replace(
            snapshot, axes=tuple(_resolved_divider_bounds(source, axis) for axis in snapshot.axes)
        )
        plan = plan_layout(source, snapshot, axes2, colorbars, trusted_shape)
        shape, allocations, figure_title = plan.shape, plan.allocations, plan.figure_title
        adaptations: list[Any] = []
        report = [
            SemanticDiagnostic("startup", f"{startup.strategy}: {startup.reason}"),
            SemanticDiagnostic(
                "native-layout",
                "Source axes boxes identify a nonoverlapping panel grid (one shared GridSpec verified against the axes boxes, or common grid lines); spanning panels are unions of whole cells, empty cells stay blank and outer panels split at source gap midpoints. Native guide reserves determine plot rectangles.",
            ),
            SemanticDiagnostic(
                "native-theme",
                "Native backend theme adapts guide colors, fonts, spines and grid styling; Matplotlib decoration pixels are not preserved.",
            ),
        ]
        if background != (1.0, 1.0, 1.0, 1.0):
            report.append(
                SemanticDiagnostic(
                    "native-figure-face",
                    "The figure facecolor became the GSP-SCENE-033 scene background behind every panel, guide and gap.",
                    "figure",
                )
            )
        if figure_title is not None and shape is None:
            report.append(
                SemanticDiagnostic(
                    "native-figure-title",
                    f"Figure suptitle became a GSP figure title guide centred in a top band of {figure_title.band_fraction:.4f} of the figure height (Matplotlib top margin above and below a 1.2 em line); panel allocations are scaled below the band and keep native guide reserves.",
                )
            )
        panels, placements, views, visuals, attachments, guides, titles = [], [], [], [], [], [], []
        color_scales, colorbar_guides, legend_guides, contour_bands = [], [], [], []
        polar_guides: list[Any] = []
        view_ids: dict[int, str] = {}
        from .axes2 import TwinBinder, opposite_label_side, spine_name, unoccupied_spines
        from .matrix_ticks import (
            MIRROR_DIAGNOSTIC,
            MatrixTicksRefused,
            has_mirrored_marks,
            mirror_plan,
        )
        from gsp.protocol import opposite_side

        twins = TwinBinder(axes2, snapshot.dpi)
        for axis in snapshot.axes:
            if not axis.eligible:
                _reject(f"{axis.id}: {'; '.join(axis.reasons)}")
            drawn = [a for a in axis.artists if not a.invisible]
            if not drawn:
                report.append(
                    SemanticDiagnostic(
                        "native-empty-axes",
                        "Axes without visible artists became a panel with its View2D limits and guides only.",
                        axis.id,
                    )
                )
            # Images, translucent or masked ones included, take their place in the
            # GSP-SCENE-031 painter order like any other artist (G08 closed by it).
            for artist in axis.artists:
                if not artist.eligible:
                    _reject(f"{artist.id}: {'; '.join(artist.reasons)}")
                if not np.isfinite(artist.zorder):
                    _reject(f"{artist.id}: nonfinite painter order")
            texts = [a.draw_index for a in drawn if a.kind == "text"]
            if texts and any(a.draw_index > min(texts) for a in drawn if a.kind != "text"):
                _reject(f"{axis.id}: data artists painted above axes text are unsupported")
            # The native plot may grow beyond the source inner rectangle. Bound
            # coordinate precision against the whole reference target instead.
            for index in (0, 1):
                if _snapshot_axes_error_px(snapshot, axis, index) > MAX_PROJECTION_ERROR_PX:
                    _reject(f"{axis.id}: limits exceed float32 precision at native allocation size")
            ax = source.axes[axis.source_index]
            twin = twins.member(ax)
            if twin is not None:
                # A twin draws into its host's panel and View2D through an AxisDomain.
                panel_id, view_id, allocation = twins.host_ids(ax)
                twins.add_domain(axis, ax, view_id)
                twins.check_drawn(ax, drawn)
                report.append(twins.diagnostic(ax, axis))
            else:
                panel_id, view_id = f"mpl:{axis.id}", f"mpl:view:{axis.source_index}"
                allocation = allocations[axis.id]
                twins.register_host(ax, panel_id, view_id, allocation)
                twins.check_drawn(ax, drawn)
            view_ids[id(ax)] = view_id
            if twin is None:
                # Imported filled geometry uses the approved panel MSAA path.
                # GSP reports any device-specific sample-count adaptation.
                panels.append(Panel(panel_id, msaa_samples=4))
                placements.append(PanelPlacement(panel_id, NormalizedRenderTargetRect(*allocation)))
            fields = None
            if axis.polar is not None:
                from .polar import view_fields as polar_view_fields

                fields = polar_view_fields(axis.polar, _aspect_anchor(ax, axis.id))
                report.append(_polar_view_diagnostic(axis))
            else:
                fields = _static_view_fields(ax, axis) if axis.static else _view_box(ax, axis.id)
            if axis.static is not None:
                from .static_xform import StaticTransformAdaptation

                adaptation = StaticTransformAdaptation(
                    axis.id, view_id, axis.static.transform, axis.static.pan, axis.static.zoom
                )
                adaptations.append(adaptation)
                report.append(
                    SemanticDiagnostic(adaptation.adaptation, adaptation.message(), axis.id)
                )
            scales = {
                name: _gsp_scale(scale)
                for name, scale in (("x_scale", axis.x_scale), ("y_scale", axis.y_scale))
                if not scale.linear
            }
            if twin is None:
                # A shared panel takes its plot face from the bottom-most source Axes.
                curved = axis.static is not None and axis.static.curved_guides
                face = None if curved else axes_face_rgba(twins.plan.bottom(ax), background)
                if face is not None and axis.polar is not None:
                    # GSP v1 fills a projected view's rectangular plot box natively and
                    # nothing in the reference; a DATA face would cover the guide grid.
                    from .polar import POLAR_FACE

                    _reject(
                        f"{axis.id}: {POLAR_FACE}: the polar face differs from the figure face; "
                        "GSP v1 cannot draw its colour inside the polar patch without covering "
                        "the grid. Dropping it could hide data drawn in the figure colour."
                    )
                if face is not None:
                    scales["plot_background_rgba"] = face
                views.append(
                    View2D(view_id, panel_id, axis.xlim, axis.ylim, **(fields or {}), **scales)
                )
            if shape is None and ax.get_axes_locator() is not None and twin is None:
                report.append(
                    SemanticDiagnostic(
                        "native-divider-locator",
                        "axes_grid1 divider locator (fixed, scaled, axes-proportional and stock automatic decoration margins) resolved once at import: the drawn box became a static panel allocation, so native resizing scales it instead of re-running the divider.",
                        axis.id,
                    )
                )
            if fields is not None and "box_aspect" in fields:
                report.append(
                    SemanticDiagnostic(
                        "native-box-aspect",
                        f"Box aspect {fields['box_aspect']:g} (set_box_aspect) became GSP View2D.box_aspect: the plot rectangle keeps that height/width ratio inside the guide-reserved area at the source anchor, independently of the limits.",
                        axis.id,
                    )
                )
            aspect = fields if fields is not None and "aspect_policy" in fields else None
            if aspect is not None and axis.polar is None:
                adjust = (
                    "the plot rectangle shrinks inside the guide-reserved area at the source anchor"
                    if aspect["aspect_adjustable"] is AspectAdjustable.BOX
                    else "the native backend expands one axis' limits about their centre"
                )
                report.append(
                    SemanticDiagnostic(
                        "native-fixed-aspect",
                        f"Fixed data aspect {aspect['data_aspect']:g} ({aspect['aspect_adjustable'].value}) became a GSP View2D aspect constraint: {adjust}; limits start from Matplotlib's resolved limits and zoom stays uniform.",
                        axis.id,
                    )
                )
            ordered = sorted(axis.artists, key=lambda a: a.draw_index)
            compiled: list[_Visual] = []
            # ARCH-POLAR-1 P7: strokes Matplotlib curves between vertices (DATA).
            data_interpolated: set[str] = set()
            # Source draw_index span of the group behind each compiled visual (GSP-SCENE-037).
            draw_spans: list[tuple[int, int]] = []
            for group in _bar_groups(ordered, merge=axis.polar is None):
                mapping = group[0].coordinate_mapping
                if mapping is not None:
                    if (
                        axis.static is not None
                        or axis.polar is not None
                        or twin is not None
                        or len(group) != 1
                    ):
                        _reject(
                            f"{group[0].id}: mixed coordinates require a primary Cartesian view"
                        )
                    _mixed_precision(snapshot, axis, group[0])
                    report.append(
                        SemanticDiagnostic(
                            "native-mixed-coordinates",
                            f"Retained {mapping.x.value} x and {mapping.y.value} y coordinates relative to the live plot.",
                            group[0].id,
                        )
                    )
                if group[0].kind in _FILLED:
                    produced_bars = _compile_bars(snapshot, group)
                    bars = [a for a in group if a.kind == "bar"]
                    patches = [a for a in group if a.kind == "patch"]
                    if mapping is None and any(a.positions is not None for a in bars):
                        report.append(
                            SemanticDiagnostic(
                                "native-bars",
                                f"{len(bars)} painter-adjacent rectangles became one DATA triangle list; corners, baselines, signed widths and orientation preserved. Native triangles are not pixel-snapped or edge-antialiased.",
                                group[0].id,
                            )
                        )
                    if mapping is None and any(a.outline is not None for a in bars):
                        report.append(
                            SemanticDiagnostic(
                                "native-outlines",
                                "Mitred rectangle edge became a DATA path with square corner closure or butt caps at a side midpoint for translucent loops and a point-sized width, painted after its own fill and before later fills that can reach it. Agg pixel-snaps rectilinear strokes; native strokes are not snapped.",
                                next(a for a in bars if a.outline is not None).id,
                            )
                        )
                    if patches:
                        report.append(
                            SemanticDiagnostic(
                                "native-patches",
                                f"{len(patches)} patches (polygon, wedge, circle, ellipse, regular polygon, arrow, fancy box or path) became exact DATA geometry: the affine patch transform applied, Bezier curves flattened with Matplotlib's path segments to within 0.05 source pixels, faces filled by the nonzero rule as verified triangles, solid edges as DATA paths with the source width (points), join and cap, closed rings joined at their start. Faces of painter-adjacent patches share one triangle list and edges one path only when no later face reaches an earlier edge. Native triangles are not edge-antialiased; strokes are not pixel-snapped.",
                                patches[0].id,
                            )
                        )
                    compiled.extend(produced_bars)
                    draw_spans.extend([_draw_span(group)] * len(produced_bars))
                    if axis.polar is not None:
                        data_interpolated |= _polar_data_strokes(group, produced_bars, report)
                elif group[0].invisible:
                    report.append(
                        SemanticDiagnostic(
                            "native-invisible",
                            "Line2D has no drawable stroke or selected marker positions. Matplotlib paints nothing and no native visual was emitted.",
                            group[0].id,
                        )
                    )
                else:
                    produced = _compile_visuals(snapshot, axis, group[0])
                    compiled.extend(produced)
                    draw_spans.extend([_draw_span(group)] * len(produced))
                    if axis.polar is not None:
                        data_interpolated |= _polar_data_strokes(group, produced, report)
                    if group[0].kind != "text":
                        report.append(
                            SemanticDiagnostic(
                                "native-data",
                                f"Detached {group[0].kind} payload; source limits, line gaps/stroke style, image origin and painted marker diameter preserved.",
                                group[0].id,
                            )
                        )
                    if group[0].kind == "text":
                        offsets = group[0].text["offsets_px"]
                        offset = offsets[0]
                        space = (
                            "AXES" if group[0].text.get("coordinate_space") == "axes" else "DATA"
                        )
                        anchor = "axes-fraction point" if space == "AXES" else "data point"
                        report.append(
                            SemanticDiagnostic(
                                "native-text",
                                (
                                    f"Plain single-line axes text became a {space} TextVisual with Matplotlib's resolved string, RGBA, point size (as canvas pixels), alignment anchors and rotation"
                                    if len(offsets) == 1
                                    else f"Plain {len(offsets)}-line axes text became one {space} TextVisual string per line with Matplotlib's resolved strings, RGBA, point size (as canvas pixels) and rotation; each line is anchored at its multialignment point on the baseline Matplotlib's layout gives it (textvisual.pixel_offset.v1)"
                                )
                                + (
                                    f", offset {offset[0]:g},{offset[1]:g} canvas px from its {anchor} (textvisual.pixel_offset.v1)"
                                    if len(offsets) == 1 and offset != (0.0, 0.0)
                                    else ""
                                )
                                + "; it lies inside the axes rectangle and is painted after the data."
                                + (
                                    f" Generic {group[0].text['font_role']} font role kept; backends without that family adapt it."
                                    if group[0].text["font_role"] != "default"
                                    else " The native font replaces DejaVu Sans."
                                ),
                                group[0].id,
                            )
                        )
                    if group[0].kind in ("mesh", "triangles") and group[0].color_scale is not None:
                        report.append(
                            SemanticDiagnostic(
                                "native-scalar-mesh",
                                "Each DATA triangle vertex retains its source scalar and uses "
                                "the colorbar's scale. Independent cell edges retain their own stroke. Flat faces repeat one value. "
                                "Edges that follow the face mapping use the same scale. "
                                "Gouraud triangles interpolate the mapped vertex colours.",
                                group[0].id,
                            )
                        )
                    elif group[0].kind == "triangles":
                        report.append(
                            SemanticDiagnostic(
                                "native-triangles",
                                "Flat polygon collection paths (tripcolor triangles, axis-aligned rectangles such as broken_barh, one convex polygon repeated at data offsets such as hexbin) became exact DATA triangles (one per triangle, two per rectangle, a fan per repeated polygon) with Matplotlib's resolved face colour (masked triangles omitted, bad values skipped); there is no live colour scale. Native triangles are not edge-antialiased.",
                                group[0].id,
                            )
                        )
                    if group[0].kind == "steps-fill":
                        report.append(
                            SemanticDiagnostic(
                                "native-filled-steps",
                                "Opaque filled stairs/stepfilled histogram became exact DATA rectangles per bin (StepPatch data, or an axis-aligned staircase polygon verified as a monotone band); empty bins keep degenerate strips. Native triangles are not edge-antialiased.",
                                group[0].id,
                            )
                        )
                    if group[0].kind == "band":
                        report.append(
                            SemanticDiagnostic(
                                "native-bands",
                                "Solid fill_between/stackplot paths became DATA triangles in source order with resolved RGBA. Each visible solid edge follows its own fill. Monotone strips split at crossings, simple nonmonotone rings use verified patch tessellation and isolated samples have zero area. Native triangles are not edge-antialiased.",
                                group[0].id,
                            )
                        )
                    if group[0].baked_scalar:
                        report.append(
                            SemanticDiagnostic(
                                "native-baked-colours",
                                "Colour-mapped segments use Matplotlib's resolved per-segment RGBA (one colour per segment); there is no live colour scale or colorbar, so norm or colormap changes are re-resolved on the next draw.",
                                group[0].id,
                            )
                        )
                    if group[0].kind == "contour-fill":
                        report.append(
                            SemanticDiagnostic(
                                "native-filled-contours",
                                "Filled contour intervals became DATA triangles in source order with verified nonzero winding, holes and masks preserved. Boundaries, representative values and empty intervals remain in the snapshot; a linked guide keeps shared band identities and unlinked fills keep resolved colors. Only non-antialiased opaque fills are supported.",
                                group[0].id,
                            )
                        )
                    if group[0].kind == "contour":
                        report.append(
                            SemanticDiagnostic(
                                "native-contours",
                                f"Unlabelled contour lines became {len(produced)} DATA path visual(s) in level order with each level's resolved colour and point width (prebaked; no live colour scale). Closed loops repeat their first vertex with round caps, which equals Agg's round join at the closure; open runs keep the source cap.",
                                group[0].id,
                            )
                        )
                    if group[0].kind == "mesh" and group[0].color_scale is None:
                        report.append(
                            SemanticDiagnostic(
                                "native-mesh",
                                "pcolormesh/pcolor became DATA cell triangles with Matplotlib's resolved cmap/norm RGBA (prebaked; no live colour scale). Flat cells: two triangles per convex source quad, fully transparent (masked) cells omitted. Gouraud cells: Matplotlib's own four-triangle fan with per-vertex RGBA interpolated linearly by the GPU. Native mesh triangles are not antialiased."
                                + (
                                    " pcolor cell edges: one closed DATA ring per drawn cell with the source colour, point width and join, painted after all faces (equal to Agg's per-cell order on a rectilinear grid); strokes are not pixel-snapped."
                                    if group[0].outline is not None
                                    else ""
                                ),
                                group[0].id,
                            )
                        )
                    if group[0].stock_paint is not None:
                        report.append(
                            SemanticDiagnostic(
                                "stock-marker-paint",
                                f"{group[0].stock_paint.profile} markers retain source row order, nominal size and centered edge paint. Native antialiasing and snapping may differ from Agg.",
                                group[0].id,
                            )
                        )
                    elif (
                        group[0].marker is not None
                        or group[0].marker_positions is not None
                        or group[0].marker_stroke_color is not None
                    ):
                        after = " after their own line" if len(produced) > 1 else ""
                        report.append(
                            SemanticDiagnostic(
                                "native-markers",
                                f"{group[0].marker or 'disc'} markers matched exactly from the source marker path; point-sized extent, orientation and finite positions preserved, drawn{after} in painter order. Agg pixel-snaps marker centres; native markers are not snapped.",
                                group[0].id,
                            )
                        )
                        if group[0].marker_stroke_color is not None:
                            report.append(
                                SemanticDiagnostic(
                                    "native-marker-edges",
                                    "Distinct marker edges became an inset GSP marker stroke (GSP-VIS-008): the outer extent includes Agg's centred edge, so outer and inner edges match; a 'none' face stays transparent.",
                                    group[0].id,
                                )
                            )
            panel_clipped = _panel_clipped_texts(snapshot, axis, allocation)
            if panel_clipped:
                report.append(
                    SemanticDiagnostic(
                        "native-unclipped-text",
                        f"{len(panel_clipped)} unclipped axes text artist(s) extending past the plot became TextVisuals in their original coordinate space with ClipScope.PANEL (GSP-SCENE-026): glyphs may cover the guide reserves and are clipped at the panel allocation, which contains their Matplotlib extent.",
                        axis.id,
                    )
                )
            curved = axis.static is not None and axis.static.curved_guides
            if (
                ax.axison
                and ax.get_frame_on()
                and ax.patch.get_visible()
                and float(getattr(ax.patch, "get_facecolor")()[3]) > 0.0
            ):
                # The shared plot face cannot cover artists from an earlier Axes.
                twins.check_face(ax)
            if not curved and axis.polar is None and axes_face_rgba(ax, background) is not None:
                report.append(
                    SemanticDiagnostic(
                        "native-axes-face",
                        "The axes face became the view's plot face (GSP-VIEW-013), painted below the grid and the data; a translucent face is composited over the figure face first.",
                        axis.id,
                    )
                )
            painted: list[tuple[_Visual, ClipScope | None]] = [(v, None) for v in compiled]
            if curved:
                guides_z = _static_guide_visuals(ax, axis, snapshot.dpi, report)
                painted = _static_paint_order(compiled, drawn, guides_z)
            for order, (visual, guide_clip) in enumerate(painted):
                visuals.append(visual)
                if guide_clip is not None:
                    attachments.append(
                        VisualAttachment(
                            visual.id, panel_id, view_id, z_order=order, clip_scope=guide_clip
                        )
                    )
                    continue
                attachments.append(
                    VisualAttachment(
                        visual.id,
                        panel_id,
                        view_id,
                        z_order=order,
                        clip_scope=ClipScope.PANEL
                        if visual.id in panel_clipped
                        else ClipScope.PLOT,
                        **twins.binding(ax, visual),
                        interpolation=Interpolation.DATA
                        if visual.id in data_interpolated
                        else Interpolation.CHORD,
                    )
                )
                twins.order(ax, len(attachments) - 1, order)
            if axis.polar is not None:
                from .polar import PolarImportError, polar_guide

                try:
                    guide, notes = polar_guide(
                        ax,
                        axis.polar,
                        f"mpl:polar-guide:{axis.source_index}",
                        view_id,
                        snapshot.dpi,
                        axis.id,
                    )
                except PolarImportError as error:
                    _reject(f"{axis.id}: {error}")
                polar_guides.append(guide)
                report += [SemanticDiagnostic(code, text, axis.id) for code, text in notes]
                report += _polar_grid_order(axis, drawn, guide)
            for name, mpl_axis, dimension, side in (
                ()
                if axis.polar is not None
                else (
                    ("x", ax.xaxis, AxisDimension.X, AxisSide.BOTTOM),
                    ("y", ax.yaxis, AxisDimension.Y, AxisSide.LEFT),
                )
            ):
                if twin is not None and not twins.owns(ax, dimension):
                    continue  # The host draws the shared axis.
                if ax.axison and not curved:
                    side, tick_marks, tick_labels = _guide_side(mpl_axis, axis.id)
                elif twin is not None:
                    side = twins.default_side(ax)
                if not ax.axison or curved or not mpl_axis.get_visible():
                    # Axis.set_visible hides its decorations, but the Axes still draws
                    # the spine. axis("off") suppresses both. Curved guides are recorded.
                    spine = spine_name(side)
                    show_spine = bool(
                        ax.axison
                        and not curved
                        and ax.get_frame_on()
                        and ax.spines[spine].get_visible()
                    )
                    style = AxisGuideStyle()
                    if show_spine:
                        style = replace(
                            _guide_dashes(
                                ax, mpl_axis, spine, f"{axis.id}:{name}", snapshot.dpi, False
                            ),
                            **axis_style_sizes(ax, name, snapshot.dpi, spine=spine),
                        )
                    guides.append(
                        AxisGuide(
                            f"mpl:guide:{axis.source_index}:{name}",
                            view_id,
                            dimension,
                            side,
                            visible=show_spine,
                            spine_visible=show_spine,
                            tick_marks_visible=False,
                            tick_labels_visible=False,
                            grid_visible=False,
                            minor_grid_visible=False,
                            tick_spec=TickSpec(kind=TickSpecKind.NONE, target_count=None),
                            style=style,
                            **twins.guide_domain(ax),
                        )
                    )
                    continue
                if (
                    tick_marks
                    and side in (AxisSide.BOTTOM, AxisSide.LEFT)
                    and _marks_under_later_face(ax, name)
                ):
                    tick_marks = False
                    report.append(
                        SemanticDiagnostic(
                            "native-covered-ticks",
                            f"The {name} tick marks point into a later axes whose opaque face covers them in Matplotlib, so they are hidden.",
                            axis.id,
                        )
                    )
                grid = [tick.gridline.get_visible() for tick in mpl_axis.get_major_ticks()]
                if grid and any(grid) != all(grid):
                    _reject(f"{axis.id}:{name}: nonuniform grid visibility is unsupported")
                spine = spine_name(side)
                guide_style = replace(
                    _guide_dashes(
                        ax,
                        mpl_axis,
                        spine,
                        f"{axis.id}:{name}",
                        snapshot.dpi,
                        bool(grid and all(grid)),
                    ),
                    **axis_style_sizes(ax, name, snapshot.dpi, spine=spine),
                    tick_direction=axis_tick_direction(ax, name, f"{axis.id}:{name}"),
                    axis_label_font_size_px=_font_px(
                        mpl_axis.label, "axes.labelsize", snapshot.dpi
                    ),
                    axis_label_rgba=axis_label_rgba(mpl_axis.label),
                )
                minor_grid = _minor_grid(mpl_axis, f"{axis.id}:{name}", snapshot.dpi)
                minor_grid_visible = minor_grid.pop("minor_grid_visible", False)
                if minor_grid:
                    guide_style = replace(guide_style, **minor_grid)
                grid_z_order = _grid_z_order(
                    axis,
                    name,
                    draw_spans,
                    bool(grid and all(grid)) or minor_grid_visible,
                    f"{axis.id}:{name}",
                )
                if grid_z_order is not None:
                    report.append(
                        SemanticDiagnostic(
                            "native-grid-order",
                            f"Matplotlib draws the {name} grid lines after the first {grid_z_order + 1} native visual(s) of this axes, so the grid is placed there in the painter order (GSP-SCENE-037); tick marks and labels stay above the data.",
                            axis.id,
                        )
                    )
                if (
                    name == "x"
                    and "\n" in str(mpl_axis.label.get_text())
                    and (mpl_axis.label.get_visible())
                ):
                    # The native bottom reserve holds one label line: later lines are cut
                    # off at the canvas edge (multiline#fig00) until reserves are measured.
                    _reject(f"{axis.id}:x:label: multi-line x-axis labels are unsupported")
                if axis.static is not None:
                    from .static_xform import static_tick_spec

                    tick_spec, decades = static_tick_spec(ax, mpl_axis, f"{axis.id}:{name}")
                    report.append(
                        SemanticDiagnostic(
                            "native-static-ticks",
                            f"{len(tick_spec.explicit_values)} major ticks Matplotlib drew on the "
                            f"{axis.static.transform} panel became explicit ticks at their "
                            "projected positions with Matplotlib's labels"
                            + (
                                f" ({decades} decades as Unicode superscripts, U-05)"
                                if decades
                                else ""
                            )
                            + "; frozen at import, they never regenerate under navigation.",
                            f"{axis.id}:{name}",
                        )
                    )
                else:
                    tick_spec = _ticks(mpl_axis, f"{axis.id}:{name}", report)
                if minor_grid_visible and tick_spec.minor is None and not tick_spec.minor_visible:
                    _reject(f"{axis.id}:{name}: minor grid requires resolved minor positions")
                if twin is not None:
                    twins.check_extra_guide(ax, bool(grid and all(grid)), tick_spec, guide_style)
                mirror = None
                if has_mirrored_marks(mpl_axis) and ax.axison and not curved:
                    if (
                        twin is not None
                        or axis.static is not None
                        or axis.polar is not None
                        or len(axes2.group(ax)) != 1
                        or axes2.secondaries.get(id(ax))
                    ):
                        _reject(f"{axis.id}:{name}: mirrored marks need a single plain host")
                    try:
                        mirror = mirror_plan(mpl_axis, dimension, f"{axis.id}:{name}")
                    except MatrixTicksRefused as error:
                        _reject(str(error))
                    report.append(
                        SemanticDiagnostic(
                            MIRROR_DIAGNOSTIC,
                            f"Matplotlib's {name} major marks on the {mirror.opposite.value} side are drawn from the same committed ticks as the {mirror.side.value} side"
                            + (", with its spine" if mirror.spine else "")
                            + ".",
                            f"{axis.id}:{name}",
                        )
                    )
                rotation, centered = (
                    _tick_label_rotation(mpl_axis, f"{axis.id}:{name}", top=side is AxisSide.TOP)
                    if name == "x"
                    and (
                        side is AxisSide.BOTTOM
                        or (
                            twin is None
                            and len(axes2.group(ax)) == 1
                            and id(ax) not in axes2.secondaries
                            and axis.static is None
                            and axis.polar is None
                        )
                    )
                    else _no_rotation(mpl_axis, f"{axis.id}:{name}")
                )
                guides.append(
                    AxisGuide(
                        f"mpl:guide:{axis.source_index}:{name}",
                        view_id,
                        dimension,
                        side,
                        visible=mpl_axis.get_visible(),
                        label_text=_text(
                            mpl_axis.label,
                            f"{axis.id}:{name}:label",
                            rotation=0 if name == "x" else 90,
                            size_key="axes.labelsize",
                        )
                        or None,
                        label_markup=_markup(mpl_axis.label, f"{axis.id}:{name}:label"),
                        label_position=_label_position(mpl_axis, f"{axis.id}:{name}:label"),
                        spine_visible=ax.get_frame_on() and ax.spines[spine].get_visible(),
                        grid_visible=bool(grid and all(grid)),
                        minor_grid_visible=minor_grid_visible,
                        grid_z_order=grid_z_order,
                        tick_spec=tick_spec,
                        tick_marks_visible=tick_marks,
                        tick_labels_visible=tick_labels and not _blank_major_labels(mpl_axis),
                        tick_label_rotation_rad=rotation,
                        tick_label_rotation_centered=centered,
                        style=guide_style,
                        mirror_tick_marks=mirror is not None,
                        mirror_spine_visible=mirror is not None and mirror.spine,
                        **twins.guide_domain(ax),
                    )
                )
                twins.order_guide(ax, guides[-1])
                label_side = opposite_label_side(mpl_axis, side)
                if label_side is not None:
                    if twin is not None or axis.static is not None or axis.polar is not None:
                        _reject(f"{axis.id}:{name}: split axis label requires a Cartesian host")
                    primary = guides[-1]
                    extra = _opposite_label_guide(ax, mpl_axis, primary, label_side, snapshot.dpi)
                    guides[-1] = replace(
                        primary,
                        label_text=None,
                        label_markup=TextMarkup.PLAIN,
                        label_position=GuideLabelPosition.CENTER,
                    )
                    guides.append(extra)
                    report.append(
                        SemanticDiagnostic(
                            "native-opposite-axis-label",
                            f"The {name} label occupies a separate {label_side.value} guide with the same DATA range and no ticks or grid.",
                            extra.id,
                        )
                    )
            if twin is None:
                guides += (
                    ()
                    if axis.polar is not None
                    else twins.secondary_guides(
                        ax,
                        view_id,
                        axis,
                        report,
                        lambda *args: _secondary_guide(*args, adaptations=adaptations),
                    )
                )
                if axis.polar is None and axis.static is None:
                    by_side = {g.side: g for g in guides if g.view_id == view_id}
                    occupied = set(by_side) | {
                        opposite_side(g.side)
                        for g in guides
                        if g.view_id == view_id and (g.mirror_tick_marks or g.mirror_spine_visible)
                    }
                    for side, owner in unoccupied_spines(ax, axes2, occupied):
                        primary = next(
                            g for g in by_side.values() if g.dimension.value == owner.axis_name
                        )
                        extra = _opposite_label_guide(
                            ax, owner, primary, side, snapshot.dpi, spine_only=True
                        )
                        guides.append(extra)
                        report.append(
                            SemanticDiagnostic(
                                "native-frame-spine",
                                f"The {side.value} spine follows the primary data range without ticks, grids or labels.",
                                extra.id,
                            )
                        )
            elif axis.colorbar is not None or any(
                _text(t, f"{axis.id}:title")
                for t in (ax.title, getattr(ax, "_left_title"), getattr(ax, "_right_title"))  # noqa: SLF001
            ):
                twins.refuse_decoration(ax, "a colorbar or title on a twin axes")
            if axis.colorbar is not None:
                linked = [a for a in axis.artists if a.id == axis.colorbar["artist_id"]]
                if len(linked) != 1 or linked[0].color_scale is None:
                    _reject(f"{axis.id}: colorbar mappable is not a supported colour-scaled artist")
                color_scales.append(_color_scale(axis, linked[0]))
                body = ColorbarBody()
                linked_artist = linked[0]
                if linked_artist.kind == "contour-fill":
                    ends = axis.colorbar["ends"]
                    low = ends.side in (ColorbarExtend.MIN, ColorbarExtend.BOTH)
                    high = ends.side in (ColorbarExtend.MAX, ColorbarExtend.BOTH)
                    interior = slice(int(low), -1 if high else None)
                    reps = linked_artist.contour_values
                    if reps is None or linked_artist.contour_boundaries is None:
                        _reject(f"{axis.id}: missing contour band data")
                    bands = ContourBands(
                        f"mpl:bands:{axis.source_index}",
                        linked_artist.contour_boundaries[interior],
                        reps[interior],
                        low=ContourBandEnd("low", float(reps[0])) if low else None,
                        high=ContourBandEnd("high", float(reps[-1])) if high else None,
                    )
                    contour_bands.append(bands)
                    body = ColorbarBody(ColorbarBodyKind.BANDS, bands.id)
                elif axis.colorbar.get("guide_bands") is not None:
                    bands = replace(
                        axis.colorbar["guide_bands"], id=f"mpl:guide-bands:{axis.source_index}"
                    )
                    contour_bands.append(bands)
                    body = ColorbarBody(ColorbarBodyKind.BANDS, bands.id)
                elif isinstance(color_scales[-1].normalize, BoundaryNormalize):
                    body = ColorbarBody(ColorbarBodyKind.BINS)
                colorbar_guides.append(
                    ColorbarGuide(
                        f"mpl:colorbar:{axis.source_index}",
                        panel_id,
                        _scale_id(axis),
                        linked_visual_ids=(f"mpl:{linked[0].id}",),
                        orientation=ColorbarOrientation(axis.colorbar["orientation"]),
                        placement=ColorbarPlacement(axis.colorbar["placement"]),
                        label=axis.colorbar["label"],
                        label_position=axis.colorbar["label_position"],
                        title_direction=axis.colorbar["title_direction"],
                        label_markup=axis.colorbar["label_markup"],
                        ticks=axis.colorbar["ticks"],
                        tick_labels=axis.colorbar["tick_labels"],
                        body=body,
                        auto_ticks=False,
                        axis_transform=axis.colorbar["axis_transform"],
                        tick_label_markups=axis.colorbar["tick_label_markups"],
                        minor_ticks=axis.colorbar["minor_ticks"],
                        minor_tick_labels=axis.colorbar["minor_tick_labels"],
                        minor_tick_label_markups=axis.colorbar["minor_tick_label_markups"],
                        spacing=ColorbarSpacing(axis.colorbar["spacing"]),
                        inverted=axis.colorbar["inverted"],
                        ends=axis.colorbar["ends"],
                        style=axis.colorbar["style"],
                        anchor_fraction=axis.colorbar["anchor_fraction"],
                    )
                )
                report.append(
                    SemanticDiagnostic(
                        "native-colorbar",
                        f"Colorbar linked to the {linked[0].kind} scalar values and detached palette. "
                        "The guide keeps the source ticks, tick labels and axis label.",
                        linked[0].id,
                    )
                )
            if any(a.kind == "scatter" and a.marker_stroke_color is not None for a in ordered) or (
                axis.legend is not None
                and any(entry["handle"].get("outlined_scatter") for entry in axis.legend["entries"])
            ):
                report.append(
                    SemanticDiagnostic(
                        OUTLINED_SCATTER_DIAGNOSTIC,
                        "Opaque outlined scatter discs and their legend handles require "
                        "a host with qualified inset disc strokes.",
                        axis.id,
                    )
                )
            if axis.legend is not None:
                legend = legend_guide(axis, panel_id, [v.id for v in compiled])
                legend_guides.append(legend)
                report.append(
                    SemanticDiagnostic(
                        "native-legend",
                        f"Axes legend became a guide.legend.v1 guide at {legend.location.value} (plot anchor {legend.anchor}) with {len(legend.entries)} entries in source order, each linked to its plotted visuals; Matplotlib's resolved font size, paddings, handle geometry and frame colours are kept in canvas pixels. Datoviz composes it from panel-pixel primitives and its own font.",
                        axis.id,
                    )
                )
            for suffix, title_artist, alignment in (
                ("", ax.title, TitleAlignment.CENTER),
                (":left", getattr(ax, "_left_title"), TitleAlignment.LEFT),
                (":right", getattr(ax, "_right_title"), TitleAlignment.RIGHT),
            ):
                title = _text(title_artist, f"{axis.id}:title{suffix}", size_key="axes.titlesize")
                if "\r" in title:
                    _reject(f"{axis.id}:title: carriage returns in axes titles are unsupported")
                if "\n" in title:
                    # GSP-SCENE-022 lines: 1.2 x font size, each aligned like the title.
                    # Text has no public multialignment getter; None follows the alignment.
                    multialign = getattr(title_artist, "_multialignment", None)
                    # Matplotlib 3.11 'normal' spacing is the font's line height (about
                    # 1.22 x size for DejaVu Sans): within 0.4 px per line of 1.2 x size.
                    if title_artist.get_linespacing() not in ("normal", 1.2):
                        _reject(f"{axis.id}:title: multi-line titles need default linespacing")
                    if multialign not in (None, title_artist.get_horizontalalignment()):
                        _reject(
                            f"{axis.id}:title: realigned multi-line title lines are unsupported"
                        )
                    if any(not line.strip() for line in title.split("\n")):
                        _reject(f"{axis.id}:title: blank multi-line title lines are unsupported")
                if title:
                    size_px = _font_px(title_artist, "axes.titlesize", snapshot.dpi)
                    color = title_rgba(title_artist)
                    titles.append(
                        PanelTextGuide(
                            f"mpl:title:{axis.source_index}{suffix}",
                            panel_id,
                            PanelTextRole.TITLE,
                            title,
                            alignment=alignment,
                            markup=_markup(title_artist, f"{axis.id}:title{suffix}"),
                            style=PanelTextGuideStyle(title_font_size_px=size_px, title_rgba=color),
                        )
                    )
        attachments = twins.finish(attachments)
        ordered_guides = twins.finish_guides(guides)
        for before, after in zip(guides, ordered_guides):
            if before.grid_z_order != after.grid_z_order:
                report.append(
                    SemanticDiagnostic(
                        "native-grid-order-twin",
                        f"The grid of {after.id} follows the complete twin-Axes draw order: "
                        f"grid_z_order={after.grid_z_order}, including earlier Axes' data "
                        "(GRID-ORDER-1 section 5.3).",
                        after.id,
                    )
                )
        guides = ordered_guides
        links = _view_links(source, view_ids)
        hidden = [
            g.id
            for g in guides
            if g.visible and not (g.tick_marks_visible and g.tick_labels_visible)
        ]
        if links:
            report.append(
                SemanticDiagnostic(
                    "native-shared-axes",
                    f"{len(links)} Matplotlib shared x/y group(s) became GSP-SCENE-021 view links: "
                    "the shared range stays equal through navigation; ticks and guides stay per axes.",
                    "figure",
                )
            )
        if hidden:
            report.append(
                SemanticDiagnostic(
                    "native-tick-visibility",
                    "Tick labels or marks hidden by shared axes, label_outer or tick_params became "
                    f"GSP-SCENE-020 hidden tick labels/marks on {len(hidden)} axis guide(s); "
                    "hidden labels take no reserve.",
                    "figure",
                )
            )
        aligned_grids = align_layout(plan, source, snapshot, axes2, colorbars, views, links, report)
        if len(panels) > 9:
            # Keep the original small-figure path unchanged. For larger layouts
            # charge the compiled visuals (after batching), extra axes and guide
            # decorations as well. This is a conservative layout preflight, not
            # a guarantee that every backend can allocate every artist.
            slots = (
                _PANEL_DECORATIONS * len(panels)
                + _AXIS_VISUALS * (len(guides) + 2 * len(polar_guides))
                + len(visuals)
                + sum(
                    isinstance(v, TextVisual) and (v.box is not None or v.arrow is not None)
                    for v in visuals
                )
                + len(titles)
                + int(figure_title is not None)
                + _FIGURE_BACKGROUND
                + 3 * len(colorbar_guides)
                + sum(
                    3
                    + 3 * len(legend.entries)
                    + 2 * bool(legend.frame.shadow_offset_px)
                    + sum(len(e.handle.strokes) for e in legend.entries)
                    for legend in legend_guides
                )
            )
            if slots > _GRID_VISUAL_BUDGET:
                _reject(f"panel grid needs {slots} visual slots, budget is {_GRID_VISUAL_BUDGET}")
        layout: PlotTrackLayoutV1 | ExplicitPanelLayoutV1
        if shape:
            if figure_title is None:
                _reject("plot tracks require a plain centered title")
            font_px = float(getattr(source, "_suptitle").get_fontsize()) * snapshot.dpi / 72
            guide = figure_title.guide
            figure_title = replace(
                figure_title, guide=replace(guide, style=replace(guide.style, font_size_px=font_px))
            )
            try:
                layout, guides = capture_shape.build(source, shape, panels, guides, snapshot.dpi)
            except ValueError as exc:
                _reject(f"unsupported plot tracks: {exc}")
            report[1] = SemanticDiagnostic(
                "plot-tracks", "Fixed and scalable plot tracks with measured reserves."
            )
        else:
            layout = ExplicitPanelLayoutV1(tuple(placements), aligned_grids=aligned_grids)
        scene = Scene(
            "mpl:semantic-figure",
            tuple(panels),
            layout,
            visuals=tuple(visuals),
            views2d=tuple(views),
            attachments=tuple(attachments),
            axis_guides=tuple(guides),
            panel_text_guides=tuple(titles),
            figure_title_guides=() if figure_title is None else (figure_title.guide,),
            view2d_links=links,
            axis_domains=twins.domains(),
            color_scales=tuple(color_scales),
            contour_bands=tuple(contour_bands),
            colorbar_guides=tuple(colorbar_guides),
            legend_guides=tuple(legend_guides),
            polar_axis_guides=tuple(polar_guides),
            canvas_size=CanvasSize.reference_px(
                snapshot.width_px, snapshot.height_px, reference_dpi=snapshot.dpi
            ),
            background_rgba=background,
        )
        if shape:
            try:
                capture_shape.check(source, scene)
            except ValueError as exc:
                _reject(f"unsupported plot tracks: {exc}")
        return CompiledFigure(scene, tuple(report), tuple(adaptations))
