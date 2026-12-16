"""Panel partitioning, view constraints and measured guide reserves."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from . import plot_tracks as capture_shape

import numpy as np
from gsp.protocol import (
    AspectAdjustable,
    AspectPolicy,
    AxisDimension,
    AlignedPanelGridV1,
    GridPlotMargins,
    PanelGridCell,
    NormalizedRenderTargetRect,
    View2D,
    View2DLink,
)


from .figure_title import touching_extent, below_band, import_figure_title
from .diagnostics import SemanticImportError, SemanticDiagnostic, _reject


class _NonalternatingBoundaries(SemanticImportError):
    """Start and end events cannot be alternated into independent grid cells."""


_MAX_GRID_TRACKS = 32
_MAX_ALIGNED_GRIDS = 16


def _view_links(source: Any, view_ids: dict[int, str]) -> tuple[View2DLink, ...]:
    """GSP-SCENE-021 links for Matplotlib shared x/y groups among the imported panels."""
    links: list[View2DLink] = []
    for dimension, getter in (
        (AxisDimension.X, "get_shared_x_axes"),
        (AxisDimension.Y, "get_shared_y_axes"),
    ):
        seen: set[frozenset[int]] = set()
        for ax in source.axes:
            if id(ax) not in view_ids:
                continue
            members = frozenset(id(s) for s in getattr(ax, getter)().get_siblings(ax))
            if len(members) < 2 or members in seen:
                continue
            seen.add(members)
            ordered = [v for k, v in view_ids.items() if k in members]
            if len(ordered) != len(members):
                _reject(f"{ordered[0]}: shared axes outside the imported panels are unsupported")
            # A twin shares its host's View2D: drop repeated views (ARCH-AXES-2).
            ordered = list(dict.fromkeys(ordered))
            if len(ordered) < 2:
                continue
            links.append(
                View2DLink(f"mpl:link:{dimension.value}:{len(links)}", tuple(ordered), dimension)
            )
    return tuple(links)


def _fixed_aspect(ax: Any, context: str) -> dict[str, Any] | None:
    """GSP-SCENE-019 View2D fields for a Matplotlib fixed data aspect, or None for auto."""
    aspect = ax.get_aspect()
    if aspect == "auto":
        return None
    adjustable = ax.get_adjustable()
    if adjustable not in ("box", "datalim"):
        _reject(f"{context}: aspect adjustable {adjustable!r} is unsupported")
    return {
        "aspect_policy": AspectPolicy.EQUAL,
        "data_aspect": float(aspect),
        "aspect_adjustable": AspectAdjustable(adjustable),
        "aspect_anchor": _aspect_anchor(ax, context),
    }


def _aspect_anchor(ax: Any, context: str) -> tuple[float, float]:
    from matplotlib.transforms import Bbox

    anchor = ax.get_anchor()
    fx, fy = Bbox.coefs[anchor] if isinstance(anchor, str) else anchor
    if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
        _reject(f"{context}: aspect anchor outside the axes box is unsupported")
    # Matplotlib anchors from the bottom; GSP anchor fractions run from the top.
    return (float(fx), 1.0 - float(fy))


def _view_box(ax: Any, context: str) -> dict[str, Any] | None:
    """GSP-SCENE-019/024 View2D fields: fixed data aspect and/or fixed box aspect."""
    fields = _fixed_aspect(ax, context)
    box = ax.get_box_aspect()
    if box is None:
        return fields
    # Matplotlib forces adjustable='datalim' whenever a box aspect is set.
    if fields is not None and fields["aspect_adjustable"] is AspectAdjustable.BOX:
        _reject(f"{context}: a box aspect with a box-adjustable data aspect is unsupported")
    return {
        **(fields or {"aspect_anchor": _aspect_anchor(ax, context)}),
        "box_aspect": float(box),
    }


SHARED_BOX_DIAGNOSTIC = "native-layout-shared-box"


def _shared_box_grid(
    views: list[View2D],
    links: tuple[View2DLink, ...],
    grids: tuple[_SourceGrid, ...],
    aligned: tuple[AlignedPanelGridV1, ...],
) -> bool:
    """Prove equal fitted dimensions and aligned edges within each row and column.

    The host pools guide bands before distributing the remaining width and
    height by track weight. Equal tracks therefore give every plot the same
    available size even when labels differ. Fitting the same centered box
    removes the same inset on every plot, independently of linked limits.
    """
    linked = {view_id for link in links for view_id in link.view_ids}
    fixed = any(v.id in linked and v.fixed_aspect for v in views)
    if not fixed and not any(v.id in linked and v.box_aspect is not None for v in views):
        return False
    reason = (
        "box aspect on shared axes requires a complete aligned GridSpec of identical "
        "centered boxes on equal tracks, sharing X down columns or Y across rows"
    )
    if fixed:
        reason = "shared axes with a fixed aspect require equal centered plots on a complete aligned grid with both dimensions linked"
        all_views = frozenset(v.id for v in views)
        if (
            len(links) != 2
            or any(frozenset(link.view_ids) != all_views for link in links)
            or any(
                not v.fixed_aspect
                or v.data_aspect != views[0].data_aspect
                or v.box_aspect is not None
                or v.aspect_adjustable is not AspectAdjustable.BOX
                for v in views
            )
        ):
            _reject(reason)
    if (
        len(grids) != 1
        or len(aligned) != 1
        or not grids[0].from_gridspec
        or grids[0].region is not None
        or grids[0].spans
        or any(
            v.box_aspect != views[0].box_aspect
            or v.aspect_anchor != (0.5, 0.5)
            or v.fixed_aspect != fixed
            for v in views
        )
    ):
        _reject(reason)
    grid = aligned[0]
    by_panel = {view.panel_id: view.id for view in views}
    if (
        len(grid.cells) != grid.rows * grid.cols
        or len(by_panel) != len(views)
        or set(by_panel) != {cell.panel_id for cell in grid.cells}
        or any(
            not math.isclose(min(weights), max(weights), rel_tol=1e-12)
            for weights in (grid.row_weights, grid.col_weights)
            if weights
        )
    ):
        _reject(reason)

    if fixed:
        return True
    # Matplotlib can share all limits or group them per column (X) or row (Y).
    # Sharing all limits additionally synchronizes parallel tracks. Within each
    # track the corresponding physical edges must still coincide.
    for dim in (AxisDimension.X, AxisDimension.Y):
        groups = {frozenset(link.view_ids) for link in links if link.dimension is dim}
        if not groups:
            continue
        tracks: dict[int, set[str]] = {}
        for cell in grid.cells:
            track = cell.col if dim is AxisDimension.X else cell.row
            tracks.setdefault(track, set()).add(by_panel[cell.panel_id])
        if len(tracks) == len(views) or groups not in (
            {frozenset(by_panel.values())},
            {frozenset(ids) for ids in tracks.values()},
        ):
            _reject(reason)
    return True


ZERO_GAP_DIAGNOSTIC = "native-layout-zero-gap"


def _aligned_grid(
    source: Any,
    snapshot: Any,
    grid: _SourceGrid,
    colorbars: dict[int, Any],
    figure_title: Any,
    axes2: Any = None,
    *,
    exact_margins: bool = False,
    outer: _SourceGrid | None = None,
) -> AlignedPanelGridV1:
    """GSP-VIEW-011 grid of the imported panels (track weights = source extents).

    ``exact_margins``: a static panel whose guides are recorded paths and text has no
    native guide band, so every outer plot edge keeps Matplotlib's (ARCH-XFORM-1 X5).
    """
    row_gap, col_gap = _grid_gaps_px(source, snapshot, grid, colorbars, axes2)
    band = 0.0 if figure_title is None else figure_title.band_fraction
    cells = tuple(
        PanelGridCell(f"mpl:{axis_id}", r0, c0, r1 - r0 + 1, c1 - c0 + 1)
        for axis_id, (r0, r1, c0, c1) in grid.cells.items()
    )
    region = (
        NormalizedRenderTargetRect(0.0, band, 1.0, touching_extent(band, 1.0))
        if grid.region is None
        else NormalizedRenderTargetRect(*below_band(grid.region, band))
    )
    return AlignedPanelGridV1(
        rows=len(grid.row_tracks),
        cols=len(grid.col_tracks),
        cells=cells,
        region=region,
        row_weights=tuple(float(end - start) for start, end in grid.row_tracks),
        col_weights=tuple(float(end - start) for start, end in grid.col_tracks),
        row_gap_px=row_gap,
        col_gap_px=col_gap,
        min_plot_margins=_script_set_margins(source, outer or grid, exact=exact_margins),
    )


def _margins_note(margins: GridPlotMargins | None) -> str:
    if margins is None:
        return ""
    edges = ", ".join(
        f"{name} {getattr(margins, name):.3f}"
        for name in ("left", "right", "top", "bottom")
        if getattr(margins, name) > 0.0
    )
    return (
        f" Source margins ({edges} of the figure) became GSP-VIEW-012 lower bounds "
        "for the outer plot edges; guide bands may move plots further in."
    )


def _script_set_margins(
    source: Any, grid: _SourceGrid, *, exact: bool = False
) -> GridPlotMargins | None:
    """GSP-VIEW-012 lower bounds for the outer plot edges the source chose explicitly.

    An edge counts as script-set when the source grid's outer plot edge differs from
    Matplotlib's built-in default margin (``subplots_adjust``, GridSpec margins or a
    style's ``figure.subplot.*``). Default edges and figures placed by a layout engine
    keep the native outer padding (no bound), except for the empty side left
    behind when the script moves a single subplot's tick labels.
    """
    import matplotlib as mpl

    managed = source.get_layout_engine() is not None and not exact
    if managed and len(source.axes) != 1:
        return None
    default = mpl.rcParamsDefault
    left, right = grid.col_tracks[0][0], 1.0 - grid.col_tracks[-1][1]
    top, bottom = grid.row_tracks[0][0], 1.0 - grid.row_tracks[-1][1]
    margins = {
        "left": (left, default["figure.subplot.left"]),
        "right": (right, 1.0 - default["figure.subplot.right"]),
        "top": (top, 1.0 - default["figure.subplot.top"]),
        "bottom": (bottom, default["figure.subplot.bottom"]),
    }
    chosen = {
        name: float(value)
        for name, (value, built_in) in margins.items()
        if not managed and (exact or abs(value - built_in) > 1e-6) and value > 0.0
    }
    # Moving ticks to the opposite side removes the native guide band on the
    # original edge. Preserve its subplot inset even if the value is the default.
    if len(source.axes) == 1:
        ax = source.axes[0]
        if ax.name == "rectilinear" and ax.get_aspect() == "auto":
            from matplotlib.legend import Legend

            # Reserve default insets only where unclipped content needs them.
            labels = [text for text in ax.texts if not text.get_clip_on()]
            if not managed:
                labels.extend(c for c in ax.get_children() if isinstance(c, Legend))
            for child in labels:
                if not child.get_visible():
                    continue
                box = child.get_window_extent()
                for side, extent in (
                    ("left", ax.bbox.x0 - box.x0),
                    ("right", box.x1 - ax.bbox.x1),
                    ("top", box.y1 - ax.bbox.y1),
                    ("bottom", ax.bbox.y0 - box.y0),
                ):
                    if extent > 0.5 and margins[side][0] > 0:
                        chosen[side] = float(margins[side][0])
        if managed:
            # The layout engine may have made room for an external text label.
            # Only keep the edges it actually occupies, avoiding a second title band.
            return GridPlotMargins(**chosen) if chosen else None
        if ax.axison and ax.name == "rectilinear" and ax.get_subplotspec() is not None:
            if ax.xaxis.get_visible() and ax.xaxis.get_ticks_position() == "top" and bottom > 0:
                chosen["bottom"] = bottom
            if ax.yaxis.get_visible() and ax.yaxis.get_ticks_position() == "right" and left > 0:
                chosen["left"] = left
    return GridPlotMargins(**chosen) if chosen else None


@dataclass(frozen=True, slots=True)
class _SourceGrid:
    """The source panel grid: tracks as top-left figure fractions and each axes' cells."""

    col_tracks: tuple[tuple[float, float], ...]
    row_tracks: tuple[tuple[float, float], ...]
    cells: dict[str, tuple[int, int, int, int]]  # axes id -> first/last row, first/last col
    # True when the cells come from one shared GridSpec; False for the geometric
    # partition of axes a layout engine moved (or of independent top-level GridSpecs).
    from_gridspec: bool = True
    # Top-left normalized area the grid divides, before any figure title band: the
    # parent cell of a nested GridSpec group. None is the whole figure.
    region: tuple[float, float, float, float] | None = None

    @property
    def spans(self) -> bool:
        return any(r0 != r1 or c0 != c1 for r0, r1, c0, c1 in self.cells.values())


