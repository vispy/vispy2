"""Bounded one-shot Matplotlib import into an ordinary detached GSP scene.

This importer deliberately has no raster fallback. Native guides own their
layout and styling after import; source artist geometry is never a live link.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any, Never, TYPE_CHECKING
from collections.abc import Sequence

if TYPE_CHECKING:
    from gsp.protocol import StockMarkerBatchV1
    from gsp.protocol.plot_tracks import PlotTrackLayoutV1
    from matplotlib.ticker import Formatter, Locator
    from matplotlib.axis import Axis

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
    ColorScale,
    CoordinateSpace,
    AlignedPanelGridV1,
    GridPlotMargins,
    GuideLabelPosition,
    ExplicitPanelLayoutV1,
    PanelGridCell,
    PanelTextGuideStyle,
    FontRole,
    ImageInterpolation,
    Interpolation,
    ImageOrigin,
    ImageVisual,
    MarkerShape,
    MarkerVisual,
    NormalizedRenderTargetRect,
    Panel,
    PanelPlacement,
    PanelTextGuide,
    PanelTextRole,
    TitleAlignment,
    PointVisual,
    PathVisual,
    ScalarColorDomain,
    ScalarColorEncoding,
    ScalarColorSlot,
    PrimitiveTopology,
    PrimitiveVisual,
    StrokeCap,
    StrokeDash,
    StrokeJoin,
    TextAnchorX,
    TextAnchorY,
    TextMarkup,
    TextVisual,
    MinorTickSpec,
    TickSpec,
    TickSpecKind,
    View2D,
    View2DLink,
    VisualAttachment,
    ClipScope,
)

from .extraction import (
    LINEAR_SCALE,
    MAX_PROJECTION_ERROR_PX,
    AxisScaleSnapshot,
    FigureSnapshot,
    AxesSnapshot,
    ArtistSnapshot,
    _frozen,
    axis_scale,
    extract_figure,
    image_alpha_refusal,
    scaled_coordinates,
    scaled_projection_error_px,
)
from .style_fidelity import (
    axes_face_rgba,
    axis_label_rgba,
    axis_style_sizes,
    title_rgba,
    axis_tick_direction,
    figure_background_rgba,
)
from .figure_title import touching_extent, below_band, figure_title_artist, import_figure_title
from .legends import legend_guide
from .source import source_transaction
from .startup import _full_agg_reason, initial_draw


if TYPE_CHECKING:
    _Visual = (
        PointVisual
        | MarkerVisual
        | ImageVisual
        | PathVisual
        | TextVisual
        | PrimitiveVisual
        | StockMarkerBatchV1
    )


class SemanticImportError(ValueError):
    """The figure has semantics outside this importer's bounded subset."""


@dataclass(frozen=True, slots=True)
class SemanticDiagnostic:
    """Detached adaptation evidence; contains only immutable scalar values."""

    code: str
    message: str
    source_id: str | None = None


@dataclass(frozen=True, slots=True)
class CompiledFigure:
    """A detached ordinary scene and immutable import diagnostics."""

    scene: Scene
    report: tuple[SemanticDiagnostic, ...]
    # ARCH-XFORM-1 X5: transform.producer_static.v1 outcome records (never live native).
    adaptations: tuple[Any, ...] = ()


class _NonalternatingBoundaries(SemanticImportError):
    """Start and end events cannot be alternated into independent grid cells."""


def _reject(message: str) -> Never:
    raise SemanticImportError(message)


def _label_position(axis: Any, context: str) -> GuideLabelPosition:
    from .label_position import guide_label_position

    try:
        return guide_label_position(axis)
    except ValueError as error:
        _reject(f"{context}: {error}")


def _font_px(text: Any, size_key: str, dpi: float) -> float | None:
    """Explicit guide font size in canvas px, or None at the rc default (native theme)."""
    from .style_fidelity import default_font_points

    if not (text.get_visible() and str(text.get_text())):
        return None
    default = default_font_points(size_key)
    size = float(text.get_fontsize())
    return None if abs(size - default) <= 1e-6 else size * float(dpi) / 72.0


def _text(text: Any, context: str, *, rotation: float = 0, size_key: str | None = None) -> str:
    """Guide text; explicit sizes travel separately (``_font_px``)."""
    value = _reading(text, context)[0]
    if value and text.get_rotation() != rotation:
        _reject(f"{context}: rotated text is unsupported")
    if value:
        _check_guide_font(text, context)
    return value


def _reading(text: Any, context: str) -> tuple[str, TextMarkup]:
    """Display string and GSP markup of a guide ``Text`` as Matplotlib draws it (M5).

    A plain reading is a detached copy with Matplotlib's ``\\$`` normalization; the source
    artist is never changed.
    """
    from .mathtext import source_text

    return source_text(text, context, str(text.get_text()) if text.get_visible() else "")


def _markup(text: Any, context: str) -> TextMarkup:
    """GSP markup of a guide ``Text`` as Matplotlib reads it (PLAN-MATH-1 M5)."""
    return _reading(text, context)[1]


_NORMAL_WEIGHTS = ("normal", "regular", "book", "medium", 400, 500)


def _check_guide_font(text: Any, context: str) -> None:
    """Guide text uses the native theme font: refuse source fonts it would lose."""
    from matplotlib.font_manager import FontProperties, findfont

    props = text.get_fontproperties()
    if props.get_style() != "normal" or props.get_variant() != "normal":
        _reject(f"{context}: italic/oblique or small-caps text is unsupported")
    if props.get_weight() not in _NORMAL_WEIGHTS:
        _reject(f"{context}: non-normal font weight is unsupported")
    if findfont(props) != findfont(FontProperties(weight=props.get_weight())):
        _reject(f"{context}: font family other than the default font is unsupported")


def _is_math(label: str) -> bool:
    """Matplotlib would typeset the label as math (an even count of unescaped $)."""
    import matplotlib
    from matplotlib import cbook

    return bool(matplotlib.rcParams["text.usetex"] or cbook.is_math_text(label))


def _plain_tick_labels(axis: Any, labels: tuple[str, ...], source_id: str) -> tuple[str, ...]:
    """Explicit tick strings as Matplotlib's tick label artists draw them (plain path)."""
    from .mathtext import plain_tick_labels

    return plain_tick_labels(labels, axis.get_majorticklabels(), source_id)


def _is_category_axis(axis: Any) -> bool:
    """Stock string categories: converter, locator and formatter all unmodified."""
    from matplotlib.category import StrCategoryConverter, StrCategoryFormatter, StrCategoryLocator

    return (
        type(axis.get_converter()) is StrCategoryConverter
        and type(axis.get_major_locator()) is StrCategoryLocator
        and type(axis.get_major_formatter()) is StrCategoryFormatter
    )


def _tick_label_rotation(axis: Any, source_id: str, *, top: bool = False) -> float:
    """GSP-SCENE-025 rotation of x tick labels, or 0.0; refuses other forms.

    The GSP contract is Matplotlib's rotation_mode "xtick": the rotated box sits
    outside the axis with the edge given by ``rotated_tick_label_anchor``. Labels in
    "xtick" mode, or in "default" mode with exactly that horizontal alignment,
    are drawn that way by Matplotlib.
    """
    from gsp.protocol import rotated_tick_label_anchor

    labels = [t for t in axis.get_majorticklabels() if t.get_visible() and t.get_text()]
    angles = {float(t.get_rotation()) % 360.0 for t in labels}
    if not angles or angles == {0.0}:
        return 0.0
    if len(angles) > 1:
        _reject(f"{source_id}: tick labels with different rotations are unsupported")
    angle = angles.pop()
    rotation = math.radians(angle - 360.0 if angle > 180.0 else angle)
    anchor = rotated_tick_label_anchor(rotation, top=top)
    for label in labels:
        mode = label.get_rotation_mode()
        edge = "bottom" if top else "top"
        if label.get_verticalalignment() != edge:
            _reject(f"{source_id}: rotated tick labels must align on their {edge} edge")
        if not (
            mode == "xtick" or (mode == "default" and label.get_horizontalalignment() == anchor)
        ):
            _reject(
                f"{source_id}: rotated tick labels must follow Matplotlib's xtick alignment "
                f"({anchor} edge on the tick)"
            )
    return rotation


def _check_tick_callbacks(axis: Any, source_id: str) -> None:
    """Check before source capture, which can resolve locators via Figure.findobj()."""
    from functools import partial

    from matplotlib import ticker
    from matplotlib.axis import Axis

    from .date_ticks import check_date_axis, is_date_axis

    if is_date_axis(axis):
        check_date_axis(axis, source_id)
        return
    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    category = _is_category_axis(axis)
    if axis.get_converter() is not None and not category:
        _reject(f"{source_id}: unit converters are unsupported")
    for component in (locator, formatter, axis.get_minor_locator(), axis.get_minor_formatter()):
        if any(
            callable(value) and callable(getattr(type(component), key, None))
            for key, value in vars(component).items()
        ):
            _reject(f"{source_id}: instance-overridden locator/formatter behavior is unsupported")
        # Leave scale-specific qualification to _ticks, but never call a custom
        # ticker to discover its positions or labels during layout.
        cls = type(component)
        if category and (component is locator or component is formatter):
            continue
        if getattr(ticker, cls.__name__, None) is not cls:
            _reject(f"{source_id}: unsupported locator or formatter")
        if cls is ticker.FuncFormatter:
            # set_ticks(labels=...) installs a dictionary lookup, not a user function.
            func = component.func
            if not (
                component is formatter
                and type(locator) is ticker.FixedLocator
                and type(func) is partial
                and func.func is getattr(Axis, "_format_with_dict")  # noqa: SLF001
                and len(func.args) == 1
                and type(func.args[0]) is dict
                and not func.keywords
            ):
                _reject(f"{source_id}: unsupported formatter callback")
    if type(formatter) is ticker.PercentFormatter and (
        not math.isfinite(formatter.xmax) or formatter.xmax == 0
    ):
        _reject(f"{source_id}: percent formatter requires a finite, nonzero xmax")
    if type(locator) is ticker.FixedLocator and not np.all(np.isfinite(getattr(locator, "locs"))):
        _reject(f"{source_id}: nonfinite explicit ticks")


