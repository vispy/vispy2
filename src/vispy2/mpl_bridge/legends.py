"""Matplotlib axes legends as GSP ``guide.legend.v1`` legend guides.

Only the stock axes legend is accepted: one of the ten named locations
(``"best"`` is resolved from the drawn position), one or more columns
(GSP-SCENE-027), plain multiline labels and single-line title, and entries whose
handles are solid lines (with an optional exactly matched marker), filled
patches or scatter markers. Every entry must trace back to plotted artists of
the same axes, so the guide can name the visuals it describes. Sizes are read
from the legend Matplotlib drew and converted to canvas pixels at the figure
DPI. Everything else is refused with a reason; nothing is rasterized.

``bbox_to_anchor`` accepts points and rectangles in axes fractions. A legend that leaves the
axes box also needs a margin the native layout keeps (see ``_margin_reasons``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from gsp.protocol import LegendGuide

import numpy as np

# Matplotlib location codes, in the order its "best" search tries them.
_LOCATIONS = {
    1: "upper-right",
    2: "upper-left",
    3: "lower-left",
    4: "lower-right",
    5: "right",
    6: "center-left",
    7: "center-right",
    8: "lower-center",
    9: "upper-center",
    10: "center",
}
_FRACTIONS = {  # (x from left, y from top) of the box inside the padded axes box
    1: (1.0, 0.0),
    2: (0.0, 0.0),
    3: (0.0, 1.0),
    4: (1.0, 1.0),
    5: (1.0, 0.5),
    6: (0.0, 0.5),
    7: (1.0, 0.5),
    8: (0.5, 1.0),
    9: (0.5, 0.0),
    10: (0.5, 0.5),
}
_MATCH_TOLERANCE_PX = 0.5
_CAPS = {"projecting": "square", "butt": "butt", "round": "round"}


def legend_record(
    legend: Any, ax: Any, fig: Any, artist_ids: dict[int, str]
) -> tuple[list[str], dict[str, Any] | None]:
    """Return refusal reasons, or a detached legend record for ``guide.legend.v1``.

    ``artist_ids`` maps ``id(child)`` of the axes children to snapshot artist ids.
    The figure must already be drawn so the legend layout and "best" location exist.
    """
    from matplotlib.legend import Legend
    from matplotlib.container import ErrorbarContainer
    from matplotlib.legend_handler import HandlerErrorbar

    if legend is None or not legend.get_visible():
        return [], None
    if type(legend) is not Legend:
        return [f"legend subclass {type(legend).__name__} is unsupported"], None
    reasons: list[str] = []
    px = float(fig.dpi) / 72.0
    location = _location(legend, ax, px, reasons)
    anchor = _anchor(legend, ax, fig, location, reasons)
    if getattr(legend, "_mode") is not None:
        reasons.append("legend mode='expand' is unsupported")
    if legend.shadow and (
        getattr(legend, "_shadow_props", None) != {"ox": 2, "oy": -2}
        or not legend.get_frame_on()
        or not legend.get_frame().get_visible()
    ):
        reasons.append("custom or frameless legend shadows are unsupported")
    if not _marker_first(legend):
        reasons.append("legend markerfirst=False is unsupported")
    if getattr(legend, "_outside_loc", None):
        reasons.append("legend 'outside' locations are unsupported")
    if getattr(legend, "_alignment") != "center":
        reasons.append("legend title alignment other than center is unsupported")
    if legend.get_draggable():
        reasons.append("draggable legends are unsupported")

    texts = legend.get_texts()
    labels = [_plain(text, "legend label", reasons) for text in texts]
    # Source labels trace entries to artists; the drawn (display) copies go to GSP.
    readings = [_reading(text, "legend label", reasons) for text in texts]
    colors = [_rgba_key(text.get_color(), text.get_alpha()) for text in texts]
    title_rgba = None
    title_text = legend.get_title()
    title = title_text.get_text() if title_text.get_visible() else ""
    title, title_markup = _reading(title_text, "legend title", reasons) if title else ("", "plain")
    if title:
        _plain(title_text, "legend title", reasons)
        title_rgba = _rgba_key(title_text.get_color(), title_text.get_alpha())
    font_px = float(getattr(legend, "_fontsize")) * px
    if any(abs(float(text.get_fontsize()) * px - font_px) > 1e-6 for text in texts):
        reasons.append("legend labels must share the legend font size")

    handles, source_labels = ax.get_legend_handles_labels()
    traced = source_labels == labels and len(handles) == len(legend.legend_handles)
    if not traced and len(legend.legend_handles) != len(labels):
        reasons.append("legend entries do not trace back to this axes' labelled artists")
        return reasons, None
    entries = []
    box_artists = _handle_box_artists(legend)
    for index, (label, drawn) in enumerate(zip(labels, legend.legend_handles, strict=True)):
        if traced:
            linked = _linked_artist_ids(handles[index], artist_ids)
            if not linked:
                reasons.append(f"legend entry {label!r} does not name a plotted artist")
                continue
        else:
            # Explicit handles (proxy artists): the drawn handle is the whole entry,
            # with no link to plotted visuals (guide.legend.v1 allows unlinked rows).
            linked = []
        # legend_handles keeps only the first artist a handler made. Tuple, compound and
        # custom handlers draw more into the same box; importing the first alone would
        # silently drop the rest of what the legend shows.
        siblings = [
            artist
            for artist in box_artists.get(id(drawn), ())
            if artist is not drawn and artist.get_visible()
        ]
        if (
            traced
            and type(handles[index]) is ErrorbarContainer
            and type(legend.get_legend_handler(legend.get_legend_handler_map(), handles[index]))
            is HandlerErrorbar
            and len(box_artists.get(id(drawn), ())) >= 3
        ):
            handle = _errorbar_sample(
                box_artists[id(drawn)],
                px,
                legend.handlelength * font_px / px,
                f"legend entry {label!r}",
                reasons,
            )
        elif siblings:
            reasons.append(
                f"legend entry {label!r}: handle drawn as {len(siblings) + 1} artists "
                "(tuple, compound or custom legend handler) is unsupported"
            )
            continue
        else:
            handle = _handle(drawn, px, label, reasons)
        if handle is not None:
            entries.append(
                {
                    "label": readings[index][0],
                    "markup": readings[index][1],
                    "handle": handle,
                    "artist_ids": tuple(linked),
                    "text_rgba": _override(colors[index], colors[0]),
                }
            )
    if not labels:
        # Entries that were refused already carry their own reasons.
        reasons.append("legend has no entries")
    frame = _frame(legend, font_px, px, reasons)
    if reasons:
        return reasons, None
    title_px = float(title_text.get_fontsize()) * px
    return [], {
        "location": location,
        "anchor": anchor,
        "title": title or None,
        "title_markup": title_markup,
        "text_rgba": colors[0],  # Shared default; texts that differ carry their own.
        "title_rgba": _override(title_rgba, colors[0]),
        "entries": tuple(entries),
        "frame": frame,
        "layout": {
            "font_size_px": font_px,
            "title_font_size_px": title_px,
            "border_pad_px": legend.borderpad * font_px,
            "label_spacing_px": legend.labelspacing * font_px,
            "handle_length_px": legend.handlelength * font_px,
            "handle_height_px": legend.handleheight * font_px,
            "handle_text_pad_px": legend.handletextpad * font_px,
            "border_axes_pad_px": legend.borderaxespad * font_px,
            "columns": int(getattr(legend, "_ncols")),
            "column_spacing_px": legend.columnspacing * font_px,
        },
    }


def _marker_first(legend: Any) -> bool:
    """Return whether every drawn row puts its handle box before its label."""
    from matplotlib.offsetbox import DrawingArea, HPacker

    rows = [
        row for column in legend._legend_handle_box.get_children() for row in column.get_children()
    ]
    return all(
        isinstance(row, HPacker) and isinstance(row.get_children()[0], DrawingArea) for row in rows
    )


def _handle_box_artists(legend: Any) -> dict[int, list[Any]]:
    """Map each artist drawn in a legend handle box to every artist in that box."""
    from matplotlib.offsetbox import DrawingArea

    boxes: dict[int, list[Any]] = {}
    for column in legend._legend_handle_box.get_children():
        for row in column.get_children():
            children = row.get_children()
            if not children or not isinstance(children[0], DrawingArea):
                continue  # _marker_first already refuses rows without a leading handle box
            artists = list(children[0].get_children())
            for artist in artists:
                boxes[id(artist)] = artists
    return boxes


def _anchor(
    legend: Any, ax: Any, fig: Any, location: str | None, reasons: list[str]
) -> tuple[float, float] | None:
    """Return the ``bbox_to_anchor`` point as plot fractions, y from the top."""
    from matplotlib.transforms import BboxTransformTo, TransformedBbox

    bbox = getattr(legend, "_bbox_to_anchor")
    if bbox is None:
        return None
    if ax.name == "3d":
        reasons.append("legend bbox_to_anchor on 3D axes is unsupported")
        return None
    transform = getattr(bbox, "_transform", None)
    if (
        type(bbox) is not TransformedBbox
        or type(transform) is not BboxTransformTo
        or getattr(transform, "_boxout") is not ax.bbox
    ):
        reasons.append("legend bbox_to_anchor outside axes fractions is unsupported")
        return None
    x, y, width, height = (float(v) for v in getattr(bbox, "_bbox").bounds)
    if width < 0 or height < 0:
        reasons.append("legend bbox_to_anchor has negative width or height")
        return None
    if width or height:
        # Without mode='expand', a named location uses exactly one point of
        # its anchor rectangle. The same border padding applies about that point.
        if location is None:
            return None
        fx, fy = next(_FRACTIONS[k] for k, v in _LOCATIONS.items() if v == location)
        x += fx * width
        y += (1.0 - fy) * height
    if not np.isfinite((x, y)).all():
        reasons.append("legend bbox_to_anchor must be finite")
        return None
    reasons += _margin_reasons(legend, ax, fig)
    return x, 1.0 - y


def _margin_reasons(legend: Any, ax: Any, fig: Any) -> list[str]:
    """Check that the native layout keeps every margin the drawn legend extends into.

    Margins used by decorations on a single 2D axes become lower bounds of the native
    plot margins (GSP-VIEW-012). Others shrink to the measured guide text, so a legend
    placed there could be cut or cover another panel.
    """
    from .panel_layout import _script_set_margins, _SourceGrid

    box, tol = legend.get_window_extent(), _MATCH_TOLERANCE_PX

    def crossed(outer: Any) -> list[str]:
        sides = {
            "left": box.x0 < outer.x0 - tol,
            "right": box.x1 > outer.x1 + tol,
            "top": box.y1 > outer.y1 + tol,
            "bottom": box.y0 < outer.y0 - tol,
        }
        return [side for side, used in sides.items() if used]

    outside = crossed(ax.bbox)
    if not outside:
        return []
    where = "legend bbox_to_anchor outside the axes"
    if crossed(fig.bbox):
        return [f"{where} extends past the figure edge"]
    if len(fig.axes) != 1 or ax.name != "rectilinear":
        return [f"{where} requires a figure with one 2D axes"]
    if ax.get_aspect() != "auto" or ax.get_box_aspect() is not None:
        return [f"{where} requires an automatic aspect"]
    x0, y0, x1, y1 = (float(v) for v in ax.get_position().extents)
    grid = _SourceGrid(((x0, x1),), ((1.0 - y1, 1.0 - y0),), {})
    margins = _script_set_margins(fig, grid)
    lost = [side for side in outside if margins is None or not getattr(margins, side) > 0.0]
    if lost:
        return [f"{where} requires an explicit {' and '.join(lost)} margin (subplots_adjust)"]
    return []


def _location(legend: Any, ax: Any, px: float, reasons: list[str]) -> str | None:
    """Return the named location, resolving "best" from the drawn frame."""
    loc = legend._loc
    if not isinstance(loc, int) or loc not in (0, *_LOCATIONS):
        reasons.append("legend loc given as coordinates is unsupported")
        return None
    if loc:
        return _LOCATIONS[loc]
    # Matplotlib already chose a location when it drew; find which named one it was.
    box = legend.get_window_extent()
    pad = legend.borderaxespad * float(getattr(legend, "_fontsize")) * px
    parent = legend.get_bbox_to_anchor()
    for code in _LOCATIONS:
        fx, fy = _FRACTIONS[code]
        x0 = parent.x0 + pad + fx * (parent.width - 2 * pad - box.width)
        y1 = parent.y1 - pad - fy * (parent.height - 2 * pad - box.height)
        if abs(x0 - box.x0) <= _MATCH_TOLERANCE_PX and abs(y1 - box.y1) <= _MATCH_TOLERANCE_PX:
            return _LOCATIONS[code]
    reasons.append("legend loc='best' did not resolve to a named location")
    return None


def _plain(text: Any, what: str, reasons: list[str]) -> str:
    value: str = text.get_text()
    if "\r" in value or ("\n" in value and what != "legend label"):
        reasons.append(f"multi-line {what} is unsupported")
    elif "\n" in value:
        if any(not line.strip() for line in value.split("\n")):
            reasons.append(f"blank lines in {what} are unsupported")
        if text._get_multialignment() != "left" or text._linespacing not in ("normal", 1.2):
            reasons.append(f"custom multi-line {what} alignment or spacing is unsupported")
    if text.get_rotation() != 0:
        reasons.append(f"rotated {what} is unsupported")
    return value


def _reading(text: Any, what: str, reasons: list[str]) -> tuple[str, str]:
    """Display string and GSP markup value of a legend text as Matplotlib draws it (M5)."""
    from .mathtext import MathTextImportError, source_text

    try:
        display, markup = source_text(text, what)
        return display, markup.value
    except MathTextImportError as error:
        reasons.append(str(error))
        return str(text.get_text()), "plain"


def _solid(style: Any) -> bool:
    if style in ("solid", "-"):
        return True
    return isinstance(style, tuple) and len(style) == 2 and style[1] is None


def _rgba_key(color: Any, alpha: Any) -> tuple[float, ...]:
    from matplotlib.colors import to_rgba

    return tuple(float(c) for c in to_rgba(color, alpha))


def _override(
    rgba: tuple[float, ...] | None, default: tuple[float, ...]
) -> tuple[float, ...] | None:
    """Return ``rgba`` only where it differs from the legend's shared text colour."""
    return None if rgba == default else rgba