def _moved_tracks(
    axes: Any, spans: list[tuple[int, int]], offset: int, count: int
) -> tuple[tuple[float, float], ...] | None:
    """Track extents (figure fractions) from the axes that occupy exactly one track.

    None when a track has no single-track axes or its axes disagree (atol 1e-5).
    """
    tracks: list[tuple[float, float]] = []
    for index in range(count):
        extents = [
            (axis.bounds[offset], axis.bounds[offset] + axis.bounds[offset + 2])
            for axis, (first, last) in zip(axes, spans)
            if first == last == index
        ]
        if not extents or not np.allclose(extents, extents[0], rtol=0, atol=1e-5):
            return None
        tracks.append((float(extents[0][0]), float(extents[0][1])))
    return tuple(tracks)


def _tracks_have_single_cells(grid: Any) -> bool:
    """Every partition track is the exact extent of at least one single-track axes."""
    for index, tracks in ((0, grid.row_tracks), (2, grid.col_tracks)):
        for track in range(len(tracks)):
            if not any(c[index] == c[index + 1] == track for c in grid.cells.values()):
                return False
    return True


class _NotOneGridSpecTree(Exception):
    """The axes do not form one GridSpec tree with nested sibling groups."""


@dataclass(slots=True)
class _GridSpecNode:
    """One GridSpec of a nested layout and what occupies its cells.

    ``children`` pairs each occupied cell span (first/last row, first/last column)
    with the axes alone in it or with the nested GridSpec node that divides it.
    """

    edges_x: tuple[tuple[float, float], ...]
    edges_y: tuple[tuple[float, float], ...]
    children: list[tuple[tuple[int, int, int, int], Any]]