def _ticks(
    axis: Any, source_id: str, report: list[SemanticDiagnostic], *, resolved: bool = True
) -> TickSpec:
    from matplotlib.ticker import (
        AutoLocator,
        EngFormatter,
        FixedFormatter,
        FixedLocator,
        FormatStrFormatter,
        FuncFormatter,
        NullFormatter,
        NullLocator,
        PercentFormatter,
        ScalarFormatter,
        StrMethodFormatter,
    )

    from .date_ticks import check_date_range, is_date_axis

    date = is_date_axis(axis)
    if date:
        check_date_range(axis.get_view_interval(), source_id)

    # Freeze view-dependent precision at import, only for fixed positions.
    fixed_label_formatters = (
        EngFormatter,
        PercentFormatter,
        ScalarFormatter,
        FixedFormatter,
        FuncFormatter,
        StrMethodFormatter,
        FormatStrFormatter,
    )

    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    # Native axis tick labels are horizontal and aligned by the axis itself; a rotated
    # or realigned Matplotlib tick label would be silently drawn differently.
    # Right-side y labels (label2: tick_right, twinx) are left-aligned by Matplotlib.
    second = {id(tick.label2) for tick in axis.get_major_ticks()}
    for label in axis.get_majorticklabels():
        if not (label.get_visible() and label.get_text()):
            continue
        default_ha = (
            "center" if axis.axis_name == "x" else "left" if id(label) in second else "right"
        )
        if float(label.get_rotation()) % 360.0:
            if axis.axis_name != "x":
                _reject(f"{source_id}: rotated tick labels are unsupported")
            continue  # Rotated x labels: qualified by _tick_label_rotation.
        if label.get_horizontalalignment() != default_ha:
            _reject(f"{source_id}: realigned tick labels are unsupported")
    scale = axis_scale(axis)
    minor: MinorTickSpec | None = None
    from .multiple_ticks import (
        MULTIPLE_DIAGNOSTIC,
        PERCENT_DIAGNOSTIC,
        MultipleTicksRefused,
        is_multiple_profile,
        multiple_tick_spec,
        percent_auto_spec,
    )

    if is_multiple_profile(locator) and not date:
        # Ticks slice 3a: MultipleLocator majors (and minors), verified natively.
        try:
            spec = multiple_tick_spec(axis, source_id)
        except MultipleTicksRefused as error:
            _reject(str(error))
        report.append(
            SemanticDiagnostic(
                MULTIPLE_DIAGNOSTIC,
                "Native MultipleLocator ticks with Matplotlib's label format; the provider verifies the committed native ticks, labels and minors against Matplotlib's drawn reading of the source view before every capture (static only).",
                source_id,
            )
        )
        return spec
    if type(locator) is AutoLocator and type(formatter) is PercentFormatter and not date:
        # Ticks slice 3a: native automatic positions, Matplotlib's percent labels.
        try:
            spec = percent_auto_spec(axis, source_id)
        except MultipleTicksRefused as error:
            _reject(str(error))
        report.append(
            SemanticDiagnostic(
                PERCENT_DIAGNOSTIC,
                "Native linear nice ticks replace Matplotlib automatic tick placement; their labels follow Matplotlib's PercentFormatter rule, and the provider verifies the committed native labels against it before every capture (static only).",
                source_id,
            )
        )
        return spec
    if scale is not None and scale.kind == "symlog":
        symlog_spec = _symlog_ticks(axis, scale, source_id, report, resolved=resolved)
        if symlog_spec is not None:
            return symlog_spec
        if type(locator) is AutoLocator:
            _reject(f"{source_id}: automatic linear ticks on a symlog axis are unsupported")
    elif scale is not None and not scale.linear:
        log_spec = _log_ticks(axis, scale, source_id, report, resolved=resolved)
        if log_spec is not None:
            return log_spec
        if type(locator) is AutoLocator:
            _reject(f"{source_id}: automatic linear ticks on a log axis are unsupported")
    elif type(axis.get_minor_formatter()) not in (NullFormatter, ScalarFormatter):
        _reject(f"{source_id}: unsupported minor formatter")
    else:
        minor = _linear_minor_ticks(axis, source_id, report)
    if date and type(locator) is not FixedLocator:
        from .calendar_ticks import checked_calendar

        calendar = checked_calendar(axis, source_id)
        report.append(
            SemanticDiagnostic(
                "native-utc-calendar",
                "UTC date readings regenerate from the current view and retained formatter.",
                source_id,
            )
        )
        return TickSpec.calendar_spec(calendar)
    if type(locator) is NullLocator or (
        type(locator) is FixedLocator and not len(getattr(locator, "locs"))
    ):
        if minor is not None:
            _reject(f"{source_id}: minor ticks without major ticks are unsupported")
        report.append(
            SemanticDiagnostic(
                "native-no-ticks",
                "An axis with no major ticks (set_xticks([]) or NullLocator) keeps its spine and draws no ticks, tick labels or grid lines.",
                source_id,
            )
        )
        return TickSpec(kind=TickSpecKind.NONE, target_count=None)
    if axis.get_converter() is not None and not date:
        if not _is_category_axis(axis):
            _reject(f"{source_id}: unit converters are unsupported")
        # Categories sit at 0..n-1 in data space; every category is a fixed tick.
        values = tuple(float(v) for v in locator())
        labels = tuple(str(v) for v in formatter.format_ticks(values))
        if not values or not np.all(np.isfinite(values)):
            _reject(f"{source_id}: empty or nonfinite category ticks")
        if any(_is_math(label) for label in labels):
            _reject(f"{source_id}: math tick labels are unsupported")
        labels = _plain_tick_labels(axis, labels, source_id)
        report.append(
            SemanticDiagnostic(
                "native-category-ticks",
                f"String categories became {len(values)} explicit ticks at their data positions with Matplotlib's category labels; adding categories requires recreating the figure.",
                source_id,
            )
        )
        return TickSpec(
            kind=TickSpecKind.EXPLICIT,
            explicit_values=values,
            explicit_labels=labels,
            target_count=None,
            minor=minor,
        )
    from .matrix_ticks import (
        MAXN_DIAGNOSTIC,
        MatrixTicksRefused,
        is_maxn_profile,
        maxn_tick_spec,
    )

    if is_maxn_profile(locator) and not date:
        # Matrix guides (DESIGN-r2 V2): matshow/spy MaxNLocator, verified natively.
        if minor is not None:
            _reject(f"{source_id}: minor ticks with integer matrix ticks are unsupported")
        try:
            spec = maxn_tick_spec(axis, source_id)
        except MatrixTicksRefused as error:
            _reject(str(error))
        report.append(
            SemanticDiagnostic(
                MAXN_DIAGNOSTIC,
                "Native MaxNLocator(nbins=9, steps=[1, 2, 5, 10], integer=True) ticks with plain labels; the provider verifies the committed native ticks against Matplotlib's reading of the source view before every capture (static only).",
                source_id,
            )
        )
        return spec
    if type(locator) is FixedLocator:
        if not date and type(formatter) not in fixed_label_formatters:
            _reject(f"{source_id}: unsupported formatter for fixed ticks")
    elif type(locator) is not AutoLocator or type(formatter) not in (
        ScalarFormatter,
        FixedFormatter,
        NullFormatter,
    ):
        _reject(f"{source_id}: unsupported locator or formatter")
    if type(locator) is AutoLocator:
        # set_ticklabels([]) installs a NullFormatter: ticks stay, labels are blank,
        # which the caller maps to tick_labels_visible=False.
        if type(formatter) not in (ScalarFormatter, NullFormatter):
            _reject(f"{source_id}: automatic ticks require ScalarFormatter")
        report.append(
            SemanticDiagnostic(
                "native-auto-ticks",
                "Native linear nice ticks replace Matplotlib automatic tick placement and numeric formatting.",
                source_id,
            )
        )
        return TickSpec(minor=minor)
    # FixedLocator(nbins=...) subsamples its candidates. Format the same array
    # Matplotlib passes to the formatter, including integer dtype and positional index.
    locations = axis.get_majorticklocs()
    values = tuple(float(v) for v in locations)
    if not values:
        _reject(f"{source_id}: empty explicit ticks are outside the initial semantic profile")
    if not np.all(np.isfinite(values)):
        _reject(f"{source_id}: nonfinite explicit ticks")
    labels = tuple(str(v) for v in formatter.format_ticks(locations))
    if any(_is_math(label) for label in labels):
        _reject(f"{source_id}: math tick labels are unsupported")
    if any("\n" in label for label in labels):
        _reject(f"{source_id}: multi-line tick labels are unsupported")
    labels = _plain_tick_labels(axis, labels, source_id)
    # Separate offsets would make detached explicit labels misleading.
    if formatter.get_offset():
        _reject(f"{source_id}: offset/scientific explicit tick formatting is unsupported")
    if date:
        report.append(
            SemanticDiagnostic(
                "native-fixed-date-ticks",
                f"{len(values)} fixed ticks retain Matplotlib epoch days and "
                f"{type(formatter).__name__} labels. Navigation keeps these positions "
                "and strings fixed. The scene has no calendar or timezone metadata.",
                source_id,
            )
        )
    elif type(formatter) not in (ScalarFormatter, FixedFormatter):
        report.append(
            SemanticDiagnostic(
                "native-fixed-tick-labels",
                f"{len(values)} fixed tick positions kept the labels Matplotlib's {type(formatter).__name__} gives them, resolved once at import as explicit ticks; the positions do not move under navigation.",
                source_id,
            )
        )
    return TickSpec(
        kind=TickSpecKind.EXPLICIT,
        explicit_values=values,
        explicit_labels=labels,
        target_count=None,
        minor=minor,
    )


def _check_minor_labels(axis: Any, shown: tuple[float, ...], source_id: str) -> None:
    """Minor ticks are unlabelled in GSP (GSP-SCENE-030/034)."""
    from matplotlib.ticker import NullFormatter

    formatter = axis.get_minor_formatter()
    if type(formatter) is NullFormatter or not shown:
        return
    if any(str(label) for label in formatter.format_ticks(list(shown))):
        _reject(f"{source_id}: labelled minor ticks are unsupported")


def _view_interval(axis: Axis) -> tuple[float, float]:
    start, end = axis.get_view_interval()
    return float(start), float(end)


def _linear_minor_ticks(
    axis: Any, source_id: str, report: list[SemanticDiagnostic]
) -> MinorTickSpec | None:
    """GSP-SCENE-034 minor ticks for a linear axis, or None when none are drawn.

    ``AutoMinorLocator(n)`` stays automatic (it regenerates under navigation and
    subdivides the native major step), a ``FixedLocator`` keeps its static positions,
    and ``MultipleLocator`` minor ticks become the fixed positions Matplotlib draws in
    the imported view, with a diagnostic. Other minor locators are refused.
    """
    import matplotlib
    from gsp.protocol import MAX_EXPLICIT_MINOR_TICKS, resolve_minor_ticks
    from matplotlib.ticker import AutoMinorLocator, FixedLocator, MultipleLocator, NullLocator

    locator = axis.get_minor_locator()
    if type(locator) is NullLocator:
        return None
    shown = _shown_minor_ticks(axis, LINEAR_SCALE, source_id)
    if not shown and type(locator) is FixedLocator:
        # Keep a fixed grid outside the initial limits available on pan.
        locations = axis.get_minorticklocs()
        if any(t.gridline.get_visible() for t in axis.get_minor_ticks(len(locations))):
            shown = tuple(float(v) for v in locations)
    if not shown:
        return None
    _check_minor_labels(axis, shown, source_id)
    if len(shown) > MAX_EXPLICIT_MINOR_TICKS:
        _reject(
            f"{source_id}: {len(shown)} minor ticks in view exceed the "
            f"{MAX_EXPLICIT_MINOR_TICKS} a native axis draws"
        )
    view = _view_interval(axis)
    if type(locator) is AutoMinorLocator:
        ndivs: int | str | None = getattr(locator, "ndivs")
        if ndivs is None:
            ndivs = getattr(matplotlib.rcParams, "__getitem__")(f"{axis.axis_name}tick.minor.ndivs")
        if ndivs == "auto":
            divisions = None
        elif isinstance(ndivs, (int, np.integer)) and 1 <= int(ndivs) <= 100:
            divisions = int(ndivs)
        else:
            _reject(f"{source_id}: AutoMinorLocator n={ndivs!r} is unsupported")
        spec = MinorTickSpec.auto_linear(divisions)
        majors = tuple(float(v) for v in axis.get_majorticklocs())
        expected = resolve_minor_ticks(spec, majors, view)
        if len(expected) != len(shown) or not np.allclose(
            expected, shown, rtol=0, atol=1e-9 * abs(view[1] - view[0])
        ):
            _reject(f"{source_id}: AutoMinorLocator ticks differ from GSP-SCENE-034")
        report.append(
            SemanticDiagnostic(
                "native-auto-minor-ticks",
                "Native automatic minor ticks (GSP-SCENE-034) divide each native major "
                f"step into {'4 or 5 (n=auto)' if divisions is None else divisions} parts "
                "as AutoMinorLocator does, and regenerate under navigation.",
                source_id,
            )
        )
        return spec
    if type(locator) is FixedLocator:
        # FixedLocator(nbins=...) subsamples the candidates in .locs.
        values = tuple(float(v) for v in locator())
        if not values or not np.all(np.isfinite(values)):
            _reject(f"{source_id}: empty or nonfinite fixed minor ticks")
        if len(values) > MAX_EXPLICIT_MINOR_TICKS:
            _reject(f"{source_id}: more than {MAX_EXPLICIT_MINOR_TICKS} fixed minor ticks")
        return MinorTickSpec.explicit(values)
    if type(locator) is MultipleLocator:
        # Every lattice position in the view, including those under Matplotlib's majors:
        # the native axis removes the ones under its own (possibly different) majors.
        lattice = _in_view(locator(), axis, LINEAR_SCALE)
        if len(lattice) > MAX_EXPLICIT_MINOR_TICKS:
            _reject(f"{source_id}: more than {MAX_EXPLICIT_MINOR_TICKS} minor ticks in view")
        # Extend the lattice past the view (up to one view span per side, within the
        # native cap) so panning and zooming out keep showing Matplotlib's positions.
        lo, hi = sorted(view)
        step = float(getattr(locator, "_edge").step)  # noqa: SLF001 - MultipleLocator base
        spare = (MAX_EXPLICIT_MINOR_TICKS - len(lattice)) // 2
        pad = min(hi - lo, spare * step)
        tolerance = 1e-10 * (hi - lo)
        beyond = tuple(
            float(v)
            for v in locator.tick_values(lo - pad, hi + pad)
            if np.isfinite(v) and (lo - pad <= v < lo - tolerance or hi + tolerance < v <= hi + pad)
        )
        # The source's own view positions stay as they are; the lattice beyond is added.
        values = tuple(sorted((*lattice, *beyond)))
        if len(values) > MAX_EXPLICIT_MINOR_TICKS:
            values = lattice
        report.append(
            SemanticDiagnostic(
                "native-fixed-minor-ticks",
                f"MultipleLocator minor ticks became {len(values)} fixed DATA positions of "
                f"its lattice ({len(lattice)} in the imported view, the rest up to one view "
                "span beyond it; GSP-SCENE-034 explicit minor ticks, minus those under a "
                "major tick); they do not extend further under navigation.",
                source_id,
            )
        )
        return MinorTickSpec.explicit(values)
    _reject(f"{source_id}: unsupported minor locator {type(locator).__name__}")


