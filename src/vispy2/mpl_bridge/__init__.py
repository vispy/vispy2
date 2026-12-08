"""Explicit detached and hybrid Matplotlib producers; imports Matplotlib lazily.

``compile_figure`` creates source-independent scenes. ``bridge_figure`` retains
Matplotlib for the explicitly selected hybrid compatibility path.
"""

from typing import Any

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


def __getattr__(name: str) -> Any:
    """Keep legacy runtime imports out of the detached compiler import graph."""
    from importlib import import_module

    module = {
        "MatplotlibBridge": ".bridge",
        "bridge_figure": ".bridge",
        "MatplotlibController": ".controller",
    }.get(name)
    if module is None:
        raise AttributeError(name)
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value