def _linked_artist_ids(source: Any, artist_ids: dict[int, str]) -> list[str]:
    from matplotlib.container import BarContainer, Container, ErrorbarContainer

    members: list[Any]
    if isinstance(source, BarContainer):
        members = list(source.patches)
    elif type(source) is ErrorbarContainer:
        members = list(source.get_children())
    elif isinstance(source, Container):
        return []  # other containers have no supported handle yet
    else:
        members = [source]
    linked = [artist_ids.get(id(member)) for member in members]
    if any(item is None for item in linked):
        return []
    return [item for item in linked if item is not None]


def _errorbar_sample(
    artists: list[Any], px: float, width: float, where: str, reasons: list[str]
) -> dict[str, Any] | None:
    """Read the actual stock HandlerErrorbar sample, in DrawingArea points."""
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D

    line, symbol = artists[-2:]
    if (
        type(line) is not Line2D
        or type(symbol) is not Line2D
        or any(a.get_path_effects() for a in artists)
    ):
        reasons.append(f"{where}: unsupported error bar sample artists")
        return None
    xy = np.asarray(line.get_xydata())
    if xy.shape != (2, 2) or not np.allclose(xy[:, 0], [0, width]) or xy[0, 1] != xy[1, 1]:
        reasons.append(f"{where}: expected one centred error bar sample")
        return None
    center = xy.mean(axis=0)
    strokes = []
    for part in artists[:-2]:
        if not part.get_visible():
            continue
        if type(part) is LineCollection:
            segments = part.get_segments()
            widths = np.atleast_1d(part.get_linewidth())
            colors = np.asarray(part.get_colors())
            styles = getattr(part, "get_linestyles")()
            if (
                len(segments) != 1
                or segments[0].shape != (2, 2)
                or len(colors) != 1
                or len(widths) != 1
                or any(pattern is not None for _, pattern in styles)
            ):
                reasons.append(f"{where}: only a single solid error interval is supported")
                return None
            ends = segments[0]
            rgba = tuple(float(c) for c in colors[0])
            thickness = float(widths[0])
            cap = _CAPS[part.get_capstyle() or "butt"]
        elif (
            type(part) is Line2D
            and part.get_marker() in ("|", "_")
            and len(np.asarray(part.get_xydata())) == 1
        ):
            half = float(part.get_markersize()) / 2
            vec = np.array([half, 0] if part.get_marker() == "_" else [0, half])
            ends = np.asarray(part.get_xydata())[0] + np.stack([-vec, vec])
            rgba = _rgba_key(part.get_markeredgecolor(), part.get_alpha())
            thickness = float(part.get_markeredgewidth())
            cap = "butt"
        else:
            reasons.append(f"{where}: unsupported error bar decoration")
            return None
        if thickness > 0 and rgba[3] > 0 and not np.array_equal(ends[0], ends[1]):
            start, end = (ends - center) * px
            strokes.append(
                (tuple(map(float, start)), tuple(map(float, end)), thickness * px, rgba, cap)
            )
    handle: dict[str, Any] = {"kind": "line", "rgba": (0.0,) * 4, "width_px": 0.0, "cap": "butt"}
    if (
        line.get_visible()
        and line.get_linestyle() not in ("None", "none", " ", "")
        and line.get_linewidth() > 0
    ):
        data = _line_handle(line, px, where, reasons)
        if data is None:
            return None
        handle.update(data)
    if symbol.get_visible():
        marker = _marker(symbol, px, where, reasons)
        if marker == "refused":
            return None
        handle["marker"] = marker
    if not strokes and not handle["width_px"] and not handle.get("marker"):
        reasons.append(f"{where}: empty error bar sample")
        return None
    handle["strokes"] = tuple(strokes)
    return handle


