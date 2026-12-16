"""Detach axes text and annotations into data anchors and display offsets."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TYPE_CHECKING

import numpy as np

from ._arrays import _frozen
from .artist_checks import _clip_reasons

if TYPE_CHECKING:
    from matplotlib.axes import Axes


_TEXT_ANCHOR_Y = {"baseline": "baseline", "top": "top", "center": "center", "bottom": "bottom"}
_OFFSET_UNITS = {
    "offset points": "points",
    "offset pixels": "pixels",
    "offset fontsize": "fontsize",
}
# Matplotlib's bundled generic families; anything else names a specific font.
_GENERIC_FONT_ROLES = {
    "DejaVuSans.ttf": "default",
    "DejaVuSerif.ttf": "serif",
    "DejaVuSansMono.ttf": "monospace",
}


def _stock_bar_label_centre(artist: Any, ax: Axes) -> tuple[float, float] | None:
    """DATA centre of a stock ``bar_label(label_type="center")`` bar, if unclipped.

    Matplotlib anchors such labels at the centre of the bar's visible window box
    through a callable ``xycoords``; for a bar inside the axes that is the
    rectangle's DATA centre. Any other callable coordinates stay refused.
    """
    from matplotlib.patches import Rectangle

    coords = artist.xycoords
    defaults: tuple[object, ...] = getattr(coords, "__defaults__", None) or ()
    if (
        not callable(coords)
        or getattr(coords, "__qualname__", "") != "Axes.bar_label.<locals>.<lambda>"
        or tuple(artist.xy) != (0.5, 0.5)
        or len(defaults) != 1
        or type(defaults[0]) is not Rectangle
        or defaults[0].axes is not ax
        or defaults[0].get_data_transform() is not ax.transData
    ):
        return None
    bar = defaults[0]
    box, axes_box = bar.get_window_extent(), ax.bbox
    # Adjacent stacks can end a few ULPs beyond an exact data limit after
    # the affine transform. Keep the refusal for genuinely clipped bars.
    eps = 16 * np.finfo(float).eps * max(1.0, *np.abs(axes_box.extents))
    if (
        box.x0 < axes_box.x0 - eps
        or box.x1 > axes_box.x1 + eps
        or box.y0 < axes_box.y0 - eps
        or box.y1 > axes_box.y1 + eps
    ):
        return None
    return (bar.get_x() + bar.get_width() / 2, bar.get_y() + bar.get_height() / 2)


def _text_transform(transform: Any, ax: Axes) -> tuple[str, tuple[float, float]] | None:
    """Keep the live anchor separate from a trailing display translation."""
    from matplotlib.transforms import Affine2D, CompositeGenericTransform, ScaledTranslation

    offset = (0.0, 0.0)
    if type(transform) is CompositeGenericTransform and transform is not ax.transData:
        base, shift = getattr(transform, "_a"), getattr(transform, "_b")
        if type(shift) is ScaledTranslation:
            # A translation relative to another axes or its limits would move
            # during navigation. Only the figure's physical scale is constant.
            if getattr(shift, "_scale_trans") is not ax.figure.dpi_scale_trans:
                return None
        elif type(shift) is not Affine2D:
            return None
        if any(
            callable(getattr(type(obj), name, None))
            for obj in (transform, shift)
            for name in vars(obj)
        ):
            return None
        matrix = shift.get_matrix()
        if not np.array_equal(matrix[:, :2], np.eye(3)[:, :2]) or matrix[2, 2] != 1:
            return None
        offset = (float(matrix[0, 2]), float(matrix[1, 2]))
        transform = base
    if transform is ax.transAxes:
        return "axes", offset
    if transform is ax.transData:
        return "data", offset
    return None


def _annotation_space(coords: Any, ax: Axes) -> str | None:
    """Only uniform coordinate pairs have a native TextVisual space."""
    if type(coords) is tuple and len(coords) == 2:
        x, y = coords
        if x is not y and not (type(x) is str and type(y) is str and x == y):
            return None
        coords = x
    if coords is ax.transAxes or (type(coords) is str and coords == "axes fraction"):
        return "axes"
    if coords is ax.transData or (type(coords) is str and coords == "data"):
        return "data"
    return None


def default_line_spacing(artist: Any) -> bool:
    """Matplotlib 3.10 has the setter but no public getter."""
    getter = getattr(artist, "get_linespacing", None)
    spacing = getter() if getter is not None else getattr(artist, "_linespacing", None)
    return spacing in ("normal", 1.2)


def _line_metrics(row: Any) -> tuple[str, float, float, float]:
    """Normalize Text._get_layout line records from Matplotlib 3.10 and 3.11."""
    if len(row) == 4:
        line, (width, _), dx, dy = row
    else:
        line, (width, _, _), (dx, dy) = row
    return line, width, dx, dy


def _text_item(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    """One plain axes Text or Annotation anchored in DATA or AXES.

    Multi-line text becomes one anchored string per line: Matplotlib's own layout
    gives each line's baseline offset and its multialignment point (left, centre or
    right of the line), which is kept as the native horizontal anchor.

    Text and annotations keep data or axes-fraction coordinates. Point, font-size and
    pixel offsets become display-plane pixel offsets. Crossing data labels keep rectangular
    plot clipping; unclipped text retains its display box for panel containment.
    """
    from pathlib import Path

    from matplotlib.colors import to_rgba
    from matplotlib.font_manager import findfont
    from matplotlib.patches import Rectangle
    from matplotlib.text import Annotation, Text

    renderer = getattr(ax.figure.canvas, "get_renderer")()
    string = str(artist.get_text())
    if not string:
        return [], {"invisible": True}
    reasons = []
    from gsp.protocol import TextMarkup

    from .mathtext import MathTextImportError, plain_display, source_text

    try:
        markup = source_text(artist, "text", string)[1]
    except MathTextImportError as error:
        reasons.append(str(error))
    else:
        # Matplotlib draws each plain line with \$ shown as $ (unless parse_math=False);
        # the emitted lines are detached copies, the artist keeps its string.
        drawn_plain = markup is TextMarkup.PLAIN and artist.get_parse_math()
    if "\r" in string:
        reasons.append("carriage return in text")
    from ._text_box import text_decoration

    found, decoration = text_decoration(artist, ax, renderer)
    reasons += found
    if artist.get_wrap():
        reasons.append("wrapped text")
    if artist.get_transform_rotates_text():
        reasons.append("transform-rotated text")
    rotation = float(artist.get_rotation()) % 360.0
    if artist.get_rotation_mode() not in ("default", "anchor", "xtick", "ytick"):
        reasons.append(f"rotation mode {artist.get_rotation_mode()!r}")
    if artist.get_verticalalignment() not in _TEXT_ANCHOR_Y:
        reasons.append(f"vertical alignment {artist.get_verticalalignment()!r}")
    if artist.get_horizontalalignment() not in ("left", "center", "right"):
        reasons.append(f"horizontal alignment {artist.get_horizontalalignment()!r}")
    props = artist.get_fontproperties()
    role = _GENERIC_FONT_ROLES.get(Path(findfont(props)).name)
    if role is None:
        reasons.append("font family other than Matplotlib's generic DejaVu families")
    if props.get_style() != "normal" or props.get_variant() != "normal":
        reasons.append("italic/oblique or small-caps text")
    if props.get_weight() not in ("normal", "regular", 400):
        reasons.append("non-normal font weight")
    rgba = to_rgba(artist.get_color(), artist.get_alpha())
    if rgba[3] != 1.0 and not (
        type(artist) is Text
        and artist.get_transform() is ax.transAxes
        and not reasons
        and markup is TextMarkup.PLAIN
        and 0 < rgba[3] < 1
    ):
        reasons.append("translucent text")
    offset = (0.0, 0.0)
    space = "data"
    if type(artist) is Annotation:
        bar = _stock_bar_label_centre(artist, ax)
        point_space = _annotation_space(artist.xycoords, ax)
        if point_space is not None:
            space = point_space
        elif bar is None:
            reasons.append(f"annotation point coordinates {artist.xycoords!r}")
        units = _OFFSET_UNITS.get(artist.anncoords) if isinstance(artist.anncoords, str) else None
        if units is None and _annotation_space(artist.anncoords, ax) != space:
            reasons.append(f"annotation text coordinates {artist.anncoords!r}")
        if reasons:
            return reasons, {}
        if not getattr(artist, "_check_xy")(renderer):
            return [], {"invisible": True}  # annotation_clip: Matplotlib paints nothing.
        if space == "axes":
            # Axes fraction: no unit conversion; the point is relative to the plot.
            point = (float(artist.xy[0]), float(artist.xy[1]))
            if units is None:
                point = (float(artist.xyann[0]), float(artist.xyann[1]))
        else:
            convert_x: Callable[[object], float] = ax.convert_xunits
            convert_y: Callable[[object], float] = ax.convert_yunits
            point = (convert_x(artist.xy[0]), convert_y(artist.xy[1]))
            if bar is not None:
                point = bar
            if units is None:
                point = (convert_x(artist.xyann[0]), convert_y(artist.xyann[1]))
        if units is not None:
            scale = 1.0 if units == "pixels" else ax.figure.dpi / 72.0
            if units == "fontsize":
                scale *= float(artist.get_fontsize())
            offset = (float(artist.xyann[0]) * scale, float(artist.xyann[1]) * scale)
    elif type(artist) is Text:
        placement = _text_transform(artist.get_transform(), ax)
        if placement is None:
            return [*reasons, "text coordinates other than data or axes (figure or blended)"], {}
        if reasons:
            return reasons, {}
        space, offset = placement
        point = artist.get_unitless_position()
    else:
        return [f"unsupported text artist type: {type(artist).__name__}"], {}
    position = np.asarray([point], dtype=np.float64)
    if not np.all(np.isfinite(position)) or not np.all(np.isfinite(offset)):
        return ["nonfinite text position"], {}
    box, axes_box = artist.get_window_extent(renderer), ax.bbox
    inside = axes_box.contains(box.x0, box.y0) and axes_box.contains(box.x1, box.y1)
    rectangular = ax.name == "rectilinear" and type(ax.patch) is Rectangle
    no_clip = artist.get_clip_box() is None and artist.get_clip_path() is None
    clipped = artist.get_clip_on() and not (no_clip and rectangular and space == "axes")
    if clipped and rectangular:
        # Stock Annotation has clip_on=True but no configured raster clip.
        # Plot clipping is harmless only while its full extent stays inside.
        if not (inside and no_clip):
            clip = _clip_reasons(artist, ax)
            if clip:
                return [f"clipped text: {reason}" for reason in clip], {}
    unclipped_box = None
    if not inside:
        if clipped:
            # DATA placement uses the plot scissor. AXES placement anchors to the
            # plot but uses the panel scissor, so it cannot clip crossing glyphs.
            if not rectangular or space != "data":
                return ["clipped text extends outside the axes rectangle"], {}
        else:
            # Check the full display extent against the panel after grid allocation.
            unclipped_box = (float(box.x0), float(box.y0), float(box.x1), float(box.y1))
    # Normalise the vertical alignment to the baseline: Matplotlib's own layout gives
    # each line's (left, baseline) display offset from the anchor, rotated with the
    # text. The native anchor is the line's multialignment point on that baseline, so
    # backends only need exact baseline anchors, not Matplotlib's box metrics.
    _, info, _ = artist._get_layout(renderer)
    theta = np.deg2rad(rotation)
    align = artist._get_multialignment()
    share = {"left": 0.0, "center": 0.5, "right": 1.0}.get(align)
    if share is None:
        return [f"multialignment {align!r}"], {}
    strings, offsets = [], []
    for row in info:
        line, width, line_dx, line_dy = _line_metrics(row)
        if not line.strip():
            continue  # Matplotlib paints nothing for a blank line; its spacing is kept.
        along = share * float(width)
        dx = float(line_dx) + np.cos(theta) * along
        dy = float(line_dy) + np.sin(theta) * along
        if len(info) == 1 and (not rotation or artist.get_rotation_mode() == "anchor"):
            # Single line aligned in its own frame: only the component across the
            # baseline is nonzero (up to rounding); dropping the rest keeps exact zeros.
            rise = -np.sin(theta) * dx + np.cos(theta) * dy
            dx, dy = -np.sin(theta) * rise, np.cos(theta) * rise
        strings.append(plain_display(line) if drawn_plain else line)
        offsets.append((offset[0] + dx, offset[1] + dy))
    if not strings:
        return [], {"invisible": True}
    if not np.all(np.isfinite(offsets)):
        return ["nonfinite text layout"], {}
    return [], {
        "positions": _frozen(np.repeat(position, len(strings), axis=0), np.float64),
        "text": {
            "strings": tuple(strings),
            "offsets_px": tuple((float(x), float(y)) for x, y in offsets),
            "rgba": tuple(float(v) for v in rgba),
            "size_px": float(artist.get_fontsize()) * ax.figure.dpi / 72.0,
            "anchor_x": align,
            "anchor_y": "baseline",
            "rotation_deg": rotation,
            "font_role": role,
            "markup": markup.value,
            "coordinate_space": space,
            "unclipped_box_px": unclipped_box,
            **decoration,
        },
    }
