"""Translate stock Matplotlib axis and colorbar label locations without measuring pixels."""

from __future__ import annotations

from typing import Any

from gsp.protocol import GuideLabelPosition, ColorbarTitleDirection


def colorbar_title_direction(axis: Any) -> ColorbarTitleDirection:
    """Only a vertical colorbar may opt into downward reading."""
    if (
        axis.axis_name == "y"
        and axis.label.get_visible()
        and axis.label.get_text()
        and axis.label.get_rotation() == 270
    ):
        return ColorbarTitleDirection.REVERSE
    return ColorbarTitleDirection.FORWARD


def guide_label_position(axis: Any, *, colorbar: bool = False) -> GuideLabelPosition:
    """Read the physical along-axis anchor. The perpendicular pixel offset belongs to layout."""
    from matplotlib.transforms import IdentityTransform, blended_transform_factory

    label = axis.label
    if not label.get_visible() or not label.get_text():
        return GuideLabelPosition.CENTER
    horizontal = axis.axis_name == "x"
    coords = axis.axes.transAxes
    pixels = IdentityTransform()
    transform = (
        blended_transform_factory(coords, pixels)
        if horizontal
        else blended_transform_factory(pixels, coords)
    )
    # set_label_coords switches off automatic placement even when the caller
    # supplies the original transform. Matplotlib exposes no public getter.
    if not axis._autolabelpos or label.get_transform() != transform:  # noqa: SLF001
        raise ValueError("custom label coordinates or transform are unsupported")
    along = label.get_position()[0 if horizontal else 1]
    anchors: dict[tuple[float, str | None], GuideLabelPosition] = {
        (0.0, "left"): GuideLabelPosition.START,
        (0.5, "center"): GuideLabelPosition.CENTER,
        (1.0, "right"): GuideLabelPosition.END,
    }
    # Matplotlib rotates the Y label about its anchor. Its horizontal alignment
    # therefore selects bottom/centre/top independently of axis inversion.
    anchor = anchors.get((along, label.get_horizontalalignment()))
    expected = {"bottom": "top", "top": "baseline", "left": "bottom", "right": "top"}
    rotation = 0 if horizontal else 90
    if colorbar and colorbar_title_direction(axis) is ColorbarTitleDirection.REVERSE:
        rotation = 270
        expected = {"left": "top", "right": "bottom"}
        mirrored = {"left": "right", "center": "center", "right": "left"}
        anchor = anchors.get((along, mirrored.get(label.get_horizontalalignment())))
    if (
        anchor is None
        or label.get_verticalalignment() != expected[axis.get_label_position()]
        or label.get_rotation() != rotation
        or (not horizontal and label.get_rotation_mode() != "anchor")
    ):
        raise ValueError("custom label position, rotation or alignment is unsupported")
    return anchor