def _symlog_ticks(
    axis: Any,
    scale: AxisScaleSnapshot,
    source_id: str,
    report: list[SemanticDiagnostic],
    *,
    resolved: bool = True,
) -> TickSpec | None:
    """GSP-SCENE-034 ``auto-symlog-v1`` ticks for a stock Matplotlib symlog axis, or None.

    Returns None when the major locator is not the stock ``SymmetricalLogLocator``
    (fixed ticks are imported as explicit ticks by the caller). Refuses unless the GSP
    reference resolver reproduces Matplotlib's in-view major and minor ticks exactly and
    every major label is ``0`` or a decade (``10²``, ``-10²`` for
    ``$\\mathdefault{-10^{2}}$``).
    """
    from gsp.protocol import MAX_EXPLICIT_MINOR_TICKS, resolve_ticks
    from matplotlib.ticker import (
        FixedLocator,
        LogFormatterSciNotation,
        NullLocator,
        SymmetricalLogLocator,
    )

    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    minor_locator = axis.get_minor_locator()
    shown_minor = _shown_minor_ticks(axis, scale, source_id)
    if type(locator) is not SymmetricalLogLocator:
        if shown_minor:
            _reject(
                f"{source_id}: symlog minor ticks with non-automatic major ticks are unsupported"
            )
        return None
    blank = _blank_major_labels(axis)
    if not blank and type(formatter) is not LogFormatterSciNotation:
        _reject(f"{source_id}: automatic symlog ticks require LogFormatterSciNotation labels")

    def same_transform(loc: Any) -> bool:
        return (
            float(getattr(loc, "_base")) == scale.base
            and float(getattr(loc, "_linthresh")) == scale.linthresh
            and loc.numticks == 15
        )

    if not same_transform(locator) or list(getattr(locator, "_subs")) != [1.0]:
        _reject(
            f"{source_id}: symlog locator base, linthresh, subs or numticks differ from the defaults"
        )
    if not blank and (
        float(getattr(formatter, "_base")) != scale.base
        or getattr(formatter, "_linthresh") not in (None, scale.linthresh)
        or getattr(formatter, "labelOnlyBase")
    ):
        _reject(f"{source_id}: symlog tick formatter differs from the axis scale")
    minor: MinorTickSpec | None = None
    if shown_minor:
        _check_minor_labels(axis, shown_minor, source_id)
        if len(shown_minor) > MAX_EXPLICIT_MINOR_TICKS:
            _reject(
                f"{source_id}: {len(shown_minor)} minor ticks in view exceed the native capacity"
            )
        if type(minor_locator) is SymmetricalLogLocator and same_transform(minor_locator):
            minor = MinorTickSpec.auto_symlog(
                tuple(float(v) for v in getattr(minor_locator, "_subs"))
            )
        elif type(minor_locator) is FixedLocator:
            minor = MinorTickSpec.explicit(tuple(float(v) for v in minor_locator()))
        else:
            _reject(f"{source_id}: unsupported minor locator on a symlog axis")
    elif type(minor_locator) not in (SymmetricalLogLocator, NullLocator, FixedLocator):
        _reject(f"{source_id}: unsupported minor locator on a symlog axis")
    spec = TickSpec.auto_symlog(minor=minor)
    if not resolved:
        return spec
    view = _view_interval(axis)
    result = resolve_ticks(spec, view, scale=scale.gsp())
    majors = _in_view(axis.get_majorticklocs(), axis, scale)
    if len(result.values) != len(majors) or not np.allclose(result.values, majors, rtol=1e-12):
        _reject(
            f"{source_id}: automatic symlog ticks differ from GSP-SCENE-034 "
            f"({list(result.values)} vs Matplotlib {list(majors)})"
        )
    if len(result.minor_values) != len(shown_minor) or not np.allclose(
        result.minor_values, shown_minor, rtol=1e-12
    ):
        _reject(f"{source_id}: symlog minor ticks differ from GSP-SCENE-034")
    if not blank:
        base_text = "%d" % scale.base if scale.base % 1 == 0.0 else "%s" % scale.base

        def decade(v: float) -> str:
            if v == 0.0:
                return "$\\mathdefault{0}$"
            sign = "-" if v < 0 else ""
            exponent = round(math.log(abs(v), scale.base))
            return "$\\mathdefault{%s%s^{%d}}$" % (sign, base_text, exponent)

        if list(formatter.format_ticks(list(majors))) != [decade(v) for v in majors]:
            _reject(
                f"{source_id}: symlog tick labels other than 0 and plain decades are unsupported"
            )
    report.append(
        SemanticDiagnostic(
            "native-auto-symlog-ticks",
            "Native automatic symlog ticks (GSP-SCENE-034) replace Matplotlib's "
            "SymmetricalLogLocator; decade labels are drawn as Unicode superscripts "
            "instead of mathtext"
            + (", with unlabelled minor ticks." if minor is not None else "."),
            source_id,
        )
    )
    return spec


def _blank_major_labels(axis: Any) -> bool:
    """Automatic ticks whose labels ``set_ticklabels([])`` blanked (a NullFormatter)."""
    from matplotlib.ticker import AutoLocator, LogLocator, NullFormatter, SymmetricalLogLocator

    return type(axis.get_major_formatter()) is NullFormatter and type(axis.get_major_locator()) in (
        AutoLocator,
        LogLocator,
        SymmetricalLogLocator,
    )


def _in_view(values: Any, axis: Any, scale: AxisScaleSnapshot) -> tuple[float, ...]:
    """Tick values Matplotlib draws: scaled position inside the view, rtol 1e-10."""
    low, high = sorted(float(v) for v in scaled_coordinates(scale, axis.get_view_interval()))
    tolerance = 1e-10 * max(high - low, 1e-300)
    return tuple(
        float(v)
        for v, sv in zip(values, scaled_coordinates(scale, values))
        if (scale.kind != "log" or float(v) > 0.0)
        and low - tolerance <= float(sv) <= high + tolerance
    )


def _shown_minor_ticks(axis: Any, scale: AxisScaleSnapshot, source_id: str) -> tuple[float, ...]:
    """Minor locations used by visible tick marks or grid lines."""
    values = _in_view(axis.get_minorticklocs(), axis, scale)
    ticks = axis.get_minor_ticks(len(values)) if values else []
    first = any(t.tick1line.get_visible() or t.label1.get_visible() for t in ticks)
    second = any(t.tick2line.get_visible() or t.label2.get_visible() for t in ticks)
    if first and second:
        _reject(f"{source_id}: minor ticks on both sides are unsupported")
    marks = any(t.tick1line.get_visible() or t.tick2line.get_visible() for t in ticks)
    grid = any(t.gridline.get_visible() for t in ticks)
    return values if marks or grid else ()


def _log_ticks(
    axis: Any,
    scale: AxisScaleSnapshot,
    source_id: str,
    report: list[SemanticDiagnostic],
    *,
    resolved: bool = True,
) -> TickSpec | None:
    """GSP-SCENE-030 ``auto-log-v1`` ticks for a stock Matplotlib log axis, or None.

    Returns None when the major locator is not the stock ``LogLocator`` (fixed ticks
    are imported as explicit ticks by the caller). Refuses unless the GSP reference
    resolver reproduces Matplotlib's in-view major and minor ticks exactly, every
    major label is the decade label GSP renders in Unicode (``10⁻³`` for
    ``$\\mathdefault{10^{-3}}$``, U-05) and no minor tick is labelled (version 1).
    """
    from gsp.protocol import AxisScale, resolve_ticks
    from matplotlib.ticker import LogFormatterSciNotation, LogLocator, NullFormatter, NullLocator

    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    minor_locator, minor_formatter = axis.get_minor_locator(), axis.get_minor_formatter()
    shown_minor = _shown_minor_ticks(axis, scale, source_id)
    if type(locator) is not LogLocator:
        if shown_minor:
            _reject(f"{source_id}: log minor ticks with non-automatic major ticks are unsupported")
        return None
    blank = _blank_major_labels(axis)  # Labels hidden: their text is not imported.
    if not blank and type(formatter) is not LogFormatterSciNotation:
        _reject(f"{source_id}: automatic log ticks require LogFormatterSciNotation labels")
    if not (
        float(getattr(locator, "_base")) == scale.base
        and list(getattr(locator, "_subs")) == [1.0]
        and (blank or float(getattr(formatter, "_base")) == scale.base)
    ):
        _reject(f"{source_id}: log locator/formatter base or subs differ from the axis scale")
    numticks: int | str = getattr(locator, "numticks")
    if numticks != "auto" and not (isinstance(numticks, (int, np.integer)) and numticks > 0):
        _reject(f"{source_id}: unsupported LogLocator numticks {numticks!r}")
    minor_visible = bool(shown_minor)
    if minor_visible:
        if not (
            type(minor_locator) is LogLocator
            and isinstance(getattr(minor_locator, "_subs"), str)
            and getattr(minor_locator, "_subs") == "auto"
            and float(getattr(minor_locator, "_base")) == scale.base
            and minor_locator.numticks == numticks
        ):
            _reject(f"{source_id}: only LogLocator(subs='auto') minor ticks are supported")
        if type(minor_formatter) not in (LogFormatterSciNotation, NullFormatter):
            _reject(f"{source_id}: unsupported minor tick formatter on a log axis")
    elif type(minor_locator) not in (LogLocator, NullLocator):
        _reject(f"{source_id}: unsupported minor locator on a log axis")
    # Preserve the source density after layout: a backend role font can otherwise
    # estimate fewer slots and omit entire decades and their minor grid lines.
    # Keep automatic preflight layout-independent; explicit source budgets survive.
    budget = None if numticks == "auto" else int(numticks)
    if numticks == "auto" and resolved:
        budget = min(9, max(2, int(axis.get_tick_space())))
    spec = TickSpec.auto_log(numticks=budget, minor_visible=minor_visible)
    if not resolved:  # Preflight: class checks only; layout has not set the axis length.
        return spec
    ticks = resolve_ticks(
        spec,
        _view_interval(axis),
        scale=AxisScale.log(scale.base, scale.nonpositive),
        tick_space=int(axis.get_tick_space()),
    )
    majors = _in_view(axis.get_majorticklocs(), axis, scale)
    if ticks.values != majors:
        _reject(
            f"{source_id}: automatic log ticks differ from GSP-SCENE-030 "
            f"({list(ticks.values)} vs Matplotlib {list(majors)})"
        )
    if minor_visible and ticks.minor_values != shown_minor:
        _reject(
            f"{source_id}: log minor ticks differ from GSP-SCENE-030 (Matplotlib AutoLocator minors?)"
        )
    base_text = "%d" % scale.base if scale.base % 1 == 0.0 else "%s" % scale.base
    expected = [
        "$\\mathdefault{%s^{%d}}$" % (base_text, round(math.log(v, scale.base))) for v in majors
    ]
    if not blank and list(formatter.format_ticks(list(majors))) != expected:
        _reject(f"{source_id}: log tick labels other than plain decades are unsupported")
    if minor_visible and type(minor_formatter) is not NullFormatter:
        if any(str(label) for label in minor_formatter.format_ticks(list(shown_minor))):
            _reject(f"{source_id}: labelled log minor ticks are unsupported (GSP-SCENE-030 v1)")
    report.append(
        SemanticDiagnostic(
            "native-auto-log-ticks",
            "Native automatic log ticks (GSP-SCENE-030) replace Matplotlib's LogLocator; "
            "the source tick budget is retained and decade labels are drawn as Unicode "
            "superscripts instead of mathtext"
            + (", with unlabelled minor ticks." if minor_visible else "."),
            source_id,
        )
    )
    return spec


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
_MAX_GRID_TRACKS = 32
_MAX_ALIGNED_GRIDS = 16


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
            if aspect is not None:
                _reject(f"{context}: shared axes with a fixed aspect are unsupported")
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
    rotation = _tick_label_rotation(mpl_axis, source_id) if name == "x" else 0.0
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


def _no_rotation(axis: Any, source_id: str) -> float:
    """Reject rotated labels outside the supported primary x guide cases."""
    if axis.axis_name == "x" and _tick_label_rotation(axis, source_id):
        _reject(f"{source_id}: rotated top tick labels are unsupported")
    return 0.0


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


def _view_links(source: Any, view_ids: dict[int, str]) -> tuple[View2DLink, ...]:
    """GSP-SCENE-021 links for Matplotlib shared x/y groups among the imported panels."""
    links: list[View2DLink] = []
    for dimension, getter in (
        (AxisDimension.X, "get_shared_x_axes"),
        (AxisDimension.Y, "get_shared_y_axes"),
    ):
        seen: set[frozenset[int]] = set()
        for ax in source.axes:
            if id(ax) not in view_ids:
                continue
            members = frozenset(id(s) for s in getattr(ax, getter)().get_siblings(ax))
            if len(members) < 2 or members in seen:
                continue
            seen.add(members)
            ordered = [v for k, v in view_ids.items() if k in members]
            if len(ordered) != len(members):
                _reject(f"{ordered[0]}: shared axes outside the imported panels are unsupported")
            # A twin shares its host's View2D: drop repeated views (ARCH-AXES-2).
            ordered = list(dict.fromkeys(ordered))
            if len(ordered) < 2:
                continue
            links.append(
                View2DLink(f"mpl:link:{dimension.value}:{len(links)}", tuple(ordered), dimension)
            )
    return tuple(links)


def _fixed_aspect(ax: Any, context: str) -> dict[str, Any] | None:
    """GSP-SCENE-019 View2D fields for a Matplotlib fixed data aspect, or None for auto."""
    aspect = ax.get_aspect()
    if aspect == "auto":
        return None
    adjustable = ax.get_adjustable()
    if adjustable not in ("box", "datalim"):
        _reject(f"{context}: aspect adjustable {adjustable!r} is unsupported")
    return {
        "aspect_policy": AspectPolicy.EQUAL,
        "data_aspect": float(aspect),
        "aspect_adjustable": AspectAdjustable(adjustable),
        "aspect_anchor": _aspect_anchor(ax, context),
    }


def _aspect_anchor(ax: Any, context: str) -> tuple[float, float]:
    from matplotlib.transforms import Bbox

    anchor = ax.get_anchor()
    fx, fy = Bbox.coefs[anchor] if isinstance(anchor, str) else anchor
    if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
        _reject(f"{context}: aspect anchor outside the axes box is unsupported")
    # Matplotlib anchors from the bottom; GSP anchor fractions run from the top.
    return (float(fx), 1.0 - float(fy))