def _gridspec_tree(axes: Any, depth: int = 0) -> _GridSpecNode:
    """Group ``axes`` by their cell at GridSpec level ``depth``, recursing into cells
    that hold two or more axes (a nested GridSpec, the sibling group)."""
    records = [axis.grid_levels[depth] for axis in axes]
    if len({record[0] for record in records}) != 1:
        raise _NotOneGridSpecTree  # Two GridSpecs divide the same cell.
    occupants: dict[tuple[int, int, int, int], list[Any]] = {}
    for axis, (_, rows, columns, _, _) in zip(axes, records):
        occupants.setdefault((*rows, *columns), []).append(axis)
    node = _GridSpecNode(records[0][3], records[0][4], [])
    for span, group in occupants.items():
        if len(group) == 1:
            # Alone in its cell, even through deeper single-axes levels (a gridspec
            # colorbar's wrapper): the axes and its guides use the whole cell.
            node.children.append((span, group[0]))
        elif all(len(axis.grid_levels) > depth + 1 for axis in group):
            node.children.append((span, _gridspec_tree(group, depth + 1)))
        else:
            raise _NotOneGridSpecTree  # An axes shares its cell with a nested grid.
    spans = [span for span, _ in node.children]
    for index, (r0, r1, c0, c1) in enumerate(spans):
        for q0, q1, d0, d1 in spans[index + 1 :]:
            if r0 <= q1 and q0 <= r1 and c0 <= d1 and d0 <= c1:
                raise _NotOneGridSpecTree  # Overlapping cells.
    return node


def _tree_axes(item: Any) -> list[Any]:
    if not isinstance(item, _GridSpecNode):
        return [item]
    return [axis for _, child in item.children for axis in _tree_axes(child)]


def _leaf_box(axis: Any) -> tuple[float, float, float, float]:
    """The axes' own GridSpec cell box (x, y, w, h), top-origin figure fractions."""
    _, (r0, r1), (c0, c1), edges_x, edges_y = axis.grid_levels[-1]
    return (
        edges_x[c0][0],
        edges_y[r0][0],
        edges_x[c1][1] - edges_x[c0][0],
        edges_y[r1][1] - edges_y[r0][0],
    )


