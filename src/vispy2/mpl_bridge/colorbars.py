"""Detach source color mappings and validate linked colorbar guides against GSP."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

from .label_position import guide_label_position

if TYPE_CHECKING:
    from gsp.protocol import ColorScale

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


def _opaque(alpha: Any) -> bool:
    """Matplotlib uses None for inherited alpha and can also store an explicit one."""
    return alpha is None or (np.ndim(alpha) == 0 and float(alpha) == 1.0)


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
    ramp = colorbar.solids
    if ramp is None or not ramp.get_visible() or ramp not in cax.collections:
        reasons.append("colorbar ramp is missing or hidden")
    elif not _opaque(ramp.get_alpha()):
        reasons.append("translucent colorbar ramp is unsupported")
    if colorbar.spacing != "uniform" or not _opaque(colorbar.alpha):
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


def _byte_colors(values: Any) -> np.ndarray:
    rgba = np.asarray(values, dtype=np.float64)
    if not np.all(np.isfinite(rgba)) or np.any((rgba < 0) | (rgba > 1)):
        raise ValueError("colormap rows must be finite straight RGBA in [0,1]")
    return np.rint(255 * rgba).astype(np.uint8)


def scale_reasons(artist: Any) -> tuple[list[str], ColorScale | None]:
    """Snapshot the resolved stock mapping without retaining mutable Matplotlib state."""
    import matplotlib
    from matplotlib.colors import LinearSegmentedColormap, ListedColormap, Normalize
    from gsp.protocol import (
        ColorMapId,
        ColorMapRef,
        ColorScale,
        ExtremeColors,
        LinearNormalize,
        ListedPalette,
    )

    cmap, norm = artist.get_cmap(), artist.norm
    if type(cmap) not in (ListedColormap, LinearSegmentedColormap):
        return ["unsupported custom colormap implementation"], None
    if not 1 <= cmap.N <= 65536:
        return ["colorbar table must contain 1 to 65536 colors"], None
    if type(norm) is not Normalize:
        return ["only linear Normalize colorbars are supported"], None
    vmin, vmax = norm.vmin, norm.vmax
    if vmin is None or vmax is None or not np.isfinite([vmin, vmax]).all() or vmin >= vmax:
        return ["colour limits must be finite with vmin < vmax"], None
    if not _opaque(artist.get_alpha()):
        return ["translucent colour-mapped artists are unsupported"], None
    rows = _byte_colors(cmap(np.arange(cmap.N)))
    if rows.shape != (cmap.N, 4):
        return ["invalid colorbar palette shape"], None
    name = str(cmap.name)
    palette: ColorMapRef | ListedPalette
    if (
        name in {member.value for member in ColorMapId}
        and cmap.N == 256
        and cmap == matplotlib.colormaps[name]
    ):
        palette = ColorMapRef(ColorMapId(name))
    else:
        palette = ListedPalette(rows, label=name)
    under, over, bad = _byte_colors([cmap.get_under(), cmap.get_over(), cmap.get_bad()])

    def special(row: Any, default: Any) -> tuple[int, int, int, int] | None:
        if np.array_equal(row, default):
            return None
        return int(row[0]), int(row[1]), int(row[2]), int(row[3])

    extremes = ExtremeColors(
        under=special(under, rows[0]), over=special(over, rows[-1]), bad=special(bad, [0] * 4)
    )
    return [], ColorScale(
        "mpl:pending",
        palette,
        LinearNormalize(float(vmin), float(vmax), clip=bool(norm.clip)),
        description="Matplotlib linear Normalize",
        extremes=extremes,
    )


def check_scalar_mapping(artist: Any, values: Any, scale: ColorScale) -> list[str]:
    """Validate original precision and resolved row colors before promoting to binary64."""
    from gsp.protocol.color_mapping import map_scalar_values, palette_lut

    raw = np.asarray(artist.get_array()).ravel()
    samples = np.asarray(values, dtype=np.float64).ravel()
    if raw.size != samples.size:
        return ["source scalar count differs from the emitted values"]
    count = len(palette_lut(scale))
    for start in range(0, raw.size, 65536):
        original = raw[start : start + 65536]
        chunk = samples[start : start + 65536]
        if not np.array_equal(original, chunk):
            return ["source scalar precision cannot be preserved"]
        u = np.asarray(artist.norm(original))
        v = (chunk - scale.normalize.vmin) / (scale.normalize.vmax - scale.normalize.vmin)
        if scale.normalize.clip:
            v = np.clip(v, 0.0, 1.0)

        def rows(x: Any) -> Any:
            return np.where(
                x < 0, -1, np.where(x > 1, count, np.minimum(count - 1, np.floor(x * count)))
            )

        if not np.array_equal(rows(u), rows(v)) or not np.allclose(
            artist.to_rgba(original), map_scalar_values(chunk, scale), rtol=0, atol=1 / 255
        ):
            return ["source colors or lookup indices differ at scalar precision"]
    return []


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


def mesh_scalar_values(
    artist: Any, data: dict[str, Any], scale: ColorScale
) -> tuple[list[str], Any]:
    """Recover one source scalar for each emitted triangle vertex, in draw order."""
    from matplotlib.collections import PolyCollection, TriMesh
    from gsp.protocol.color_mapping import map_scalar_values

    if data.get("outline") is not None:
        return ["colour-scaled mesh edges are unsupported"], None
    if type(artist) is TriMesh:
        # Gouraud tripcolor has one input per point. Masking removes whole
        # triangles, not points, and the same point may appear many times.
        tri = artist._triangulation
        reasons, values = scalar_values(artist, len(tri.x))
        if reasons:
            return reasons, None
        values = values[tri.get_masked_triangles().ravel()]
    elif type(artist) is PolyCollection:
        # Flat tripcolor has already averaged point data and removed masked faces.
        paths = artist.get_paths()
        if any(len(path.vertices) != 4 for path in paths):
            return ["colour-scaled polygons must be flat triangles"], None
        reasons, values = scalar_values(artist, len(paths))
        if reasons:
            return reasons, None
        values = np.repeat(values, 3)
    else:
        if artist._shading != "flat":
            # QuadMesh's fan centre is a mean of mapped colours. Mapping the
            # mean scalar would generally produce a different colour.
            return ["Gouraud quad mesh colorbars require an RGBA-averaged centre"], None
        reasons, values = scalar_values(artist, None)
        if reasons:
            return reasons, None
        rows, cols = artist.get_coordinates().shape[:2]
        if values.shape != (rows - 1, cols - 1):
            return ["mesh scalar shape must match the cell grid"], None
        values = np.repeat(values.ravel(), 6)

    colors = data["colors"]
    if len(values) != len(data["positions"]) or colors.shape != (len(values), 4):
        return ["mesh scalar count must match the emitted triangle vertices"], None
    if np.any(colors[:, 3] != 1):
        return ["translucent colour-mapped mesh vertices are unsupported"], None
    # Compare against both Matplotlib's actual resolved colours and the GSP
    # lookup. In particular a float32 Normalize can cross a LUT boundary when
    # recomputed in float64. Never silently substitute a different mapping.
    # Bound temporary RGBA buffers even for the full 1.5 million quad vertices.
    block = 65536
    for start in range(0, len(values), block):
        samples = values[start : start + block]
        resolved = colors[start : start + block]
        if not np.allclose(
            artist.to_rgba(samples), resolved, rtol=0, atol=1e-12
        ) or not np.allclose(map_scalar_values(samples, scale), resolved, rtol=0, atol=1 / 255):
            return ["mesh colours are not the colour mapping of their scalar values"], None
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