def _view_box(ax: Any, context: str) -> dict[str, Any] | None:
    """GSP-SCENE-019/024 View2D fields: fixed data aspect and/or fixed box aspect."""
    fields = _fixed_aspect(ax, context)
    box = ax.get_box_aspect()
    if box is None:
        return fields
    # Matplotlib forces adjustable='datalim' whenever a box aspect is set.
    if fields is not None and fields["aspect_adjustable"] is AspectAdjustable.BOX:
        _reject(f"{context}: a box aspect with a box-adjustable data aspect is unsupported")
    return {
        **(fields or {"aspect_anchor": _aspect_anchor(ax, context)}),
        "box_aspect": float(box),
    }


OUTLINED_SCATTER_DIAGNOSTIC = "native-scatter-disc-outline"
SHARED_BOX_DIAGNOSTIC = "native-layout-shared-box"


def _shared_box_grid(
    views: list[View2D],
    links: tuple[View2DLink, ...],
    grids: tuple[_SourceGrid, ...],
    aligned: tuple[AlignedPanelGridV1, ...],
) -> bool:
    """Prove equal fitted dimensions and aligned edges within each row and column.

    The host pools guide bands before distributing the remaining width and
    height by track weight. Equal tracks therefore give every plot the same
    available size even when labels differ. Fitting the same centered box
    removes the same inset on every plot, independently of linked limits.
    """
    linked = {view_id for link in links for view_id in link.view_ids}
    if not any(v.id in linked and v.box_aspect is not None for v in views):
        return False
    reason = (
        "box aspect on shared axes requires a complete aligned GridSpec of identical "
        "centered boxes on equal tracks, sharing X down columns or Y across rows"
    )
    if (
        len(grids) != 1
        or len(aligned) != 1
        or not grids[0].from_gridspec
        or grids[0].region is not None
        or grids[0].spans
        or any(
            v.box_aspect != views[0].box_aspect or v.aspect_anchor != (0.5, 0.5) or v.fixed_aspect
            for v in views
        )
    ):
        _reject(reason)
    grid = aligned[0]
    by_panel = {view.panel_id: view.id for view in views}
    if (
        len(grid.cells) != grid.rows * grid.cols
        or len(by_panel) != len(views)
        or set(by_panel) != {cell.panel_id for cell in grid.cells}
        or any(
            not math.isclose(min(weights), max(weights), rel_tol=1e-12)
            for weights in (grid.row_weights, grid.col_weights)
            if weights
        )
    ):
        _reject(reason)

    # Matplotlib can share all limits or group them per column (X) or row (Y).
    # Sharing all limits additionally synchronizes parallel tracks. Within each
    # track the corresponding physical edges must still coincide.
    for dim in (AxisDimension.X, AxisDimension.Y):
        groups = {frozenset(link.view_ids) for link in links if link.dimension is dim}
        if not groups:
            continue
        tracks: dict[int, set[str]] = {}
        for cell in grid.cells:
            track = cell.col if dim is AxisDimension.X else cell.row
            tracks.setdefault(track, set()).add(by_panel[cell.panel_id])
        if len(tracks) == len(views) or groups not in (
            {frozenset(by_panel.values())},
            {frozenset(ids) for ids in tracks.values()},
        ):
            _reject(reason)
    return True


ZERO_GAP_DIAGNOSTIC = "native-layout-zero-gap"


def _aligned_grid(
    source: Any,
    snapshot: Any,
    grid: _SourceGrid,
    colorbars: dict[int, Any],
    figure_title: Any,
    axes2: Any = None,
    *,
    exact_margins: bool = False,
    outer: _SourceGrid | None = None,
) -> AlignedPanelGridV1:
    """GSP-VIEW-011 grid of the imported panels (track weights = source extents).

    ``exact_margins``: a static panel whose guides are recorded paths and text has no
    native guide band, so every outer plot edge keeps Matplotlib's (ARCH-XFORM-1 X5).
    """
    row_gap, col_gap = _grid_gaps_px(source, snapshot, grid, colorbars, axes2)
    band = 0.0 if figure_title is None else figure_title.band_fraction
    cells = tuple(
        PanelGridCell(f"mpl:{axis_id}", r0, c0, r1 - r0 + 1, c1 - c0 + 1)
        for axis_id, (r0, r1, c0, c1) in grid.cells.items()
    )
    region = (
        NormalizedRenderTargetRect(0.0, band, 1.0, touching_extent(band, 1.0))
        if grid.region is None
        else NormalizedRenderTargetRect(*below_band(grid.region, band))
    )
    return AlignedPanelGridV1(
        rows=len(grid.row_tracks),
        cols=len(grid.col_tracks),
        cells=cells,
        region=region,
        row_weights=tuple(float(end - start) for start, end in grid.row_tracks),
        col_weights=tuple(float(end - start) for start, end in grid.col_tracks),
        row_gap_px=row_gap,
        col_gap_px=col_gap,
        min_plot_margins=_script_set_margins(source, outer or grid, exact=exact_margins),
    )


def _margins_note(margins: GridPlotMargins | None) -> str:
    if margins is None:
        return ""
    edges = ", ".join(
        f"{name} {getattr(margins, name):.3f}"
        for name in ("left", "right", "top", "bottom")
        if getattr(margins, name) > 0.0
    )
    return (
        f" Source margins ({edges} of the figure) became GSP-VIEW-012 lower bounds "
        "for the outer plot edges; guide bands may move plots further in."
    )


def _script_set_margins(
    source: Any, grid: _SourceGrid, *, exact: bool = False
) -> GridPlotMargins | None:
    """GSP-VIEW-012 lower bounds for the outer plot edges the source chose explicitly.

    An edge counts as script-set when the source grid's outer plot edge differs from
    Matplotlib's built-in default margin (``subplots_adjust``, GridSpec margins or a
    style's ``figure.subplot.*``). Default edges and figures placed by a layout engine
    keep the native outer padding (no bound), except for the empty side left
    behind when the script moves a single subplot's tick labels.
    """
    import matplotlib as mpl

    if source.get_layout_engine() is not None and not exact:
        return None
    default = mpl.rcParamsDefault
    left, right = grid.col_tracks[0][0], 1.0 - grid.col_tracks[-1][1]
    top, bottom = grid.row_tracks[0][0], 1.0 - grid.row_tracks[-1][1]
    margins = {
        "left": (left, default["figure.subplot.left"]),
        "right": (right, 1.0 - default["figure.subplot.right"]),
        "top": (top, 1.0 - default["figure.subplot.top"]),
        "bottom": (bottom, default["figure.subplot.bottom"]),
    }
    chosen = {
        name: float(value)
        for name, (value, built_in) in margins.items()
        if (exact or abs(value - built_in) > 1e-6) and value > 0.0
    }
    # Moving ticks to the opposite side removes the native guide band on the
    # original edge. Preserve its subplot inset even if the value is the default.
    if len(source.axes) == 1:
        ax = source.axes[0]
        if ax.axison and ax.name == "rectilinear" and ax.get_subplotspec() is not None:
            if ax.xaxis.get_visible() and ax.xaxis.get_ticks_position() == "top" and bottom > 0:
                chosen["bottom"] = bottom
            if ax.yaxis.get_visible() and ax.yaxis.get_ticks_position() == "right" and left > 0:
                chosen["left"] = left
    return GridPlotMargins(**chosen) if chosen else None


@dataclass(frozen=True, slots=True)
class _SourceGrid:
    """The source panel grid: tracks as top-left figure fractions and each axes' cells."""

    col_tracks: tuple[tuple[float, float], ...]
    row_tracks: tuple[tuple[float, float], ...]
    cells: dict[str, tuple[int, int, int, int]]  # axes id -> first/last row, first/last col
    # True when the cells come from one shared GridSpec; False for the geometric
    # partition of axes a layout engine moved (or of independent top-level GridSpecs).
    from_gridspec: bool = True
    # Top-left normalized area the grid divides, before any figure title band: the
    # parent cell of a nested GridSpec group. None is the whole figure.
    region: tuple[float, float, float, float] | None = None

    @property
    def spans(self) -> bool:
        return any(r0 != r1 or c0 != c1 for r0, r1, c0, c1 in self.cells.values())


def _moved_tracks(
    axes: Any, spans: list[tuple[int, int]], offset: int, count: int
) -> tuple[tuple[float, float], ...] | None:
    """Track extents (figure fractions) from the axes that occupy exactly one track.

    None when a track has no single-track axes or its axes disagree (atol 1e-5).
    """
    tracks: list[tuple[float, float]] = []
    for index in range(count):
        extents = [
            (axis.bounds[offset], axis.bounds[offset] + axis.bounds[offset + 2])
            for axis, (first, last) in zip(axes, spans)
            if first == last == index
        ]
        if not extents or not np.allclose(extents, extents[0], rtol=0, atol=1e-5):
            return None
        tracks.append((float(extents[0][0]), float(extents[0][1])))
    return tuple(tracks)


def _tracks_have_single_cells(grid: Any) -> bool:
    """Every partition track is the exact extent of at least one single-track axes."""
    for index, tracks in ((0, grid.row_tracks), (2, grid.col_tracks)):
        for track in range(len(tracks)):
            if not any(c[index] == c[index + 1] == track for c in grid.cells.values()):
                return False
    return True


class _NotOneGridSpecTree(Exception):
    """The axes do not form one GridSpec tree with nested sibling groups."""


@dataclass(slots=True)
class _GridSpecNode:
    """One GridSpec of a nested layout and what occupies its cells.

    ``children`` pairs each occupied cell span (first/last row, first/last column)
    with the axes alone in it or with the nested GridSpec node that divides it.
    """

    edges_x: tuple[tuple[float, float], ...]
    edges_y: tuple[tuple[float, float], ...]
    children: list[tuple[tuple[int, int, int, int], Any]]


def _gridspec_tree(axes: Any, depth: int = 0) -> _GridSpecNode:
    """Group ``axes`` by their cell at GridSpec level ``depth``, recursing into cells
    that hold two or more axes (a nested GridSpec, the sibling group)."""
    records = [axis.grid_levels[depth] for axis in axes]
    if len({record[0] for record in records}) != 1:
        raise _NotOneGridSpecTree  # Two GridSpecs divide the same cell.
    occupants: dict[tuple[int, int, int, int], list[Any]] = {}
    for axis, (_, rows, columns, _, _) in zip(axes, records):
        occupants.setdefault((*rows, *columns), []).append(axis)
    node = _GridSpecNode(records[0][3], records[0][4], [])
    for span, group in occupants.items():
        if len(group) == 1:
            # Alone in its cell, even through deeper single-axes levels (a gridspec
            # colorbar's wrapper): the axes and its guides use the whole cell.
            node.children.append((span, group[0]))
        elif all(len(axis.grid_levels) > depth + 1 for axis in group):
            node.children.append((span, _gridspec_tree(group, depth + 1)))
        else:
            raise _NotOneGridSpecTree  # An axes shares its cell with a nested grid.
    spans = [span for span, _ in node.children]
    for index, (r0, r1, c0, c1) in enumerate(spans):
        for q0, q1, d0, d1 in spans[index + 1 :]:
            if r0 <= q1 and q0 <= r1 and c0 <= d1 and d0 <= c1:
                raise _NotOneGridSpecTree  # Overlapping cells.
    return node


def _tree_axes(item: Any) -> list[Any]:
    if not isinstance(item, _GridSpecNode):
        return [item]
    return [axis for _, child in item.children for axis in _tree_axes(child)]


def _leaf_box(axis: Any) -> tuple[float, float, float, float]:
    """The axes' own GridSpec cell box (x, y, w, h), top-origin figure fractions."""
    _, (r0, r1), (c0, c1), edges_x, edges_y = axis.grid_levels[-1]
    return (
        edges_x[c0][0],
        edges_y[r0][0],
        edges_x[c1][1] - edges_x[c0][0],
        edges_y[r1][1] - edges_y[r0][0],
    )


def _node_tracks(node: _GridSpecNode, offset: int, exact: bool) -> tuple[tuple[float, float], ...]:
    """Track extents of one GridSpec along x (offset 0) or y (offset 1).

    ``exact``: the GridSpec positions are where Matplotlib placed every axes, so they
    are the tracks. Otherwise a layout engine moved the boxes: each track takes the
    extent of the axes or nested groups in that track alone, and a track covered only
    by spans divides a span's extent in the GridSpec's own proportions.
    """
    edges = node.edges_x if offset == 0 else node.edges_y
    if exact:
        return edges
    first_key = 2 if offset == 0 else 0
    extents = []
    for span, item in node.children:
        boxes = [axis.bounds for axis in _tree_axes(item)]
        start = min(box[offset] for box in boxes)
        end = max(box[offset] + box[offset + 2] for box in boxes)
        extents.append((span[first_key], span[first_key + 1], start, end))
    tracks = []
    for index in range(len(edges)):
        alone = [(s, e) for first, last, s, e in extents if first == last == index]
        if not alone:
            # Map the GridSpec interval of each covering span onto its moved extent.
            alone = []
            for first, last, s, e in extents:
                if first <= index <= last:
                    low, high = edges[first][0], edges[last][1]
                    scale = (e - s) / (high - low)
                    alone.append(
                        (
                            s + (edges[index][0] - low) * scale,
                            s + (edges[index][1] - low) * scale,
                        )
                    )
            if not alone:
                raise _NotOneGridSpecTree  # An empty track of a moved layout.
        tracks.append((min(a for a, _ in alone), max(b for _, b in alone)))
    return tuple(tracks)


