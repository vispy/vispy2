"""Detach source color mappings and validate linked colorbar guides against GSP."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

from .label_position import guide_label_position, colorbar_title_direction

if TYPE_CHECKING:
    from gsp.protocol import ColorScale, ContourBands
    from gsp.protocol.color import TransformedNormalize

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


def _is_transformed(norm: Any) -> bool:
    """Stock norms with a typed nonlinear counterpart; subclasses may redefine the mapping."""
    from matplotlib.colors import PowerNorm, SymLogNorm, TwoSlopeNorm

    return type(norm) in (PowerNorm, SymLogNorm, TwoSlopeNorm)


def _transformed_normalize(norm: Any) -> TransformedNormalize:
    """Detach a resolved stock norm, raising for parameters GSP cannot represent."""
    from gsp.protocol.color import PowerNormalize, SymLogNormalize, TwoSlopeNormalize
    from matplotlib.colors import PowerNorm, SymLogNorm

    vmin, vmax, clip = float(norm.vmin), float(norm.vmax), bool(norm.clip)
    if type(norm) is PowerNorm:
        return PowerNormalize(vmin, vmax, float(norm.gamma), clip=clip)
    if type(norm) is SymLogNorm:
        # The transform maps the data; a later linthresh assignment only changes the scale.
        mapping = getattr(norm, "_trf")
        return SymLogNormalize(
            vmin,
            vmax,
            float(mapping.linthresh),
            float(mapping.linscale),
            float(mapping.base),
            clip=clip,
        )
    # TwoSlopeNorm documents that it ignores clip.
    return TwoSlopeNormalize(vmin, float(norm.vcenter), vmax)


def _has_transformed_body(bar: Any) -> bool:
    """Whether the ramp has one cell per palette row of a nonlinear norm."""
    return bar.boundaries is None and bar.values is None and _is_transformed(bar.norm)


def _transformed_axis_reasons(bar: Any) -> list[str]:
    """Accept only the norm's own spacing or linear data spacing over the whole domain."""
    from gsp.protocol.color_mapping import inverse_normalize, transformed_coordinates

    _, scale = scale_reasons(bar.mappable)
    if scale is None or not _is_transformed(bar.norm):
        return []  # The scale failure is reported with the mappable.
    norm = _transformed_normalize(bar.norm)
    axis = bar.long_axis
    body = np.asarray(bar._boundaries[bar._inside], dtype=np.float64)
    ends = transformed_coordinates(norm, body[[0, -1]])
    if not np.allclose(ends, (0, 1), rtol=0, atol=1e-9) or not np.allclose(
        np.sort(axis.get_view_interval()), body[[0, -1]], rtol=1e-12, atol=0
    ):
        return ["colorbar limits differ from its normalization domain"]
    even = np.linspace(0, 1, 65)
    edges = inverse_normalize(scale, np.linspace(0, 1, len(body)))
    if np.any(np.diff(body) <= 0) or np.any(np.diff(edges) <= 0):
        return ["normalization collapses adjacent colorbar cells"]
    if axis.get_scale() == "linear":
        return []
    samples = np.r_[inverse_normalize(scale, even), norm.vmin + even * (norm.vmax - norm.vmin)]
    samples = np.clip(samples, norm.vmin, norm.vmax)
    with np.errstate(all="ignore"):
        drawn = np.ma.filled(
            axis.get_transform().transform(np.r_[norm.vmin, norm.vmax, samples]), np.nan
        )
        drawn = (drawn[2:] - drawn[0]) / (drawn[1] - drawn[0])
    if not np.allclose(drawn, transformed_coordinates(norm, samples), rtol=0, atol=1e-9):
        return ["colorbar axis scale differs from its normalization"]
    return []


