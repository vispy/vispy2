"""Native import of Matplotlib ``mplot3d`` figures (ARCH-3D-1 stage 3D-6).

A figure whose axes are all stock ``Axes3D`` becomes one GSP ``View3D`` panel per axes:

- the camera is Matplotlib's own (``mplot3d_camera``), in perspective or orthographic
  projection, with elevation, azimuth and roll;
- a ``DataBox3D`` carries the axes limits (Matplotlib margins included) and box aspect, and
  the source coordinates go to GSP unchanged, in float64, before any Matplotlib projection;
- one ``Axes3DGuide`` per axes: the native engine draws and orients the panes, grids, axis
  lines, ticks and labels from the live camera. This importer never draws or projects them;
- opaque filled contours use their original coordinate planes and resolved per-face
  colours in an unlit two-sided mesh. Linked 3D colour scales remain unsupported;
- stock line legends keep their named panel location and links to the source line visuals;
- data visuals keep their source colours, widths and marker sizes and are drawn with real
  depth instead of Matplotlib's painter sorting (the approved ``C-3D-DEPTH`` order);
- translucent filled surfaces keep their RGBA alpha and need a session that advertises
  ``view3d.depth_order.v1``: the native engine blends them with weighted order-independent
  transparency, labels on top (ARCH-3D-1 section D), and the report says overlaps are
  approximate (``mpl.mplot3d.transparency.wboit_adapted``).

Other unsupported features are refused with a stable code
``mpl.mplot3d.<what>.unsupported``. Data stays as geometry; the transparency adaptation
above is reported explicitly.
"""

from __future__ import annotations

from .text_extraction import default_line_spacing

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Never

import numpy as np
import numpy.typing as npt
from gsp import Scene
from gsp.protocol import (
    Axes3DGuide,
    Axes3DGuideStyle,
    Axis3DSpec,
    CanvasSize,
    CoordinateSpace,
    ExplicitPanelLayoutV1,
    DepthMode,
    FaceCulling,
    LegendGuide,
    MarkerShape,
    MarkerVisual,
    MeshColorMode,
    MeshShading,
    MeshVisual,
    SurfaceQuadVisual,
    NormalizedRenderTargetRect,
    Panel,
    PanelPlacement,
    PathVisual,
    PointVisual,
    StrokeCap,
    StrokeJoin,
    TextAnchorX,
    TextAnchorY,
    TextMarkup,
    TextVisual,
    TickSpec,
    TickSpecKind,
    View3D,
    VisualAttachment,
)

from ._arrays import source_rows
from .semantic import CompiledFigure, SemanticDiagnostic, SemanticImportError

__all__ = [
    "MPLOT3D_DEPTH_DIAGNOSTIC",
    "MPLOT3D_TRANSPARENCY_DIAGNOSTIC",
    "Mplot3DImportError",
    "compile_mplot3d_figure",
    "is_mplot3d_figure",
]

MPLOT3D_DEPTH_DIAGNOSTIC = "mpl.mplot3d.depth.native"
MPLOT3D_TRANSPARENCY_DIAGNOSTIC = "mpl.mplot3d.transparency.wboit_adapted"
DEPTH_ORDER_CAPABILITY = "view3d.depth_order.v1"
_MAX_EXPLICIT_TICKS = 64
_MAX_TICK_LABEL_BYTES = 127  # DVZ_AXES3D_LABEL_SIZE includes the terminating NUL.
_NO_STYLE = (None, "None", "none", "", " ")


