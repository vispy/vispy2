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

    # Matplotlib's stubs enumerate literal rc keys. Guide keys are built per axis.
    return getattr(matplotlib.rcParamsDefault, "__getitem__")(key)


def _same_color(a: Any, b: Any) -> bool:
    from matplotlib.colors import to_rgba

    return bool(np.allclose(to_rgba(a), to_rgba(b), atol=_COLOR_TOLERANCE))


def _same_number(a: Any, b: Any) -> bool:
    return bool(np.isclose(float(a), float(b), rtol=1e-6, atol=1e-6))


def figure_style_reasons(figure: Any) -> list[str]:
    """Figure-level styling the native theme cannot show."""
    if figure.patch.get_visible() and figure_background_rgba(figure)[3] != 1.0:
        return ["translucent figure facecolor is unsupported (GSP backgrounds are opaque)"]
    return []


def figure_background_rgba(figure: Any) -> tuple[float, float, float, float]:
    """GSP-SCENE-033 background: the figure face Matplotlib saves, white when hidden.

    An explicit ``savefig.facecolor`` (the grayscale style sets white over a grey figure
    face) replaces the figure face in the saved picture, as in the gallery images.
    """
    import matplotlib
    from matplotlib.colors import to_rgba

    if not figure.patch.get_visible():
        return (1.0, 1.0, 1.0, 1.0)
    saved = matplotlib.rcParams["savefig.facecolor"]
    if not (isinstance(saved, str) and saved in ("auto", "none")):
        return tuple(float(v) for v in to_rgba(saved))  # type: ignore[return-value]
    return tuple(float(v) for v in to_rgba(figure.patch.get_facecolor()))  # type: ignore[return-value]


def axes_face_rgba(ax: Any, background: tuple[float, ...]) -> tuple[float, ...] | None:
    """Opaque plot-area colour Matplotlib shows over ``background``, or None when equal.

    A translucent axes face is composited over the figure face here, so the NDC fill
    that carries it is opaque and shows exactly Matplotlib's colour.
    """
    from matplotlib.colors import to_rgba

    # Axes.draw paints its patch only with the axis on and the frame on.
    if not (ax.patch.get_visible() and ax.axison and ax.get_frame_on()):
        return None
    face = np.asarray(to_rgba(ax.patch.get_facecolor()), dtype=np.float64)
    shown = face[3] * face[:3] + (1.0 - face[3]) * np.asarray(background[:3], dtype=np.float64)
    if np.allclose(shown, background[:3], atol=_COLOR_TOLERANCE):
        return None
    return (*(float(v) for v in shown), 1.0)


def default_font_points(key: str) -> float:
    """Matplotlib's built-in default size of ``key`` in points.

    A relative default ('medium', 'large', ...) scales the built-in ``font.size``, not
    the current one, so a style sheet or rc change to ``font.size`` counts as explicit.
    """
    import matplotlib
    from matplotlib.font_manager import font_scalings

    value = _default(key)
    if isinstance(value, str):
        base = float(matplotlib.rcParamsDefault["font.size"])
        return base * float(font_scalings[value]) if value in font_scalings else float(value)
    return float(value)


def _shown_mark(tick: Any) -> Any:
    """The tick mark Matplotlib draws: bottom/left, else top/right (tick_top/tick_right)."""
    return (
        tick.tick2line
        if tick.tick2line.get_visible() and not tick.tick1line.get_visible()
        else tick.tick1line
    )


def _shown_label(tick: Any) -> Any:
    """The tick label Matplotlib draws: bottom/left, else top/right (tick_top/tick_right)."""
    return (
        tick.label2 if tick.label2.get_visible() and not tick.label1.get_visible() else tick.label1
    )


def _tick_reasons(ax: Any, name: str) -> list[str]:
    axis = ax.xaxis if name == "x" else ax.yaxis
    if not axis.get_visible():
        return []
    ticks = axis.get_major_ticks()
    if not ticks:
        return []
    tick = ticks[0]
    reasons = []
    # Tick mark colours (GSP-SCENE-035) and tick label colours (GSP-SCENE-036) are
    # carried as guide style (axis_style_sizes).
    label = _shown_label(tick)
    if label.get_visible():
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
        # Grid colour and alpha are carried as GSP-SCENE-035 style (axis_style_sizes).
    return reasons


def _rgba(color: Any, alpha: float | None = None) -> tuple[float, float, float, float]:
    from matplotlib.colors import to_rgba

    return tuple(float(c) for c in to_rgba(color, alpha))  # type: ignore[return-value]


def _default_tick_label_color(prefix: str) -> Any:
    color = _default(f"{prefix}.labelcolor")
    return _default(f"{prefix}.color") if color == "inherit" else color


def axis_label_rgba(label: Any) -> tuple[float, float, float, float] | None:
    """GSP-SCENE-036 axis label colour, or None for Matplotlib's default."""
    if not label.get_visible() or not label.get_text():
        return None
    color = _default("axes.labelcolor")
    if _same_color(label.get_color(), _default("text.color") if color == "inherit" else color):
        return None
    return _rgba(label.get_color())