def _extension_reasons(bar: Any) -> list[str]:
    """Only exempt the source bar's own measured extension patches."""
    from matplotlib.patches import PathPatch

    patches = bar._extend_patches
    inverted = bar.long_axis.get_inverted()
    lower, upper = bar._extend_lower(), bar._extend_upper()
    if len(patches) != int(lower) + int(upper):
        return ["colorbar extension count differs from source"]
    if not patches:
        return []
    lengths = bar._proportional_y()[1]
    if not np.all(np.isfinite(lengths)) or np.any(np.asarray(lengths) <= 0):
        return ["colorbar extension lengths must be finite and positive"]
    for end, patch in zip(
        [i for i, shown in enumerate((lower, upper)) if shown], patches, strict=True
    ):
        tip = end + (1 if end else -1) * lengths[end]
        points = np.asarray(
            [[0, end], [0, tip], [1, tip], [1, end]]
            if bar.extendrect
            else [[0, end], [0.5, tip], [1, end]]
        )
        if bar.orientation == "horizontal":
            points = np.asarray(points)[:, ::-1]
        value = bar._values[-1 if bool(end) != inverted else 0]
        if (
            type(patch) is not PathPatch
            or patch not in bar.ax.patches
            or not patch.get_visible()
            or patch.get_transform() is not bar.ax.transAxes
            or patch.get_clip_on()
            or patch.get_hatch()
            or patch.get_linewidth() != 0
            or patch.get_antialiased()
            or patch.get_path().codes is not None
            or not np.array_equal(patch.get_path().vertices, points)
            or not np.allclose(patch.get_facecolor(), bar.cmap(bar.norm(value)), rtol=0, atol=1e-12)
        ):
            return ["modified colorbar extension geometry or color"]
    return []


def _tick_side(bar: Any) -> str | None:
    """Resolve the drawn side even after tick relocation or label suppression.

    Colorbar.ticklocation retains the construction default when the user changes
    the long axis directly. Axis.get_ticks_position can also return "unknown"
    for visible marks without labels. A native guide needs a single shared side.
    """
    axis = bar.long_axis
    sides = ("left", "right") if bar.orientation == "vertical" else ("bottom", "top")
    visible = set()
    for tick in (*axis.get_major_ticks(), *axis.get_minor_ticks()):
        if not tick.get_visible():
            continue
        if tick.tick1line.get_visible() or tick.label1.get_visible():
            visible.add(sides[0])
        if tick.tick2line.get_visible() or tick.label2.get_visible():
            visible.add(sides[1])
    if len(visible) > 1:
        return None
    return next(iter(visible), str(bar.ticklocation))


def _guide_geometry(bar: Any) -> dict[str, Any]:
    from gsp.protocol import (
        ColorbarEndShape,
        ColorbarExtend,
        GuideEnds,
        GuideEndLength,
        ColorbarGuideStyle,
    )
    from matplotlib.colors import BoundaryNorm

    info = getattr(bar.ax, "_colorbar_info", {})
    vertical = bar.orientation == "vertical"
    width = bar.ax.bbox.width if vertical else bar.ax.bbox.height
    shrink = float(info.get("shrink", 1))
    anchor = float(info.get("anchor", (0.5, 0.5))[1 if vertical else 0])
    ends = GuideEnds()
    if bar.extend != "neither":
        policy = GuideEndLength.FIXED
        lengths = bar._proportional_y()[1]
        if isinstance(bar.extendfrac, str) and bar.extendfrac.lower() == "auto":
            if bar.boundaries is None and not isinstance(bar.norm, BoundaryNorm):
                # Matplotlib measures these in normalized units, even on a linear axis.
                if not (_has_transformed_body(bar) and bar.long_axis.get_scale() == "linear"):
                    policy = GuideEndLength.AUTO_GUIDE
            elif bar.spacing == "uniform":
                policy = GuideEndLength.AUTO_UNIFORM
            else:
                policy = GuideEndLength.AUTO_DATA
        if bar.long_axis.get_inverted():
            lengths = lengths[::-1]
            if lengths[0] != lengths[1]:
                # Matplotlib leaves unequal lengths on the same physical sides on inversion.
                policy = GuideEndLength.FIXED
        ends = GuideEnds(
            ColorbarExtend(bar.extend),
            ColorbarEndShape.RECTANGLE if bar.extendrect else ColorbarEndShape.TRIANGLE,
            float(lengths[0]),
            float(lengths[1]),
            policy,
        )
    minor = {}
    first = _tick_side(bar) in ("left", "bottom")
    for tick in bar.long_axis.get_minor_ticks():
        line = tick.tick1line if first else tick.tick2line
        label = tick.label1 if first else tick.label2
        if not tick.get_visible() or not line.get_visible():
            continue
        unit = bar.ax.figure.dpi / 72
        if min(line.get_markersize(), line.get_markeredgewidth(), label.get_fontsize()) > 0:
            minor = dict(
                minor_tick_length_px=float(line.get_markersize() * unit),
                minor_tick_width_px=float(line.get_markeredgewidth() * unit),
                minor_tick_label_size_px=float(label.get_fontsize() * unit),
            )
        break
    return dict(
        ends=ends,
        anchor_fraction=anchor,
        style=ColorbarGuideStyle(
            ramp_width_px=float(width), min_length_px=1.0, length_fraction=shrink, **minor
        ),
    )


