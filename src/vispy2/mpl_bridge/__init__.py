"""Detached Matplotlib semantic compilation; imports Matplotlib lazily."""

from .extraction import extract_figure
from .semantic import CompiledFigure, SemanticDiagnostic, SemanticImportError, compile_figure

__all__ = [
    "extract_figure",
    "CompiledFigure",
    "SemanticDiagnostic",
    "SemanticImportError",
    "compile_figure",
]
