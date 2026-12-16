"""Detached diagnostics shared by Matplotlib import stages."""

from dataclasses import dataclass
from typing import Never


class SemanticImportError(ValueError):
    """The figure has semantics outside this importer's bounded subset."""


@dataclass(frozen=True, slots=True)
class SemanticDiagnostic:
    """Detached adaptation evidence; contains only immutable scalar values."""

    code: str
    message: str
    source_id: str | None = None


def _reject(message: str) -> Never:
    raise SemanticImportError(message)
