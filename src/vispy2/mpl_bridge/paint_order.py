"""When an imported scene depends on GSP-SCENE-031 2D painter order.

The importer admits translucent fills, marker faces and images in Matplotlib's
draw order. Their stacking is only right on a target that composites every visual
of a 2D panel source-over in attachment order (``scene.paint_order_2d.v1``); a
target drawing opaque visuals first would tint an opaque artist painted above a
translucent one. Hosts check :func:`scene_needs_paint_order` and refuse with
``GSP_VIEW2D_PAINT_ORDER_UNSUPPORTED`` instead of rendering another stacking.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any

import numpy as np
from gsp import Scene
from gsp.protocol import ImageVisual, MarkerVisual, TextVisual, StockMarkerBatchV1

PAINT_ORDER_UNSUPPORTED = "GSP_VIEW2D_PAINT_ORDER_UNSUPPORTED"


def _translucent_array(name: str, value: Any) -> bool:
    array = np.asarray(value)
    if array.ndim == 0 or array.shape[-1] != 4 or not ("color" in name or name == "image"):
        return False
    if array.dtype == np.uint8:
        return bool(np.any(array[..., 3] < 255))
    return bool(np.any(np.asarray(array[..., 3], dtype=np.float64) < 1.0))


def visual_is_translucent(visual: Any) -> bool:
    """Whether any RGBA colour or texel of a visual has alpha below one."""
    if isinstance(visual, StockMarkerBatchV1):
        return any(
            color is not None and np.any(color[:, 3] < 255)
            for color in (visual.face_rgba8, visual.edge_rgba8)
        )
    if isinstance(visual, MarkerVisual) and visual.symbol is not None:
        alternate = visual.symbol.alternate_rgba
        if alternate is not None and alternate[3] < 255:
            return True
    if isinstance(visual, ImageVisual) and np.asarray(visual.image).ndim == 2:
        # Colour-mapped scalars: masked (NaN) samples take the transparent bad colour.
        return bool(np.any(~np.isfinite(np.asarray(visual.image, dtype=np.float64))))
    for field in fields(visual):
        value = getattr(visual, field.name)
        if isinstance(value, np.ndarray) and _translucent_array(field.name, value):
            return True
    return False


def scene_needs_paint_order(scene: Scene) -> bool:
    """A 2D panel paints a translucent visual below another (non-text) visual."""
    if any(isinstance(v, StockMarkerBatchV1) for v in scene.visuals):
        return True
    for view in scene.views2d:
        drawn = [v for v in scene.visuals_for_panel(view.panel_id) if not isinstance(v, TextVisual)]
        if any(visual_is_translucent(v) for v in drawn[:-1]):
            return True
    return False