def _handle(drawn: Any, px: float, label: str, reasons: list[str]) -> dict[str, Any] | None:
    from matplotlib.collections import PathCollection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    where = f"legend entry {label!r}"
    if drawn.get_path_effects():
        reasons.append(f"{where}: path effects are unsupported")
        return None
    if type(drawn) is Rectangle:
        return _patch_handle(drawn, px, where, reasons)
    if type(drawn) is Line2D:
        return _line_handle(drawn, px, where, reasons)
    if type(drawn) is PathCollection:
        return _scatter_handle(drawn, px, where, reasons)
    reasons.append(f"{where}: {type(drawn).__name__} handles are unsupported")
    return None


def _patch_handle(drawn: Any, px: float, where: str, reasons: list[str]) -> dict[str, Any] | None:
    if drawn.get_hatch():
        reasons.append(f"{where}: hatched patches are unsupported")
        return None
    face = tuple(float(c) for c in drawn.get_facecolor()) if drawn.get_fill() else (0.0,) * 4
    edge = tuple(float(c) for c in drawn.get_edgecolor())
    width = float(drawn.get_linewidth()) * px
    if width > 0 and edge[3] > 0 and not _solid(drawn.get_linestyle()):
        reasons.append(f"{where}: dashed patch edges are unsupported")
        return None
    return {
        "kind": "patch",
        "rgba": face,
        "edge_rgba": edge if width > 0 else (0.0,) * 4,
        "edge_width_px": width if edge[3] > 0 else 0.0,
    }


