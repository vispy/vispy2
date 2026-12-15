"""Matplotlib's resolved dash patterns as GSP-VIS-022 dash records.

Matplotlib resolves a line style to ``(offset, dashes)`` in points, already reduced
modulo the period and multiplied by the line width when ``lines.scale_dashes`` is
set. Agg then repeats an odd sequence once, converts points with ``dpi / 72``, and
dashes along the stroke in device space, restarting at every subpath. Antialiased
Agg paints nothing for a zero-length dash, whatever the cap (checked against
Matplotlib 3.11 Agg), while GSP-VIS-022 paints the caps of zero-length dashes, so
zero-length dashes are removed here without moving the others. Lengths stay in
points; ``semantic`` converts them with the figure DPI, as it does widths.

Importing this module does not import Matplotlib.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Final, Literal

DashPoints = tuple[float, tuple[float, ...]]
"""``(offset, even on/off pattern)`` in points, offset in ``[0, period)``."""

INVISIBLE: Final = "invisible"
"""A pattern whose dashes all have zero length: Agg paints nothing."""

MAX_ENTRIES = 16
"""GSP-VIS-022 ``STROKE_DASH_MAX_ENTRIES``."""


def resolve(
    offset: Any, dashes: Sequence[Any] | None
) -> tuple[list[str], DashPoints | Literal["invisible"] | None]:
    """Normalize one resolved Matplotlib dash pattern.

    Returns reasons and ``None`` (solid), ``INVISIBLE`` or a ``DashPoints`` value.
    """
    if dashes is None:
        return [], None
    try:
        values = [float(v) for v in dashes]
        start = float(offset)
    except (TypeError, ValueError):
        return ["dash pattern is not numeric"], None
    if not values or not all(math.isfinite(v) for v in (*values, start)):
        return ["dash pattern must be finite and non-empty"], None
    if any(v < 0 for v in values) or not any(v > 0 for v in values):
        return ["dash pattern must be non-negative with a positive length"], None
    if len(values) % 2:
        values += values  # Agg, PDF and SVG repeat odd sequences once.
    return _drop_zero_dashes(start, values)


def resolve_gaps(
    offset: Any, dashes: Sequence[Any] | None
) -> tuple[list[str], DashPoints | Literal["invisible"] | None]:
    """The stroke Matplotlib paints in a line's ``gapcolor``: exactly its gaps.

    Like ``lines._get_inverse_dash_pattern``, the last gap moves to the front and
    the offset skips it; ``None`` for solid lines, which have no gaps.
    """
    if dashes is None:
        return [], None
    values = [float(v) for v in dashes]
    if len(values) % 2:
        values += values
    return resolve(float(offset) + values[-1], (values[-1], *values[:-1]))


def _drop_zero_dashes(
    offset: float, values: list[float]
) -> tuple[list[str], DashPoints | Literal["invisible"] | None]:
    period = math.fsum(values)
    edges = [0.0]
    for v in values:
        edges.append(edges[-1] + v)
    dashes = [(edges[i], edges[i + 1]) for i in range(0, len(values), 2) if values[i] > 0]
    if not dashes:
        return [], INVISIBLE
    if len(dashes) * 2 != len(values):
        # Restart the cycle at the first kept dash; gaps absorb the dropped ones.
        first = dashes[0][0]
        pattern: list[float] = []
        for k, (a, b) in enumerate(dashes):
            following = dashes[k + 1][0] if k + 1 < len(dashes) else first + period
            pattern += [b - a, following - b]
        values, offset = pattern, offset - first
    if len(values) > MAX_ENTRIES:
        return [f"dash patterns longer than {MAX_ENTRIES} entries are unsupported"], None
    offset %= period
    return [], (0.0 if offset >= period else offset, tuple(values))


def project(dash: DashPoints, width: float) -> tuple[list[str], DashPoints | None]:
    """Fold projecting dash ends into a butt-ended pattern for straight strokes.

    A projecting cap lengthens each dash by half the width at both ends, so on a
    straight line the stroke equals butt dashes ``width`` longer, gaps ``width``
    shorter and every dash starting ``width / 2`` earlier.
    """
    offset, values = dash
    width = float(width)
    pattern = [v + width if k % 2 == 0 else v - width for k, v in enumerate(values)]
    if min(pattern[1::2]) < 0:
        return ["projecting dash ends that overlap the next dash are unsupported"], None
    return [], ((offset + width / 2) % math.fsum(values), tuple(pattern))
