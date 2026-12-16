"""Resolve guide text, label placement, tick locators and formatters."""

from __future__ import annotations

import math
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from matplotlib.axis import Axis

import numpy as np
from gsp.protocol import (
    GuideLabelPosition,
    TextMarkup,
    MinorTickSpec,
    TickSpec,
    TickSpecKind,
)

from .extraction import (
    LINEAR_SCALE,
    AxisScaleSnapshot,
    axis_scale,
    scaled_coordinates,
)
from .diagnostics import (
    SemanticDiagnostic,
    _reject,
)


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
    """Shared siblings can inherit UnitData and tickers without a converter."""
    from collections import OrderedDict

    from matplotlib.category import (
        StrCategoryConverter,
        StrCategoryFormatter,
        StrCategoryLocator,
        UnitData,
    )
    from matplotlib.ticker import FixedLocator, NullFormatter, NullLocator

    from .date_ticks import fixed_unit_labels

    converter, units = axis.get_converter(), axis.get_units()
    if type(units) is not UnitData or (
        converter is not None and type(converter) is not StrCategoryConverter
    ):
        return False
    mapping = getattr(units, "_mapping", None)
    if type(mapping) is not OrderedDict or any(
        type(key) not in (str, bytes, np.str_, np.bytes_)
        or type(value) is not int
        or value != index
        for index, (key, value) in enumerate(mapping.items())
    ):
        return False
    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    for component in (converter, units, locator, formatter):
        if component is not None and any(
            callable(getattr(type(component), key, None)) for key in vars(component)
        ):
            return False
    if type(locator) is StrCategoryLocator:
        if getattr(locator, "_units", None) is not mapping:
            return False
    elif type(locator) not in (FixedLocator, NullLocator):
        return False
    if type(formatter) is StrCategoryFormatter:
        return getattr(formatter, "_units", None) is mapping
    return type(formatter) is NullFormatter or (
        type(locator) is FixedLocator and fixed_unit_labels(formatter)
    )


def _tick_label_rotation(axis: Any, source_id: str, *, top: bool = False) -> tuple[float, bool]:
    """GSP-SCENE-025 (rotation, centered) of x tick labels; refuses other forms.

    The GSP contract is Matplotlib's rotation_mode "xtick": the rotated box sits
    outside the axis with the edge given by ``rotated_tick_label_anchor``. Labels in
    "xtick" mode, or in "default" mode with exactly that horizontal alignment,
    are drawn that way by Matplotlib. When every label is center-aligned in "default"
    mode (plain ``tick_params(rotation=...)``), the boxes are centered on the ticks.
    """
    from gsp.protocol import rotated_tick_label_anchor

    labels = [t for t in axis.get_majorticklabels() if t.get_visible() and t.get_text()]
    angles = {float(t.get_rotation()) % 360.0 for t in labels}
    if not angles or angles == {0.0}:
        return 0.0, False
    if len(angles) > 1:
        _reject(f"{source_id}: tick labels with different rotations are unsupported")
    angle = angles.pop()
    rotation = math.radians(angle - 360.0 if angle > 180.0 else angle)
    anchor = rotated_tick_label_anchor(rotation, top=top)
    centered = anchor != "center" and all(
        label.get_rotation_mode() == "default" and label.get_horizontalalignment() == "center"
        for label in labels
    )
    for label in labels:
        mode = label.get_rotation_mode()
        edge = "bottom" if top else "top"
        if label.get_verticalalignment() != edge:
            _reject(f"{source_id}: rotated tick labels must align on their {edge} edge")
        if not (
            centered
            or mode == "xtick"
            or (mode == "default" and label.get_horizontalalignment() == anchor)
        ):
            _reject(
                f"{source_id}: rotated tick labels must follow Matplotlib's xtick alignment "
                f"({anchor} edge on the tick) or all be centered"
            )
    return rotation, centered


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
    if category and type(locator) is ticker.FixedLocator:
        from .date_ticks import check_fixed_unit_ticks

        check_fixed_unit_ticks(locator, source_id, "category")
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
    category = _is_category_axis(axis)
    if axis.get_converter() is not None and not (date or category):
        _reject(f"{source_id}: unit converters are unsupported")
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
    if category or type(locator) is FixedLocator:
        if not (date or category) and type(formatter) not in fixed_label_formatters:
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
    elif category:
        report.append(
            SemanticDiagnostic(
                "native-category-ticks",
                f"{len(values)} category ticks keep their data positions and labels during "
                "navigation. Adding categories requires recreating the figure.",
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


def _has_minor_labels(axis: Any, shown: tuple[float, ...]) -> bool:
    """Whether Matplotlib draws text at the shown minor ticks (not hidden labels)."""
    from matplotlib.ticker import NullFormatter

    formatter = axis.get_minor_formatter()
    if type(formatter) is NullFormatter or not shown:
        return False
    ticks = axis.get_minor_ticks(len(axis.get_minorticklocs()))
    if not any(tick.label1.get_visible() or tick.label2.get_visible() for tick in ticks):
        return False
    return any(str(label) for label in formatter.format_ticks(list(shown)))


def _check_minor_labels(axis: Any, shown: tuple[float, ...], source_id: str) -> None:
    """Minor ticks are unlabelled in GSP (GSP-SCENE-030/034)."""
    if _has_minor_labels(axis, shown):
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
    if minor_visible and _has_minor_labels(axis, shown_minor):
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