def _region_lines(tracks: tuple[tuple[float, float], ...], low: float, high: float) -> list[float]:
    """Cell boundaries: the region edges outside, source gap midpoints inside."""
    for before, after in zip(tracks, tracks[1:]):
        if before[1] > after[0] + 1e-9:
            raise _NotOneGridSpecTree  # Moved tracks overlap.
    lines = [low, *((a[1] + b[0]) / 2 for a, b in zip(tracks, tracks[1:])), high]
    if any(b <= a for a, b in zip(lines, lines[1:])):
        raise _NotOneGridSpecTree
    return lines


def _nested_partition(
    axes: Any,
) -> (
    tuple[dict[str, tuple[float, float, float, float]], tuple[_SourceGrid, ...], _SourceGrid] | None
):
    """Allocations and one grid per sibling GridSpec group of a nested layout.

    Applies when every axes comes from one top-level GridSpec through
    ``GridSpecFromSubplotSpec`` levels and some cell holds a nested GridSpec with two
    or more axes; None otherwise (one flat GridSpec, gridspec colorbar wrappers alone,
    overlapping cells), leaving the flat partition to decide. Each GridSpec with axes
    of its own becomes a grid over its occupied tracks; a nested GridSpec divides the
    region of its parent cell, regions split at source gap midpoints. The last value
    holds the top-level GridSpec's tracks, whose outer edges carry the figure's
    script-set margins.
    """
    if any(axis.grid_levels is None for axis in axes):
        return None
    if len({axis.grid_levels[0][0] for axis in axes}) != 1:
        return None
    try:
        root = _gridspec_tree(axes)
    except _NotOneGridSpecTree:
        return None

    def nested(node: _GridSpecNode) -> bool:
        return any(isinstance(item, _GridSpecNode) for _, item in node.children)

    if not nested(root):
        return None
    exact = all(np.allclose(axis.bounds, _leaf_box(axis), rtol=0, atol=1e-5) for axis in axes)
    allocations: dict[str, tuple[float, float, float, float]] = {}
    grids: list[_SourceGrid] = []
    outer: list[_SourceGrid] = []

    def place(node: _GridSpecNode, region: tuple[float, float, float, float]) -> None:
        tracks_x, tracks_y = _node_tracks(node, 0, exact), _node_tracks(node, 1, exact)
        x, y, w, h = region
        lines_x = _region_lines(tracks_x, x, x + w)
        lines_y = _region_lines(tracks_y, y, y + h)

        def area(r0: int, r1: int, c0: int, c1: int) -> tuple[float, float, float, float]:
            left, top = lines_x[c0], lines_y[r0]
            return (
                left,
                top,
                touching_extent(left, lines_x[c1 + 1]),
                touching_extent(top, lines_y[r1 + 1]),
            )

        panels = [
            (span, item) for span, item in node.children if not isinstance(item, _GridSpecNode)
        ]
        if not outer:
            outer.append(_SourceGrid(tracks_x, tracks_y, {}))
        if panels:
            r_lo = min(span[0] for span, _ in panels)
            r_hi = max(span[1] for span, _ in panels)
            c_lo = min(span[2] for span, _ in panels)
            c_hi = max(span[3] for span, _ in panels)
            for span, axis in panels:
                allocations[axis.id] = area(*span)
            grids.append(
                _SourceGrid(
                    tracks_x[c_lo : c_hi + 1],
                    tracks_y[r_lo : r_hi + 1],
                    {
                        axis.id: (r0 - r_lo, r1 - r_lo, c0 - c_lo, c1 - c_lo)
                        for (r0, r1, c0, c1), axis in panels
                    },
                    region=area(r_lo, r_hi, c_lo, c_hi),
                )
            )
        for span, item in node.children:
            if isinstance(item, _GridSpecNode):
                place(item, area(*span))

    try:
        place(root, (0.0, 0.0, 1.0, 1.0))
    except _NotOneGridSpecTree:
        return None
    return allocations, tuple(grids), outer[0]


def _check_grid_tracks(rows: Any, columns: Any) -> None:
    if max(len(rows), len(columns)) > _MAX_GRID_TRACKS:
        _reject(f"grid exceeds {_MAX_GRID_TRACKS} tracks per dimension")


def _allocations(
    snapshot: Any, *, single_grid: bool = False
) -> tuple[
    dict[str, tuple[float, float, float, float]], tuple[_SourceGrid, ...], _SourceGrid | None
]:
    """Panel allocations, the source grids and, for nested GridSpec groups, the
    top-level grid whose outer edges carry script-set margins."""
    axes = snapshot.axes
    for ax in axes:
        x, y, w, h = ax.bounds
        if min(x, y) < 0 or w <= 0 or h <= 0 or x + w > 1.000001 or y + h > 1.000001:
            _reject(f"{ax.id}: axes are outside the figure")
    if len(axes) == 1 and not single_grid:
        return {axes[0].id: (0.0, 0.0, 1.0, 1.0)}, (), None
    nested = _nested_partition(axes)
    if nested is not None:
        if len(nested[1]) > _MAX_ALIGNED_GRIDS:
            _reject(f"nested layout exceeds {_MAX_ALIGNED_GRIDS} aligned grids")
        for grid in nested[1]:
            _check_grid_tracks(grid.row_tracks, grid.col_tracks)
        return nested
    tracks: dict[int, list[tuple[float, float]]] = {}

    def partition(
        offset: int,
    ) -> tuple[list[tuple[float, float]], dict[str, tuple[int, int]]]:
        """Grid lines along one dimension and each axes' first/last cell index.

        Distinct start and end edges (atol 1e-5) must alternate start, end, start,
        end: every axes then starts on a cell's start and ends on a cell's end, so
        spanning axes (GridSpec slices, ``subplot_mosaic``) are unions of whole
        cells. Outer panels split at the midpoints of the gaps between cells.
        """

        def cluster(values: list[float]) -> list[float]:
            found: list[float] = []
            for value in sorted(values):
                if not found or value - found[-1] > 1e-5:
                    found.append(value)
            return found

        starts = cluster([a.bounds[offset] for a in axes])
        ends = cluster([a.bounds[offset] + a.bounds[offset + 2] for a in axes])
        events = sorted([(v, 0) for v in starts] + [(v, 1) for v in ends])
        if len(starts) != len(ends) or [k for _, k in events] != [0, 1] * len(starts):
            raise _NonalternatingBoundaries(
                "axes must share a common grid-line partition; spans must start and end on shared cell edges and overlaps are unsupported"
            )
        assignments: dict[str, tuple[int, int]] = {}
        for axis in axes:
            first = int(np.argmin([abs(axis.bounds[offset] - v) for v in starts]))
            last = int(
                np.argmin([abs(axis.bounds[offset] + axis.bounds[offset + 2] - v) for v in ends])
            )
            if last < first:
                _reject("axes must share a common grid-line partition")
            assignments[axis.id] = (first, last)
        boundaries = [0.0]
        boundaries += [(end + following) / 2 for end, following in zip(ends, starts[1:])]
        boundaries.append(1.0)
        if np.any(np.diff(boundaries) <= 0):
            # A layout engine moved edges so that a cell ends after the next starts.
            _reject("axes must share a common grid-line partition; cells overlap after layout")
        tracks[offset] = list(zip(starts, ends))
        return list(zip(boundaries, np.diff(boundaries))), assignments

    def from_grid() -> (
        tuple[
            list[tuple[float, float]],
            dict[str, tuple[int, int]],
            list[tuple[float, float]],
            dict[str, tuple[int, int]],
        ]
        | None
    ):
        """Cells of one shared top-level GridSpec, verified against the axes bounds."""
        grids = [axis.grid for axis in axes]
        if any(g is None for g in grids) or len({(g[0], g[3], g[4]) for g in grids}) != 1:
            return None
        edges_x, edges_y = grids[0][3], grids[0][4]

        def matches(ex: Any, ey: Any) -> bool:
            for axis, (_, (r0, r1), (c0, c1), _, _) in zip(axes, grids):
                expected = (
                    ex[c0][0],
                    ey[r0][0],
                    ex[c1][1] - ex[c0][0],
                    ey[r1][1] - ey[r0][0],
                )
                if not np.allclose(axis.bounds, expected, rtol=0, atol=1e-5):
                    return False
            return True

        if not matches(edges_x, edges_y):
            # A layout engine moved the boxes: the GridSpec still names the cells, and
            # each track takes the moved extent of its single-track axes.
            moved_x = _moved_tracks(axes, [g[2] for g in grids], 0, len(edges_x))
            moved_y = _moved_tracks(axes, [g[1] for g in grids], 1, len(edges_y))
            if moved_x is None or moved_y is None or not matches(moved_x, moved_y):
                return None  # Moved inconsistently (colorbar or manual): geometric check.
            edges_x, edges_y = moved_x, moved_y

        def cells(edges: tuple[tuple[float, float], ...]) -> list[tuple[float, float]]:
            if any(a[1] > b[0] + 1e-9 for a, b in zip(edges, edges[1:])):
                _reject("axes must not overlap; GridSpec tracks overlap")
            lines = [0.0, *((a[1] + b[0]) / 2 for a, b in zip(edges, edges[1:])), 1.0]
            return list(zip(lines, np.diff(lines)))

        tracks[0], tracks[1] = list(edges_x), list(edges_y)

        return (
            cells(edges_x),
            {axis.id: g[2] for axis, g in zip(axes, grids)},
            cells(edges_y),
            {axis.id: g[1] for axis, g in zip(axes, grids)},
        )

    shared = from_grid()
    if shared is not None:
        columns, column, rows, row = shared
    else:
        columns, column = partition(0)
        rows, row = partition(1)
    # Check before expanding spans into individual cells, including sparse grids.
    _check_grid_tracks(rows, columns)
    claimed: set[tuple[int, int]] = set()
    for axis in axes:
        cells = {
            (r, c)
            for r in range(row[axis.id][0], row[axis.id][1] + 1)
            for c in range(column[axis.id][0], column[axis.id][1] + 1)
        }
        if cells & claimed:
            _reject("axes must not overlap; overlapping or duplicate cells are unsupported")
        claimed |= cells

    def span(cells: list[tuple[float, float]], first: int, last: int) -> tuple[float, float]:
        # The next cell's exact start (or the figure edge) closes the span.
        start = cells[first][0]
        end = cells[last + 1][0] if last + 1 < len(cells) else 1.0
        return start, touching_extent(start, end)

    allocations = {}
    for axis in axes:
        x, w = span(columns, *column[axis.id])
        y, h = span(rows, *row[axis.id])
        allocations[axis.id] = (x, y, w, h)
    grid = _SourceGrid(
        tuple(tracks[0]),
        tuple(tracks[1]),
        {axis.id: (*row[axis.id], *column[axis.id]) for axis in axes},
        from_gridspec=shared is not None,
    )
    return allocations, (grid,), None


# Two Matplotlib constrained-layout pads (w_pad/h_pad, 3 pt each): the least space kept
# between the guide bands of neighbouring aligned panels when the source has a gap.
_GRID_MIN_SEPARATION_PT = 6.0


def _decoration_box(ax: Any, renderer: Any, colorbar_axes: list[Any], axes2: Any = None) -> Any:
    """Union of the axes box, its axis guides, titles and attached colorbars (display px)."""
    from matplotlib.transforms import Bbox

    from .axes2 import guide_axes

    boxes = [ax.bbox]
    for axis in guide_axes(ax, axes2):
        if axis.get_visible():
            box = axis.get_tightbbox(renderer)
            if box is not None:
                boxes.append(box)
    for title in (ax.title, getattr(ax, "_left_title"), getattr(ax, "_right_title")):
        if title.get_visible() and title.get_text():
            boxes.append(title.get_window_extent(renderer))
    for cax in colorbar_axes:
        box = cax.get_tightbbox(renderer)
        if box is not None:
            boxes.append(box)
    return Bbox.union(boxes)


def _grid_gaps_px(
    source: Any, snapshot: Any, grid: _SourceGrid, colorbars: dict[int, Any], axes2: Any = None
) -> tuple[float, float]:
    """(row gap, column gap) in source px between neighbouring guide bands.

    Matplotlib keeps plots one source gap apart and draws guide text inside it; native
    aligned bands already hold the guide text, so the gutter is the source gap minus the
    widest guide content across that boundary (never negative). A positive source gap
    keeps at least two constrained-layout pads, a zero gap stays zero.
    """
    renderer = source.canvas.get_renderer()
    width, height = snapshot.width_px, snapshot.height_px
    attached: dict[int, list[Any]] = {}
    for cax_id, colorbar in colorbars.items():
        parent = getattr(colorbar.mappable, "axes", None)
        cax = next((a for a in source.axes if id(a) == cax_id), None)
        if parent is not None and cax is not None:
            attached.setdefault(id(parent), []).append(cax)
    # Overflow of each axes' decorations past its own box: left, right, top, bottom px.
    overflow: dict[str, tuple[float, float, float, float]] = {}
    for axis in snapshot.axes:
        ax = source.axes[axis.source_index]
        box, deco = ax.bbox, _decoration_box(ax, renderer, attached.get(id(ax), []), axes2)
        overflow[axis.id] = (
            max(0.0, box.x0 - deco.x0),
            max(0.0, deco.x1 - box.x1),
            max(0.0, deco.y1 - box.y1),
            max(0.0, box.y0 - deco.y0),
        )
    floor_px = _GRID_MIN_SEPARATION_PT * snapshot.dpi / 72.0
    return _row_col_gutters(grid, overflow, width, height, floor_px)