def _explicit_bands(bar: Any) -> ContourBands | None:
    """Snapshot the resolved guide-only intervals of a continuous mappable."""
    from matplotlib.colors import Normalize, LogNorm
    from matplotlib.contour import ContourSet
    from gsp.protocol import ContourBands, ContourBandEnd

    if isinstance(bar.mappable, ContourSet) or (bar.boundaries is None and bar.values is None):
        return None
    if bar.boundaries is None or not (
        type(bar.norm) in (Normalize, LogNorm) or _is_transformed(bar.norm)
    ):
        raise ValueError("explicit guide bands require finite boundaries on a continuous mappable")
    edges = np.asarray(bar._boundaries[bar._inside], dtype=np.float64)
    values = np.asarray(bar._values, dtype=np.float64)
    if edges.ndim != 1 or len(edges) < 2 or values.ndim != 1:
        raise ValueError("explicit guide bands require one-dimensional readings")
    if (edges[0], edges[-1]) != (bar.vmin, bar.vmax):
        raise ValueError("explicit guide boundaries differ from the drawn body")
    return ContourBands(
        "mpl:guide-bands",
        edges,
        values[bar._inside],
        low=ContourBandEnd("low", float(values[0])) if bar.extend in ("min", "both") else None,
        high=ContourBandEnd("high", float(values[-1])) if bar.extend in ("max", "both") else None,
    )