def _line_handle(drawn: Any, px: float, where: str, reasons: list[str]) -> dict[str, Any] | None:
    from matplotlib.colors import to_rgba

    from . import dashes

    style = drawn.get_linestyle()
    stroked = style not in ("None", "none", " ", "")
    dash = None
    if stroked:
        # GSP-VIS-022: the handle repeats the line's resolved dash from its left end.
        found, resolved_dash = dashes.resolve(*drawn._dash_pattern)  # noqa: SLF001 - resolved pattern
        if found:
            reasons += [f"{where}: {reason}" for reason in found]
            return None
        if resolved_dash is not None and drawn.get_gapcolor() is not None:
            reasons.append(f"{where}: gap-coloured dashed handles are unsupported")
            return None
        if resolved_dash == dashes.INVISIBLE:
            stroked = False  # Zero-length dashes paint nothing.
        else:
            dash = resolved_dash
    # A legend line handle has constant y (HandlerLine2D), so every step drawstyle
    # paints exactly the default straight segment; anything else stays refused.
    if drawn.get_drawstyle() not in ("default", "steps", "steps-pre", "steps-mid", "steps-post"):
        reasons.append(f"{where}: drawstyle {drawn.get_drawstyle()!r} handles are unsupported")
        return None
    width = float(drawn.get_linewidth()) * px if stroked else 0.0
    marker = _marker(drawn, px, where, reasons)
    if marker == "refused":
        return None
    if width <= 0 and marker is None:
        reasons.append(f"{where}: the handle paints nothing")
        return None
    return {
        "kind": "line" if width > 0 else "marker",
        "rgba": tuple(float(c) for c in to_rgba(drawn.get_color(), drawn.get_alpha())),
        "width_px": width,
        "cap": _CAPS.get(
            str(drawn.get_dash_capstyle() if dash is not None else drawn.get_solid_capstyle()),
            "square",
        ),
        "marker": marker,
        "dash": None
        if dash is None or width <= 0
        else (dash[0] * px, tuple(length * px for length in dash[1])),
    }


