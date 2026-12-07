"""Public conveniences for the shared Matplotlib producer controller."""

from typing import Any, Literal

from .controller import MatplotlibController


class MatplotlibBridge(MatplotlibController):
    """Existing bridge entry point; snapshot ownership remains the default."""


def bridge_figure(
    figure: Any,
    *,
    fast_layout: bool = True,
    ownership: Literal["snapshot", "live"] = "snapshot",
    updates: bool = False,
) -> MatplotlibBridge:
    """Build a source-preserving export or an explicit live Figure controller."""
    return MatplotlibBridge(figure, fast_layout=fast_layout, ownership=ownership, updates=updates)