def _row_col_gutters(
    grid: _SourceGrid,
    overflow: dict[str, tuple[float, float, float, float]],
    width: float,
    height: float,
    floor_px: float,
) -> tuple[float, float]:
    def gutter(
        tracks: tuple[tuple[float, float], ...], extent: float, first_key: int, lo: int, hi: int
    ) -> float:
        gaps, frees = [], []
        for index in range(len(tracks) - 1):
            gap = (tracks[index + 1][0] - tracks[index][1]) * extent
            before = [overflow[i][hi] for i, c in grid.cells.items() if c[first_key + 1] == index]
            after = [overflow[i][lo] for i, c in grid.cells.items() if c[first_key] == index + 1]
            gaps.append(gap)
            frees.append(gap - max(before, default=0.0) - max(after, default=0.0))
        if not gaps:
            return 0.0
        smallest = max(0.0, min(gaps))
        return float(min(smallest, max(min(frees), min(smallest, floor_px))))

    # cells: (first row, last row, first col, last col); overflow: left, right, top, bottom.
    row_gap = gutter(grid.row_tracks, height, 0, 2, 3)
    col_gap = gutter(grid.col_tracks, width, 2, 0, 1)
    return row_gap, col_gap


_FILLED = ("bar", "patch")


def _outline_style(artist: Any) -> tuple[str, str, Any]:
    """Stroke (cap, join, dash in points) of a bar or patch edge."""
    dash = artist.run_dashes[0] if artist.run_dashes else None
    if artist.kind == "bar" and dash is None:
        # A closed rectangle loop uses square caps (an exact mitred closure); a
        # zero-height rectangle is one butt-capped band.
        return ("square" if len(artist.outline) == 5 else "butt", "miter", None)
    if artist.kind == "bar":
        # A dashed loop starts at Matplotlib's first corner with the patch cap.
        return (artist.cap, "miter", dash)
    return (artist.cap, artist.join, dash)


def _stroke_dash(dash: Any, dpi: float) -> StrokeDash | None:
    """GSP-VIS-022 logical-pixel dash from Matplotlib points (``dpi / 72``, like widths)."""
    if dash is None:
        return None
    offset, pattern = dash
    scale = dpi / 72.0
    return StrokeDash(tuple(length * scale for length in pattern), offset * scale)


def _consecutive(keys: list[Any]) -> list[list[int]]:
    """Indices grouped into runs of equal consecutive keys (painter order kept)."""
    groups: list[list[int]] = []
    for index, key in enumerate(keys):
        if groups and keys[groups[-1][0]] == key:
            groups[-1].append(index)
        else:
            groups.append([index])
    return groups


def _paint_box(artist: Any) -> tuple[float, float, float, float] | None:
    if artist.positions is None:
        return None
    low, high = np.min(artist.positions, axis=0), np.max(artist.positions, axis=0)
    return (float(low[0]), float(low[1]), float(high[0]), float(high[1]))


