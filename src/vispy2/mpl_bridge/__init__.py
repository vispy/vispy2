"""Experimental, explicit Matplotlib Figure producer; imports Matplotlib lazily.

This module provides an offscreen bridge, not a Matplotlib GUI backend.
"""

from .bridge import MatplotlibBridge, bridge_figure
from .controller import MatplotlibController
from .extraction import extract_figure

__all__ = ["MatplotlibBridge", "MatplotlibController", "bridge_figure", "extract_figure"]