def _node_tracks(node: _GridSpecNode, offset: int, exact: bool) -> tuple[tuple[float, float], ...]:
    """Track extents of one GridSpec along x (offset 0) or y (offset 1).

    ``exact``: the GridSpec positions are where Matplotlib placed every axes, so they
    are the tracks. Otherwise a layout engine moved the boxes: each track takes the
    extent of the axes or nested groups in that track alone, and a track covered only
    by spans divides a span's extent in the GridSpec's own proportions.
    """
    edges = node.edges_x if offset == 0 else node.edges_y
    if exact:
        return edges
    first_key = 2 if offset == 0 else 0
    extents = []
    for span, item in node.children:
        boxes = [axis.bounds for axis in _tree_axes(item)]
        start = min(box[offset] for box in boxes)
        end = max(box[offset] + box[offset + 2] for box in boxes)
        extents.append((span[first_key], span[first_key + 1], start, end))
    tracks = []
    for index in range(len(edges)):
        alone = [(s, e) for first, last, s, e in extents if first == last == index]
        if not alone:
            # Map the GridSpec interval of each covering span onto its moved extent.
            alone = []
            for first, last, s, e in extents:
                if first <= index <= last:
                    low, high = edges[first][0], edges[last][1]
                    scale = (e - s) / (high - low)
                    alone.append(
                        (
                            s + (edges[index][0] - low) * scale,
                            s + (edges[index][1] - low) * scale,
                        )
                    )
            if not alone:
                raise _NotOneGridSpecTree  # An empty track of a moved layout.
        tracks.append((min(a for a, _ in alone), max(b for _, b in alone)))
    return tuple(tracks)


def _region_lines(tracks: tuple[tuple[float, float], ...], low: float, high: float) -> list[float]:
    """Cell boundaries: the region edges outside, source gap midpoints inside."""
    for before, after in zip(tracks, tracks[1:]):
        if before[1] > after[0] + 1e-9:
            raise _NotOneGridSpecTree  # Moved tracks overlap.
    lines = [low, *((a[1] + b[0]) / 2 for a, b in zip(tracks, tracks[1:])), high]
    if any(b <= a for a, b in zip(lines, lines[1:])):
        raise _NotOneGridSpecTree
    return lines


def _nested_partition(
    axes: Any,
) -> (
    tuple[dict[str, tuple[float, float, float, float]], tuple[_SourceGrid, ...], _SourceGrid] | None
):
    """Allocations and one grid per sibling GridSpec group of a nested layout.

    Applies when every axes comes from one top-level GridSpec through
    ``GridSpecFromSubplotSpec`` levels and some cell holds a nested GridSpec with two
    or more axes; None otherwise (one flat GridSpec, gridspec colorbar wrappers alone,
    overlapping cells), leaving the flat partition to decide. Each GridSpec with axes
    of its own becomes a grid over its occupied tracks; a nested GridSpec divides the
    region of its parent cell, regions split at source gap midpoints. The last value
    holds the top-level GridSpec's tracks, whose outer edges carry the figure's
    script-set margins.
    """
    if any(axis.grid_levels is None for axis in axes):
        return None
    if len({axis.grid_levels[0][0] for axis in axes}) != 1:
        return None
    try:
        root = _gridspec_tree(axes)
    except _NotOneGridSpecTree:
        return None

    def nested(node: _GridSpecNode) -> bool:
        return any(isinstance(item, _GridSpecNode) for _, item in node.children)

    if not nested(root):
        return None
    exact = all(np.allclose(axis.bounds, _leaf_box(axis), rtol=0, atol=1e-5) for axis in axes)
    allocations: dict[str, tuple[float, float, float, float]] = {}
    grids: list[_SourceGrid] = []
    outer: list[_SourceGrid] = []

    def place(node: _GridSpecNode, region: tuple[float, float, float, float]) -> None:
        tracks_x, tracks_y = _node_tracks(node, 0, exact), _node_tracks(node, 1, exact)
        x, y, w, h = region
        lines_x = _region_lines(tracks_x, x, x + w)
        lines_y = _region_lines(tracks_y, y, y + h)

        def area(r0: int, r1: int, c0: int, c1: int) -> tuple[float, float, float, float]:
            left, top = lines_x[c0], lines_y[r0]
            return (
                left,
                top,
                touching_extent(left, lines_x[c1 + 1]),
                touching_extent(top, lines_y[r1 + 1]),
            )

        panels = [
            (span, item) for span, item in node.children if not isinstance(item, _GridSpecNode)
        ]
        if not outer:
            outer.append(_SourceGrid(tracks_x, tracks_y, {}))
        if panels:
            r_lo = min(span[0] for span, _ in panels)
            r_hi = max(span[1] for span, _ in panels)
            c_lo = min(span[2] for span, _ in panels)
            c_hi = max(span[3] for span, _ in panels)
            for span, axis in panels:
                allocations[axis.id] = area(*span)
            grids.append(
                _SourceGrid(
                    tracks_x[c_lo : c_hi + 1],
                    tracks_y[r_lo : r_hi + 1],
                    {
                        axis.id: (r0 - r_lo, r1 - r_lo, c0 - c_lo, c1 - c_lo)
                        for (r0, r1, c0, c1), axis in panels
                    },
                    region=area(r_lo, r_hi, c_lo, c_hi),
                )
            )
        for span, item in node.children:
            if isinstance(item, _GridSpecNode):
                place(item, area(*span))

    try:
        place(root, (0.0, 0.0, 1.0, 1.0))
    except _NotOneGridSpecTree:
        return None
    return allocations, tuple(grids), outer[0]


def _check_grid_tracks(rows: Any, columns: Any) -> None:
    if max(len(rows), len(columns)) > _MAX_GRID_TRACKS:
        _reject(f"grid exceeds {_MAX_GRID_TRACKS} tracks per dimension")


