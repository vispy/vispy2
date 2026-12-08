"""Explicit detached and hybrid Matplotlib producers; imports Matplotlib lazily.

``compile_figure`` creates source-independent scenes. ``bridge_figure`` retains
Matplotlib for the explicitly selected hybrid compatibility path.
"""

from .bridge import MatplotlibBridge, bridge_figure
from .controller import MatplotlibController
from .extraction import extract_figure
from .semantic import CompiledFigure, SemanticDiagnostic, SemanticImportError, compile_figure

__all__ = [
    "MatplotlibBridge",
    "MatplotlibController",
    "bridge_figure",
    "extract_figure",
    "CompiledFigure",
    "SemanticDiagnostic",
    "SemanticImportError",
    "compile_figure",
]
