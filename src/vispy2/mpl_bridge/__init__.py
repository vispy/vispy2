"""Experimental, explicit Matplotlib Figure producer; imports Matplotlib lazily.

This module provides an offscreen bridge, not a Matplotlib GUI backend.
"""

from .bridge import MatplotlibBridge, bridge_figure
from .extraction import extract_figure

__all__ = ["MatplotlibBridge", "bridge_figure", "extract_figure"]
