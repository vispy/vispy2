"""Matplotlib colorbars as existing GSP color scales and colorbar guides.

Only a bounded, exactly representable subset is accepted: an outward-facing
single-panel colorbar for one opaque scatter (disc markers) or scalar image,
a stock named colormap that GSP also defines (``ColorMapId``) without custom
under/over/bad colours, a plain linear ``Normalize`` and finite unmasked
values. GSP's canonical LUT sampling (256 entries, ``floor(x * 256)``
clamped) is Matplotlib's own lookup; LUT bytes differ by at most one unit
from rounding. Everything else is refused: there is no prebaked colorbar
over resolved RGBA and no raster fallback.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .label_position import guide_label_position

# Children of a stock colorbar axes; anything else (lines, texts) is refused.
_COLORBAR_CHILD_TYPES = frozenset(
    {"LineCollection", "QuadMesh", "Spine", "_ColorbarSpine", "XAxis", "YAxis", "Text", "Rectangle"}
)


def colorbar_axes(fig: Any) -> dict[int, Any]:
    """Map ``id(colorbar.ax)`` to its Colorbar, found through public mappable links."""
    found = {}
    for ax in fig.axes:
        for artist in ax.get_children():
            colorbar = getattr(artist, "colorbar", None)
            if colorbar is not None and getattr(colorbar, "ax", None) is not None:
                found[id(colorbar.ax)] = colorbar
    return found


def colorbar_reasons(colorbar: Any) -> list[str]:
    """Reasons a colorbar is outside the supported guide subset."""
    from matplotlib.colorbar import Colorbar
    from matplotlib.ticker import NullLocator

    if type(colorbar) is not Colorbar:
        return ["custom colorbar type"]
    reasons = []
    cax = colorbar.ax
    axis = colorbar.long_axis
    side = colorbar.ticklocation
    vertical = colorbar.orientation == "vertical"
    short_axis = cax.xaxis if vertical else cax.yaxis
    if axis.get_ticks_position() != side or axis.get_label_position() != side:
        reasons.append("colorbar ticks and label must face the placement side")
    if axis.get_scale() != "linear":
        reasons.append("only linear Normalize colorbars are supported")
    if axis.get_inverted():
        reasons.append("inverted colorbars are unsupported")
    if colorbar.extend != "neither":
        reasons.append("colorbar extensions are unsupported")
    if colorbar.boundaries is not None or colorbar.values is not None:
        reasons.append("explicit colorbar boundaries/values are unsupported")
    if colorbar.drawedges or colorbar.lines:
        reasons.append("colorbar edges and added lines are unsupported")
    if colorbar.spacing != "uniform" or colorbar.alpha is not None:
        reasons.append("non-uniform or translucent colorbars are unsupported")
    if not cax.get_visible() or not isinstance(axis.get_minor_locator(), NullLocator):
        reasons.append("hidden colorbar or colorbar minor ticks are unsupported")
    if any(type(child).__name__ not in _COLORBAR_CHILD_TYPES for child in cax.get_children()):
        reasons.append("extra artists on the colorbar axes are unsupported")
    if cax.texts or cax.get_title() or short_axis.label.get_text():
        reasons.append("colorbar titles and texts are unsupported")
    if axis.get_offset_text().get_text():
        reasons.append("colorbar tick offsets/multipliers are unsupported")
    try:
        guide_label_position(axis)
    except ValueError as error:
        reasons.append(str(error))
    if axis.label.get_text() and not axis.label.get_visible():
        reasons.append("hidden colorbar labels are unsupported")
    reasons += _readings(colorbar)[0]
    mappable = colorbar.mappable
    parent = getattr(mappable, "axes", None)
    if parent is None or parent.figure is not cax.figure:
        return [*reasons, "colorbar mappable is not in a figure axes"]
    # Matplotlib records the axes that donated space only for automatic placement.
    # Geometry alone cannot distinguish adjacent hosts or a shared row/column.
    info = getattr(cax, "_colorbar_info", None)
    if info is not None:
        if len(info["parents"]) != 1:
            reasons.append("shared colorbars are unsupported")
        elif info["parents"][0] is not parent:
            reasons.append("colorbar host differs from its mappable's axes")
    box, host = cax.get_position(), parent.get_position()
    outside = {
        "left": box.x1 <= host.x0,
        "right": box.x0 >= host.x1,
        "bottom": box.y1 <= host.y0,
        "top": box.y0 >= host.y1,
    }
    if not outside.get(side, False):
        reasons.append("colorbar is not outside its axes on the tick side")
    # A fixed-aspect image may occupy only part of its allocated subplot.
    if info is not None:
        host = parent.get_position(original=True)
    lo, hi = box.intervaly if vertical else box.intervalx
    start, end = host.intervaly if vertical else host.intervalx
    tolerance = 0.01 * (end - start)
    if lo < start - tolerance or hi > end + tolerance:
        # The native colorbar guide belongs to its mappable's panel; a colorbar axes
        # spanning other panels (a shared, hand-placed cax) would shrink silently.
        reasons.append("colorbar axes extends beyond its mappable's axes (shared colorbar)")
    return reasons


def scale_reasons(artist: Any) -> tuple[list[str], tuple[str, float, float] | None]:
    """Return refusal reasons or ``(colormap id, vmin, vmax)`` for a colorbar mappable."""
    import matplotlib
    from matplotlib.colors import Normalize
    from gsp.protocol import ColorMapId

    reasons = []
    cmap, norm = artist.get_cmap(), artist.norm
    names = {member.value for member in ColorMapId}
    name = getattr(cmap, "name", None)
    # Colormap equality compares the LUT including under/over/bad entries.
    if name not in names or cmap.N != 256 or cmap != matplotlib.colormaps[name]:
        reasons.append(f"colorbar colormap must be one of {sorted(names)} without custom extremes")
    if type(norm) is not Normalize:
        reasons.append("only linear Normalize colorbars are supported")
    vmin, vmax = norm.vmin, norm.vmax
    if vmin is None or vmax is None or not np.isfinite([vmin, vmax]).all() or vmin >= vmax:
        reasons.append("colour limits must be finite with vmin < vmax")
    if artist.get_alpha() is not None:
        reasons.append("translucent colour-mapped artists are unsupported")
    if reasons:
        return reasons, None
    return [], (str(name), float(vmin), float(vmax))


def scalar_values(artist: Any, count: int | None) -> tuple[list[str], Any]:
    """Finite, unmasked scalar values (missingness has no GSP encoding here)."""
    data = artist.get_array()
    if data is None:
        return ["colour-mapped artist has no scalar values"], None
    if np.ma.is_masked(data):
        return ["masked colour-mapped values are unsupported"], None
    values = np.asarray(np.ma.getdata(data), dtype=np.float64)
    if not np.all(np.isfinite(values)):
        return ["nonfinite colour-mapped values are unsupported"], None
    if count is not None:
        if values.ndim != 1 or len(values) != count:
            return ["scalar colour count must equal the point count"], None
    elif values.ndim != 2:
        return ["colour-scaled images must be 2D scalar arrays"], None
    return [], values


def colorbar_record(colorbar: Any) -> dict[str, Any]:
    """Ticks inside the colour range with Matplotlib's own labels, plus the axis label.

    Labels are the strings Matplotlib draws (plain readings normalize ``\\$``); the source
    artists are not changed.
    """
    vmin, vmax = colorbar.norm.vmin, colorbar.norm.vmax
    axis = colorbar.long_axis
    locations = axis.get_majorticklocs()
    _, labels, label, markup = _readings(colorbar)
    span = vmax - vmin
    pairs = [
        (float(t), text)
        for t, text in zip(locations, labels, strict=True)
        if vmin - 1e-9 * span <= t <= vmax + 1e-9 * span
    ]
    return {
        "orientation": colorbar.orientation,
        "placement": colorbar.ticklocation,
        "ticks": tuple(t for t, _ in pairs),
        "tick_labels": tuple(text for _, text in pairs),
        "label": label,
        "label_position": guide_label_position(axis),
        "label_markup": markup,
    }


def _readings(colorbar: Any) -> tuple[list[str], list[str], str, Any]:
    """Refusals, drawn tick labels, label display string and GSP label markup (M5).

    The label takes MATHTEXT as Matplotlib reads it; tick labels stay on the plain path.
    A refused reading falls back to the source strings, which the refusal keeps unused.
    """
    from gsp.protocol import TextMarkup

    from .mathtext import MathTextImportError, plain_tick_label, source_text

    axis = colorbar.long_axis
    artists = axis.get_majorticklabels()
    try:
        ticks = [plain_tick_label(label, "colorbar tick label") for label in artists]
        label, markup = source_text(axis.label, "colorbar label", axis.label.get_text())
        return [], ticks, label, markup
    except MathTextImportError as error:
        raw = [label.get_text() for label in artists]
        return [str(error)], raw, axis.label.get_text(), TextMarkup.PLAIN