def _marker(drawn: Any, px: float, where: str, reasons: list[str]) -> Any:
    """Return a centred marker record, None for no marker, or "refused"."""
    from matplotlib.colors import to_rgba
    from matplotlib.markers import MarkerStyle

    from .markers import _marker_geometry, _stroke_extent

    if drawn.get_marker() in ("None", "none", "", " ", None):
        return None
    style = getattr(drawn, "_marker", None)
    if not isinstance(style, MarkerStyle) or not style.is_filled():
        reasons.append(f"{where}: unfilled markers are unsupported")
        return "refused"
    if drawn.get_fillstyle() != "full":
        reasons.append(f"{where}: partially filled markers are unsupported")
        return "refused"
    xdata = np.asarray(drawn.get_xdata(), dtype=np.float64)
    every = drawn.get_markevery()
    if not (len(xdata) == 1 or (every is not None and list(every) == [len(xdata) // 2])):
        reasons.append(f"{where}: only one centred marker per handle is supported (numpoints=1)")
        return "refused"
    geometry = _marker_geometry(style.get_path().transformed(style.get_transform()))
    if isinstance(geometry, str):
        reasons.append(f"{where}: {geometry}")
        return "refused"
    shape, angle, factor = geometry
    if shape == "thin_diamond":
        reasons.append(f"{where}: thin diamond legend markers are unsupported")
        return "refused"
    if angle != 0.0:
        reasons.append(f"{where}: rotated legend markers are unsupported")
        return "refused"
    extent = float(drawn.get_markersize()) * factor
    face = tuple(float(c) for c in to_rgba(drawn.get_markerfacecolor(), drawn.get_alpha()))
    edge = tuple(float(c) for c in to_rgba(drawn.get_markeredgecolor(), drawn.get_alpha()))
    width = float(drawn.get_markeredgewidth())
    stroke_width = 0.0
    if width > 0 and edge[3] > 0:
        grown = _stroke_extent(shape, extent, width, str(style.get_joinstyle()))
        if isinstance(grown, str):
            reasons.append(f"{where}: {grown}")
            return "refused"
        extent = float(grown)
        if not np.allclose(edge, face, rtol=0, atol=1e-6):
            stroke_width = width
    return {
        "shape": shape or "disc",
        "size_px": extent * px,
        "face_rgba": face,
        "edge_rgba": edge if stroke_width else (0.0,) * 4,
        "edge_width_px": stroke_width * px,
    }


def _scatter_handle(drawn: Any, px: float, where: str, reasons: list[str]) -> dict[str, Any] | None:
    from .markers import _marker_geometry, _stroke_extent

    paths = drawn.get_paths()
    sizes = np.asarray(drawn.get_sizes(), dtype=np.float64)
    offsets = np.asarray(drawn.get_offsets())
    faces = np.asarray(drawn.get_facecolors(), dtype=np.float64)
    if len(paths) != 1 or len(sizes) != 1 or len(offsets) != 1 or len(faces) != 1:
        reasons.append(f"{where}: only one uniform scatter marker per handle is supported")
        return None
    edges = np.asarray(drawn.get_edgecolors(), dtype=np.float64)
    widths = np.asarray(drawn.get_linewidths(), dtype=np.float64)
    geometry = _marker_geometry(paths[0])
    if isinstance(geometry, str):
        reasons.append(f"{where}: {geometry}")
        return None
    shape, angle, factor = geometry
    if shape == "thin_diamond":
        reasons.append(f"{where}: thin diamond legend markers are unsupported")
        return None
    if angle != 0.0:
        reasons.append(f"{where}: rotated legend markers are unsupported")
        return None
    extent = float(np.sqrt(sizes[0])) * factor
    stroke_width = 0.0
    if len(edges) and edges[0][3] > 0 and len(widths) and widths[0] > 0:
        if (
            len(edges) != 1
            or len(widths) != 1
            or faces[0][3] != 1
            or edges[0][3] != 1
            or any(dashes is not None for _, dashes in drawn.get_linestyle())
        ):
            reasons.append(f"{where}: scatter legend edges require one opaque solid stroke")
            return None
        if not np.allclose(edges[0], faces[0], rtol=0, atol=1e-6):
            if shape is not None:
                reasons.append(f"{where}: distinct scatter legend edges require a disc")
                return None
            stroke_width = float(widths[0])
        grown = _stroke_extent(
            shape, extent, float(widths[0]), str(drawn.get_joinstyle() or "round")
        )
        if isinstance(grown, str):
            reasons.append(f"{where}: {grown}")
            return None
        extent = float(grown)
    return {
        # Keep the source family until host qualification. A marker-only Line2D
        # can otherwise produce the same GSP legend handle as an outlined scatter.
        "outlined_scatter": stroke_width > 0,
        "kind": "marker",
        "rgba": (0.0,) * 4,
        "width_px": 0.0,
        "cap": "butt",
        "marker": {
            "shape": shape or "disc",
            "size_px": extent * px,
            "face_rgba": tuple(float(c) for c in faces[0]),
            "edge_rgba": tuple(float(c) for c in edges[0]) if stroke_width else (0.0,) * 4,
            "edge_width_px": stroke_width * px,
        },
    }


def _frame(legend: Any, font_px: float, px: float, reasons: list[str]) -> dict[str, Any]:
    from matplotlib.patches import BoxStyle

    patch = legend.get_frame()
    if not legend.get_frame_on() or not patch.get_visible():
        return {"visible": False}
    style = patch.get_boxstyle()
    if isinstance(style, BoxStyle.Round):
        if style.pad != 0:
            reasons.append("legend frame padding other than 0 is unsupported")
        rounding = style.rounding_size if style.rounding_size is not None else style.pad
        radius = float(rounding) * font_px
    elif isinstance(style, BoxStyle.Square) and style.pad == 0:
        radius = 0.0
    else:
        reasons.append(f"legend frame box style {type(style).__name__} is unsupported")
        radius = 0.0
    if patch.get_hatch():
        reasons.append("hatched legend frames are unsupported")
    return {
        "visible": True,
        "face_rgba": tuple(float(c) for c in patch.get_facecolor()),
        "edge_rgba": tuple(float(c) for c in patch.get_edgecolor()),
        "edge_width_px": float(patch.get_linewidth()) * px,
        "corner_radius_px": radius,
        **({"shadow_offset_px": 2 * px} if legend.shadow else {}),
    }


def legend_guides_for_panel(axis: Any, panel_id: str, visual_ids: list[str]) -> list[LegendGuide]:
    """Build GSP legend guides for one compiled panel.

    ``visual_ids`` are the panel's compiled visuals. A visual describes an
    artist when it is named after it (``mpl:<artist>`` or ``mpl:<artist>:...``)
    or is the batched fill of the painter group the artist starts or belongs to.
    """
    groups = _bar_group_starts(axis)

    def visuals_for(artist_id: str) -> list[str]:
        start = groups.get(artist_id, artist_id)
        names = {f"mpl:{artist_id}", f"mpl:bars:{start}", f"mpl:bars:{start}:outline"}
        return [v for v in visual_ids if v in names or v.startswith(f"mpl:{artist_id}:")]

    return [
        legend_guide_from_record(record, axis.source_index, panel_id, visuals_for, ordinal=i)
        for i, record in enumerate(axis.legends)
    ]


def legend_guide_from_record(
    record: dict[str, Any],
    source_index: int,
    panel_id: str,
    visuals_for: Callable[[str], list[str]],
    *,
    ordinal: int = 0,
) -> LegendGuide:
    """Bind detached legend entries to the visuals emitted for each source artist."""
    from gsp.protocol import (
        LegendEntry,
        TextMarkup,
        LegendFrame,
        LegendHandle,
        LegendHandleKind,
        LegendLayout,
        LegendLocation,
        LegendMarker,
        LegendStroke,
        MarkerShape,
        StrokeCap,
        StrokeDash,
    )

    def marker(data: dict[str, Any] | None) -> Any:
        if data is None:
            return None
        return LegendMarker(
            MarkerShape(data["shape"]),
            data["size_px"],
            data["face_rgba"],
            data["edge_rgba"],
            data["edge_width_px"],
        )

    entries = []
    for entry in record["entries"]:
        handle = entry["handle"]
        linked = tuple(dict.fromkeys(v for a in entry["artist_ids"] for v in visuals_for(a)))
        if entry["artist_ids"] and not linked:
            raise ValueError(f"legend entry {entry['label']!r} names no compiled visual")
        if handle["kind"] == "patch":
            gsp_handle = LegendHandle(
                LegendHandleKind.PATCH,
                handle["rgba"],
                edge_rgba=handle["edge_rgba"],
                edge_width_px=handle["edge_width_px"],
            )
        else:
            gsp_handle = LegendHandle(
                LegendHandleKind(handle["kind"]),
                handle["rgba"],
                width_px=handle["width_px"],
                marker=marker(handle.get("marker")),
                cap=StrokeCap(handle["cap"]),
                strokes=tuple(
                    LegendStroke(start, end, width, color, StrokeCap(cap))
                    for start, end, width, color, cap in handle.get("strokes", ())
                ),
                dash=None
                if handle.get("dash") is None
                else StrokeDash(handle["dash"][1], handle["dash"][0]),
            )
        entries.append(
            LegendEntry(
                entry["label"],
                gsp_handle,
                linked,
                markup=TextMarkup(entry["markup"]),
                text_rgba=entry["text_rgba"],
            )
        )
    frame = record["frame"]
    return LegendGuide(
        f"mpl:legend:{source_index}" + (f":{ordinal}" if ordinal else ""),
        panel_id,
        tuple(entries),
        location=LegendLocation(record["location"]),
        anchor=record["anchor"],
        title=record["title"],
        title_markup=TextMarkup(record["title_markup"]),
        text_rgba=record["text_rgba"],
        title_rgba=record["title_rgba"],
        frame=LegendFrame(**frame) if frame["visible"] else LegendFrame(visible=False),
        layout=LegendLayout(**record["layout"]),
    )


def _bar_group_starts(axis: Any) -> dict[str, str]:
    """Map each bar artist id to the id of the first artist of its batched group."""
    from .visual_compiler import _bar_groups

    ordered = sorted(axis.artists, key=lambda a: a.draw_index)
    return {member.id: group[0].id for group in _bar_groups(ordered) for member in group}