def _allocations(
    snapshot: Any, *, single_grid: bool = False
) -> tuple[
    dict[str, tuple[float, float, float, float]], tuple[_SourceGrid, ...], _SourceGrid | None
]:
    """Panel allocations, the source grids and, for nested GridSpec groups, the
    top-level grid whose outer edges carry script-set margins."""
    axes = snapshot.axes
    for ax in axes:
        x, y, w, h = ax.bounds
        if min(x, y) < 0 or w <= 0 or h <= 0 or x + w > 1.000001 or y + h > 1.000001:
            _reject(f"{ax.id}: axes are outside the figure")
    if len(axes) == 1 and not single_grid:
        return {axes[0].id: (0.0, 0.0, 1.0, 1.0)}, (), None
    nested = _nested_partition(axes)
    if nested is not None:
        if len(nested[1]) > _MAX_ALIGNED_GRIDS:
            _reject(f"nested layout exceeds {_MAX_ALIGNED_GRIDS} aligned grids")
        for grid in nested[1]:
            _check_grid_tracks(grid.row_tracks, grid.col_tracks)
        return nested
    tracks: dict[int, list[tuple[float, float]]] = {}

    def partition(
        offset: int,
    ) -> tuple[list[tuple[float, float]], dict[str, tuple[int, int]]]:
        """Grid lines along one dimension and each axes' first/last cell index.

        Distinct start and end edges (atol 1e-5) must alternate start, end, start,
        end: every axes then starts on a cell's start and ends on a cell's end, so
        spanning axes (GridSpec slices, ``subplot_mosaic``) are unions of whole
        cells. Outer panels split at the midpoints of the gaps between cells.
        """

        def cluster(values: list[float]) -> list[float]:
            found: list[float] = []
            for value in sorted(values):
                if not found or value - found[-1] > 1e-5:
                    found.append(value)
            return found

        starts = cluster([a.bounds[offset] for a in axes])
        ends = cluster([a.bounds[offset] + a.bounds[offset + 2] for a in axes])
        events = sorted([(v, 0) for v in starts] + [(v, 1) for v in ends])
        if len(starts) != len(ends) or [k for _, k in events] != [0, 1] * len(starts):
            raise _NonalternatingBoundaries(
                "axes must share a common grid-line partition; spans must start and end on shared cell edges and overlaps are unsupported"
            )
        assignments: dict[str, tuple[int, int]] = {}
        for axis in axes:
            first = int(np.argmin([abs(axis.bounds[offset] - v) for v in starts]))
            last = int(
                np.argmin([abs(axis.bounds[offset] + axis.bounds[offset + 2] - v) for v in ends])
            )
            if last < first:
                _reject("axes must share a common grid-line partition")
            assignments[axis.id] = (first, last)
        boundaries = [0.0]
        boundaries += [(end + following) / 2 for end, following in zip(ends, starts[1:])]
        boundaries.append(1.0)
        if np.any(np.diff(boundaries) <= 0):
            # A layout engine moved edges so that a cell ends after the next starts.
            _reject("axes must share a common grid-line partition; cells overlap after layout")
        tracks[offset] = list(zip(starts, ends))
        return list(zip(boundaries, np.diff(boundaries))), assignments

    def from_grid() -> (
        tuple[
            list[tuple[float, float]],
            dict[str, tuple[int, int]],
            list[tuple[float, float]],
            dict[str, tuple[int, int]],
        ]
        | None
    ):
        """Cells of one shared top-level GridSpec, verified against the axes bounds."""
        grids = [axis.grid for axis in axes]
        if any(g is None for g in grids) or len({(g[0], g[3], g[4]) for g in grids}) != 1:
            return None
        edges_x, edges_y = grids[0][3], grids[0][4]

        def matches(ex: Any, ey: Any) -> bool:
            for axis, (_, (r0, r1), (c0, c1), _, _) in zip(axes, grids):
                expected = (
                    ex[c0][0],
                    ey[r0][0],
                    ex[c1][1] - ex[c0][0],
                    ey[r1][1] - ey[r0][0],
                )
                if not np.allclose(axis.bounds, expected, rtol=0, atol=1e-5):
                    return False
            return True

        if not matches(edges_x, edges_y):
            # A layout engine moved the boxes: the GridSpec still names the cells, and
            # each track takes the moved extent of its single-track axes.
            moved_x = _moved_tracks(axes, [g[2] for g in grids], 0, len(edges_x))
            moved_y = _moved_tracks(axes, [g[1] for g in grids], 1, len(edges_y))
            if moved_x is None or moved_y is None or not matches(moved_x, moved_y):
                return None  # Moved inconsistently (colorbar or manual): geometric check.
            edges_x, edges_y = moved_x, moved_y

        def cells(edges: tuple[tuple[float, float], ...]) -> list[tuple[float, float]]:
            if any(a[1] > b[0] + 1e-9 for a, b in zip(edges, edges[1:])):
                _reject("axes must not overlap; GridSpec tracks overlap")
            lines = [0.0, *((a[1] + b[0]) / 2 for a, b in zip(edges, edges[1:])), 1.0]
            return list(zip(lines, np.diff(lines)))

        tracks[0], tracks[1] = list(edges_x), list(edges_y)

        return (
            cells(edges_x),
            {axis.id: g[2] for axis, g in zip(axes, grids)},
            cells(edges_y),
            {axis.id: g[1] for axis, g in zip(axes, grids)},
        )

    shared = from_grid()
    if shared is not None:
        columns, column, rows, row = shared
    else:
        columns, column = partition(0)
        rows, row = partition(1)
    # Check before expanding spans into individual cells, including sparse grids.
    _check_grid_tracks(rows, columns)
    claimed: set[tuple[int, int]] = set()
    for axis in axes:
        cells = {
            (r, c)
            for r in range(row[axis.id][0], row[axis.id][1] + 1)
            for c in range(column[axis.id][0], column[axis.id][1] + 1)
        }
        if cells & claimed:
            _reject("axes must not overlap; overlapping or duplicate cells are unsupported")
        claimed |= cells

    def span(cells: list[tuple[float, float]], first: int, last: int) -> tuple[float, float]:
        # The next cell's exact start (or the figure edge) closes the span.
        start = cells[first][0]
        end = cells[last + 1][0] if last + 1 < len(cells) else 1.0
        return start, touching_extent(start, end)

    allocations = {}
    for axis in axes:
        x, w = span(columns, *column[axis.id])
        y, h = span(rows, *row[axis.id])
        allocations[axis.id] = (x, y, w, h)
    grid = _SourceGrid(
        tuple(tracks[0]),
        tuple(tracks[1]),
        {axis.id: (*row[axis.id], *column[axis.id]) for axis in axes},
        from_gridspec=shared is not None,
    )
    return allocations, (grid,), None