def title_rgba(title: Any) -> tuple[float, float, float, float] | None:
    """GSP-SCENE-036 axes title colour, or None for Matplotlib's default."""
    color = _default("axes.titlecolor")
    if _same_color(title.get_color(), _default("text.color") if color == "auto" else color):
        return None
    return _rgba(title.get_color())


def axis_style_sizes(ax: Any, name: str, dpi: float, *, spine: str | None = None) -> dict[str, Any]:
    """``AxisGuideStyle`` fields for non-default tick, minor tick, grid and spine styling.

    Matplotlib defaults map to the native theme; an explicit size the source sets
    (``tick_params``, rcParams, style sheets) is carried in px (points x dpi / 72), and
    an explicit tick mark, grid (with its alpha) or bottom/left spine colour as straight
    RGBA (GSP-SCENE-035). Minor tick styling is read only from minor ticks Matplotlib
    draws.
    """
    axis = ax.xaxis if name == "x" else ax.yaxis
    px = float(dpi) / 72.0
    sizes: dict[str, Any] = {}
    drawn = ax.spines[spine or ("bottom" if name == "x" else "left")]
    if drawn.get_visible():
        if not _same_color(drawn.get_edgecolor(), _default("axes.edgecolor")):
            sizes["spine_rgba"] = _rgba(drawn.get_edgecolor())
        if not _same_number(drawn.get_linewidth(), _default("axes.linewidth")):
            sizes["spine_width_px"] = float(drawn.get_linewidth()) * px
    ticks = axis.get_major_ticks() if axis.get_visible() else []
    if not ticks:
        return sizes
    tick, prefix = ticks[0], f"{name}tick"
    mark = _shown_mark(tick)
    if mark.get_visible():
        if not _same_number(mark.get_markeredgewidth(), _default(f"{prefix}.major.width")):
            sizes["tick_width_px"] = float(mark.get_markeredgewidth()) * px
        if not _same_number(mark.get_markersize(), _default(f"{prefix}.major.size")):
            sizes["tick_length_px"] = float(mark.get_markersize()) * px
        if not _same_color(mark.get_color(), _default(f"{prefix}.color")):
            sizes["tick_rgba"] = _rgba(mark.get_color())
    minor_locs = axis.get_minorticklocs()
    minor = [t for t in axis.get_minor_ticks(len(minor_locs)) if _shown_mark(t).get_visible()]
    if len(minor_locs) and minor:
        mark = _shown_mark(minor[0])
        if not _same_number(mark.get_markeredgewidth(), _default(f"{prefix}.minor.width")):
            sizes["minor_tick_width_px"] = float(mark.get_markeredgewidth()) * px
        if not _same_number(mark.get_markersize(), _default(f"{prefix}.minor.size")):
            sizes["minor_tick_length_px"] = float(mark.get_markersize()) * px
        if not _same_color(mark.get_color(), _default(f"{prefix}.color")):
            sizes["minor_tick_rgba"] = _rgba(mark.get_color())
    label = _shown_label(tick)
    if label.get_visible():
        default_size = default_font_points(f"{prefix}.labelsize")
        if not _same_number(label.get_fontsize(), default_size):
            sizes["tick_label_font_size_px"] = float(label.get_fontsize()) * px
        # Native labels inherit the tick colour unless explicitly set.
        if "tick_rgba" in sizes or not _same_color(
            label.get_color(), _default_tick_label_color(prefix)
        ):
            sizes["tick_label_rgba"] = _rgba(label.get_color())
    gridline = tick.gridline
    if gridline.get_visible():
        if not _same_number(gridline.get_linewidth(), _default("grid.linewidth")):
            sizes["grid_width_px"] = float(gridline.get_linewidth()) * px
        alpha = gridline.get_alpha()
        default_alpha = float(_default("grid.alpha"))
        if not (
            _same_color(gridline.get_color(), _default("grid.color"))
            and _same_number(default_alpha if alpha is None else alpha, default_alpha)
        ):
            sizes["grid_rgba"] = _rgba(gridline.get_color(), alpha)
    return sizes


def axis_tick_direction(ax: Any, name: str, source_id: str) -> Any:
    """GSP-SCENE-032 direction of the drawn ticks (``tick_params(direction=...)``).

    GSP has one direction for major and minor ticks; shown minor ticks pointing the
    other way are refused rather than redrawn.
    """
    from gsp.protocol import TickDirection

    from .diagnostics import SemanticImportError

    axis = ax.xaxis if name == "x" else ax.yaxis
    major = axis.get_major_ticks()
    direction = major[0].get_tickdir() if major else _default(f"{name}tick.direction")
    minor = [
        tick.get_tickdir()
        for tick in axis.get_minor_ticks(len(axis.get_minorticklocs()))
        if _shown_mark(tick).get_visible()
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
    # Spine colour and width are carried as GSP-SCENE-035 style (axis_style_sizes).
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