class Mplot3DImportError(SemanticImportError):
    """A refused mplot3d semantic, with a stable ``mpl.mplot3d.*`` code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def _refuse(what: str, message: str) -> Never:
    raise Mplot3DImportError(f"mpl.mplot3d.{what}.unsupported", message)


def is_mplot3d_figure(source: Any) -> bool:
    """Whether any axes of the figure is an mplot3d axes (the dispatch guard)."""
    return any(getattr(ax, "name", None) == "3d" for ax in source.axes)


# ---------------------------------------------------------------------------------------
# Preflight: refusals that need no draw
# ---------------------------------------------------------------------------------------

_FAMILIES = {
    "mpl_toolkits.mplot3d.art3d.Line3D": "line",
    "mpl_toolkits.mplot3d.art3d.Path3DCollection": "scatter",
    "mpl_toolkits.mplot3d.art3d.Poly3DCollection": "poly3d",
    "mpl_toolkits.mplot3d.art3d.Line3DCollection": "line3d_collection",
    "mpl_toolkits.mplot3d.art3d.Patch3DCollection": "patch3d_collection",
    "mpl_toolkits.mplot3d.art3d.Patch3D": "patch3d",
    "mpl_toolkits.mplot3d.art3d.PathPatch3D": "pathpatch3d",
    "mpl_toolkits.mplot3d.art3d.Text3D": "text",
    "mpl_toolkits.mplot3d.art3d.QuadContourSet3D": "contour",
    "mpl_toolkits.mplot3d.art3d.TriContourSet3D": "contour",
    "matplotlib.text.Text": "text",
    "matplotlib.legend.Legend": "legend",
}
_SUPPORTED_FAMILIES = ("line", "scatter", "poly3d", "patch3d", "line3d_collection", "contour")


def _type_name(value: object) -> str:
    return f"{type(value).__module__}.{type(value).__qualname__}"


def _family(artist: Any) -> str:
    return _FAMILIES.get(_type_name(artist), type(artist).__name__.lower())


def _preflight_line_legend(ax: Any, legend: Any, context: str) -> None:
    """Check handlers and their actual output before the source layout draw."""
    from matplotlib.legend import Legend
    from matplotlib.legend_handler import HandlerLine2D
    from matplotlib.lines import Line2D
    from matplotlib.offsetbox import DrawingArea, HPacker, TextArea, VPacker
    from matplotlib.patches import FancyBboxPatch
    from matplotlib.text import Text

    if type(legend) is not Legend or getattr(legend, "_custom_handler_map"):
        _refuse("legend", f"{context}: only stock 3D line legends are supported")
    # The global map may override a specific line, Line3D or its Line2D base.
    handlers = legend.get_legend_handler_map()
    defaults = vars(HandlerLine2D())
    for line in ax.lines:
        if line.get_label() and not line.get_label().startswith("_"):
            handler = Legend.get_legend_handler(handlers, line)
            if type(handler) is not HandlerLine2D or vars(handler) != defaults:
                _refuse("legend", f"{context}: custom 3D line legend handlers are unsupported")

    # An explicit proxy or a handler installed when the legend was created
    # can leave custom artists behind even after the global map is restored.
    stock = (Legend, DrawingArea, HPacker, TextArea, VPacker, FancyBboxPatch, Text, Line2D)
    from matplotlib.artist import Artist

    pending: list[Artist] = [legend]
    while pending:
        artist = pending.pop()
        if (
            type(artist) not in stock
            or "draw" in vars(artist)
            or artist.get_path_effects()
            or artist.get_agg_filter() is not None
        ):
            _refuse("legend", f"{context}: expected stock legend artists without draw effects")
        pending.extend(artist.get_children())


def _preflight_contour(artist: Any, ax: Any, context: str) -> None:
    """Check stock 3D contour data before Matplotlib replaces paths with its projection."""
    from matplotlib.transforms import IdentityTransform

    from .artist_checks import _clip_reasons, _effect_reasons

    if _FAMILIES.get(_type_name(artist)) != "contour":
        _refuse("contour", f"{context}: expected stock 3D contours")
    if artist.labelTexts or hasattr(artist, "labelLevelList"):
        _refuse("contour", f"{context}: labelled 3D contours are unsupported")
    if "draw" in vars(artist) or "do_3d_projection" in vars(artist):
        _refuse("contour", f"{context}: custom 3D contour drawing is unsupported")
    if any(dash is not None for _, dash in artist.get_linestyles()):
        _refuse("contour", f"{context}: dashed 3D contours are unsupported")
    # The 3D plane offset is already in _3dverts_codes. A collection offset
    # instead translates (or repeats) a path after camera projection.
    offsets = np.ma.asarray(artist.get_offsets())
    if offsets.shape != (1, 2) or np.ma.is_masked(offsets) or np.any(offsets.data != 0):
        _refuse("contour", f"{context}: expected one unmasked zero collection offset")
    if (
        artist._offset_transform is not None
        and type(artist._offset_transform) is not IdentityTransform
    ):
        _refuse("contour", f"{context}: transformed contour offsets are unsupported")
    reasons = _clip_reasons(artist, ax) + _effect_reasons(artist)
    if reasons:
        _refuse("contour", f"{context}: {', '.join(reasons)}")
    records = getattr(artist, "_3dverts_codes", None)
    expected = len(artist._levels) - 1 if artist.filled else len(artist.levels)
    if records is None or len(records) != expected:
        _refuse("contour", f"{context}: expected one 3D path per contour level")
    for vertices, codes in records:
        if (
            vertices.ndim != 2
            or vertices.shape[1] != 3
            or (artist.filled and (np.ma.is_masked(vertices) or not np.isfinite(vertices).all()))
            or (codes is not None and codes.shape != (len(vertices),))
        ):
            _refuse("contour", f"{context}: invalid 3D contour path")


@contextmanager
def _preserve_projected_artists(axes: list[Any]) -> Iterator[None]:
    # The source transaction covers matplotlib.* collections. Collection3D lives
    # in mpl_toolkits and its layout draw also overwrites the original paths.
    fields = (
        "_paths",
        "_mapped_colors",
        "_edge_is_mapped",
        "_face_is_mapped",
        "_alpha",
        "_facecolors",
        "_edgecolors",
        "_offset_transform",
        "_transform",
    )
    saved = [
        (c, {key: vars(c)[key] for key in fields})
        for ax in axes
        for c in ax.collections
        if _family(c) == "contour"
    ]
    # Projection creates _path2d and may shadow the class-level zorder.
    patches = [
        (patch, vars(patch).copy())
        for ax in axes
        for patch in ax.patches
        if _family(patch) == "patch3d"
    ]
    try:
        yield
    finally:
        for patch, state in patches:
            vars(patch).clear()
            vars(patch).update(state)
        for artist, state in saved:
            vars(artist).update(state)


def _preflight_ticks(axis: Any, context: str) -> None:
    """Source capture can already evaluate tickers while traversing the artist tree."""
    from matplotlib.ticker import LinearLocator, NullLocator

    from .guide_ticks import _check_tick_callbacks

    if axis.get_converter() is not None:
        _refuse("units", f"{context}: unit converters are unsupported")
    try:
        _check_tick_callbacks(axis, context)
    except SemanticImportError as exc:
        _refuse("ticks", str(exc))
    locator = axis.get_major_locator()
    if type(axis.get_minor_locator()) is LinearLocator:
        _refuse("ticks", f"{context}: LinearLocator is supported only for major ticks")
    if type(locator) is LinearLocator:
        # Presets can bypass both the count and the evenly spaced interval, and
        # their mapping can run user code even on an otherwise stock locator.
        if type(locator.presets) is not dict or locator.presets or locator.axis is not axis:
            _refuse("ticks", f"{context}: expected an unshared LinearLocator without presets")
        count = locator.numticks
        if type(count) is not int or not 1 <= count <= _MAX_EXPLICIT_TICKS:
            _refuse("ticks", f"{context}: LinearLocator requires 1 to {_MAX_EXPLICIT_TICKS} ticks")
        if type(getattr(axis, "get_minor_locator")()) is not NullLocator:
            _refuse("ticks", f"{context}: minor ticks are unsupported in 3D")


def _preflight(source: Any) -> list[Any]:
    from matplotlib.figure import Figure
    from matplotlib.layout_engine import PlaceHolderLayoutEngine
    from importlib import import_module

    Axes3D = import_module("mpl_toolkits.mplot3d.axes3d").Axes3D

    from .mplot3d_camera import untested_version_reason

    if type(source) is not Figure:
        _refuse("figure", "compile requires a stock top-level matplotlib Figure")
    reason = untested_version_reason()
    if reason is not None:
        raise Mplot3DImportError("mpl.mplot3d.version.untested", reason)
    if source.subfigs:
        _refuse("subfigure", "subfigures are unsupported")
    if any(type(ax) is not Axes3D for ax in source.axes):
        _refuse(
            "mixed_axes",
            "figures mixing 3D axes with 2D, colorbar or custom axes are unsupported",
        )
    if not 1 <= len(source.axes) <= 9:
        _refuse("layout", "one to nine 3D axes are supported")
    for child in source.get_children():
        if child is not source.patch and child not in source.axes:
            what = (
                "figure_title" if child is getattr(source, "_suptitle", None) else "figure_artist"
            )
            _refuse(what, f"figure-level {type(child).__name__} artists are unsupported")
    engine = source.get_layout_engine()
    # tight_layout() leaves an inert compatibility marker. Its completed boxes
    # still pass the same panel containment and overlap checks as manual positions.
    if engine is not None and not (
        type(engine) is PlaceHolderLayoutEngine
        and "execute" not in vars(engine)
        and engine.adjust_compatible is True
        and engine.colorbar_gridspec is True
    ):
        _refuse("layout", "active or custom layout engines are unsupported for 3D figures")
    from .style_fidelity import figure_style_reasons

    for message in figure_style_reasons(source):
        _refuse("figure_style", message)
    axes = list(source.axes)
    for index, ax in enumerate(axes):
        context = f"axes:{index}"
        if not ax.get_visible():
            _refuse("axes", f"{context}: hidden axes are unsupported")
        if ax.get_axes_locator() is not None:
            _refuse("layout", f"{context}: axes locators are unsupported")
        if getattr(ax, "_vertical_axis") != 2:
            raise Mplot3DImportError(
                "mpl.mplot3d.vertical_axis.unsupported",
                f"{context}: only the z axis may be vertical",
            )
        if not getattr(ax, "computed_zorder"):
            raise Mplot3DImportError(
                "mpl.mplot3d.computed_zorder.unsupported",
                f"{context}: computed_zorder=False (artist-order drawing without depth) has "
                "no native equivalent yet",
            )
        for name in ("x", "y", "z"):
            if getattr(ax, f"get_{name}scale")() != "linear":
                raise Mplot3DImportError(
                    "mpl.mplot3d.scale.unsupported",
                    f"{context}: {name} axis scale {getattr(ax, f'get_{name}scale')()!r}; "
                    "only linear 3D scales are supported",
                )
            _preflight_ticks(getattr(ax, f"{name}axis"), f"{context}:{name}axis")
        if ax.get_shared_x_axes().get_siblings(ax) != [ax] or (
            ax.get_shared_y_axes().get_siblings(ax) != [ax]
        ):
            _refuse("shared_axes", f"{context}: shared 3D axes are unsupported")
        legend = ax.get_legend()
        if ax.patch.get_visible() and ax.patch.get_facecolor() != (1.0, 1.0, 1.0, 1.0):
            _refuse("axes_face", f"{context}: a non-white 3D axes face is unsupported")
        infrastructure = {id(legend), id(ax.patch), *(id(s) for s in ax.spines.values())}
        infrastructure |= {id(ax.xaxis), id(ax.yaxis), id(getattr(ax, "zaxis"))}
        infrastructure |= {
            id(t) for t in (ax.title, getattr(ax, "_left_title"), getattr(ax, "_right_title"))
        }
        for child in ax.get_children():
            if id(child) in infrastructure:
                continue
            family = _family(child)
            if family not in _SUPPORTED_FAMILIES:
                _refuse(
                    family,
                    f"{context}: {type(child).__name__} artists are not supported yet "
                    "(including invisible artists)",
                )
            if getattr(child, "_axlim_clip", False):
                raise Mplot3DImportError(
                    "mpl.mplot3d.axlim_clip.unsupported",
                    f"{context}: axlim_clip=True is unsupported",
                )
            if family == "contour":
                _preflight_contour(child, ax, context)
            if family == "scatter" and getattr(child, "get_depthshade")():
                raise Mplot3DImportError(
                    "mpl.mplot3d.depthshade.unsupported",
                    f"{context}: depthshade=True fades markers by depth and has no native "
                    "equivalent; pass depthshade=False",
                )
        if legend is not None:
            _preflight_line_legend(ax, legend, context)
    return axes


# ---------------------------------------------------------------------------------------
# Families
# ---------------------------------------------------------------------------------------


def _rgba8(colors: Any) -> Any:
    return np.ascontiguousarray(np.rint(np.clip(colors, 0.0, 1.0) * 255.0), dtype=np.uint8)


def _float64(values: Any) -> Any:
    array = np.array(values, dtype=np.float64, copy=True)
    array.setflags(write=False)
    return array


def _opaque(rgba: Any, context: str) -> None:
    """Lines, markers and wireframes: no weighted-transparency variant exists for them."""
    if np.any(np.asarray(rgba, dtype=np.float64)[..., 3] != 1.0):
        raise Mplot3DImportError(
            "mpl.mplot3d.transparency.unsupported",
            f"{context}: translucent 3D lines, markers and wireframes are unsupported; only "
            f"filled surfaces take weighted transparency ({DEPTH_ORDER_CAPABILITY})",
        )


def _translucent(visual: Any) -> bool:
    return (
        isinstance(visual, MeshVisual)
        and visual.color is not None
        and bool(np.any(np.asarray(visual.color, dtype=np.float64)[..., 3] < 255))
    )


def _check_artist(artist: Any, context: str) -> None:
    if artist.get_path_effects() or artist.get_agg_filter() is not None:
        _refuse("effects", f"{context}: path effects and filters are unsupported")
    if artist.get_snap():
        _refuse("snap", f"{context}: forced pixel snapping is unsupported")
    if artist.get_hatch() if hasattr(artist, "get_hatch") else False:
        _refuse("hatch", f"{context}: hatching is unsupported")
    clip = artist.get_clip_path()
    if clip is not None:
        _refuse("clip", f"{context}: clip paths are unsupported")


def _line(artist: Any, visual_id: str, dpi: float, context: str) -> list[Any]:
    """Line3D: source vertices in float64, solid stroke and exact markers."""
    from matplotlib.colors import to_rgba

    from .extraction import _CAPS
    from .markers import _line_markers

    _check_artist(artist, context)
    if not artist.get_visible():
        return []
    xs, ys, zs = artist.get_data_3d()
    xyz = np.column_stack(
        [np.ma.asarray(v, dtype=np.float64).filled(np.nan).ravel() for v in (xs, ys, zs)]
    )
    has_line = artist.get_linestyle() not in _NO_STYLE
    has_markers = artist.get_marker() not in _NO_STYLE
    if not has_line and not has_markers:
        return []
    if artist.get_drawstyle() != "default":
        _refuse("line", f"{context}: step drawstyles are unsupported in 3D")
    if not artist.get_antialiased():
        _refuse("line", f"{context}: aliased lines are unsupported")
    visuals: list[Any] = []
    if has_line:
        if artist.get_linestyle() not in ("-", "solid"):
            _refuse("line", f"{context}: dashed 3D lines are not supported yet")
        rgba = np.asarray(to_rgba(artist.get_color(), artist.get_alpha()), dtype=np.float64)
        _opaque(rgba, context)
        width = float(artist.get_linewidth())
        if not np.isfinite(width) or width <= 0:
            _refuse("line", f"{context}: line width must be finite and positive")
        finite = np.all(np.isfinite(xyz), axis=1)
        edges = np.diff(np.r_[False, finite, False].astype(np.int8))
        runs = [
            xyz[a:b]
            for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))
            if b - a >= 2
        ]
        if runs:
            join = str(artist.get_solid_joinstyle())
            width_px = width * dpi / 72.0
            visuals.append(
                PathVisual(
                    visual_id,
                    _float64(np.concatenate(runs)),
                    tuple(len(run) for run in runs),
                    _rgba8(np.tile(rgba, (len(runs), 1))),
                    width_px,
                    cap=StrokeCap(_CAPS[str(artist.get_solid_capstyle())]),
                    join=StrokeJoin(join),
                    # Agg's miter limit is the stroke width in pixels (see semantic.py).
                    miter_limit=max(width_px, 1.0) if join == "miter" else 4.0,
                    coordinate_space=CoordinateSpace.DATA,
                )
            )
        elif not has_markers:
            _refuse("line", f"{context}: no finite run with at least two vertices")
    if has_markers:
        reasons, data = _line_markers(artist, xyz)
        if reasons:
            _refuse("marker", f"{context}: {'; '.join(reasons)}")
        _opaque(data["marker_colors"], context)
        visuals.append(
            _markers(
                f"{visual_id}:markers",
                data["marker"],
                data["marker_angle"],
                data["marker_positions"],
                data["marker_colors"],
                data["marker_sizes"],
                dpi,
                data["marker_stroke_color"],
                data["marker_stroke_width"],
                data["marker_indices"],
            )
        )
    return visuals


def _markers(
    visual_id: str,
    shape: str | None,
    angle: float,
    positions: Any,
    colors: Any,
    areas: Any,
    dpi: float,
    stroke_color: Any = None,
    stroke_width: float = 0.0,
    source_indices: npt.NDArray[np.int64] | None = None,
) -> PointVisual | MarkerVisual:
    """Screen-facing markers at DATA anchors; sizes are the source extents in pixels.

    A disc is a GSP point (as in the 2D importer), other exact shapes are markers. They are
    never turned into lit world spheres: their pixel size stays what the script asked for.
    """
    pixels = np.ascontiguousarray(np.sqrt(areas) * dpi / 72.0, dtype=np.float32)
    if stroke_color is None and shape is None:
        return PointVisual(
            visual_id,
            _float64(positions),
            colors=_rgba8(colors),
            sizes=pixels,
            coordinate_space=CoordinateSpace.DATA,
            source_indices=source_indices,
        )
    if stroke_color is None:
        return MarkerVisual(
            visual_id,
            _float64(positions),
            MarkerShape(shape),
            fill_colors=_rgba8(colors),
            sizes=pixels,
            angle=float(angle),
            coordinate_space=CoordinateSpace.DATA,
            source_indices=source_indices,
        )
    return MarkerVisual(
        visual_id,
        _float64(positions),
        MarkerShape(shape or "disc"),
        fill_colors=_rgba8(colors),
        sizes=pixels,
        angle=float(angle),
        stroke_color=_rgba8(stroke_color),
        stroke_width=float(stroke_width * dpi / 72.0),
        coordinate_space=CoordinateSpace.DATA,
        source_indices=source_indices,
    )


def _scatter(artist: Any, visual_id: str, dpi: float, context: str) -> list[Any]:
    """Path3DCollection with depthshade off: source offsets, sizes and colours.

    The draw-time state of a Path3DCollection is depth-sorted (``_offsets``, ``_sizes`` and
    the ``get_facecolor`` override). The source order lives in ``_offsets3d``,
    ``_sizes3d`` and ``_linewidths3d`` and in the base PathCollection colour getters.
    """
    from matplotlib.collections import PathCollection
    from matplotlib.transforms import IdentityTransform

    from .markers import _marker_geometry, _stroke_extent

    _check_artist(artist, context)
    if not artist.get_visible():
        return []
    transform = artist.get_transform()
    if not isinstance(transform, IdentityTransform) and not (
        transform.is_affine and np.array_equal(transform.get_affine().get_matrix(), np.eye(3))
    ):
        _refuse("scatter", f"{context}: non-standard marker transform")
    if not np.all(artist.get_antialiased()):
        _refuse("scatter", f"{context}: aliased markers are unsupported")
    paths = artist.get_paths()
    geometry = _marker_geometry(paths[0]) if len(paths) == 1 else "multiple marker paths"
    if isinstance(geometry, str):
        _refuse("marker", f"{context}: {geometry}")
    shape, angle, factor = geometry
    xyz = np.ma.column_stack(
        [np.ma.asarray(v, dtype=np.float64).ravel() for v in artist._offsets3d]
    )
    count = len(xyz)
    if count == 0:
        return []
    valid = ~np.ma.getmaskarray(xyz).any(axis=1) & np.all(np.isfinite(np.ma.getdata(xyz)), axis=1)
    if not valid.any():
        _refuse("scatter", f"{context}: no finite positions")
    positions = np.ma.getdata(xyz)[valid]
    sizes = np.ma.asarray(artist._sizes3d, dtype=np.float64)
    faces = np.asarray(PathCollection.get_facecolor(artist), dtype=np.float64)
    if sizes.size == 0 or np.ma.is_masked(sizes) or not np.all(np.isfinite(sizes.data)):
        _refuse("scatter", f"{context}: missing, masked or nonfinite sizes")
    if np.any(sizes.data <= 0):
        _refuse("scatter", f"{context}: nonpositive sizes")
    if faces.size == 0:
        _refuse("marker", f"{context}: unfilled markers are unsupported")
    areas = np.resize(np.asarray(sizes.data).ravel(), count)[valid] * factor**2
    faces = np.resize(faces, (count, 4))[valid]
    _opaque(faces, context)
    edges = np.asarray(PathCollection.get_edgecolor(artist), dtype=np.float64)
    widths = np.atleast_1d(np.asarray(artist._linewidths3d, dtype=np.float64))
    if edges.size and widths.size:
        edges = np.resize(edges, (count, 4))[valid]
        widths = np.resize(widths, count)[valid]
        stroked = (widths != 0) & (edges[:, 3] != 0)
        if stroked.any():
            if not np.all(np.isfinite(widths)) or np.any(widths < 0):
                _refuse("marker", f"{context}: invalid edge widths")
            if not np.allclose(edges[stroked], faces[stroked], rtol=0, atol=1e-6):
                _refuse("marker", f"{context}: marker edges that differ from the face")
            if any(dashes is not None for _, dashes in artist.get_linestyle()):
                _refuse("marker", f"{context}: dashed marker edges")
            grown = _stroke_extent(
                shape, np.sqrt(areas), widths, str(artist.get_joinstyle() or "round")
            )
            if isinstance(grown, str):
                _refuse("marker", f"{context}: {grown}")
            # An opaque solid stroke in the face colour is exactly a larger marker.
            areas = np.where(stroked, np.asarray(grown) ** 2, areas)
    rows = source_rows(np.flatnonzero(valid))
    return [_markers(visual_id, shape, angle, positions, faces, areas, dpi, source_indices=rows)]


def _surface_fan_safe(
    faces: npt.NDArray[np.float64], counts: npt.NDArray[np.intp]
) -> npt.NDArray[np.bool_]:
    """Triangles and quads whose two fan normals agree need no planar tessellator."""
    safe: npt.NDArray[np.bool_] = counts == 3
    quads = counts == 4
    if np.any(quads):
        a, b, c = np.moveaxis(faces[quads, 1:4] - faces[quads, :1], 1, 0)
        # For a planar quad this proves that the two triangles lie on opposite
        # sides of the diagonal. Ordinary nonplanar surface quads keep their fan.
        safe[quads] = np.einsum("ij,ij->i", np.cross(a, b), np.cross(b, c)) > 0
    return safe


def _planar_faces(polygon: npt.NDArray[np.float64], context: str) -> npt.NDArray[np.intp] | None:
    """Return original vertex indices for a planar fill, or None to keep the surface fan."""
    from .patches import MAX_VERTICES, _ear_clip, _orient, is_simple, signed_area

    # Ignore consecutive duplicates and a closing copy, without rounding or
    # merging distinct DATA samples. Keep indices into the original mesh.
    ids = np.flatnonzero(np.r_[True, np.any(polygon[1:] != polygon[:-1], axis=1)])
    if len(ids) > 1 and np.array_equal(polygon[ids[-1]], polygon[0]):
        ids = ids[:-1]
    if len(ids) < 3:
        return np.empty((0, 3), dtype=np.intp)
    local = polygon[ids] - polygon[ids[0]]
    # Axes can have independent units. A tiny Z span may occupy the entire box.
    scale = np.max(np.abs(local), axis=0)
    if not np.all(np.isfinite(scale)):
        _refuse("poly3d", f"{context}: polygon span exceeds float64")
    scale[scale == 0] = 1.0
    local /= scale
    far = local[np.argmax(np.einsum("ij,ij->i", local, local))]
    normals = np.cross(far, local)
    normal = normals[np.argmax(np.einsum("ij,ij->i", normals, normals))]
    length = float(np.linalg.norm(normal))
    if length == 0:
        if np.any(normals):
            _refuse("poly3d", f"{context}: ambiguous planar polygon normal")
        return np.empty((0, 3), dtype=np.intp)
    normal /= length
    # The source may have a large common translation. Allow its coordinate
    # rounding error in the normal direction when testing for planarity.
    tolerance = 64 * np.finfo(float).eps + 4 * (
        (np.spacing(np.abs(polygon).max(axis=0)) / scale) @ np.abs(normal)
    )
    if np.max(np.abs(local @ normal)) > tolerance:
        return None

    # Dropping the dominant normal coordinate maximizes the projected area.
    # Normalize each surviving dimension for the 2D orientation predicates.
    ring = np.delete(local, np.argmax(np.abs(normal)), axis=1)
    ring /= np.ptp(ring, axis=0)
    area = signed_area(ring)
    direction = 1 if area > 0 else -1
    # A strictly ordered fan within one half-plane covers the ring once.
    # This also handles large convex polygons in linear time.
    if np.all(direction * _orient(ring[0], ring[1], ring[2:]) > 0) and np.all(
        direction * _orient(ring[0], ring[1:-1], ring[2:]) > 0
    ):
        return np.column_stack((np.full(len(ids) - 2, ids[0]), ids[1:-1], ids[2:]))

    if len(ids) > MAX_VERTICES:
        _refuse("poly3d", f"{context}: planar tessellation exceeds {MAX_VERTICES} vertices")
    if not is_simple(ring):
        _refuse("poly3d", f"{context}: self-intersecting or self-touching planar polygon")
    order = list(range(len(ids)))[::direction]
    try:
        clipped = _ear_clip(ring, order, preserve_vertices=True)
    except OverflowError as exc:
        _refuse("poly3d", f"{context}: {exc}")
    if clipped is None or len(clipped) != len(ids) - 2:
        _refuse("poly3d", f"{context}: ambiguous planar polygon triangulation")
    indices = np.asarray(clipped, dtype=np.intp)[:, ::direction]
    a, b, c = np.moveaxis(ring[indices], 1, 0)
    areas = 0.5 * _orient(a, b, c)
    if np.any(direction * areas <= 0) or not np.isclose(areas.sum(), area, rtol=1e-12, atol=0):
        _refuse("poly3d", f"{context}: planar polygon winding or area was not preserved")
    return ids[indices]


def _surface_quads(
    artist: Any,
    visual_id: str,
    context: str,
    report: list[SemanticDiagnostic],
    faces: Any,
    colors: Any,
    edges: Any,
    widths: Any,
) -> list[Any]:
    """Preserve each visible ring before any fill triangulation or projection sorting."""
    from matplotlib.backend_bases import GraphicsContextBase

    if any(not np.isfinite(array).all() for array in (colors, edges, widths)) or np.any(widths < 0):
        _refuse("poly3d", f"{context}: expected finite polygon colors and nonnegative widths")
    if any(np.any((array < 0) | (array > 1)) for array in (colors, edges)):
        _refuse("poly3d", f"{context}: polygon colors outside [0,1]")
    # Collections cycle each style independently in source polygon order.
    indices = np.arange(len(faces))
    fills = colors[indices % len(colors)]
    strokes = edges[indices % len(edges)]
    stroke_widths = widths[indices % len(widths)]
    if np.any(fills[:, 3] != 1.0) or np.any((strokes[:, 3] != 1.0) & (strokes[:, 3] != 0.0)):
        _refuse(
            "poly3d",
            f"{context}: stroked polygon edges require opaque faces and opaque or disabled edges",
        )
    dpi = float(artist.axes.figure.dpi)
    join = artist.get_joinstyle() or GraphicsContextBase().get_joinstyle()
    try:
        visual = SurfaceQuadVisual(
            visual_id,
            faces,
            _rgba8(fills),
            _rgba8(strokes),
            stroke_widths * (dpi / 72.0),
            tuple(range(len(faces))),
            join=StrokeJoin(join),
        )
    except (ValueError, TypeError) as exc:
        _refuse("poly3d", f"{context}: unsupported stroked polygon edges: {exc}")
    report.append(
        SemanticDiagnostic(
            "mpl.mplot3d.surface_quad",
            "Original solid rings and faces share depth. Native edge coverage and occlusion may differ from antialiased painter sorting.",
            context,
        )
    )
    return [visual]


def _polygons(
    artist: Any, visual_id: str, context: str, report: list[SemanticDiagnostic]
) -> list[Any]:
    """Poly3DCollection (plot_surface, plot_trisurf, ...): an unlit, depth-tested mesh.

    Each source polygon keeps its float64 vertices and its own colour (Matplotlib's mapped
    or light-shaded colour, in source order). Planar fills use interior triangles. Matplotlib
    sorts polygons back to front instead; the approved native order draws them with real
    depth, so crossing surfaces cut each other correctly.

    Translucent colours keep their alpha. Such a mesh tests depth against opaque data but
    does not write it: the session blends translucent fragments order-independently, and
    ``require_mplot3d_capabilities`` refuses sessions that cannot.
    """
    _check_artist(artist, context)
    if not artist.get_visible():
        return []
    if artist._codes3d is not None:
        _refuse("poly3d", f"{context}: polygons with path codes are unsupported")
    faces = np.asarray(artist._faces, dtype=np.float64)
    if faces.ndim != 3 or faces.shape[-1] != 3 or len(faces) == 0:
        return []
    invalid = np.broadcast_to(np.asarray(artist._invalid_vertices), faces.shape[:2])
    counts = (~invalid).sum(axis=1)
    if np.any(invalid & (np.cumsum(~invalid, axis=1) < counts[:, None])):
        _refuse("poly3d", f"{context}: polygons with interior invalid vertices are unsupported")
    if not np.all(np.isfinite(faces[~invalid])):
        _refuse("poly3d", f"{context}: nonfinite polygon vertices are unsupported")
    offsets = np.ma.asarray(artist.get_offsets())
    if offsets.shape != (1, 2) or np.ma.is_masked(offsets) or np.any(offsets.data != 0):
        _refuse("poly3d", f"{context}: expected one unmasked zero polygon offset")
    edges = np.asarray(artist._edgecolor3d, dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=np.float64))
    colors = np.asarray(artist._facecolor3d, dtype=np.float64).reshape(-1, 4)
    if type(artist._original_edgecolor) is str and artist._original_edgecolor.lower() == "face":
        edges = colors
    if edges.size and np.any(edges[:, 3] > 0) and np.any(widths > 0):
        from matplotlib.transforms import IdentityTransform

        if not artist._closed or faces.shape[1] != 4 or np.any(counts != 4):
            _refuse("poly3d", f"{context}: stroked polygon edges require closed four-corner faces")
        if len(colors) == 0:
            _refuse("poly3d", f"{context}: edge-only polygon collections are unsupported")
        if (
            artist.get_transform() is not artist.axes.transData
            or type(artist.get_offset_transform()) is not IdentityTransform
        ):
            _refuse("poly3d", f"{context}: transformed polygon rings are unsupported")
        if any(dash is not None for _, dash in artist.get_linestyles()):
            _refuse("poly3d", f"{context}: dashed polygon rings are unsupported")
        return _surface_quads(artist, visual_id, context, report, faces, colors, edges, widths)
    if colors.size == 0:
        return []
    colors = np.broadcast_to(colors.reshape(-1, 4), (len(faces), 4)) if len(colors) == 1 else colors
    if len(colors) != len(faces):
        _refuse("poly3d", f"{context}: face colours do not match the polygons")
    return _filled_mesh(artist, visual_id, context, report, faces, counts, colors)


def _patch3d(
    artist: Any, visual_id: str, context: str, report: list[SemanticDiagnostic]
) -> list[Any]:
    """Axes3D.bar converts rectangles into closed, unprojected Patch3D rings."""
    _check_artist(artist, context)
    if not artist.get_visible():
        return []
    from .artist_checks import _clip_reasons, _effect_reasons

    reasons = _clip_reasons(artist, artist.axes) + _effect_reasons(artist)
    if reasons:
        _refuse("patch3d", f"{context}: {', '.join(reasons)}")
    if artist.get_transform() is not artist.axes.transData:
        _refuse("patch3d", f"{context}: transformed patches are unsupported")
    ring = np.asarray(artist._segment3d, dtype=np.float64)
    # Matplotlib omits the redundant closing copy on zero-height bars.
    if ring.shape == (4, 3) and np.array_equal(ring[0], ring[-1]):
        ring = np.vstack((ring, ring[0]))
    if ring.shape != (5, 3) or not np.isfinite(ring).all() or not np.array_equal(ring[0], ring[-1]):
        _refuse("patch3d", f"{context}: expected a closed four-corner patch")
    # Require axis-aligned bar geometry. Degenerate, unpainted fills are
    # removed by the shared tessellator, without losing visible outlines.
    sides = np.diff(ring, axis=0)
    if np.any(np.count_nonzero(sides, axis=1) > 1) or not np.array_equal(sides[:2], -sides[2:]):
        _refuse("patch3d", f"{context}: expected an axis-aligned rectangle")
    faces = ring[None, :4]
    colors = np.asarray([artist.get_facecolor()], dtype=np.float64)
    edges = np.asarray([artist.get_edgecolor()], dtype=np.float64)
    widths = np.asarray([artist.get_linewidth()], dtype=np.float64)
    if edges[0, 3] and widths[0] and artist.get_linestyle() not in _NO_STYLE:
        if artist.get_linestyle() not in ("-", "solid"):
            _refuse("patch3d", f"{context}: dashed patch edges are unsupported")
        return _surface_quads(artist, visual_id, context, report, faces, colors, edges, widths)
    if not colors[0, 3]:
        return []
    return _filled_mesh(artist, visual_id, context, report, faces, np.array([4]), colors)


def _filled_mesh(
    artist: Any,
    visual_id: str,
    context: str,
    report: list[SemanticDiagnostic],
    faces: Any,
    counts: Any,
    colors: Any,
) -> list[MeshVisual]:
    if np.any(artist.get_antialiased()):
        report.append(
            SemanticDiagnostic(
                "mpl.mplot3d.antialiased_polygon_seams",
                "Filled polygons form a watertight native mesh. Matplotlib Agg can show "
                "background seams between antialiased polygons; these are not requested "
                "edge strokes.",
                context,
            )
        )
    keep = counts >= 3
    positions, triangles, face_colors = [], [], []
    start = 0
    safe = _surface_fan_safe(faces, counts)
    for polygon, count, rgba, fan in zip(
        faces[keep], counts[keep], colors[keep], safe[keep], strict=True
    ):
        points = polygon[:count]
        indices = None if fan else _planar_faces(points, context)
        if indices is None:
            indices = np.column_stack(
                [np.zeros(count - 2, dtype=np.intp), np.arange(1, count - 1), np.arange(2, count)]
            )
        positions.append(points)
        triangles.append(indices + start)
        face_colors.append(np.tile(rgba, (len(indices), 1)))
        start += count
    if not positions:
        return []
    vertices = np.concatenate(positions)
    triangles_all = np.concatenate(triangles)
    corners = vertices[triangles_all]
    area2 = np.linalg.norm(
        np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1
    )
    # Zero-area triangles (for example the pole quads of a sphere) paint nothing in
    # Matplotlib either; GSP refuses them, so they are dropped.
    painted = area2 > 0
    if not painted.any():
        return []
    translucent = bool(np.any(_rgba8(colors[keep])[:, 3] < 255))
    return [
        MeshVisual(
            visual_id,
            _float64(vertices),
            np.ascontiguousarray(triangles_all[painted], dtype=np.uint32),
            CoordinateSpace.DATA,
            color=_rgba8(np.concatenate(face_colors)[painted]),
            color_mode=MeshColorMode.FACE,
            shading=MeshShading.UNLIT_RGBA,
            face_culling=FaceCulling.NONE,
            depth_test=DepthMode.ENABLED,
            depth_write=DepthMode.DISABLED if translucent else DepthMode.ENABLED,
        )
    ]


def _filled_contours(artist: Any, visual_id: str, context: str) -> list[MeshVisual]:
    """Tessellate unlinked, opaque intervals in their original DATA planes."""
    from matplotlib.path import Path

    from .extraction import _contour_filled

    if artist.colorbar is not None:
        _refuse("contour", f"{context}: linked 3D contour colorbars are unsupported")
    records = artist._3dverts_codes
    # Plane heights are authored geometry. They may be fixed offsets, and for
    # log or extended intervals they need not equal the colour representatives.
    constant = np.ones(3, dtype=bool)
    for vertices, _ in records:
        if len(vertices):
            constant &= np.all(vertices == vertices[0], axis=0)
    if np.count_nonzero(constant) != 1:
        _refuse("contour", f"{context}: expected parallel coordinate planes")
    normal = int(np.flatnonzero(constant)[0])
    plane = np.flatnonzero(~constant)
    heights = np.array([points[0, normal] for points, _ in records if len(points)])
    with np.errstate(over="ignore"):
        native = heights.astype(np.float32)
    if not np.all(np.isfinite(native)) or len(np.unique(native)) != len(np.unique(heights)):
        _refuse("contour", f"{context}: contour planes collapse at float32 precision")
    paths = [Path(vertices[:, plane], codes) for vertices, codes in records]
    reasons, data = _contour_filled(artist, artist.axes, plane_paths=paths)
    if reasons:
        _refuse("contour", f"{context}: {', '.join(reasons)}")
    positions = np.empty((len(data["positions"]), 3), dtype=np.float64)
    positions[:, plane] = data["positions"]
    start = 0
    for (vertices, _), length in zip(records, data["contour_interval_lengths"], strict=True):
        if length:
            positions[start : start + length, normal] = vertices[0, normal]
        start += length
    # Use one mesh so that all planes share depth ordering, including when
    # looking at the underside. Triangles keep their source interval colour.
    return [
        MeshVisual(
            visual_id,
            _float64(positions),
            np.arange(len(positions), dtype=np.uint32).reshape(-1, 3),
            CoordinateSpace.DATA,
            color=_rgba8(data["colors"][::3]),
            color_mode=MeshColorMode.FACE,
            shading=MeshShading.UNLIT_RGBA,
            face_culling=FaceCulling.NONE,
            depth_test=DepthMode.ENABLED,
            depth_write=DepthMode.ENABLED,
        )
    ]


def _contours(artist: Any, visual_id: str, dpi: float, context: str) -> list[PathVisual]:
    """Reuse contour splitting on the original DATA coordinates, including zdir and offset."""
    from .extraction import _contour_lines
    from .visual_compiler import _agg_miter_limit, _consecutive

    if not artist.get_visible():
        return []
    if np.asarray(artist.get_facecolor()).size:
        _refuse("contour", f"{context}: contour faces are unsupported")
    _opaque(artist.get_edgecolor(), context)
    reasons, data = _contour_lines(artist, artist.axes, paths3d=artist._3dverts_codes)
    if reasons:
        _refuse("contour", f"{context}: {', '.join(reasons)}")
    if not data:
        return []  # All levels empty. The panel still owns its box and guide.
    lengths = data["path_lengths"]
    starts = np.concatenate([[0], np.cumsum(lengths)])
    # Agg derives each miter limit from that run's pixel width. GSP has
    # one limit per visual, so only adjacent equal widths can share it.
    keys = list(data["widths"]) if data["join"] == "miter" else list(data["closed"])
    groups = _consecutive(keys)
    paths = []
    for index, runs in enumerate(groups):
        # A round cap at the repeated first point reproduces a round seam join.
        first, stop = runs[0], runs[-1] + 1
        widths = data["widths"][first:stop] * dpi / 72.0
        paths.append(
            PathVisual(
                visual_id if len(groups) == 1 else f"{visual_id}:{index}",
                data["positions"][starts[first] : starts[stop]],
                lengths[first:stop],
                _rgba8(data["colors"][first:stop]),
                np.asarray(widths, dtype=np.float32),
                cap=StrokeCap.ROUND if data["closed"][first] else StrokeCap(data["cap"]),
                join=StrokeJoin(data["join"]),
                miter_limit=_agg_miter_limit(widths, data["join"]),
                coordinate_space=CoordinateSpace.DATA,
            )
        )
    return paths


def _segments(artist: Any, visual_id: str, dpi: float, context: str) -> list[Any]:
    """Line3DCollection (plot_wireframe, ...): solid polylines with per-line colour and width."""
    from matplotlib.collections import LineCollection

    _check_artist(artist, context)
    if not artist.get_visible():
        return []
    if any(dashes is not None for _, dashes in artist.get_linestyle()):
        _refuse("line3d_collection", f"{context}: dashed 3D line collections are unsupported")
    if not np.all(artist.get_antialiased()):
        _refuse("line3d_collection", f"{context}: aliased 3D line collections are unsupported")
    if np.asarray(LineCollection.get_facecolor(artist)).size and np.any(
        np.asarray(LineCollection.get_facecolor(artist))[..., 3] > 0
    ):
        _refuse("line3d_collection", f"{context}: filled 3D line collections are unsupported")
    lines = [np.ma.asarray(line, dtype=np.float64) for line in artist._segments3d]
    count = len(lines)
    if count == 0:
        return []
    colors = np.asarray(LineCollection.get_color(artist), dtype=np.float64).reshape(-1, 4)
    widths = np.atleast_1d(np.asarray(artist.get_linewidth(), dtype=np.float64))
    if colors.size == 0 or not len(widths):
        return []
    colors = np.resize(colors, (count, 4))
    widths = np.resize(widths, count)
    if np.any(~np.isfinite(widths)) or np.any(widths < 0):
        _refuse("line3d_collection", f"{context}: invalid line widths")
    runs, run_colors, run_widths = [], [], []
    for line, rgba, width in zip(lines, colors, widths):
        if line.ndim != 2 or line.shape[1] != 3:
            _refuse("line3d_collection", f"{context}: segments are not (N, 3)")
        if width == 0 or rgba[3] == 0:
            continue
        xyz = line.filled(np.nan)
        finite = np.all(np.isfinite(xyz), axis=1)
        edges = np.diff(np.r_[False, finite, False].astype(np.int8))
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            if b - a >= 2:
                runs.append(xyz[a:b])
                run_colors.append(rgba)
                run_widths.append(width)
    if not runs:
        return []
    _opaque(np.asarray(run_colors), context)
    from .extraction import _CAPS

    cap = StrokeCap(_CAPS[str(artist.get_capstyle() or "butt")])  # Agg collection default
    join = str(artist.get_joinstyle() or "round")
    widths_px = np.asarray(run_widths, dtype=np.float32) * dpi / 72.0
    return [
        PathVisual(
            visual_id,
            _float64(np.concatenate(runs)),
            tuple(len(run) for run in runs),
            _rgba8(np.asarray(run_colors)),
            np.ascontiguousarray(widths_px, dtype=np.float32),
            cap=cap,
            join=StrokeJoin(join),
            miter_limit=max(float(widths_px.min()), 1.0) if join == "miter" else 4.0,
            coordinate_space=CoordinateSpace.DATA,
        )
    ]


# ---------------------------------------------------------------------------------------
# Guides
# ---------------------------------------------------------------------------------------


def _plain_text(text: Any, context: str) -> str:
    """Tick-label text: always the plain path (PLAN-MATH-1 M5)."""
    from .mathtext import plain_tick_label

    if text.get_visible():
        plain_tick_label(text, context)
    return _guide_text(text, context)[0]


def _guide_text(text: Any, context: str) -> tuple[str, TextMarkup]:
    """Drawn label or title string with its GSP markup, as Matplotlib reads it.

    A plain reading is a detached copy with Matplotlib's ``\\$`` normalization.
    """
    from .mathtext import source_text
    from .guide_ticks import _check_guide_font

    value = str(text.get_text()) if text.get_visible() else ""
    value, markup = source_text(text, context, value)
    if value:
        try:
            _check_guide_font(text, context)
        except SemanticImportError as exc:
            _refuse("text", str(exc))
    return value, markup


def _tick_spec(axis: Any, limits: tuple[float, float], context: str) -> TickSpec:
    """Auto ticks follow the native camera; script-fixed ticks travel as explicit values."""
    from matplotlib.ticker import AutoLocator, FixedLocator, LinearLocator, ScalarFormatter

    locator, formatter = axis.get_major_locator(), axis.get_major_formatter()
    if type(locator) is AutoLocator and type(formatter) is ScalarFormatter:
        return TickSpec(TickSpecKind.AUTO_LINEAR_NICE_V0)
    if type(locator) not in (FixedLocator, LinearLocator):
        _refuse(
            "ticks",
            f"{context}: tick locator {type(locator).__name__} is unsupported; "
            "use the default, LinearLocator or set_[xyz]ticks",
        )
    lo, hi = limits
    values = [float(v) for v in axis.get_majorticklocs() if lo <= v <= hi]
    if type(locator) is LinearLocator and (
        tuple(axis.get_view_interval()) != limits or len(values) != locator.numticks
    ):
        _refuse("ticks", f"{context}: LinearLocator must resolve inside the unchanged data box")
    if not values:
        # GSP draws an axis line, ticks and labels together (Axis3DSpec.axis_visible).
        _refuse("ticks", f"{context}: an axis line without ticks has no native equivalent")
    if len(values) > _MAX_EXPLICIT_TICKS:
        _refuse("ticks", f"{context}: more than {_MAX_EXPLICIT_TICKS} explicit ticks")
    labels = [str(label) for label in formatter.format_ticks(values)]
    offset = formatter.get_offset() if hasattr(formatter, "get_offset") else ""
    if offset:
        _refuse("ticks", f"{context}: tick offset text {offset!r} is unsupported")
    if any(_is_math_label(label) for label in labels):
        _refuse("text", f"{context}: TeX/math tick labels are unsupported")
    from .mathtext import plain_tick_labels

    artists = axis.get_ticklabels()
    if type(locator) is LinearLocator and [artist.get_text() for artist in artists] != labels:
        _refuse("ticks", f"{context}: expected one visible label per LinearLocator tick")
    plain = plain_tick_labels(tuple(labels), artists, context)
    if type(locator) is LinearLocator and any(
        "\x00" in label or len(label.encode("utf-8")) > _MAX_TICK_LABEL_BYTES for label in plain
    ):
        _refuse("ticks", f"{context}: LinearLocator tick labels exceed native string capacity")
    return TickSpec(TickSpecKind.EXPLICIT, tuple(values), plain)


def _is_math_label(label: str) -> bool:
    from .guide_ticks import _is_math

    return _is_math(label)


def _same(values: list[Any], what: str, context: str) -> Any:
    first = values[0]
    if any(v != first for v in values[1:]):
        _refuse("guide_style", f"{context}: {what} differs between the x, y and z axes")
    return first


def _rgba(color: Any) -> tuple[float, float, float, float]:
    from matplotlib.colors import to_rgba

    return tuple(float(v) for v in to_rgba(color))  # type: ignore[return-value]


def _guide(
    ax: Any, guide_id: str, view: View3D, dpi: float, context: str
) -> tuple[Axes3DGuide | None, list[str]]:
    """One Axes3DGuide from the source axes; native code owns its geometry and text."""
    if not ax._axis3don:
        return None, ["axes switched off: data box only, no panes, grid, ticks or labels"]
    assert view.data_box is not None
    notes = []
    axes = (ax.xaxis, ax.yaxis, ax.zaxis)
    specs = []
    for name, axis, limits in zip("xyz", axes, view.data_box.limits):
        where = f"{context}:{name}axis"
        if not axis.get_visible():
            _refuse("axis_visibility", f"{where}: individually hidden 3D axes are unsupported")
        if axis.get_converter() is not None:
            _refuse("units", f"{where}: unit converters are unsupported")
        pane = axis.pane
        label, label_markup = _guide_text(axis.label, f"{where}:label")
        specs.append(
            Axis3DSpec(
                label_text=label or None,
                label_markup=label_markup,
                tick_spec=_tick_spec(axis, limits, where),
                grid_visible=bool(ax._draw_grid),
                pane_visible=bool(pane.get_visible()),
                pane_color=_rgba(pane.get_facecolor()),
            )
        )
    tick_labels = [axis.get_ticklabels() for axis in axes]
    for labels in tick_labels:
        for label in labels:
            _plain_text(label, f"{context}:tick label")
    label_sizes = [float(axis.label.get_fontsize()) for axis in axes]
    sizes = [float(labels[0].get_fontsize()) for labels in tick_labels if labels]
    tick_px = _same(sizes, "tick label size", context) * dpi / 72.0 if sizes else None
    label_px = _same(label_sizes, "axis label size", context) * dpi / 72.0
    for kind, colors in (
        ("axis label colour", [_rgba(axis.label.get_color()) for axis in axes]),
        (
            "tick label colour",
            [_rgba(labels[0].get_color()) for labels in tick_labels if labels],
        ),
    ):
        if colors and any(c != (0.0, 0.0, 0.0, 1.0) for c in colors):
            _refuse("guide_style", f"{context}: {kind} other than black is unsupported")
    grid = [axis._axinfo["grid"] for axis in axes]
    if any(item.get("linestyle", "-") not in ("-", "solid") for item in grid):
        _refuse("guide_style", f"{context}: dashed 3D grids are unsupported")
    grid_color = _same([_rgba(item["color"]) for item in grid], "grid colour", context)
    grid_width = _same([float(item["linewidth"]) for item in grid], "grid width", context)
    lines = [axis.line for axis in axes]
    line_color = _same([_rgba(line.get_color()) for line in lines], "axis line colour", context)
    style = Axes3DGuideStyle(
        tick_label_font_size_px=tick_px,
        axis_label_font_size_px=label_px,
        grid_width_px=grid_width * dpi / 72.0,
        grid_color=grid_color,
        axis_line_color=line_color,
    )
    offsets = [
        f"{name}: {axis.get_major_formatter().get_offset()}"
        for name, axis, spec in zip("xyz", axes, specs)
        if spec.tick_spec.kind is TickSpecKind.AUTO_LINEAR_NICE_V0
        and axis.get_major_formatter().get_offset()
    ]
    if offsets:
        notes.append(
            "automatic native tick labels show absolute values; Matplotlib's tick offset "
            f"text is not drawn ({', '.join(offsets)})"
        )
    if any(spec.pane_color is not None and spec.pane_color[3] < 1.0 for spec in specs):
        notes.append(
            "translucent Matplotlib pane colours are pre-blended with the background "
            "(native panes are opaque in v1)"
        )
    x, y, z = specs
    guide = Axes3DGuide(guide_id, view.id, view.data_box.limits, axes=(x, y, z), style=style)
    return guide, notes


# ---------------------------------------------------------------------------------------
# Figure
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Panel3D:
    panel: Panel
    placement: PanelPlacement
    view: View3D
    guide: Axes3DGuide | None
    legend: LegendGuide | None
    title: TextVisual | None
    visuals: tuple[Any, ...]


def _panel_rects(
    axes: list[Any], width: float, height: float
) -> tuple[list[tuple[float, float, float, float]], list[bool]]:
    """Native panels in display pixels ``(x0, y0, w, h)``, y up, one per axes.

    Matplotlib draws 3D tick labels, axis labels and titles outside the square axes box,
    while a native panel clips its guides. Each panel is therefore the largest rectangle
    around its axes box that stays inside the figure and inside the axes' cell: neighbours
    facing each other split the gap between their boxes at its midpoint. Panels never
    overlap (GSP explicit layout v1).

    GSP perspective has no lens shift, so a perspective panel is centred on Matplotlib's
    principal point (where the view axis meets the screen), which makes its camera exact.
    When a rectangle with that centre cannot cover the axes box inside the cell (a box
    touching the figure edge), the panel is centred on the box and the camera aims at it
    (W3, sub-pixel); the second list is False for those panels. Orthographic panels are
    centred on the box and are always exact.
    """
    from .mplot3d_camera import principal_point_px

    boxes = [tuple(float(v) for v in ax.bbox.extents) for ax in axes]  # x0, y0, x1, y1
    cells = []
    exact: list[bool] = []
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        if not (x0 < x1 and y0 < y1):
            _refuse("layout", f"axes:{i}: 3D axes must have positive extent")
        if x0 < -1e-6 or y0 < -1e-6 or x1 > width + 1e-6 or y1 > height + 1e-6:
            _refuse("layout", f"axes:{i}: 3D axes extending beyond the figure are unsupported")
        cell = [0.0, 0.0, width, height]
        for j, (a0, b0, a1, b1) in enumerate(boxes):
            if j == i:
                continue
            facing_x = min(y1, b1) > max(y0, b0)  # overlapping rows: left/right neighbours
            facing_y = min(x1, a1) > max(x0, a0)
            if facing_x and facing_y:
                _refuse("layout", f"axes:{i}: overlapping 3D axes are unsupported")
            if facing_x and a0 >= x1:
                cell[2] = min(cell[2], 0.5 * (x1 + a0))
            elif facing_x and a1 <= x0:
                cell[0] = max(cell[0], 0.5 * (a1 + x0))
            elif facing_y and b0 >= y1:
                cell[3] = min(cell[3], 0.5 * (y1 + b0))
            elif facing_y and b1 <= y0:
                cell[1] = max(cell[1], 0.5 * (b1 + y0))
        # A hair inside the cell, so neighbours sharing a midpoint never touch after rounding.
        hair_w, hair_h = 1e-6 * width, 1e-6 * height
        centred = (0.5 * (x0 + x1), 0.5 * (y0 + y1))
        rect = None
        if not np.isinf(float(axes[i]._focal_length)):
            cx, cy = principal_point_px(axes[i])
            half_w = min(cx - cell[0], cell[2] - cx) - hair_w
            half_h = min(cy - cell[1], cell[3] - cy) - hair_h
            if cx - half_w <= x0 and cx + half_w >= x1 and cy - half_h <= y0 and cy + half_h >= y1:
                rect = (cx - half_w, cy - half_h, 2.0 * half_w, 2.0 * half_h)
        exact.append(rect is not None or np.isinf(float(axes[i]._focal_length)))
        if rect is None:
            cx, cy = centred
            half_w = max(min(cx - cell[0], cell[2] - cx) - hair_w, 0.5 * (x1 - x0))
            half_h = max(min(cy - cell[1], cell[3] - cy) - hair_h, 0.5 * (y1 - y0))
            rect = (cx - half_w, cy - half_h, 2.0 * half_w, 2.0 * half_h)
        cells.append(rect)
    for i, a in enumerate(cells):
        for j, b in enumerate(cells[:i]):
            if (
                min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0]) + 1e-6
                and min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1]) + 1e-6
            ):
                _refuse("layout", f"axes:{i} and axes:{j}: 3D panels would overlap")
    return cells, exact


def _snap_to_target(
    rect: tuple[float, float, float, float], size: tuple[float, float], target_px: tuple[int, int]
) -> tuple[tuple[float, float, float, float], NormalizedRenderTargetRect]:
    """``rect`` (display px, y up) with the edges GSP resolves for its placement.

    GSP quantizes normalized panel edges to whole logical pixels
    (``Q(u, N) = min(N, max(0, floor(u * N + 0.5)))``); the camera is derived from the
    rectangle the backends will actually use.
    """
    import math

    def q(u: float, n: int) -> int:
        return min(n, max(0, math.floor(u * n + 0.5)))

    x0, y0, w, h = rect
    (width, height), (nw, nh) = size, target_px
    left, right = q(x0 / width, nw), q((x0 + w) / width, nw)
    top, bottom = q(1.0 - (y0 + h) / height, nh), q(1.0 - y0 / height, nh)
    camera_rect = (
        left * width / nw,
        (nh - bottom) * height / nh,
        (right - left) * width / nw,
        (bottom - top) * height / nh,
    )

    # Compute both sides from the same integer edge. Reversing the camera
    # transform independently can turn a shared edge into a tiny overlap.
    def span(start: float, end: float) -> float:
        length = end - start
        return math.nextafter(length, 0.0) if start + length > end else length

    x, y = left / nw, top / nh
    return camera_rect, NormalizedRenderTargetRect(x, y, span(x, right / nw), span(y, bottom / nh))


def _title(
    ax: Any, visual_id: str, rect: tuple[float, float, float, float], dpi: float, context: str
) -> TextVisual | None:
    """The axes title as native text at Matplotlib's own anchor in the panel.

    A GSP panel title guide reserves a band above the plot rectangle, which would shrink the
    3D camera window; the title is placed instead at Matplotlib's resolved anchor (centre,
    baseline) in panel NDC, with its source size and colour.
    """
    from matplotlib.colors import to_rgba

    for side in (getattr(ax, "_left_title"), getattr(ax, "_right_title")):
        if side.get_visible() and side.get_text():
            _refuse("title", f"{context}: left/right titles are unsupported on 3D axes")
    title = ax.title
    text, markup = _guide_text(title, f"{context}:title")
    if not text:
        return None
    if title.get_rotation() != 0:
        _refuse("title", f"{context}: rotated titles are unsupported")
    lines = text.split("\n")
    if (len(lines) > 1 and not default_line_spacing(title)) or any(
        not line.strip() for line in lines
    ):
        _refuse("title", f"{context}: blank title lines or custom line spacing are unsupported")
    if title.get_horizontalalignment() != "center" or title.get_verticalalignment() != "baseline":
        _refuse("title", f"{context}: realigned 3D titles are unsupported")
    x, y = title.get_transform().transform(title.get_unitless_position())
    x0, y0, w, h = rect
    ndc = (2.0 * (x - x0) / w - 1.0, 2.0 * (y - y0) / h - 1.0)
    if not all(-1.0 <= v <= 1.0 for v in ndc):
        _refuse("title", f"{context}: the title anchor lies outside the native panel")
    size_px = float(title.get_fontsize()) * dpi / 72.0
    rgba = np.asarray(to_rgba(title.get_color(), title.get_alpha()), dtype=np.float64)
    if rgba[3] != 1.0:
        _refuse("title", f"{context}: translucent titles are unsupported")
    # Matplotlib stacks lines upward from the baseline of the last line, 1.2 em apart.
    count = len(lines)
    positions = [(ndc[0], ndc[1] + 2.0 * (count - 1 - k) * 1.2 * size_px / h) for k in range(count)]
    return TextVisual(
        visual_id,
        tuple(lines),
        _float64(positions),
        CoordinateSpace.NDC,
        _rgba8(np.tile(rgba, (count, 1))),
        font_size_px=size_px,
        anchor_x=TextAnchorX.CENTER,
        anchor_y=TextAnchorY.BASELINE,
        markup=markup,
    )


def _line_handle_style(line: Any, marker_scale: float) -> tuple[Any, ...]:
    """Stock HandlerLine2D scales marker size but leaves edge width unchanged."""
    from matplotlib.colors import to_rgba

    alpha = line.get_alpha()
    return (
        line.get_linestyle(),
        line.get_linewidth(),
        line.get_solid_capstyle(),
        to_rgba(line.get_color(), alpha),
        line.get_marker(),
        line.get_markersize() * marker_scale,
        line.get_fillstyle(),
        to_rgba(line.get_markerfacecolor(), alpha),
        to_rgba(line.get_markeredgecolor(), alpha),
        line.get_markeredgewidth(),
    )


def _line_legend(
    ax: Any, index: int, panel_id: str, line_ids: dict[int, str], line_visuals: dict[str, list[str]]
) -> LegendGuide | None:
    """Only stock line entries that can be traced to this panel's emitted geometry."""
    from matplotlib.lines import Line2D

    from .legends import legend_guide_from_record, legend_record

    legend = ax.get_legend()
    if legend is None or not legend.get_visible():
        return None
    context = f"axes:{index}"
    reasons, record = legend_record(legend, ax, ax.figure, line_ids)
    if reasons:
        _refuse("legend", f"{context}: {'; '.join(reasons)}")
    if record is None or any(not entry["artist_ids"] for entry in record["entries"]):
        _refuse("legend", f"{context}: entries must trace to plotted 3D lines")
    # Matplotlib stores the drawn copies, not the original handles. A proxy
    # sharing a label with a plotted line must not acquire a misleading link.
    lines, _ = ax.get_legend_handles_labels()
    for line, handle, text in zip(lines, legend.legend_handles, legend.get_texts(), strict=True):
        if (
            type(handle) is not Line2D
            or not handle.get_visible()
            or not text.get_visible()
            or handle.get_label() != line.get_label()
            or _line_handle_style(handle, 1.0) != _line_handle_style(line, legend.markerscale)
        ):
            _refuse("legend", f"{context}: expected a matching stock 3D line handle")
    return legend_guide_from_record(record, index, panel_id, line_visuals.__getitem__)


