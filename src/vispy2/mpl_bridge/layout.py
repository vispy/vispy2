"""Producer panel geometry for the experimental figure bridge.

A GSP scene fixes each panel's outer allocation, while every frame may move the
plot rectangle inside it. :func:`initial_panel_layout` chooses the allocations
once; :func:`resolved_frame_layout` reads the current plot rectangles. Neither
draws, mutates the figure or reads artist data. Importing this module does not
import Matplotlib.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from gsp.protocol import (
    ExplicitPanelLayoutV1,
    LogicalPixelRect,
    NormalizedRenderTargetRect,
    PanelPlacement,
    PixelOrigin,
    RenderTarget,
    ResolvedCanvas,
    ResolvedLayoutSnapshot,
    ResolvedPanelLayout,
    View2D,
    full_target_panel_layout,
    resolve_panel_layout_intent,
)

if TYPE_CHECKING:
    from .extraction import FigureSnapshot

# Edges on a binary grid make left + width exact, so shared edges never overlap.
_EDGE_STEPS = 2.0**40
_FRACTION_TOLERANCE = 1e-9
# The protocol rounds allocation edges to whole canvas pixels.
_QUANTIZATION_PX = 0.5 + 1e-6

_Box = tuple[float, float, float, float]  # left, top, right, bottom


class UnsupportedPanelLayout(ValueError):
    """Stable nonoverlapping allocations cannot hold these plot rectangles."""


def _snap(value: float) -> float:
    return round(min(1.0, max(0.0, value)) * _EDGE_STEPS) / _EDGE_STEPS


def _contains(outer: _Box, inner: _Box) -> bool:
    t = _FRACTION_TOLERANCE
    return (
        inner[0] >= outer[0] - t
        and inner[1] >= outer[1] - t
        and inner[2] <= outer[2] + t
        and inner[3] <= outer[3] + t
    )


def _overlap(a: _Box, b: _Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _grid_edges(
    ratios: Any, count: int, spans: list[range], plots: list[tuple[float, float]]
) -> list[float]:
    """Place each grid line at its ratio position, or mid-gap if that cuts a plot.

    A ratio position that separates plots with pixel-sized margins keeps doing so
    at other figure sizes, which is why it is preferred over the gap's middle.
    """
    weights = [1.0] * count if ratios is None else [float(v) for v in ratios]
    total = sum(weights)
    edges = [0.0]
    for line in range(1, count):
        low = max((p[1] for s, p in zip(spans, plots) if s.stop <= line), default=0.0)
        high = min((p[0] for s, p in zip(spans, plots) if s.start >= line), default=1.0)
        if low > high + _FRACTION_TOLERANCE:
            raise UnsupportedPanelLayout("plot rectangles do not separate along the GridSpec")
        nominal = sum(weights[:line]) / total
        edge = nominal if low <= nominal <= high else (low + high) / 2
        edges.append(_snap(max(edge, edges[-1])))
    return [*edges, 1.0]


def _grid_boxes(specs: list[Any], plots: list[_Box]) -> list[_Box]:
    grid = specs[0].get_gridspec()
    rows = [s.rowspan for s in specs]
    columns = [s.colspan for s in specs]
    for i in range(len(specs)):
        for j in range(i):
            if max(rows[i].start, rows[j].start) < min(rows[i].stop, rows[j].stop) and max(
                columns[i].start, columns[j].start
            ) < min(columns[i].stop, columns[j].stop):
                raise UnsupportedPanelLayout("panels share GridSpec cells (twin or overlaid axes)")
    xs = _grid_edges(grid.get_width_ratios(), grid.ncols, columns, [(p[0], p[2]) for p in plots])
    ys = _grid_edges(grid.get_height_ratios(), grid.nrows, rows, [(p[1], p[3]) for p in plots])
    return [(xs[c.start], ys[r.start], xs[c.stop], ys[r.stop]) for r, c in zip(rows, columns)]


def _explicit_boxes(axes: list[Any], width: int, height: int) -> list[_Box]:
    boxes: list[_Box] = []
    for ax in axes:
        x, y, w, h = ax.get_position(original=True).bounds
        boxes.append((float(x), float(1 - y - h), float(x + w), float(1 - y)))
    # One pixel of slack absorbs edge rounding, only where it collides with nothing.
    padded = [
        (b[0] - 1 / width, b[1] - 1 / height, b[2] + 1 / width, b[3] + 1 / height) for b in boxes
    ]
    result: list[_Box] = []
    for i, box in enumerate(boxes):
        free = not any(_overlap(padded[i], other) for j, other in enumerate(padded) if i != j)
        chosen = padded[i] if free else box
        result.append((_snap(chosen[0]), _snap(chosen[1]), _snap(chosen[2]), _snap(chosen[3])))
    return result


def initial_panel_layout(
    figure: Any, snapshot: FigureSnapshot, panel_ids: dict[int, str]
) -> ExplicitPanelLayoutV1:
    """Choose the scene's fixed allocations from the resolved initial figure.

    ``panel_ids`` maps ``figure.axes`` indices to GSP panel IDs; other axes get
    no allocation. Placements follow ascending source index, so scene panels
    must use that order. One panel receives the whole target. Several panels
    must either share one top-level ``GridSpec`` or all be explicitly placed
    axes. Anything else raises :class:`UnsupportedPanelLayout`.

    Plot fractions frozen at their initial values stay contained at every size.
    A reflowing tight or constrained layout with uneven margins may not: no
    fixed fraction can follow pixel-sized margins, and
    :func:`resolved_frame_layout` then raises.
    """
    from matplotlib.gridspec import GridSpec

    if not panel_ids:
        raise ValueError("panel_ids must name at least one source axes")
    if len(set(panel_ids.values())) != len(panel_ids):
        raise ValueError("panel IDs must be unique")
    drawn = {item.source_index: item.bounds for item in snapshot.axes}
    indices = sorted(panel_ids)
    if any(i not in drawn or not 0 <= i < len(figure.axes) for i in indices):
        raise ValueError("panel_ids names an axes index absent from the figure snapshot")
    plots: list[_Box] = [(x, y, x + w, y + h) for x, y, w, h in (drawn[index] for index in indices)]
    if not all(_contains((0.0, 0.0, 1.0, 1.0), plot) for plot in plots):
        raise UnsupportedPanelLayout("a plot rectangle extends outside the figure")
    if len(indices) == 1:
        return full_target_panel_layout(panel_ids[indices[0]])

    axes = [figure.axes[index] for index in indices]
    if any(ax.figure is not figure for ax in axes):
        raise UnsupportedPanelLayout("SubFigure axes are unsupported")
    if any(ax.get_axes_locator() is not None for ax in axes):
        raise UnsupportedPanelLayout("locator-positioned axes are unsupported")
    specs = [ax.get_subplotspec() for ax in axes]
    if all(spec is None for spec in specs):
        boxes = _explicit_boxes(axes, snapshot.width_px, snapshot.height_px)
    else:
        if any(spec is None for spec in specs):
            raise UnsupportedPanelLayout("mixed GridSpec and explicit axes are unsupported")
        grid = specs[0].get_gridspec()
        if type(grid) is not GridSpec or any(s.get_gridspec() is not grid for s in specs):
            raise UnsupportedPanelLayout(
                "nested or multiple GridSpecs are unsupported for several panels"
            )
        boxes = _grid_boxes(specs, plots)

    for i, (box, plot) in enumerate(zip(boxes, plots)):
        if not _contains(box, plot):
            raise UnsupportedPanelLayout(f"axes {indices[i]} leaves its allocation")
        if any(_overlap(box, other) for other in boxes[:i]):
            raise UnsupportedPanelLayout("panel allocations would overlap")
    return ExplicitPanelLayoutV1(
        tuple(
            PanelPlacement(
                panel_ids[index],
                NormalizedRenderTargetRect(box[0], box[1], box[2] - box[0], box[3] - box[1]),
            )
            for index, box in zip(indices, boxes)
        )
    )


def _plot_rect(ax: Any, canvas: ResolvedCanvas, allocation: LogicalPixelRect) -> LogicalPixelRect:
    box = ax.bbox  # physical pixels, bottom-left origin
    width, height = canvas.framebuffer_width, canvas.framebuffer_height
    sx = canvas.canvas_width_px / width
    sy = canvas.canvas_height_px / height
    edges = (
        float(box.x0) * sx,
        (height - float(box.y1)) * sy,
        float(box.x1) * sx,
        (height - float(box.y0)) * sy,
    )
    right, bottom = allocation.x + allocation.width, allocation.y + allocation.height
    excess = max(
        allocation.x - edges[0], allocation.y - edges[1], edges[2] - right, edges[3] - bottom
    )
    if not excess <= _QUANTIZATION_PX:  # also rejects nonfinite geometry
        raise UnsupportedPanelLayout(
            f"plot rectangle exceeds its fixed panel allocation by {excess:.2f} canvas px"
        )
    left, top = max(edges[0], allocation.x), max(edges[1], allocation.y)
    w, h = min(edges[2], right) - left, min(edges[3], bottom) - top
    # The protocol compares left + width exactly; remove any rounding overshoot.
    while left + w > right:
        w -= right * 2.0**-52
    while top + h > bottom:
        h -= bottom * 2.0**-52
    if not (w > 0 and h > 0):
        raise UnsupportedPanelLayout("plot rectangle has no area at this size")
    return LogicalPixelRect(left, top, w, h)


def resolved_frame_layout(
    figure: Any,
    panel_layout: ExplicitPanelLayoutV1,
    views: tuple[View2D, ...],
    canvas: ResolvedCanvas,
    *,
    snapshot_id: str,
    panel_ids: dict[int, str],
) -> ResolvedLayoutSnapshot:
    """Read current plot rectangles into a guide-free top-left layout snapshot.

    Call after drawing the figure at ``canvas``'s framebuffer size, while that
    layout is still applied (inside ``source_transaction``). ``panel_ids`` is
    the mapping given to :func:`initial_panel_layout`; an empty mapping means a
    CPU-only scene whose plot rectangles equal their allocations. View limits
    must equal the drawn axes limits. Pass the result as ``layout_snapshot`` to
    ``session.render`` or ``FrameUpdate.from_request``: a plain render would
    otherwise use each whole allocation as its plot rectangle.
    """
    size = figure.bbox
    if (
        abs(size.width - canvas.framebuffer_width) >= 0.5
        or abs(size.height - canvas.framebuffer_height) >= 0.5
    ):
        raise ValueError("figure pixel size does not match the resolved canvas framebuffer")
    # Same construction as GSP's frame coordinator, which compares targets exactly.
    target = RenderTarget(
        canvas.canvas_width_px,
        canvas.canvas_height_px,
        device_scale=canvas.framebuffer_per_canvas_px,
        dpi=canvas.output_dpi,
        pixel_origin=PixelOrigin.TOP_LEFT,
        query_coordinate_space="plot",
    )
    sources = {panel_id: index for index, panel_id in panel_ids.items()}
    by_panel = {view.panel_id: view for view in views}
    allocations = resolve_panel_layout_intent(panel_layout, target)
    placed = {panel.panel_id for panel in allocations}
    if len(sources) != len(panel_ids) or (sources and set(sources) != placed):
        raise ValueError("panel_ids must map exactly the panels in panel_layout")
    if len(by_panel) != len(views) or set(by_panel) != set(sources):
        raise ValueError("views must provide exactly one View2D per source-backed panel")

    panels = []
    for allocation in allocations:
        panel_id, outer = allocation.panel_id, allocation.panel_rect_px
        if panel_id not in sources:
            panels.append(ResolvedPanelLayout(panel_id, outer, outer))
            continue
        ax = figure.axes[sources[panel_id]]
        view = by_panel[panel_id]
        for requested, actual in ((view.x_range, ax.get_xlim()), (view.y_range, ax.get_ylim())):
            tolerance = 1e-9 * abs(requested[1] - requested[0])
            if any(abs(a - b) > tolerance for a, b in zip(requested, actual)):
                raise ValueError("view limits differ from the drawn axes limits")
        rect = _plot_rect(ax, canvas, outer)
        (x0, x1), (y0, y1) = view.x_range, view.y_range
        sx, sy = rect.width / (x1 - x0), -rect.height / (y1 - y0)
        transform = (sx, 0.0, rect.x - sx * x0, 0.0, sy, rect.y - sy * y1, 0.0, 0.0, 1.0)
        panels.append(
            ResolvedPanelLayout(
                panel_id, outer, rect, view_id=view.id, data_to_screen_transform=transform
            )
        )
    return ResolvedLayoutSnapshot(snapshot_id, target, tuple(panels))
