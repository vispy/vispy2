"""Refuse explicit Matplotlib styling that the native theme would silently drop.

The native theme reproduces Matplotlib's default look with documented adaptations
(two open spines, native tick placement and fonts). Styling that differs from
Matplotlib's *default* rcParams (style sheets, ``rcParams.update``, ``tick_params``,
``set_facecolor``, ``grid(ls=...)``, spine customizations) has no GSP guide-style
equivalent yet, so importing it would lose part of the figure's subject without
notice. Each check below names the lost property.
"""

from __future__ import annotations

from typing import Any

import numpy as np

_COLOR_TOLERANCE = 1.0 / 255.0


def _default(key: str) -> Any:
    import matplotlib

    return matplotlib.rcParamsDefault[key]


def _same_color(a: Any, b: Any) -> bool:
    from matplotlib.colors import to_rgba

    return bool(np.allclose(to_rgba(a), to_rgba(b), atol=_COLOR_TOLERANCE))


def _same_number(a: Any, b: Any) -> bool:
    return bool(np.isclose(float(a), float(b), rtol=1e-6, atol=1e-6))


def figure_style_reasons(figure: Any) -> list[str]:
    """Figure-level styling the native theme cannot show."""
    if figure.patch.get_visible() and not _same_color(
        figure.patch.get_facecolor(), _default("figure.facecolor")
    ):
        return ["figure facecolor differs from the native theme background"]
    return []


def _font_size_points(value: Any) -> float:
    from matplotlib.font_manager import FontProperties

    return float(FontProperties(size=value).get_size_in_points())


def _tick_reasons(ax: Any, name: str) -> list[str]:
    axis = ax.xaxis if name == "x" else ax.yaxis
    if not axis.get_visible():
        return []
    ticks = axis.get_major_ticks()
    if not ticks:
        return []
    tick = ticks[0]
    reasons = []
    prefix = f"{name}tick"
    mark = tick.tick1line
    if mark.get_visible():
        if not _same_color(mark.get_color(), _default(f"{prefix}.color")):
            reasons.append(f"{name} tick colour")
    label = tick.label1
    if label.get_visible():
        if not _same_color(label.get_color(), _default(f"{prefix}.color")):
            reasons.append(f"{name} tick label colour")
        if label.get_fontweight() not in ("normal", "regular", 400):
            reasons.append(f"{name} tick label weight")
    gridline = tick.gridline
    if gridline.get_visible():
        # GSP-SCENE-028 carries grid dashes with butt ends (projecting ends fold
        # into the pattern) and no gap colour.
        if gridline.get_linestyle() not in ("-", "solid") and (
            gridline.get_dash_capstyle() == "round" or gridline.get_gapcolor() is not None
        ):
            reasons.append(f"{name} grid line style")
        if not _same_color(gridline.get_color(), _default("grid.color")):
            reasons.append(f"{name} grid colour")
        alpha = gridline.get_alpha()
        if not _same_number(1.0 if alpha is None else alpha, _default("grid.alpha")):
            reasons.append(f"{name} grid alpha")
    return reasons


def axis_style_sizes(ax: Any, name: str, dpi: float) -> dict[str, float]:
    """``AxisGuideStyle`` sizes (canvas px) for non-default tick and grid sizes.

    Matplotlib defaults map to the native theme; an explicit size the source sets
    (``tick_params``, rcParams, style sheets) is carried in px (points x dpi / 72).
    """
    axis = ax.xaxis if name == "x" else ax.yaxis
    ticks = axis.get_major_ticks() if axis.get_visible() else []
    if not ticks:
        return {}
    tick, prefix, px = ticks[0], f"{name}tick", float(dpi) / 72.0
    sizes: dict[str, float] = {}
    mark = tick.tick1line
    if mark.get_visible():
        if not _same_number(mark.get_markeredgewidth(), _default(f"{prefix}.major.width")):
            sizes["tick_width_px"] = float(mark.get_markeredgewidth()) * px
        if not _same_number(mark.get_markersize(), _default(f"{prefix}.major.size")):
            sizes["tick_length_px"] = float(mark.get_markersize()) * px
    label = tick.label1
    if label.get_visible():
        default_size = _font_size_points(_default(f"{prefix}.labelsize"))
        if not _same_number(label.get_fontsize(), default_size):
            sizes["tick_label_font_size_px"] = float(label.get_fontsize()) * px
    gridline = tick.gridline
    if gridline.get_visible() and not _same_number(
        gridline.get_linewidth(), _default("grid.linewidth")
    ):
        sizes["grid_width_px"] = float(gridline.get_linewidth()) * px
    return sizes


def axis_tick_direction(ax: Any, name: str, source_id: str) -> Any:
    """GSP-SCENE-032 direction of the drawn ticks (``tick_params(direction=...)``).

    GSP has one direction for major and minor ticks; shown minor ticks pointing the
    other way are refused rather than redrawn.
    """
    from gsp.protocol import TickDirection

    from .semantic import SemanticImportError

    axis = ax.xaxis if name == "x" else ax.yaxis
    major = axis.get_major_ticks()
    direction = major[0].get_tickdir() if major else _default(f"{name}tick.direction")
    minor = [
        tick.get_tickdir()
        for tick in axis.get_minor_ticks(len(axis.get_minorticklocs()))
        if tick.tick1line.get_visible()
    ]
    if any(value != direction for value in minor):
        raise SemanticImportError(
            f"{source_id}: minor ticks pointing another way than major ticks are unsupported"
        )
    return TickDirection(direction)


def _spine_reasons(ax: Any, side: str) -> list[str]:
    spine = ax.spines[side]
    if not spine.get_visible():
        return []
    reasons = []
    if not _same_color(spine.get_edgecolor(), _default("axes.edgecolor")):
        reasons.append(f"{side} spine colour")
    if not _same_number(spine.get_linewidth(), _default("axes.linewidth")):
        reasons.append(f"{side} spine width")
    # GSP-SCENE-028 carries spine dashes with butt ends; the projecting spine
    # default folds into the pattern, round dash ends cannot.
    if spine.get_linestyle() not in ("-", "solid") and spine.get_capstyle() == "round":
        reasons.append(f"{side} spine style")
    position = spine.get_position()
    if position not in (("outward", 0.0), ("outward", 0)):
        reasons.append(f"{side} spine position")
    if spine._bounds is not None:  # noqa: SLF001 - set_bounds has no public getter.
        reasons.append(f"{side} spine bounds")
    return reasons


def axes_style_reasons(ax: Any) -> list[str]:
    """Axes styling the native theme cannot show; empty when the defaults apply."""
    reasons = []
    if ax.patch.get_visible() and not _same_color(
        ax.patch.get_facecolor(), _default("axes.facecolor")
    ):
        reasons.append("axes facecolor")
    if ax.axison:
        for name in ("x", "y"):
            reasons += _tick_reasons(ax, name)
        for side in ("bottom", "left"):
            reasons += _spine_reasons(ax, side)
    if not reasons:
        return []
    return [
        "styling differs from Matplotlib's defaults and the native theme cannot show it: "
        + ", ".join(reasons)
    ]