# Two Matplotlib constrained-layout pads (w_pad/h_pad, 3 pt each): the least space kept
# between the guide bands of neighbouring aligned panels when the source has a gap.
_GRID_MIN_SEPARATION_PT = 6.0


def _decoration_box(ax: Any, renderer: Any, colorbar_axes: list[Any], axes2: Any = None) -> Any:
    """Union of the axes box, its axis guides, titles and attached colorbars (display px)."""
    from matplotlib.transforms import Bbox

    from .axes2 import guide_axes

    boxes = [ax.bbox]
    for axis in guide_axes(ax, axes2):
        if axis.get_visible():
            box = axis.get_tightbbox(renderer)
            if box is not None:
                boxes.append(box)
    for title in (ax.title, getattr(ax, "_left_title"), getattr(ax, "_right_title")):
        if title.get_visible() and title.get_text():
            boxes.append(title.get_window_extent(renderer))
    for cax in colorbar_axes:
        box = cax.get_tightbbox(renderer)
        if box is not None:
            boxes.append(box)
    return Bbox.union(boxes)


def _grid_gaps_px(
    source: Any, snapshot: Any, grid: _SourceGrid, colorbars: dict[int, Any], axes2: Any = None
) -> tuple[float, float]:
    """(row gap, column gap) in source px between neighbouring guide bands.

    Matplotlib keeps plots one source gap apart and draws guide text inside it; native
    aligned bands already hold the guide text, so the gutter is the source gap minus the
    widest guide content across that boundary (never negative). A positive source gap
    keeps at least two constrained-layout pads, a zero gap stays zero.
    """
    renderer = source.canvas.get_renderer()
    width, height = snapshot.width_px, snapshot.height_px
    attached: dict[int, list[Any]] = {}
    for cax_id, colorbar in colorbars.items():
        parent = getattr(colorbar.mappable, "axes", None)
        cax = next((a for a in source.axes if id(a) == cax_id), None)
        if parent is not None and cax is not None:
            attached.setdefault(id(parent), []).append(cax)
    # Overflow of each axes' decorations past its own box: left, right, top, bottom px.
    overflow: dict[str, tuple[float, float, float, float]] = {}
    for axis in snapshot.axes:
        ax = source.axes[axis.source_index]
        box, deco = ax.bbox, _decoration_box(ax, renderer, attached.get(id(ax), []), axes2)
        overflow[axis.id] = (
            max(0.0, box.x0 - deco.x0),
            max(0.0, deco.x1 - box.x1),
            max(0.0, deco.y1 - box.y1),
            max(0.0, box.y0 - deco.y0),
        )
    floor_px = _GRID_MIN_SEPARATION_PT * snapshot.dpi / 72.0
    return _row_col_gutters(grid, overflow, width, height, floor_px)


def _row_col_gutters(
    grid: _SourceGrid,
    overflow: dict[str, tuple[float, float, float, float]],
    width: float,
    height: float,
    floor_px: float,
) -> tuple[float, float]:
    def gutter(
        tracks: tuple[tuple[float, float], ...], extent: float, first_key: int, lo: int, hi: int
    ) -> float:
        gaps, frees = [], []
        for index in range(len(tracks) - 1):
            gap = (tracks[index + 1][0] - tracks[index][1]) * extent
            before = [overflow[i][hi] for i, c in grid.cells.items() if c[first_key + 1] == index]
            after = [overflow[i][lo] for i, c in grid.cells.items() if c[first_key] == index + 1]
            gaps.append(gap)
            frees.append(gap - max(before, default=0.0) - max(after, default=0.0))
        if not gaps:
            return 0.0
        smallest = max(0.0, min(gaps))
        return float(min(smallest, max(min(frees), min(smallest, floor_px))))

    # cells: (first row, last row, first col, last col); overflow: left, right, top, bottom.
    row_gap = gutter(grid.row_tracks, height, 0, 2, 3)
    col_gap = gutter(grid.col_tracks, width, 2, 0, 1)
    return row_gap, col_gap


def _located_box(ax: Any) -> Any:
    """The axes rectangle in figure fractions, resolving an axes locator if any."""
    locator = ax.get_axes_locator()
    if locator is None:
        return ax.get_position()
    return locator(ax, ax.figure._get_renderer())  # noqa: SLF001 - draw-time renderer.


def _labels_off_canvas(figure: Any, colorbars: dict[int, Any]) -> bool:
    """Whether an axes' visible bottom/left tick labels fall outside the figure."""
    eps = 1e-3
    for ax in figure.axes:
        if id(ax) in colorbars or not ax.get_visible() or not ax.axison:
            continue
        box = _located_box(ax)
        for axis, near, far in ((ax.xaxis, box.y0, box.y1), (ax.yaxis, box.x0, box.x1)):
            if not axis.get_visible():
                continue
            # get_majorticklabels() resolves the label texts (bottom/left and top/right).
            shown = {id(t) for t in axis.get_majorticklabels() if t.get_visible() and t.get_text()}
            ticks = axis.get_major_ticks()
            for edge, labels in (
                (near, [t.label1 for t in ticks]),
                (1.0 - far, [t.label2 for t in ticks]),  # top/right labels (ARCH-AXES-2)
            ):
                if any(id(t) in shown for t in labels) and edge < eps:
                    return True
    return False


def _touching_axes(figure: Any, colorbars: dict[int, Any]) -> bool:
    """Whether two visible, non-colorbar axes share an edge with no gap between them."""
    boxes = [
        ax.get_position() for ax in figure.axes if id(ax) not in colorbars and ax.get_visible()
    ]
    eps = 1e-3
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            x_overlap = min(a.x1, b.x1) - max(a.x0, b.x0) > eps
            y_overlap = min(a.y1, b.y1) - max(a.y0, b.y0) > eps
            if x_overlap and min(abs(a.y0 - b.y1), abs(b.y0 - a.y1)) < eps:
                return True
            if y_overlap and min(abs(a.x0 - b.x1), abs(b.x0 - a.x1)) < eps:
                return True
    return False