def colorbar_reasons(colorbar: Any) -> list[str]:
    """Reasons a colorbar is outside the supported guide subset."""
    from matplotlib.colorbar import Colorbar

    if type(colorbar) is not Colorbar:
        return ["custom colorbar type"]
    reasons = []
    cax = colorbar.ax
    axis = colorbar.long_axis
    side = _tick_side(colorbar)
    vertical = colorbar.orientation == "vertical"
    short_axis = cax.xaxis if vertical else cax.yaxis
    if side is None or (axis.label.get_text() and axis.get_label_position() != side):
        reasons.append("colorbar ticks and label must face the placement side")
    from matplotlib.colors import BoundaryNorm, LogNorm
    from matplotlib.contour import ContourSet

    artist = colorbar.mappable
    contour = isinstance(artist, ContourSet) and artist.filled
    bins = type(colorbar.norm) is BoundaryNorm
    reasons += _extension_reasons(colorbar)
    if contour:
        if not (
            colorbar.boundaries is not None
            and np.array_equal(colorbar.boundaries, getattr(artist, "_levels"))
            and colorbar.values is not None
            and np.array_equal(colorbar.values, getattr(artist, "cvalues"))
        ):
            reasons.append("colorbar intervals differ from the contour source")
    explicit = None
    try:
        explicit = _explicit_bands(colorbar)
    except ValueError as exc:
        reasons.append(str(exc))
    if type(colorbar.norm) is LogNorm and explicit is None:
        if axis.get_scale() != "log" or getattr(colorbar, "vmin") <= 0:
            reasons.append("LogNorm guide requires a positive logarithmic axis")
    elif _has_transformed_body(colorbar):
        reasons += _transformed_axis_reasons(colorbar)
    elif (contour or bins or explicit is not None) and colorbar.spacing == "uniform":
        edges = (
            explicit.edges
            if explicit is not None
            else np.asarray(
                getattr(artist, "levels") if contour else getattr(colorbar.norm, "boundaries"),
                dtype=np.float64,
            )
        )
        # Uniform source guides interpolate data positions between equally spaced edges.
        # Check the resolved transform, including interior positions, before transport.
        samples = np.sort(np.r_[edges, edges[:-1] + np.diff(edges) / 2])
        transformed = axis.get_transform().transform(samples)
        if axis.get_scale() != "function" or not np.allclose(
            (transformed - transformed[0]) / (transformed[-1] - transformed[0]),
            np.linspace(0, 1, len(samples)),
            rtol=0,
            atol=1e-10,
        ):
            reasons.append("unsupported uniform colorbar coordinate transform")
    elif axis.get_scale() != "linear":
        reasons.append("only linear Normalize or discrete colorbars are supported")
    if colorbar.drawedges or colorbar.lines:
        reasons.append("colorbar edges and added lines are unsupported")
    ramp = colorbar.solids
    if ramp is None or not ramp.get_visible() or ramp not in cax.collections:
        reasons.append("colorbar ramp is missing or hidden")
    elif not _opaque(ramp.get_alpha()):
        reasons.append("translucent colorbar ramp is unsupported")
    if colorbar.spacing not in ("uniform", "proportional") or not _opaque(colorbar.alpha):
        reasons.append("unsupported spacing or translucent colorbars are unsupported")
    if not cax.get_visible():
        reasons.append("hidden colorbar")
    if any(
        type(child).__name__ not in _COLORBAR_CHILD_TYPES
        for child in cax.get_children()
        if child not in getattr(colorbar, "_extend_patches")
    ):
        reasons.append("extra artists on the colorbar axes are unsupported")
    if cax.texts or cax.get_title() or short_axis.label.get_text():
        reasons.append("colorbar titles and texts are unsupported")
    if axis.get_offset_text().get_text():
        reasons.append("colorbar tick offsets/multipliers are unsupported")
    try:
        guide_label_position(axis, colorbar=True)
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
        if not (0 < info["shrink"] <= 1 and all(0 <= v <= 1 for v in info["anchor"])):
            reasons.append("colorbar shrink or anchor is out of range")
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
    if side is not None and not outside[side]:
        if side != colorbar.ticklocation:
            reasons.append("colorbar ticks and label must face the placement side")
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
    from matplotlib.colors import (
        LinearSegmentedColormap,
        ListedColormap,
        Normalize,
        BoundaryNorm,
        LogNorm,
    )
    from gsp.protocol import (
        BoundaryNormalize,
        ColorbarExtend,
        ColorMapId,
        ColorMapRef,
        ColorScale,
        ExtremeColors,
        LinearNormalize,
        LogNormalize,
        ListedPalette,
    )

    cmap, norm = artist.get_cmap(), artist.norm
    if type(cmap) not in (ListedColormap, LinearSegmentedColormap):
        return ["unsupported custom colormap implementation"], None
    if not 1 <= cmap.N <= 65536:
        return ["colorbar table must contain 1 to 65536 colors"], None
    if type(norm) not in (Normalize, BoundaryNorm, LogNorm) and not _is_transformed(norm):
        return [
            "only linear Normalize, LogNorm, PowerNorm, SymLogNorm, TwoSlopeNorm and "
            "BoundaryNorm colorbars are supported"
        ], None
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
    normalize: BoundaryNormalize | LinearNormalize | LogNormalize | TransformedNormalize
    if type(norm) is BoundaryNorm:
        edges = np.asarray(norm.boundaries, dtype=np.float64)
        if (
            norm.Ncmap != cmap.N
            or cmap.N > 32767
            or not np.all(np.diff(edges) > 0)
            or (vmin, vmax) != (edges[0], edges[-1])
        ):
            return ["BoundaryNorm needs ordered edges and a matching palette"], None
        normalize = BoundaryNormalize(
            edges,
            np.asarray(norm(edges[:-1]), dtype=np.int64),
            clip=bool(norm.clip),
            extend=ColorbarExtend(norm.extend),
        )
    elif type(norm) is LogNorm:
        if vmin <= 0 or not np.log10(vmin) < np.log10(vmax):
            return [
                "logarithmic domain must remain positive and distinct at scalar precision"
            ], None
        normalize = LogNormalize(float(vmin), float(vmax), clip=bool(norm.clip))
    elif _is_transformed(norm):
        try:
            normalize = _transformed_normalize(norm)
        except (TypeError, ValueError) as error:
            return [f"unsupported {type(norm).__name__} parameters: {error}"], None
    else:
        normalize = LinearNormalize(float(vmin), float(vmax), clip=bool(norm.clip))
    return [], ColorScale(
        "mpl:pending",
        palette,
        normalize,
        description=f"Matplotlib {type(norm).__name__}",
        extremes=extremes,
    )