def _compile_axes(
    ax: Any,
    index: int,
    dpi: float,
    rect: tuple[float, float, float, float],
    allocation: NormalizedRenderTargetRect,
) -> tuple[_Panel3D, list[SemanticDiagnostic]]:
    from .mplot3d_camera import axes_data_box, axes_view3d

    context = f"axes:{index}"
    for name in "xyz":
        lo, hi = getattr(ax, f"get_{name}lim3d")()
        if not lo < hi:
            raise Mplot3DImportError(
                "mpl.mplot3d.limits.reversed.unsupported",
                f"{context}: {name} limits ({lo}, {hi}) are reversed or empty",
            )
    panel_id = f"mpl:panel:{index}"
    view = axes_view3d(ax, f"mpl:view3d:{index}", panel_id, axes_data_box(ax), rect)
    guide, notes = _guide(ax, f"mpl:axes3d:{index}", view, dpi, context)
    report = [SemanticDiagnostic("mpl.mplot3d.adapted", note, context) for note in notes]
    visuals: list[Any] = []
    children = [c for c in ax.get_children() if _family(c) in _SUPPORTED_FAMILIES]
    line_ids: dict[int, str] = {}
    line_visuals: dict[str, list[str]] = {}
    for order, child in enumerate(children):
        visual_id = f"mpl:artist:{index}:{order}"
        where = f"{context}:artist:{order}"
        family = _family(child)
        if family == "line":
            emitted = _line(child, visual_id, dpi, where)
            if emitted:
                line_ids[id(child)] = visual_id
                line_visuals[visual_id] = [v.id for v in emitted]
                visuals += emitted
        elif family == "scatter":
            visuals += _scatter(child, visual_id, dpi, where)
        elif family == "patch3d":
            visuals += _patch3d(child, visual_id, where, report)
        elif family == "poly3d":
            visuals += _polygons(child, visual_id, where, report)
        elif family == "contour":
            if child.filled:
                if child.get_visible():
                    visuals += _filled_contours(child, visual_id, where)
            else:
                visuals += _contours(child, visual_id, dpi, where)
        else:
            visuals += _segments(child, visual_id, dpi, where)
    translucent = [visual.id for visual in visuals if _translucent(visual)]
    if translucent:
        report.append(
            SemanticDiagnostic(
                MPLOT3D_TRANSPARENCY_DIAGNOSTIC,
                f"Translucent surfaces {translucent} keep their source RGBA alpha and use "
                "native weighted blended transparency: they are hidden by nearer opaque data, "
                "but where translucent surfaces overlap the colour is a weighted average, not "
                "Matplotlib's back-to-front polygon sort, so overlaps can look different. Axis "
                "lines, ticks and labels draw after the transparent pass.",
                context,
            )
        )
    title = _title(ax, f"mpl:title:{index}", rect, dpi, context)
    if title is not None:
        report.append(
            SemanticDiagnostic(
                "mpl.mplot3d.title.native_text",
                "The 3D axes title became native panel text at Matplotlib's resolved anchor, "
                "so no title band shrinks the camera window.",
                context,
            )
        )
    legend = _line_legend(ax, index, panel_id, line_ids, line_visuals)
    if legend is not None:
        report.append(
            SemanticDiagnostic(
                "native-legend",
                f"The 3D line legend keeps its resolved {legend.location.value} location "
                "during camera movement.",
                context,
            )
        )
    panel = _Panel3D(
        Panel(panel_id, msaa_samples=4),
        PanelPlacement(panel_id, allocation),
        view,
        guide,
        legend,
        title,
        tuple(visuals),
    )
    return panel, report