def _boxes_meet(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _mergeable(group: list[Any], artist: Any) -> bool:
    """Whether ``artist`` can join ``group`` without changing what is painted.

    A group paints all faces, then all edges, in painter order. That equals
    Matplotlib's order (each edge right after its own face) when every edge
    shares one cap/join style and the new face either cannot reach the stroke
    box of an earlier edge or has exactly that edge's opaque colour (source-over
    blending of one colour commutes, antialiased coverage included).
    """
    edges = [a for a in group if a.outline is not None]
    # Keep translucent strokes in separate paths, in source order even
    # after zooming out makes previously disjoint edges touch.
    if any(e.outline_color[3] < 1 for e in edges) or (
        artist.outline is not None and artist.outline_color[3] < 1
    ):
        return False
    if artist.outline is not None and edges:
        if _outline_style(edges[0]) != _outline_style(artist):
            return False
    face = _paint_box(artist)
    if face is None:
        return True
    colour = artist.colors[0]
    if not np.all(artist.colors == colour):
        return False
    return all(
        e.outline_extent is not None
        and (not _boxes_meet(face, e.outline_extent) or np.array_equal(e.outline_color, colour))
        for e in edges
    )


def _bar_groups(artists: list[Any], *, merge: bool = True) -> list[list[Any]]:
    """Group painter-adjacent rectangles and patches; others start a new group.

    Each group becomes one DATA triangle list of faces and one path of edges
    (see ``_mergeable``), which keeps the scene's visual count bounded. ``merge=False``
    (polar axes) keeps one group per artist: a subdivided fill is many triangles, and
    one single-colour list per bar keeps translucent bars seam-free and in painter
    order on every adapter.
    """
    groups: list[list[Any]] = []
    for artist in artists:
        if (
            merge
            and artist.kind in _FILLED
            and groups
            and groups[-1][0].kind in _FILLED
            and artist.coordinate_mapping is None
            and groups[-1][0].coordinate_mapping is None
            and _mergeable(groups[-1], artist)
        ):
            groups[-1].append(artist)
        else:
            groups.append([artist])
    return groups


def _outlined_bands(snapshot: Any, artist: Any, visual_id: str) -> tuple[Any, ...]:
    """A collection paints each fill and its own edge before the next fill."""
    result: list[Any] = []
    face_start = edge_start = 0
    for i, (n, m) in enumerate(zip(artist.path_lengths, artist.outline_lengths, strict=True)):
        name = visual_id if i == 0 else f"{visual_id}:band:{i}"
        face = slice(face_start, face_start + n)
        result.append(
            PrimitiveVisual(
                name,
                PrimitiveTopology.TRIANGLE_LIST,
                _frozen(artist.positions[face], np.float64),
                _frozen(np.rint(np.clip(artist.colors[face], 0, 1) * 255), np.uint8),
                coordinate_space=CoordinateSpace.DATA,
            )
        )
        face_start += n
        if m:
            width = float(artist.widths[i]) * snapshot.dpi / 72.0
            result.append(
                PathVisual(
                    f"{name}:outline",
                    _frozen(artist.outline[edge_start : edge_start + m], np.float64),
                    (m,),
                    _frozen(
                        np.rint(np.clip(artist.outline_color[i : i + 1], 0, 1) * 255), np.uint8
                    ),
                    width,
                    cap=StrokeCap(artist.cap),
                    join=StrokeJoin(artist.join),
                    miter_limit=_agg_miter_limit(np.array([width]), artist.join),
                    coordinate_space=CoordinateSpace.DATA,
                )
            )
            edge_start += m
    return tuple(result)


def _compile_bars(snapshot: Any, artists: list[Any]) -> list[PrimitiveVisual | PathVisual]:
    """Concatenate faces in painter order as one triangle list, then all edges."""
    visuals: list[PrimitiveVisual | PathVisual] = []
    filled = [a for a in artists if a.positions is not None]
    if filled:
        visuals.append(
            PrimitiveVisual(
                f"mpl:bars:{artists[0].id}",
                PrimitiveTopology.TRIANGLE_LIST,
                _frozen(np.concatenate([a.positions for a in filled]), np.float64),
                _frozen(
                    np.rint(np.clip(np.concatenate([a.colors for a in filled]), 0, 1) * 255),
                    np.uint8,
                ),
                coordinate_space=CoordinateSpace.DATA,
                coordinate_mapping=artists[0].coordinate_mapping,
            )
        )
    edged = [a for a in artists if a.outline is not None]
    if edged:
        cap, join, dash = _outline_style(edged[0])
        lengths = [a.outline_lengths or (len(a.outline),) for a in edged]
        colors = np.concatenate(
            [np.tile(a.outline_color, (len(n), 1)) for a, n in zip(edged, lengths)]
        )
        widths = np.concatenate([np.full(len(n), a.outline_width) for a, n in zip(edged, lengths)])
        visuals.append(
            PathVisual(
                f"mpl:{edged[0].id}:outline"
                if len(edged) == 1
                else f"mpl:bars:{artists[0].id}:outline",
                _frozen(np.concatenate([a.outline for a in edged]), np.float64),
                tuple(n for run in lengths for n in run),
                _frozen(np.rint(np.clip(colors, 0, 1) * 255), np.uint8),
                float(widths[0]) * snapshot.dpi / 72.0
                if np.all(widths == widths[0])
                else _frozen(widths * snapshot.dpi / 72.0, np.float64),
                cap=StrokeCap(cap),
                join=StrokeJoin(join),
                miter_limit=_agg_miter_limit(widths * snapshot.dpi / 72.0, join),
                coordinate_space=CoordinateSpace.DATA,
                coordinate_mapping=artists[0].coordinate_mapping,
                dash=_stroke_dash(dash, snapshot.dpi),
            )
        )
    return visuals


def _agg_miter_limit(widths_px: Any, join: str | StrokeJoin) -> float:
    """Agg's miter limit for strokes of these pixel widths, as a GSP (SVG) ratio.

    Matplotlib's Agg backend sets the miter limit to the line width in pixels, so a
    miter join falls back to bevel once ``1 / sin(angle / 2)`` exceeds the width. A
    visual whose runs have different widths uses the thinnest run's limit (GSP has one
    limit per visual): thicker runs may bevel slightly earlier than Agg on very sharp
    corners. Round and bevel joins keep the GSP default, which they ignore.
    """
    if StrokeJoin(join) is not StrokeJoin.MITER:
        return 4.0
    return max(float(np.min(widths_px)), 1.0)


def _located_box(ax: Any) -> Any:
    """The axes rectangle in figure fractions, resolving an axes locator if any."""
    locator = ax.get_axes_locator()
    if locator is None:
        return ax.get_position()
    return locator(ax, ax.figure._get_renderer())  # noqa: SLF001 - draw-time renderer.


def _labels_off_canvas(figure: Any, colorbars: dict[int, Any]) -> bool:
    """Whether an axes' visible bottom/left tick labels fall outside the figure."""
    eps = 1e-3
    for ax in figure.axes:
        if id(ax) in colorbars or not ax.get_visible() or not ax.axison:
            continue
        box = _located_box(ax)
        for axis, near, far in ((ax.xaxis, box.y0, box.y1), (ax.yaxis, box.x0, box.x1)):
            if not axis.get_visible():
                continue
            # get_majorticklabels() resolves the label texts (bottom/left and top/right).
            shown = {id(t) for t in axis.get_majorticklabels() if t.get_visible() and t.get_text()}
            ticks = axis.get_major_ticks()
            for edge, labels in (
                (near, [t.label1 for t in ticks]),
                (1.0 - far, [t.label2 for t in ticks]),  # top/right labels (ARCH-AXES-2)
            ):
                if any(id(t) in shown for t in labels) and edge < eps:
                    return True
    return False


def _touching_axes(figure: Any, colorbars: dict[int, Any]) -> bool:
    """Whether two visible, non-colorbar axes share an edge with no gap between them."""
    boxes = [
        ax.get_position() for ax in figure.axes if id(ax) not in colorbars and ax.get_visible()
    ]
    eps = 1e-3
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            x_overlap = min(a.x1, b.x1) - max(a.x0, b.x0) > eps
            y_overlap = min(a.y1, b.y1) - max(a.y0, b.y0) > eps
            if x_overlap and min(abs(a.y0 - b.y1), abs(b.y0 - a.y1)) < eps:
                return True
            if y_overlap and min(abs(a.x0 - b.x1), abs(b.x0 - a.x1)) < eps:
                return True
    return False


def _gsp_scale(scale: AxisScaleSnapshot) -> Any:
    assert scale.kind in ("log", "symlog"), scale
    return scale.gsp()


def _snapshot_axes_error_px(snapshot: Any, axis: Any, index: int, values: Any = ()) -> float:
    """Projection error along ``index`` (0 x, 1 y) at the whole reference target size."""
    origin = getattr(axis, "calendar_origins", (None, None))[index]
    if origin is not None:
        limits = (axis.xlim, axis.ylim)[index]
        pixels = (snapshot.width_px, snapshot.height_px)[index]
        return scaled_projection_error_px(
            (axis.x_scale, axis.y_scale)[index],
            (limits[0] - origin, limits[1] - origin),
            pixels,
            np.asarray(values, dtype=float) - origin,
        )
    if index == 0:
        return scaled_projection_error_px(axis.x_scale, axis.xlim, snapshot.width_px, values)
    return scaled_projection_error_px(axis.y_scale, axis.ylim, snapshot.height_px, values)


def _mixed_precision(snapshot: Any, axis: Any, artist: Any) -> None:
    """Check each source component in its own coordinate system at target size."""
    mapping = artist.coordinate_mapping
    i, j = mapping.data_axis, mapping.fraction_axis
    size = (snapshot.width_px, snapshot.height_px)[j]
    for vertices in (artist.positions, artist.outline):
        if vertices is None:
            continue
        fraction = vertices[:, j]
        delta = np.max(np.abs(fraction - fraction.astype(np.float32).astype(np.float64)))
        if (
            delta * size > MAX_PROJECTION_ERROR_PX
            or _snapshot_axes_error_px(snapshot, axis, i, vertices[:, i]) > MAX_PROJECTION_ERROR_PX
        ):
            _reject(
                f"{artist.id}: mixed vertices exceed float32 precision at native allocation size"
            )


def _check_precision(snapshot: Any, axis: Any, artist_id: str, positions: Any) -> None:
    for index in (0, 1):
        if (
            _snapshot_axes_error_px(snapshot, axis, index, positions[:, index])
            > MAX_PROJECTION_ERROR_PX
        ):
            _reject(f"{artist_id}: vertices exceed float32 precision at native allocation size")


def _compile_stock(
    snapshot: FigureSnapshot,
    axis: AxesSnapshot,
    artist: ArtistSnapshot,
    visual_id: str,
    positions: Any,
    colors: Any,
) -> StockMarkerBatchV1:
    from gsp.protocol import StockMarkerBatchV1, StockMarkerProfile, StockMarkerStyleV1

    paint = artist.stock_paint
    assert paint is not None
    if (
        axis.colorbar is not None
        or (
            axis.legend is not None
            and any(artist.id in entry["artist_ids"] for entry in axis.legend["entries"])
        )
        or axis.calendar_origins != (None, None)
        or artist.coordinate_mapping is not None
    ):
        _reject(
            f"{artist.id}: stock markers require Cartesian data without a colorbar or linked legend entry"
        )
    _check_precision(snapshot, axis, artist.id, positions)
    scale = snapshot.dpi / 72.0
    style = StockMarkerStyleV1(
        StockMarkerProfile(paint.profile),
        quarter_turns=paint.quarter_turns,
        stroke_width_px=paint.width_points * scale,
    )
    return StockMarkerBatchV1(
        visual_id,
        positions,
        paint.source_indices,
        paint.nominal_points * scale,
        style,
        paint.source_count,
        face_rgba8=None if paint.profile == "open-plus" else np.rint(colors * 255).astype(np.uint8),
        edge_rgba8=np.rint(paint.edge_colors * 255).astype(np.uint8),
        order=float(artist.zorder),
    )


def _compile_markers(
    snapshot: Any,
    visual_id: str,
    shape: str | None,
    angle: float,
    positions: Any,
    colors: Any,
    sizes: Any,
    stroke_color: Any = None,
    stroke_width: float = 0.0,
    encoding: ScalarColorEncoding | None = None,
) -> PointVisual | MarkerVisual:
    """Use points for plain discs and markers for outlined discs or other shapes.

    GSP-VIS-008 insets the stroke. ``sizes`` stores the squared outer painted extent.
    """
    rgba = None if encoding is not None else _frozen(np.rint(np.clip(colors, 0, 1) * 255), np.uint8)
    pixels = _frozen(np.sqrt(sizes) * snapshot.dpi / 72.0, np.float32)
    if stroke_color is not None:
        return MarkerVisual(
            visual_id,
            _frozen(positions, np.float64),
            MarkerShape(shape or "disc"),
            fill_colors=rgba,
            fill_color_encoding=encoding,
            sizes=pixels,
            angle=float(angle),
            stroke_color=_frozen(np.rint(np.clip(stroke_color, 0, 1) * 255), np.uint8),
            stroke_width=float(stroke_width * snapshot.dpi / 72.0),
            coordinate_space=CoordinateSpace.DATA,
        )
    if shape is None:
        return PointVisual(
            visual_id,
            _frozen(positions, np.float64),
            colors=rgba,
            color_encoding=encoding,
            sizes=pixels,
            coordinate_space=CoordinateSpace.DATA,
        )
    return MarkerVisual(
        visual_id,
        _frozen(positions, np.float64),
        MarkerShape(shape),
        fill_colors=rgba,
        sizes=pixels,
        angle=float(angle),
        coordinate_space=CoordinateSpace.DATA,
    )


def _panel_clipped_texts(
    snapshot: Any, axis: Any, allocation: tuple[float, float, float, float]
) -> frozenset[str]:
    """Visual ids of unclipped texts past the plot; refuse ones past the panel."""
    x, y, w, h = allocation  # normalized, top-left origin
    width, height = float(snapshot.width_px), float(snapshot.height_px)
    clipped = set()
    for artist in axis.artists:
        box = (artist.text or {}).get("unclipped_box_px") if artist.kind == "text" else None
        if artist.invisible or box is None:
            continue
        x0, y0, x1, y1 = box  # display pixels, bottom-left origin
        left, right = x0 / width, x1 / width
        top, bottom = 1.0 - y1 / height, 1.0 - y0 / height
        eps = 1e-12  # Only allow roundoff in normalized coordinates.
        if not (
            x - eps <= left <= right <= x + w + eps and y - eps <= top <= bottom <= y + h + eps
        ):
            _reject(f"{artist.id}: text extends outside its native panel allocation")
        clipped.add(f"mpl:{artist.id}")
    return frozenset(clipped)


def _compile_text(snapshot: Any, axis: Any, artist: Any) -> TextVisual:
    item = artist.text
    axes_space = item.get("coordinate_space") == "axes"
    if not axes_space:
        _check_precision(snapshot, axis, artist.id, artist.positions)
    offsets = item["offsets_px"]
    return TextVisual(
        f"mpl:{artist.id}",
        tuple(item["strings"]),
        _frozen(artist.positions, np.float64),
        CoordinateSpace.AXES if axes_space else CoordinateSpace.DATA,
        rgba=_frozen(np.rint(np.clip(item["rgba"], 0, 1) * 255), np.uint8),
        font_size_px=item["size_px"],
        anchor_x=TextAnchorX(item["anchor_x"]),
        anchor_y=TextAnchorY(item["anchor_y"]),
        rotation_rad=float(np.deg2rad(item["rotation_deg"])),
        font_role=FontRole(item["font_role"]),
        markup=TextMarkup(item.get("markup", TextMarkup.PLAIN)),
        offset_px=None
        if all(offset == (0.0, 0.0) for offset in offsets)
        else _frozen(offsets, np.float64),
    )


def _mesh_with_outline(
    snapshot: Any, artist: Any, visual_id: str, fill: PrimitiveVisual
) -> tuple[Any, ...]:
    """The producer verified one independent stroke per disjoint DATA cell."""
    width_px = artist.outline_width * snapshot.dpi / 72.0
    colors = np.tile(artist.outline_color, (len(artist.outline_lengths), 1))
    return (
        fill,
        PathVisual(
            f"{visual_id}:outline",
            _frozen(artist.outline, np.float64),
            artist.outline_lengths,
            _frozen(np.rint(np.clip(colors, 0, 1) * 255), np.uint8),
            width_px,
            cap=StrokeCap(artist.cap),
            join=StrokeJoin(artist.join),
            miter_limit=_agg_miter_limit(np.array([width_px]), artist.join),
            coordinate_space=CoordinateSpace.DATA,
        ),
    )


def _compile_visuals(snapshot: Any, axis: Any, artist: Any) -> tuple[_Visual, ...]:
    if artist.kind == "text":
        return (_compile_text(snapshot, axis, artist),)
    """Compile one artist in its own painter order: a line before its markers."""
    visual_id = f"mpl:{artist.id}"
    visual: PointVisual | MarkerVisual | ImageVisual | PathVisual
    if artist.kind == "scatter":
        assert artist.positions is not None
        assert artist.colors is not None
        assert artist.sizes is not None
        if artist.stock_paint is not None:
            return (
                _compile_stock(snapshot, axis, artist, visual_id, artist.positions, artist.colors),
            )
        encoding = None
        if artist.color_scale is not None:
            _check_precision(snapshot, axis, artist.id, artist.positions)
            slot = (
                ScalarColorSlot.FILL
                if artist.marker_stroke_color is not None
                else ScalarColorSlot.COLOR
            )
            encoding = ScalarColorEncoding(
                slot,
                _frozen(artist.scalar_values, np.float64),
                _scale_id(axis),
                domain=ScalarColorDomain.ITEM,
            )
        return (
            _compile_markers(
                snapshot,
                visual_id,
                artist.marker,
                artist.marker_angle,
                artist.positions,
                artist.colors,
                artist.sizes,
                artist.marker_stroke_color,
                artist.marker_stroke_width,
                encoding,
            ),
        )
    if artist.kind in ("mesh", "triangles", "contour-fill") and artist.color_scale is not None:
        bands_id = None
        ordinals = None
        if artist.kind == "contour-fill":
            _check_precision(snapshot, axis, artist.id, artist.positions)
            bands_id = f"mpl:bands:{axis.source_index}"
            lengths = np.asarray(artist.contour_interval_lengths, dtype=np.int64)
            low = axis.colorbar["ends"].side in (ColorbarExtend.MIN, ColorbarExtend.BOTH)
            ordinals = np.repeat(np.arange(len(lengths), dtype=np.int64) - int(low), lengths // 3)
        assert artist.positions is not None and artist.scalar_values is not None
        if not hasattr(ScalarColorDomain, "VERTEX"):
            _reject(f"{artist.id}: mesh colorbars require GSP vertex scalar colour support")
        fill = PrimitiveVisual(
            visual_id,
            PrimitiveTopology.TRIANGLE_LIST,
            artist.positions,
            colors=None,
            coordinate_space=CoordinateSpace.DATA,
            color_encoding=ScalarColorEncoding(
                ScalarColorSlot.COLOR,
                artist.scalar_values,
                _scale_id(axis),
                domain=ScalarColorDomain.VERTEX,
                bands_id=bands_id,
                band_ordinals=ordinals,
                source_cell_ids=artist.source_cell_ids,
            ),
        )
        if artist.outline is not None:
            return _mesh_with_outline(snapshot, artist, visual_id, fill)
        return (fill,)
    if artist.kind == "band" and artist.outline is not None:
        return _outlined_bands(snapshot, artist, visual_id)
    if artist.kind in ("mesh", "band", "steps-fill", "triangles", "contour-fill"):
        assert artist.positions is not None and artist.colors is not None
        if artist.kind == "contour-fill":
            _check_precision(snapshot, axis, artist.id, artist.positions)
        fill = PrimitiveVisual(
            visual_id,
            PrimitiveTopology.TRIANGLE_LIST,
            _frozen(artist.positions, np.float64),
            _frozen(np.rint(np.clip(artist.colors, 0, 1) * 255), np.uint8),
            coordinate_space=CoordinateSpace.DATA,
        )
        if artist.outline is not None and artist.outline_lengths:
            return _mesh_with_outline(snapshot, artist, visual_id, fill)
        if artist.kind != "triangles" or artist.outline is None:
            return (fill,)
        # Face-coloured rectangle edges (one colour, so fills-then-outlines is exact).
        return (
            fill,
            PathVisual(
                f"{visual_id}:outline",
                _frozen(artist.outline, np.float64),
                artist.path_lengths,
                _frozen(
                    np.rint(
                        np.clip(np.tile(artist.outline_color, (len(artist.path_lengths), 1)), 0, 1)
                        * 255
                    ),
                    np.uint8,
                ),
                artist.outline_width * snapshot.dpi / 72.0,
                cap=StrokeCap.ROUND,
                join=StrokeJoin.ROUND,
                coordinate_space=CoordinateSpace.DATA,
            ),
        )
    if artist.kind == "contour":
        assert artist.positions is not None and artist.colors is not None
        assert artist.widths is not None
        _check_precision(snapshot, axis, artist.id, artist.positions)
        colors = _frozen(np.rint(np.clip(artist.colors, 0, 1) * 255), np.uint8)
        widths = np.asarray(artist.widths) * snapshot.dpi / 72.0
        starts = np.concatenate([[0], np.cumsum(artist.path_lengths)])
        dashes = artist.run_dashes or (None,) * len(artist.path_lengths)

        # Consecutive runs of the same kind and dash share one PathVisual; solid
        # closed loops use round caps, which equal the round join Agg paints at the
        # closure. A dashed loop restarts at its first vertex with the contour cap.
        def contour_paths(
            suffix: str, run_colors: Any, run_dashes: tuple[Any, ...], keep: list[int]
        ) -> list[PathVisual]:
            keys = [(artist.closed[r], run_dashes[r]) for r in keep]
            groups = [[keep[i] for i in group] for group in _consecutive(keys)]
            return [
                PathVisual(
                    f"{visual_id}{suffix}" if len(groups) == 1 else f"{visual_id}{suffix}:{index}",
                    _frozen(
                        np.concatenate([artist.positions[starts[r] : starts[r + 1]] for r in runs]),
                        np.float64,
                    ),
                    tuple(artist.path_lengths[r] for r in runs),
                    _frozen(run_colors[runs], np.uint8),
                    _frozen(widths[runs], np.float32),
                    cap=StrokeCap.ROUND
                    if artist.closed[runs[0]] and run_dashes[runs[0]] is None
                    else StrokeCap(artist.cap),
                    join=StrokeJoin(artist.join),
                    miter_limit=_agg_miter_limit(widths[runs], artist.join),
                    coordinate_space=CoordinateSpace.DATA,
                    dash=_stroke_dash(run_dashes[runs[0]], snapshot.dpi),
                )
                for index, runs in enumerate(groups)
            ]

        visuals = []
        if artist.gap_colors is not None:  # Matplotlib paints every gap stroke first.
            gap_colors = _frozen(np.rint(np.clip(artist.gap_colors, 0, 1) * 255), np.uint8)
            keep = [r for r, d in enumerate(artist.run_gap_dashes) if d is not None]
            visuals += contour_paths(":gaps", gap_colors, artist.run_gap_dashes, keep)
        visuals += contour_paths("", colors, dashes, list(range(len(artist.path_lengths))))
        return tuple(visuals)
    if artist.kind in ("line", "segments", "outline"):
        markers: tuple[PointVisual | MarkerVisual | StockMarkerBatchV1, ...] = ()
        if artist.stock_paint is not None:
            markers = (
                _compile_stock(
                    snapshot,
                    axis,
                    artist,
                    f"{visual_id}:markers",
                    artist.marker_positions,
                    artist.marker_colors,
                ),
            )
        elif artist.marker_positions is not None:
            _check_precision(snapshot, axis, artist.id, artist.marker_positions)
            markers = (
                _compile_markers(
                    snapshot,
                    f"{visual_id}:markers",
                    artist.marker,
                    artist.marker_angle,
                    artist.marker_positions,
                    artist.marker_colors,
                    artist.marker_sizes,
                    artist.marker_stroke_color,
                    artist.marker_stroke_width,
                ),
            )
        if artist.positions is None:
            return markers
        assert artist.colors is not None
        for index in (0, 1):
            if (
                artist.coordinate_mapping is None
                and _snapshot_axes_error_px(snapshot, axis, index, artist.positions[:, index])
                > MAX_PROJECTION_ERROR_PX
            ):
                _reject(
                    f"{artist.id}: line vertices exceed float32 precision at native allocation size"
                )
        encoding = None
        if artist.color_scale is not None:  # Colorbar-linked segments: one scalar each.
            assert artist.kind == "segments" and artist.scalar_values is not None
            encoding = ScalarColorEncoding(
                ScalarColorSlot.COLOR,
                _frozen(artist.scalar_values, np.float64),
                _scale_id(axis),
                domain=ScalarColorDomain.ITEM,
            )
        strokes = _line_strokes(snapshot, artist, visual_id, encoding)
        return (*strokes, *markers)
    else:
        assert artist.extent is not None
        for index, coordinates in ((0, artist.extent[:2]), (1, artist.extent[2:])):
            if (
                _snapshot_axes_error_px(snapshot, axis, index, coordinates)
                > MAX_PROJECTION_ERROR_PX
            ):
                _reject(
                    f"{artist.id}: image extent exceeds float32 precision at native allocation size"
                )
        if artist.color_scale is not None:
            assert artist.scalar_values is not None
            visual = ImageVisual(
                visual_id,
                _frozen(artist.scalar_values, np.float64),
                extent=artist.extent,
                origin=ImageOrigin(artist.origin),
                interpolation=_image_interpolation(artist),
                coordinate_space=CoordinateSpace.DATA,
                color_scale_id=_scale_id(axis),
                valid=artist.scalar_valid,
                invalid_reasons=artist.invalid_reasons,
            )
            return (visual,)
        visual = ImageVisual(
            visual_id,
            _frozen(artist.image, np.uint8),
            extent=artist.extent,
            origin=ImageOrigin(artist.origin),
            interpolation=_image_interpolation(artist),
            coordinate_space=CoordinateSpace.DATA,
        )
    return (visual,)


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


def _line_strokes(
    snapshot: Any, artist: Any, visual_id: str, encoding: ScalarColorEncoding | None
) -> list[PathVisual]:
    """Stroke a line, segment collection or outline as GSP-VIS-022 paths.

    Consecutive runs sharing one dash share a PathVisual, so painter order is kept;
    gap strokes (Matplotlib ``gapcolor``) are painted first, as Matplotlib does. A
    solid artist keeps its single ``visual_id`` path.
    """
    count = len(artist.path_lengths)
    starts = np.concatenate([[0], np.cumsum(artist.path_lengths)])
    widths = None if artist.widths is None else np.asarray(artist.widths)
    rgba8 = _frozen(np.rint(np.clip(artist.colors, 0, 1) * 255), np.uint8)

    def strokes(
        suffix: str, colors: Any, dashes: tuple[Any, ...], keep: list[int]
    ) -> list[PathVisual]:
        groups = [[keep[i] for i in g] for g in _consecutive([dashes[r] for r in keep])]
        visuals = []
        for index, runs in enumerate(groups):
            whole = len(runs) == count
            run_widths = None if widths is None else widths[runs]
            run_encoding = None if colors is not None else encoding
            if colors is None and not whole:
                if encoding is None:
                    _reject("missing scalar encoding for stroke runs")
                run_encoding = replace(
                    encoding, values=_frozen(np.asarray(encoding.values)[runs], np.float64)
                )
            visuals.append(
                PathVisual(
                    f"{visual_id}{suffix}" if len(groups) == 1 else f"{visual_id}{suffix}:{index}",
                    _frozen(
                        artist.positions
                        if whole
                        else np.concatenate(
                            [artist.positions[starts[r] : starts[r + 1]] for r in runs]
                        ),
                        np.float64,
                    ),
                    tuple(artist.path_lengths[r] for r in runs),
                    None if colors is None else _frozen(colors[runs], np.uint8),
                    artist.width * snapshot.dpi / 72.0
                    if run_widths is None
                    else _frozen(run_widths * snapshot.dpi / 72.0, np.float32),
                    cap=StrokeCap(artist.cap),
                    join=StrokeJoin(artist.join),
                    miter_limit=_agg_miter_limit(
                        (artist.width if run_widths is None else run_widths) * snapshot.dpi / 72.0,
                        artist.join,
                    ),
                    coordinate_space=CoordinateSpace.DATA,
                    coordinate_mapping=artist.coordinate_mapping,
                    infinite_line=artist.infinite_line,
                    color_encoding=run_encoding,
                    dash=_stroke_dash(dashes[runs[0]], snapshot.dpi),
                )
            )
        return visuals

    visuals: list[PathVisual] = []
    if artist.gap_colors is not None:
        gaps = _frozen(np.rint(np.clip(artist.gap_colors, 0, 1) * 255), np.uint8)
        keep = [r for r, dash in enumerate(artist.run_gap_dashes) if dash is not None]
        visuals += strokes(":gaps", gaps, artist.run_gap_dashes, keep)
    dashes = artist.run_dashes or (None,) * count
    visuals += strokes("", None if encoding is not None else rgba8, dashes, list(range(count)))
    return visuals


def _scale_id(axis: Any) -> str:
    return f"mpl:scale:{axis.source_index}"


def _image_interpolation(artist: Any) -> ImageInterpolation:
    return {
        "linear": ImageInterpolation.LINEAR,
        "hanning": ImageInterpolation.HANNING,
    }.get(artist.interpolation, ImageInterpolation.NEAREST)


def _color_scale(axis: Any, artist: Any) -> ColorScale:
    scale: ColorScale = artist.color_scale
    return replace(scale, id=_scale_id(axis))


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
        grid_snapshot = axes2.snapshot_without_twins(snapshot)
        shape = None
        try:
            allocations, source_grids, outer_grid = _allocations(
                grid_snapshot,
                single_grid=any(
                    (a.static is not None and a.static.curved_guides)
                    or (not source.axes[a.source_index].axison and a.bounds != (0.0, 0.0, 1.0, 1.0))
                    for a in grid_snapshot.axes
                ),
            )
        except _NonalternatingBoundaries:
            if trusted_shape is None:
                raise
            try:
                shape = capture_shape.inspect(source)
            except ValueError as exc:
                _reject(f"unsupported plot tracks: {exc}")
            if shape != trusted_shape:
                _reject("source divider changed during draw")
            allocations = {a.id: a.bounds for a in grid_snapshot.axes}
            source_grids = ()
            outer_grid = None
        if not source_grids and len(grid_snapshot.axes) == 1:
            # A single axes keeps the whole canvas as its panel; margins the script set
            # (subplots_adjust) become a 1x1 aligned grid's lower bounds (named_colors).
            x, y, w, h = grid_snapshot.axes[0].bounds
            single = _SourceGrid(
                ((x, x + w),), ((y, y + h),), {grid_snapshot.axes[0].id: (0, 0, 0, 0)}
            )
            if _script_set_margins(source, single) is not None:
                source_grids = (single,)
        touching = _touching_axes(source, colorbars)
        figure_title = import_figure_title(source, snapshot.height_px, snapshot.dpi)
        if figure_title is not None and shape is None:
            band = figure_title.band_fraction
            allocations = {key: below_band(value, band) for key, value in allocations.items()}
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
                                "Gouraud triangles interpolate the mapped vertex colours.",
                                group[0].id,
                            )
                        )
                    elif group[0].kind == "triangles":
                        report.append(
                            SemanticDiagnostic(
                                "native-triangles",
                                "Flat polygon collection paths (tripcolor triangles, axis-aligned rectangles such as broken_barh) became exact DATA triangles (one per triangle, two per rectangle) with Matplotlib's resolved face colour (masked triangles omitted, bad values skipped); there is no live colour scale. Native triangles are not edge-antialiased.",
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
                        tick_label_rotation_rad=(
                            _tick_label_rotation(
                                mpl_axis, f"{axis.id}:{name}", top=side is AxisSide.TOP
                            )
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
                        ),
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
                        f"Axes legend became a guide.legend.v1 guide at {legend.location.value} with {len(legend.entries)} entries in source order, each linked to its plotted visuals; Matplotlib's resolved font size, paddings, handle geometry and frame colours are kept in canvas pixels. Datoviz composes it from panel-pixel primitives and its own font.",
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
        aligned_grids: tuple[AlignedPanelGridV1, ...] = ()
        if source_grids:
            datalim = [
                view.id
                for view in views
                if view.fixed_aspect and view.aspect_adjustable is AspectAdjustable.DATALIM
            ]
            # Spans of a geometric partition cover the gaps between partition tracks,
            # which track weights cannot express.
            unaligned = (
                "A datalim fixed aspect needs the solved plot rectangle"
                if datalim
                else "The axes do not come from one shared GridSpec and some span several partition tracks"
                if any(
                    not grid.from_gridspec and grid.spans and not _tracks_have_single_cells(grid)
                    for grid in source_grids
                )
                else None
            )
            if unaligned is not None:
                if touching:
                    _reject("axes touching with no gap (hspace or wspace 0) are unsupported")
                report.append(
                    SemanticDiagnostic(
                        "native-layout-unaligned",
                        f"{unaligned}, so the panels keep per-panel native reserves instead of an aligned grid: plot edges of neighbouring panels may not line up.",
                        "figure",
                    )
                )
            elif outer_grid is not None:
                aligned_grids = tuple(
                    _aligned_grid(
                        source,
                        grid_snapshot,
                        grid,
                        colorbars,
                        figure_title,
                        axes2,
                        outer=outer_grid,
                        exact_margins=any(
                            a.static is not None and a.static.curved_guides
                            for a in grid_snapshot.axes
                        ),
                    )
                    for grid in source_grids
                )
                gutters = "; ".join(
                    f"{len(grid.cells)} panel(s), {grid.rows}x{grid.cols} tracks, {grid.row_gap_px:.1f} px between rows and {grid.col_gap_px:.1f} px between columns"
                    for grid in aligned_grids
                )
                report.append(
                    SemanticDiagnostic(
                        "native-layout-aligned",
                        f"The axes come from nested GridSpecs (GridSpecFromSubplotSpec): each GridSpec with axes of its own became one of {len(aligned_grids)} GSP-VIEW-011 aligned grids. A nested group fills the region of its parent cell, regions split at the source gap midpoints, and inside a group plots in one row share top and bottom edges, plots in one column share left and right edges and tracks keep the GridSpec's width and height ratios. Groups solve their guide bands separately, so plot edges of sibling groups need not line up. "
                        f"Groups: {gutters}."
                        + _margins_note(_script_set_margins(source, outer_grid)),
                        "figure",
                    )
                )
            else:
                aligned_grids = (
                    _aligned_grid(
                        source,
                        axes2.snapshot_without_twins(snapshot),
                        source_grids[0],
                        colorbars,
                        figure_title,
                        axes2,
                        exact_margins=any(
                            a.static is not None and a.static.curved_guides for a in snapshot.axes
                        ),
                    ),
                )
                row_gap, col_gap = aligned_grids[0].row_gap_px, aligned_grids[0].col_gap_px
                report.append(
                    SemanticDiagnostic(
                        "native-layout-aligned",
                        "The panel grid became a GSP-VIEW-011 aligned grid: plots in one row share top and bottom edges, plots in one column share left and right edges and tracks keep the source width and height ratios, with measured native guide bands per boundary. "
                        f"Gutters between neighbouring guide bands: {row_gap:.1f} px between rows and {col_gap:.1f} px between columns (the source gap minus its widest guide content, at least two constrained-layout pads where the source has a gap)."
                        + _margins_note(aligned_grids[0].min_plot_margins),
                        "figure",
                    )
                )
            if aligned_grids and touching:
                report.append(
                    SemanticDiagnostic(
                        ZERO_GAP_DIAGNOSTIC,
                        "Axes with no gap (hspace or wspace 0) became aligned panels with a zero gutter: they touch where no spine or tick label sits on the shared edge; a shown spine keeps them one spine width apart and visible end tick labels add their overhang (Matplotlib lets them collide).",
                        "figure",
                    )
                )
        if _shared_box_grid(views, links, source_grids, aligned_grids):
            report.append(
                SemanticDiagnostic(
                    SHARED_BOX_DIAGNOSTIC,
                    "Equal centered boxes on equal tracks keep the same plot size on resize. "
                    "Linked X edges align within columns and Y edges within rows.",
                    "figure",
                )
            )
        if len(panels) > 9:
            # Keep the original small-figure path unchanged. For larger layouts
            # charge the compiled visuals (after batching), extra axes and guide
            # decorations as well. This is a conservative layout preflight, not
            # a guarantee that every backend can allocate every artist.
            slots = (
                _PANEL_DECORATIONS * len(panels)
                + _AXIS_VISUALS * (len(guides) + 2 * len(polar_guides))
                + len(visuals)
                + len(titles)
                + int(figure_title is not None)
                + _FIGURE_BACKGROUND
                + 3 * len(colorbar_guides)
                + sum(
                    3 + 3 * len(legend.entries) + 2 * bool(legend.frame.shadow_offset_px)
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