def check_scalar_mapping(
    artist: Any, values: Any, scale: ColorScale, valid: Any = None, *, source: Any = None
) -> list[str]:
    """Validate original precision and resolved row colors before promoting to binary64."""
    from gsp.protocol.color_mapping import (
        map_scalar_values,
        palette_lut,
        transformed_coordinates,
    )

    from gsp.protocol import BoundaryNormalize, LogNormalize
    from gsp.protocol.color import TransformedNormalize

    raw = np.asarray(artist.get_array() if source is None else source).ravel()
    samples = np.asarray(values, dtype=np.float64).ravel()
    if raw.size != samples.size:
        return ["source scalar count differs from the emitted values"]
    count = len(palette_lut(scale))
    for start in range(0, raw.size, 65536):
        original = raw[start : start + 65536]
        chunk = samples[start : start + 65536]
        if valid is not None:
            mask = valid.ravel()[start : start + 65536]
            original = original[mask]
            chunk = chunk[mask]
            if not len(chunk):
                continue
        if original.dtype.kind in "iu" and np.any((chunk > 2**53) | (chunk < -(2**53))):
            if any(int(a) != int(b) for a, b in zip(original, chunk, strict=True)):
                return ["source integer scalar precision cannot be preserved"]
        if not np.array_equal(original, chunk):
            return ["source scalar precision cannot be preserved"]
        u = np.asarray(artist.norm(original))
        if isinstance(scale.normalize, BoundaryNormalize):
            norm = scale.normalize
            ordinals = np.searchsorted(norm.edges, chunk, side="right") - 1
            indices = norm.indices[np.clip(ordinals, 0, len(norm.indices) - 1)]
            indices = np.where(ordinals < 0, 0 if norm.clip else -1, indices)
            indices = np.where(
                ordinals >= len(norm.indices), count - 1 if norm.clip else count, indices
            )
            if not np.array_equal(u, indices) or not np.allclose(
                artist.to_rgba(original), map_scalar_values(chunk, scale), rtol=0, atol=1 / 255
            ):
                return ["source BoundaryNorm differs from emitted palette rows"]
            continue
        if isinstance(scale.normalize, LogNormalize):
            log_norm = scale.normalize
            bad = (chunk <= 0) & (not log_norm.clip)
            if not np.array_equal(np.ma.getmaskarray(artist.norm(original)), bad):
                return ["logarithmic source validity differs at scalar precision"]
            if not np.allclose(
                artist.to_rgba(original), map_scalar_values(chunk, scale), rtol=0, atol=1 / 255
            ):
                return ["logarithmic colors differ at scalar precision"]
            u = u[~bad]
            chunk = chunk[~bad]
            original = original[~bad]
            low, high = np.log10(log_norm.vmin), np.log10(log_norm.vmax)
            v = (np.log10(np.where(chunk > 0, chunk, log_norm.vmin)) - low) / (high - low)
            if not log_norm.clip and (
                np.any((chunk < log_norm.vmin) != (u < 0))
                or np.any((chunk > log_norm.vmax) != (u > 1))
            ):
                return ["logarithmic source rounds an exterior sample onto an endpoint"]
        elif isinstance(scale.normalize, TransformedNormalize):
            transformed = scale.normalize
            v = transformed_coordinates(transformed, chunk)
            if not np.all(np.isfinite(v)):
                return ["normalized source coordinates overflow binary64"]
            if not transformed.clip and (
                np.any((chunk < transformed.vmin) != (u < 0))
                or np.any((chunk > transformed.vmax) != (u > 1))
            ):
                return ["source normalization moves a sample across a domain endpoint"]
        else:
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

    # Repeated polygons already identify the source cell of each triangle, and their
    # edges may follow the face mapping.
    cells = data.get("source_cell_ids")
    if data.get("outline") is not None and cells is None:
        # Only independent, constant strokes can survive a scale change.
        # The extractor verified disjoint triangles or rectilinear pcolor.
        if (
            not data.get("outline_lengths")
            or getattr(artist, "_edge_is_mapped", False)
            or isinstance(getattr(artist, "_original_edgecolor", None), str)
            and artist._original_edgecolor == "face"
        ):
            return ["colour-scaled mesh edges require independent constant paint"], None
    if type(artist) is TriMesh:
        # Gouraud tripcolor has one input per point. Masking removes whole
        # triangles, not points, and the same point may appear many times.
        tri = getattr(artist, "_triangulation")
        reasons, values = scalar_values(artist, len(tri.x))
        if reasons:
            return reasons, None
        values = values[tri.get_masked_triangles().ravel()]
    elif type(artist) is PolyCollection and cells is not None:
        reasons, values = scalar_values(artist, len(np.asarray(artist.get_offsets())))
        if reasons:
            return reasons, None
        values = values[np.repeat(cells, 3)]
    elif type(artist) is PolyCollection:
        # Flat tripcolor has already averaged point data and removed masked faces.
        paths = artist.get_paths()
        if any(len(np.asarray(path.vertices)) != 4 for path in paths):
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

    # Check source row identity even when adjacent colors happen to agree.
    raw = np.asarray(artist.get_array())
    if type(artist) is TriMesh:
        raw = raw[tri.get_masked_triangles().ravel()]
    reasons = check_scalar_mapping(artist, raw, scale, source=raw)
    if reasons:
        return reasons, None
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
    """Capture source readings and effective transform independently of normalization."""
    from gsp.protocol import ColorbarAxisTransform

    axis = colorbar.long_axis
    _, readings = _readings(colorbar)
    log = axis.get_scale() == "log"
    transform = ColorbarAxisTransform.LOG if log else ColorbarAxisTransform.LINEAR
    if _has_transformed_body(colorbar) and axis.get_scale() != "linear":
        transform = ColorbarAxisTransform.NORM
    try:
        bands = _explicit_bands(colorbar)
    except ValueError:
        # colorbar_reasons already records the eligibility failure.
        bands = None
    return {
        **_guide_geometry(colorbar),
        "guide_bands": bands,
        **readings,
        "orientation": colorbar.orientation,
        "spacing": "proportional" if log else colorbar.spacing,
        "axis_transform": transform,
        "inverted": bool(axis.get_inverted()),
        "placement": _tick_side(colorbar),
        "label_position": guide_label_position(axis, colorbar=True),
        "title_direction": colorbar_title_direction(axis),
    }


