"""Validate stock axes_grid1 dividers and resolve their plot and colorbar bounds."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from .diagnostics import _reject
from .panel_layout import _located_box


def _static_locator(ax: Any) -> bool:
    """An axes_grid1 divider locator: its drawn box is imported as a static allocation."""
    import functools

    from importlib import import_module

    divider = import_module("mpl_toolkits.axes_grid1.axes_divider")
    sizes_module = import_module("mpl_toolkits.axes_grid1.axes_size")

    locator = ax.get_axes_locator()
    from types import MethodType

    if type(locator) is not functools.partial or type(locator.func) is not MethodType:
        return False
    owner: Any = locator.func.__self__
    locate = locator.func.__func__
    if not any(
        type(owner) is cls
        for cls in (
            divider.Divider,
            divider.AxesDivider,
            divider.SubplotDivider,
            divider.HBoxDivider,
            divider.VBoxDivider,
        )
    ):
        return False

    if (
        locate is not getattr(type(owner), "_locate")
        or owner._fig is not ax.figure
        or owner._locator is not None
        or locator.keywords
        or len(locator.args) != 4
        or any(type(i) is not int for i in locator.args)
        or any(name in vars(owner) for name in ("get_horizontal", "get_vertical", "get_position"))
    ):
        return False

    # Stock automatic margins measure neighbouring decorations plus fixed
    # padding. Like other dividers, the source allocation is resolved once.
    # Native axis guides reserve their own tick and label space on navigation.
    def supported(size: Any) -> bool:
        if type(size) in (
            sizes_module.AxesX,
            sizes_module.AxesY,
            sizes_module.Fixed,
            sizes_module.Scaled,
        ):
            return "get_size" not in vars(size)
        if type(size) is sizes_module.Fraction:
            return (
                type(owner) is divider.AxesDivider
                and locate is divider.Divider._locate
                and type(size._fraction_ref) in (sizes_module.AxesX, sizes_module.AxesY)
                and vars(size).keys() == {"_fraction_ref", "_fraction"}
                and type(size._fraction) in (float, int)
                and 0 < size._fraction < float("inf")
                and (size._fraction_ref is owner._xref or size._fraction_ref is owner._yref)
                and supported(size._fraction_ref)
            )
        if (
            type(owner) is not divider.AxesDivider
            or locate is not divider.Divider._locate
            or type(size) is not sizes_module.Add
            or vars(size).keys() != {"_a", "_b"}
            or type(size._a) is not sizes_module._AxesDecorationsSize
            or type(size._b) is not sizes_module.Fixed
            or vars(size._b).keys() != {"fixed_size"}
            or type(size._b.fixed_size) not in (int, float)
            or not 0 <= size._b.fixed_size < float("inf")
        ):
            return False
        from matplotlib.axes import Axes

        decorations = size._a
        return (
            vars(decorations).keys() == {"_direction", "_ax_list"}
            and type(decorations._direction) is str
            and decorations._direction in ("left", "bottom", "top", "right")
            and type(decorations._ax_list) in (list, tuple)
            and bool(decorations._ax_list)
            and all(
                type(peer) is Axes and peer in ax.figure.axes and peer.get_visible()
                for peer in decorations._ax_list
            )
        )

    sizes = [*getattr(owner, "get_horizontal")(), *getattr(owner, "get_vertical")()]
    # Equal-height/width image strips use the drawn divider slots as
    # track weights and retain each view's live fixed data aspect.
    box_strip = (
        type(owner)
        in (
            divider.HBoxDivider,
            divider.VBoxDivider,
            divider.AxesDivider,
            divider.SubplotDivider,
        )
        and ax.get_adjustable() == "box"
        and ax.get_box_aspect() is None
        and (
            type(owner) in (divider.HBoxDivider, divider.VBoxDivider)
            or (owner._anchor == "C" and ax.get_anchor() == "C")
        )
        and ax.get_xscale() == ax.get_yscale() == "linear"
        and all(
            size._axes in ax.figure.axes
            for size in sizes
            if type(size) in (sizes_module.AxesX, sizes_module.AxesY)
        )
    )
    return (ax.get_aspect() == "auto" or box_strip) and all(supported(size) for size in sizes)


def _divider_colorbar_pair(bar: Any) -> Any:
    """Match a stock Colorbar wrapper to a sibling slot on its host divider."""
    import functools
    from importlib import import_module
    from types import MethodType

    from matplotlib import colorbar

    host = getattr(bar.mappable, "axes", None)
    wrapper = bar.ax.get_axes_locator()
    if (
        host is None
        or type(wrapper) is not getattr(colorbar, "_ColorbarAxesLocator")
        or wrapper._cbar is not bar
    ):
        return None
    other = wrapper._orig_locator
    if type(other) is not functools.partial or type(other.func) is not MethodType:
        return None
    divider = import_module("mpl_toolkits.axes_grid1.axes_divider")
    owner = other.func.__self__
    if (
        type(owner) not in (divider.AxesDivider, divider.SubplotDivider)
        or other.func.__func__ is not divider.Divider._locate
        or other.keywords
        or len(other.args) != 4
        or any(type(i) is not int for i in other.args)
        or not _static_locator(host)
        or host.get_axes_locator().func.__self__ is not owner
    ):
        return None
    return owner


def _resolve_divider_colorbar(bar: Any) -> None:
    # Before the first draw both Axes still report the same original box.
    # Resolve the pair inside the source transaction so the ordinary placement
    # and shared-colorbar checks see the actual slots, even on a fresh figure.
    if _divider_colorbar_pair(bar) is not None:
        for ax in (bar.mappable.axes, bar.ax):
            ax.apply_aspect(_located_box(ax))


def _resolved_divider_bounds(source: Any, axis: Any) -> Any:
    """Measuring a peer's tight bbox can reset an earlier Axes to its original box."""
    from importlib import import_module

    ax = source.axes[axis.source_index]
    locator = ax.get_axes_locator()
    if locator is None or not _static_locator(ax):
        return axis
    owner = locator.func.__self__
    sizes = import_module("mpl_toolkits.axes_grid1.axes_size")
    if ax.get_aspect() == "auto" and not any(
        type(s) is sizes.Add for s in (*owner.get_horizontal(), *owner.get_vertical())
    ):
        return axis
    box = _located_box(ax)
    if ax.get_aspect() != "auto" and not np.allclose(
        box.transformed(source.transFigure).extents, ax.bbox.extents, rtol=0, atol=0.01
    ):
        _reject(f"{axis.id}: fixed aspect does not fill the divider slot")
    if not np.all(np.isfinite(box.extents)) or min(box.width, box.height) <= 0:
        _reject(f"{axis.id}: invalid automatic divider margins")
    divider = import_module("mpl_toolkits.axes_grid1.axes_divider")
    if ax.get_aspect() != "auto" and type(owner) in (divider.AxesDivider, divider.SubplotDivider):
        from matplotlib.transforms import Bbox

        frame = Bbox.from_bounds(*owner.get_position())

        def require_inside(slot: Any) -> None:
            if not (
                frame.x0 - 1e-8 <= slot.x0 < slot.x1 <= frame.x1 + 1e-8
                and frame.y0 - 1e-8 <= slot.y0 < slot.y1 <= frame.y1 + 1e-8
            ):
                _reject(f"{axis.id}: divider slot outside its allocation")

        require_inside(box)
        # Fixed-aspect strips leave equal empty bands along their unpartitioned
        # dimension. The native aspect fit restores those bands inside the row.
        horizontal, vertical = owner.get_horizontal(), owner.get_vertical()
        if len(vertical) == 1 and type(vertical[0]) is sizes.AxesY:
            box = Bbox.from_extents(box.x0, frame.y0, box.x1, frame.y1)
        if len(horizontal) == 1 and type(horizontal[0]) is sizes.AxesX:
            box = Bbox.from_extents(frame.x0, box.y0, frame.x1, box.y1)
        # Native guides reserve their own space inside the host panel.
        for peer in source.axes:
            bar = getattr(peer, "_colorbar", None)
            if bar is None or getattr(bar.mappable, "axes", None) is not ax:
                continue
            if _divider_colorbar_pair(bar) is owner:
                require_inside(peer.get_position())
                box = frame
                break
    if ax.get_aspect() != "auto":
        # The divider replaces the original subplot grid. A VBoxDivider
        # numbers rows from the bottom. Partition by the actual rectangles
        # and run the ordinary gap, span and overlap checks on those.
        axis = replace(axis, grid=None, grid_levels=None)
    return replace(
        axis, bounds=(float(box.x0), 1.0 - float(box.y1), float(box.width), float(box.height))
    )
