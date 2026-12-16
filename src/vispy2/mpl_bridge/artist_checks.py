"""Shared artist and clip checks for 2D and 3D extraction."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from matplotlib.artist import Artist
    from matplotlib.axes import Axes


def _effect_reasons(artist: Artist) -> list[str]:
    reasons = []
    if artist.get_animated():
        reasons.append("animated")
    if artist.get_path_effects():
        reasons.append("path effects")
    if artist.get_agg_filter() is not None:
        reasons.append("agg filter")
    if artist.get_sketch_params() is not None:
        reasons.append("sketch effect")
    return reasons


def _clip_reasons(artist: Artist, ax: Axes) -> list[str]:
    box = artist.get_clip_box()
    if not artist.get_clip_on():
        return ["clipping disabled"]
    if artist.get_clip_path() is not None:
        return ["custom clip path"]
    if box is None or not np.allclose(box.extents, ax.bbox.extents, rtol=0, atol=0.01):
        return ["clip is not the axes rectangle"]
    return []