def _readings(colorbar: Any) -> tuple[list[str], dict[str, Any]]:
    """Read only visible in-body marks and preserve mixed plain and math labels."""
    from .mathtext import MathTextImportError, source_text
    from gsp.protocol import TextMarkup

    axis = colorbar.long_axis
    reasons = []
    readings: dict[str, object] = {}
    try:
        readings["label"], readings["label_markup"] = source_text(axis.label, "colorbar label")
    except MathTextImportError as exc:
        reasons.append(str(exc))
        readings.update(label=axis.label.get_text(), label_markup=TextMarkup.PLAIN)
    first = _tick_side(colorbar) in ("left", "bottom")
    low, high = colorbar.vmin, colorbar.vmax
    snap = _has_transformed_body(colorbar)
    if snap:
        # The drawn limits went through the norm's inverse; readings use the exact domain.
        low, high = colorbar.norm.vmin, colorbar.norm.vmax
    for minor in (False, True):
        ticks = axis.get_minor_ticks() if minor else axis.get_major_ticks()
        locs = axis.get_minorticklocs() if minor else axis.get_majorticklocs()
        values = []
        labels = []
        modes = []
        for tick, value in zip(ticks, locs, strict=True):
            if snap:
                # Matplotlib also draws ticks that miss an endpoint only by rounding.
                nearest = low if value < low else high if value > high else value
                value = nearest if np.isclose(value, nearest, rtol=1e-10, atol=0) else value
            if not tick.get_visible() or not low <= value <= high:
                continue
            line = tick.tick1line if first else tick.tick2line
            label = tick.label1 if first else tick.label2
            if not line.get_visible() and not label.get_visible():
                continue
            if not line.get_visible():
                reasons.append("label without colorbar tick mark")
            text = ""
            mode = TextMarkup.PLAIN
            if label.get_visible():
                if label.get_rotation() != 0:
                    reasons.append("rotated colorbar tick labels are unsupported")
                try:
                    text, mode = source_text(label, "colorbar tick label")
                except MathTextImportError as exc:
                    reasons.append(str(exc))
            values.append(float(value))
            labels.append(text)
            modes.append(mode)
        prefix = "minor_" if minor else ""
        readings[prefix + "ticks"] = tuple(values)
        readings[prefix + "tick_labels"] = tuple(labels)
        readings[prefix + "tick_label_markups"] = tuple(modes)
    return reasons, readings
