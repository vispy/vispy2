"""Matplotlib text ``bbox`` patches and straight annotation arrows as plain snapshot values."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from matplotlib.axes import Axes


_BOX = "text background box"
_ARROW = "annotation arrow"


def _rgba8(color: tuple[float, float, float, float]) -> tuple[int, ...]:
    return tuple(round(min(max(float(v), 0.0), 1.0) * 255) for v in color)


def _patch_reasons(patch: Any, label: str) -> list[str]:
    checks = (
        (patch.get_linestyle() not in ("solid", "-"), "dashed edge"),
        (bool(patch.get_hatch()), "hatch"),
        (bool(patch.get_path_effects()), "path effects"),
        (patch.get_sketch_params() is not None, "sketch"),
        (patch.get_agg_filter() is not None, "Agg filter"),
        (not patch.get_visible(), "hidden patch"),
        (patch.get_mutation_aspect() not in (None, 1), "mutation aspect"),
    )
    return [f"{label}: {reason}" for failed, reason in checks if failed]


def _box(artist: Any, px: float) -> tuple[list[str], dict[str, Any] | None]:
    from matplotlib.patches import BoxStyle, FancyBboxPatch

    patch = artist.get_bbox_patch()
    if type(patch) is not FancyBboxPatch:
        return [f"{_BOX}: {type(patch).__name__}"], None
    reasons = _patch_reasons(patch, _BOX)
    style: Any = patch.get_boxstyle()
    size = float(artist.get_fontsize()) * px
    if type(style) is BoxStyle.Square:
        radius = 0.0
    elif type(style) is BoxStyle.Round:
        radius = size * float(style.pad if style.rounding_size is None else style.rounding_size)
    else:
        return [*reasons, f"{_BOX}: box style {type(style).__name__}"], None
    face = _rgba8(getattr(patch, "get_facecolor")()) if patch.get_fill() else (0, 0, 0, 0)
    width = float(patch.get_linewidth()) * px
    edge = _rgba8(getattr(patch, "get_edgecolor")()) if width > 0 else (0, 0, 0, 0)
    if radius > 0 and edge[3] == 255 and face[3] < 255:
        reasons.append(f"{_BOX}: opaque rounded edge around a translucent or empty face")
    if reasons or not (face[3] or edge[3]):
        return reasons, None
    return [], {
        "face_rgba": face if face[3] else None,
        "edge_rgba": edge if edge[3] else None,
        "edge_width_px": width,
        "pad_px": size * float(style.pad),
        "radius_px": radius,
    }


def _arrow(artist: Any, ax: Axes, px: float) -> tuple[list[str], dict[str, Any] | None]:
    from matplotlib.patches import ArrowStyle, ConnectionStyle

    from .text_extraction import _OFFSET_UNITS, _annotation_space

    patch, props = artist.arrow_patch, artist.arrowprops
    if "arrowstyle" not in props:
        # Legacy arrows have a filled shaft and a box-dependent attachment
        # point. TextArrow has a uniform stroke and always starts at the centre.
        return [f"{_ARROW}: tapered arrow without an arrowstyle"], None
    reasons = _patch_reasons(patch, _ARROW)
    style: Any = patch.get_arrowstyle()
    connection: Any = patch.get_connectionstyle()
    styles: Any = ArrowStyle
    if type(style) not in (styles.Curve, styles.CurveB):
        reasons.append(f"{_ARROW}: arrow style {type(style).__name__}")
    # Arc without arms is a single LINETO, even with a corner radius.
    if not (
        (type(connection) is ConnectionStyle.Arc3 and connection.rad == 0)
        or (type(connection) is ConnectionStyle.Arc and not connection.armA and not connection.armB)
    ):
        reasons.append(f"{_ARROW}: curved connection")
    if tuple(getattr(artist, "_arrow_relpos")) != (0.5, 0.5):
        reasons.append(f"{_ARROW}: relpos")
    if "patchA" in props or patch.patchB is not None:
        reasons.append(f"{_ARROW}: clip patch")
    if (
        _annotation_space(artist.xycoords, ax) is None
        or type(artist.anncoords) is not str
        or artist.anncoords not in _OFFSET_UNITS
    ):
        # Both ends must hang from one anchor to stay attached under navigation.
        reasons.append(f"{_ARROW}: text not offset from its data or axes-fraction point")
    rgba, width = _rgba8(getattr(patch, "get_edgecolor")()), float(patch.get_linewidth()) * px
    if rgba[3] != 255 or width <= 0:
        reasons.append(f"{_ARROW}: translucent or zero-width line")
    if reasons:
        return reasons, None
    scale = float(props.get("mutation_scale", artist.get_fontsize())) * px
    head = type(style) is styles.CurveB
    return [], {
        "rgba": rgba,
        "width_px": width,
        "head_length_px": float(style.head_length) * scale if head else 0.0,
        "head_width_px": float(style.head_width) * scale if head else 0.0,
        "start_gap_px": float(patch.shrinkA) * px,
        "tip_gap_px": float(patch.shrinkB) * px,
        "clearance_px": 2.0 * px,  # Matplotlib grows a boxless text extent by 4 points in all.
    }


def text_decoration(artist: Any, ax: Axes, renderer: Any) -> tuple[list[str], dict[str, Any]]:
    """Return refusals, or ``{"box": ..., "arrow": ...}`` for a decorated Text/Annotation."""
    from gsp.protocol import TextMarkup

    from .mathtext import MathTextImportError, source_text

    patch, arrow = artist.get_bbox_patch(), getattr(artist, "arrow_patch", None)
    if patch is None and arrow is None:
        return [], {}
    label = _BOX if patch is not None else _ARROW
    if ax.name != "rectilinear" or (ax.get_xscale(), ax.get_yscale()) != ("linear", "linear"):
        return [f"{label}: axes other than linear Cartesian"], {}
    try:
        if source_text(artist, "text", str(artist.get_text()))[1] is not TextMarkup.PLAIN:
            return [f"{label}: mathtext"], {}
    except MathTextImportError:
        return [], {}  # Reported by the text importer.
    px = float(artist.get_figure(root=True).dpi) / 72.0
    reasons: list[str] = []
    result: dict[str, Any] = {}
    if patch is not None:
        found, result["box"] = _box(artist, px)
        reasons += found
        artist.get_window_extent(renderer)  # Resolves an annotation's offset transform.
        artist.update_bbox_position_size(renderer)
        extent, plot = patch.get_window_extent(renderer), ax.bbox
        if not (plot.contains(*extent.p0) and plot.contains(*extent.p1)):
            reasons.append(f"{_BOX}: box extends outside the axes rectangle")
    if arrow is not None:
        found, result["arrow"] = _arrow(artist, ax, px)
        reasons += found
        extent, plot = artist.get_window_extent(renderer), ax.bbox
        if not (plot.contains(*extent.p0) and plot.contains(*extent.p1)):
            reasons.append(f"{_ARROW}: annotation extends outside the axes rectangle")
    return (reasons, {}) if reasons else ([], result)