@dataclass(frozen=True, slots=True)
class LayoutPlan:
    """Panel extents and grid evidence retained until linked views are known."""

    allocations: dict[str, tuple[float, float, float, float]]
    grids: tuple[_SourceGrid, ...]
    outer: _SourceGrid | None
    touching: bool
    shape: capture_shape._Shape | None
    figure_title: Any
    separated_labels: bool = False


def _labelled_strip(
    source: Any, snapshot: Any, allocations: dict[str, tuple[float, float, float, float]]
) -> dict[str, tuple[float, float, float, float]] | None:
    """Divide a frameless row at whitespace between plots and their side labels.

    A midpoint between bare plots can cut through a long label. Preserve each
    source plot inset and move only the panel scissors. Never split through
    another plot, a visible axis, or any of the measured labels.
    """
    axes = sorted(snapshot.axes, key=lambda a: a.bounds[0])
    if not 2 <= len(axes) <= _MAX_ALIGNED_GRIDS or len(axes) != len(source.axes):
        return None
    extents = []
    needs_room = False
    for axis in axes:
        ax = source.axes[axis.source_index]
        if (
            ax.axison
            or ax.name != "rectilinear"
            or ax.get_aspect() != "auto"
            or ax.get_box_aspect() is not None
            or axis.legends
            or axis.static is not None
            or ax.get_title()
            or ax.get_title(loc="left")
            or ax.get_title(loc="right")
            or any(
                len(group.get_siblings(ax)) > 1
                for group in (ax.get_shared_x_axes(), ax.get_shared_y_axes())
            )
        ):
            return None
        x, y, w, h = allocations[axis.id]
        if y != 0 or h != 1:
            return None
        left, _, width, _ = axis.bounds
        right = left + width
        for artist in axis.artists:
            if artist.invisible or not artist.text:
                continue
            box = artist.text.get("unclipped_box_px")
            if box is None:
                continue
            left = min(left, box[0] / snapshot.width_px)
            right = max(right, box[2] / snapshot.width_px)
        if left < 0 or right > 1:
            return None
        needs_room |= left < x or right > x + w
        extents.append((left, right))
    if not needs_room:
        return None
    cuts = [0.0]
    for (_, right), (left, _) in zip(extents, extents[1:]):
        if right >= left:
            return None
        cuts.append((right + left) * 0.5)
    cuts.append(1.0)
    return {
        axis.id: (cuts[i], 0.0, touching_extent(cuts[i], cuts[i + 1]), 1.0)
        for i, axis in enumerate(axes)
    }


def plan_layout(
    source: Any,
    snapshot: Any,
    axes2: Any,
    colorbars: dict[int, Any],
    trusted_shape: capture_shape._Shape | None,
) -> LayoutPlan:
    """Resolve the source's panel partition before compiling its artists."""
    from . import plot_tracks as capture_shape

    grid_snapshot = axes2.snapshot_without_twins(snapshot)
    if any(source.axes[a.source_index].get_axes_locator() for a in grid_snapshot.axes):
        # A stock gridspec colorbar subdivides its original cell. With adjacent
        # divider panels we partition by geometry, so compare the entire host
        # allocations, including the space that the native guide will reserve.
        hosts = {
            bar.mappable.axes
            for bar in colorbars.values()
            if getattr(bar.ax, "_colorbar_info", None) is not None
        }
        panels = []
        for axis in grid_snapshot.axes:
            ax = source.axes[axis.source_index]
            if (
                ax in hosts
                and axis.grid_levels
                and len(axis.grid_levels) > 1
                and np.allclose(axis.bounds, _leaf_box(axis), rtol=0, atol=1e-5)
                and any(
                    bar.mappable.axes is ax and bar.ax.get_gridspec() is ax.get_gridspec()
                    for bar in colorbars.values()
                )
            ):
                axis = replace(axis, grid_levels=axis.grid_levels[:-1])
                axis = replace(axis, bounds=_leaf_box(axis))
            panels.append(axis)
        grid_snapshot = replace(grid_snapshot, axes=tuple(panels))
    shape = None
    try:
        allocations, source_grids, outer_grid = _allocations(
            grid_snapshot,
            single_grid=any(
                (a.static is not None and a.static.curved_guides)
                or (not source.axes[a.source_index].axison and a.bounds != (0.0, 0.0, 1.0, 1.0))
                for a in grid_snapshot.axes
            ),
        )
    except _NonalternatingBoundaries:
        if trusted_shape is None:
            raise
        try:
            shape = capture_shape.inspect(source)
        except ValueError as exc:
            _reject(f"unsupported plot tracks: {exc}")
        if shape != trusted_shape:
            _reject("source divider changed during draw")
        allocations = {a.id: a.bounds for a in grid_snapshot.axes}
        source_grids = ()
        outer_grid = None
    if not source_grids and len(grid_snapshot.axes) == 1:
        # A single axes keeps the whole canvas as its panel; margins the script set
        # (subplots_adjust) become a 1x1 aligned grid's lower bounds (named_colors).
        x, y, w, h = grid_snapshot.axes[0].bounds
        single = _SourceGrid(((x, x + w),), ((y, y + h),), {grid_snapshot.axes[0].id: (0, 0, 0, 0)})
        if _script_set_margins(source, single) is not None:
            source_grids = (single,)
    strip = (
        _labelled_strip(source, grid_snapshot, allocations)
        if not colorbars and shape is None
        else None
    )
    if strip is not None:
        allocations = strip
    touching = _touching_axes(source, colorbars)
    figure_title = import_figure_title(source, snapshot.height_px, snapshot.dpi)
    if figure_title is not None and shape is None:
        band = figure_title.band_fraction
        allocations = {key: below_band(value, band) for key, value in allocations.items()}
    return LayoutPlan(
        allocations, source_grids, outer_grid, touching, shape, figure_title, strip is not None
    )