def compile_mplot3d_figure(source: Any) -> CompiledFigure:
    """Compile a figure of stock ``Axes3D`` into a detached native-3D GSP scene.

    Runs inside a compile-time source transaction: Matplotlib resolves limits, margins,
    the camera window and tick values with a draw whose output is disabled. Artist z-orders
    that ``Axes3D.draw`` reassigns are restored, so the source is left as it was.
    """
    from .source import source_transaction
    from .style_fidelity import figure_background_rgba

    axes = _preflight(source)
    with source_transaction(source), _preserve_projected_artists(axes):
        children = [(c, c.zorder) for ax in axes for c in ax.get_children()]
        try:
            source.draw_without_rendering()
        finally:
            for child, zorder in children:
                child.zorder = zorder
        dpi = float(source.dpi)
        width_px, height_px = (int(round(v)) for v in source.get_size_inches() * dpi)
        compiled = []
        report = [
            SemanticDiagnostic(
                MPLOT3D_DEPTH_DIAGNOSTIC,
                "Each Axes3D became a GSP View3D with Matplotlib's camera (exact when the "
                "panel is centred on the view axis, as it is unless reported), a DataBox3D of its limits "
                "and box aspect, and a native Axes3DGuide; data keeps its source float64 "
                "coordinates and is drawn with real depth instead of Matplotlib's painter "
                "sorting (approved C-3D-DEPTH order).",
                "figure",
            ),
            SemanticDiagnostic(
                "native-theme",
                "Native 3D guides own pane, grid, axis-line, tick and label placement; "
                "automatic ticks follow the live camera.",
                "figure",
            ),
        ]
        size = (float(source.bbox.width), float(source.bbox.height))
        rects, exact = _panel_rects(axes, *size)
        for index, ax in enumerate(axes):
            rect, allocation = _snap_to_target(rects[index], size, (width_px, height_px))
            panel, notes = _compile_axes(ax, index, dpi, rect, allocation)
            compiled.append(panel)
            report += notes
            if not exact[index]:
                report.append(
                    SemanticDiagnostic(
                        "mpl.mplot3d.adapted",
                        "The perspective panel could not be centred on Matplotlib's view axis "
                        "inside the figure, so its camera aims at the axes box centre "
                        "(sub-pixel W3 residual instead of an exact projection).",
                        f"axes:{index}",
                    )
                )
        background = figure_background_rgba(source)
    attachments = [
        VisualAttachment(visual.id, item.panel.id, item.view.id, z_order=order)
        for item in compiled
        for order, visual in enumerate(item.visuals)
    ] + [
        VisualAttachment(item.title.id, item.panel.id, None, z_order=len(item.visuals))
        for item in compiled
        if item.title is not None
    ]
    scene = Scene(
        "mpl:semantic-figure",
        tuple(item.panel for item in compiled),
        ExplicitPanelLayoutV1(tuple(item.placement for item in compiled)),
        visuals=tuple(v for item in compiled for v in item.visuals)
        + tuple(item.title for item in compiled if item.title is not None),
        views3d=tuple(item.view for item in compiled),
        attachments=tuple(attachments),
        legend_guides=tuple(item.legend for item in compiled if item.legend is not None),
        axes3d_guides=tuple(item.guide for item in compiled if item.guide is not None),
        canvas_size=CanvasSize.reference_px(width_px, height_px, reference_dpi=dpi),
        background_rgba=background,
    )
    return CompiledFigure(scene, tuple(report))


def require_mplot3d_capabilities(host: Any, scene: Scene) -> None:
    """Refuse by name when the session cannot realize the scene's data boxes and guides.

    An older runtime (for example Datoviz rc3) advertises neither capability; nothing is
    drawn without the native box and axes (a 3D figure without its axis box is not support).
    """
    from gsp.protocol import negotiate_axes3d_capabilities

    if not scene.views3d:
        return
    if any(isinstance(v, SurfaceQuadVisual) for v in scene.visuals):
        from gsp.protocol import negotiate_surface_quad_capabilities

        missing = negotiate_surface_quad_capabilities(
            scene, getattr(host.capabilities, "extensions", ())
        )
        if missing:
            raise Mplot3DImportError("mpl.mplot3d.capability.missing", "; ".join(missing))
    advertised = tuple(
        name
        for name in ("view3d.data_box.v1", "guide.axes3d.v1")
        if host.capabilities.supports_view3d_capability(name)
    )
    missing = negotiate_axes3d_capabilities(scene.views3d, scene.axes3d_guides, advertised)
    if missing:
        raise Mplot3DImportError(
            "mpl.mplot3d.capability.missing",
            "the GSP session does not advertise " + "; ".join(missing),
        )
    if scene.legend_guides:
        layout = getattr(host.capabilities, "guide_layout_capability", None)
        if getattr(layout, "legend", "unsupported") == "unsupported":
            raise Mplot3DImportError(
                "mpl.mplot3d.capability.missing",
                "the GSP session does not advertise guide.legend.v1",
            )
    translucent = [visual.id for visual in scene.visuals if _translucent(visual)]
    if translucent and not host.capabilities.supports_view3d_capability(DEPTH_ORDER_CAPABILITY):
        raise Mplot3DImportError(
            "mpl.mplot3d.transparency.unsupported",
            f"translucent surfaces {translucent} need order-independent transparency, and the "
            f"GSP session does not advertise {DEPTH_ORDER_CAPABILITY}",
        )