def align_layout(
    plan: LayoutPlan,
    source: Any,
    snapshot: Any,
    axes2: Any,
    colorbars: dict[int, Any],
    views: list[View2D],
    links: tuple[View2DLink, ...],
    report: list[SemanticDiagnostic],
) -> tuple[AlignedPanelGridV1, ...]:
    """Resolve shared margins and check view constraints after all panels exist."""
    source_grids, outer_grid = plan.grids, plan.outer
    figure_title, touching = plan.figure_title, plan.touching
    grid_snapshot = axes2.snapshot_without_twins(snapshot)
    aligned_grids: tuple[AlignedPanelGridV1, ...] = ()
    if plan.separated_labels:
        # A separate 1x1 aligned grid keeps each independent plot in its
        # original horizontal range while allowing labels in its margins.
        report.append(
            SemanticDiagnostic(
                "native-layout-side-labels",
                "Frameless panels split between the measured labels and neighbouring plots.",
                "figure",
            )
        )
        return tuple(
            AlignedPanelGridV1(
                rows=1,
                cols=1,
                cells=(PanelGridCell(f"mpl:{a.id}", 0, 0),),
                region=NormalizedRenderTargetRect(*plan.allocations[a.id]),
                min_plot_margins=GridPlotMargins(
                    left=a.bounds[0], right=max(0.0, 1.0 - a.bounds[0] - a.bounds[2])
                ),
            )
            for a in grid_snapshot.axes
        )
    if source_grids:
        datalim = [
            view.id
            for view in views
            if view.fixed_aspect and view.aspect_adjustable is AspectAdjustable.DATALIM
        ]
        # Spans of a geometric partition cover the gaps between partition tracks,
        # which track weights cannot express.
        unaligned = (
            "A datalim fixed aspect needs the solved plot rectangle"
            if datalim
            else "The axes do not come from one shared GridSpec and some span several partition tracks"
            if any(
                not grid.from_gridspec and grid.spans and not _tracks_have_single_cells(grid)
                for grid in source_grids
            )
            else None
        )
        if unaligned is not None:
            if touching:
                _reject("axes touching with no gap (hspace or wspace 0) are unsupported")
            report.append(
                SemanticDiagnostic(
                    "native-layout-unaligned",
                    f"{unaligned}, so the panels keep per-panel native reserves instead of an aligned grid: plot edges of neighbouring panels may not line up.",
                    "figure",
                )
            )
        elif outer_grid is not None:
            aligned_grids = tuple(
                _aligned_grid(
                    source,
                    grid_snapshot,
                    grid,
                    colorbars,
                    figure_title,
                    axes2,
                    outer=outer_grid,
                    exact_margins=any(
                        a.static is not None and a.static.curved_guides for a in grid_snapshot.axes
                    ),
                )
                for grid in source_grids
            )
            gutters = "; ".join(
                f"{len(grid.cells)} panel(s), {grid.rows}x{grid.cols} tracks, {grid.row_gap_px:.1f} px between rows and {grid.col_gap_px:.1f} px between columns"
                for grid in aligned_grids
            )
            report.append(
                SemanticDiagnostic(
                    "native-layout-aligned",
                    f"The axes come from nested GridSpecs (GridSpecFromSubplotSpec): each GridSpec with axes of its own became one of {len(aligned_grids)} GSP-VIEW-011 aligned grids. A nested group fills the region of its parent cell, regions split at the source gap midpoints, and inside a group plots in one row share top and bottom edges, plots in one column share left and right edges and tracks keep the GridSpec's width and height ratios. Groups solve their guide bands separately, so plot edges of sibling groups need not line up. "
                    f"Groups: {gutters}." + _margins_note(_script_set_margins(source, outer_grid)),
                    "figure",
                )
            )
        else:
            aligned_grids = (
                _aligned_grid(
                    source,
                    axes2.snapshot_without_twins(snapshot),
                    source_grids[0],
                    colorbars,
                    figure_title,
                    axes2,
                    exact_margins=any(
                        a.static is not None and a.static.curved_guides for a in snapshot.axes
                    ),
                ),
            )
            row_gap, col_gap = aligned_grids[0].row_gap_px, aligned_grids[0].col_gap_px
            report.append(
                SemanticDiagnostic(
                    "native-layout-aligned",
                    "The panel grid became a GSP-VIEW-011 aligned grid: plots in one row share top and bottom edges, plots in one column share left and right edges and tracks keep the source width and height ratios, with measured native guide bands per boundary. "
                    f"Gutters between neighbouring guide bands: {row_gap:.1f} px between rows and {col_gap:.1f} px between columns (the source gap minus its widest guide content, at least two constrained-layout pads where the source has a gap)."
                    + _margins_note(aligned_grids[0].min_plot_margins),
                    "figure",
                )
            )
        if aligned_grids and touching:
            report.append(
                SemanticDiagnostic(
                    ZERO_GAP_DIAGNOSTIC,
                    "Axes with no gap (hspace or wspace 0) became aligned panels with a zero gutter: they touch where no spine or tick label sits on the shared edge; a shown spine keeps them one spine width apart and visible end tick labels add their overhang (Matplotlib lets them collide).",
                    "figure",
                )
            )
    if _shared_box_grid(views, links, source_grids, aligned_grids):
        report.append(
            SemanticDiagnostic(
                SHARED_BOX_DIAGNOSTIC,
                "Equal centered boxes on equal tracks keep the same plot size on resize. "
                "Linked X edges align within columns and Y edges within rows.",
                "figure",
            )
        )
    return aligned_grids
