"""Import a stock ``Figure.suptitle`` as one GSP figure title guide.

The title gets a band at the top of the render target: its height is the
Matplotlib top margin ``1 - y`` above and below one 1.2 em line box, so the
line keeps Matplotlib's distance from the top edge. Panel allocations are
scaled into the space below the band. Anything beyond a plain, aligned,
single-line, top-anchored title in figure coordinates is refused.
"""

from __future__ import annotations

import numpy as np

from dataclasses import dataclass
from typing import Any

from gsp.protocol import FigureTitleGuide, FigureTitleGuideStyle, NormalizedRenderTargetRect

LINE_BOX_EM = 1.2
MAX_BAND_FRACTION = 0.4
BOLD_WEIGHTS = frozenset({"semibold", "demibold", "demi", "bold", "heavy", "extra bold", "black"})
NORMAL_WEIGHTS = frozenset({"normal", "regular", "book", "medium", "roman"})


@dataclass(frozen=True, slots=True)
class ImportedFigureTitle:
    guide: FigureTitleGuide
    band_fraction: float


def figure_title_artist(source: Any) -> Any | None:
    """Return the figure's suptitle artist when it is a figure child, else ``None``."""
    title = getattr(source, "_suptitle", None)
    return title if title is not None and title in source.get_children() else None


def import_figure_title(source: Any, height_px: int, dpi: float) -> ImportedFigureTitle | None:
    """Validate the suptitle and build its guide; ``None`` when nothing is drawn."""
    from matplotlib import rcParams, rcParamsDefault
    from matplotlib.colors import to_rgba
    from .style_fidelity import default_font_points
    from matplotlib.text import Text

    from .diagnostics import SemanticImportError

    title = figure_title_artist(source)
    if title is None or not title.get_visible() or not title.get_text():
        return None
    text = str(title.get_text())

    def reject(reason: str) -> None:
        raise SemanticImportError(f"figure title: {reason}")

    if type(title) is not Text:
        reject("custom text artists are unsupported")
    from gsp.protocol import TextMarkup, TitleAlignment

    from .mathtext import source_text

    # The drawn string: a plain reading is a detached copy with Matplotlib's \$ normalization.
    text, markup = source_text(title, "figure title", text)
    if "\n" in text or "\r" in text:
        reject("multi-line text is unsupported")
    if title.get_rotation() != 0:
        reject("rotated text is unsupported")
    if title.get_transform() is not source.transFigure:
        reject("only figure-fraction coordinates are supported")
    x, y = (float(v) for v in title.get_position())
    if not np.isfinite(x) or not 0 <= x <= 1:
        reject("horizontal anchor lies outside the figure")
    alignment = TitleAlignment(title.get_horizontalalignment())
    # Choose the largest band whose requested alignment gives the exact
    # source anchor. The full figure width remains free of data panels.
    if alignment is TitleAlignment.LEFT:
        left, right = x, 1.0
    elif alignment is TitleAlignment.RIGHT:
        left, right = 0.0, x
    else:
        radius = min(x, 1.0 - x)
        left, right = x - radius, x + radius
    if (left, right) != (0.0, 1.0):
        width = title.get_window_extent(source._get_renderer()).width
        if right <= left or width > (right - left) * source.bbox.width:
            reject("aligned title exceeds the figure width")
    if title.get_verticalalignment() != "top" or not 0.5 < y <= 1.0:
        reject("only top-anchored titles in the upper half (va='top') are supported")
    if title.get_bbox_patch() is not None:
        reject("background boxes are unsupported")
    if title.get_path_effects():
        reject("path effects are unsupported")
    if title.get_alpha() is not None:
        reject("text alpha is unsupported")
    if title.get_fontstyle() != "normal":
        reject("italic/oblique text is unsupported")
    if title.get_fontfamily() not in (list(rcParams["font.family"]), ["DejaVu Sans"]):
        reject("non-default font families are unsupported")
    weight = title.get_fontweight()
    if isinstance(weight, str):
        bold = weight in BOLD_WEIGHTS
        if not bold and weight not in NORMAL_WEIGHTS:
            reject(f"font weight {weight!r} is unsupported")
    else:
        if not 400 <= weight <= 900:
            reject(f"font weight {weight!r} is unsupported")
        bold = weight >= 600
    color = to_rgba(title.get_color())
    font_size_px = float(title.get_fontsize()) * dpi / 72.0
    default_pt = default_font_points("figure.titlesize")
    margin_px = (1.0 - y) * height_px
    line_px = LINE_BOX_EM * font_size_px
    if markup is TextMarkup.MATHTEXT:
        # A formula can stand taller than a text line (fractions, limits): reserve at least
        # Matplotlib's own measured extent of the source title.
        renderer = source._get_renderer()  # noqa: SLF001 - any canvas, as Figure.tight_layout
        measured = float(title.get_window_extent(renderer).height) * dpi / source.dpi
        line_px = max(line_px, measured)
    band = (line_px + 2.0 * margin_px) / height_px
    if band > MAX_BAND_FRACTION:
        reject("the title band would take more than 40% of the figure height")
    guide = FigureTitleGuide(
        "mpl:figure-title",
        text,
        NormalizedRenderTargetRect(left, 0.0, touching_extent(left, right), band),
        alignment=alignment,
        markup=markup,
        style=FigureTitleGuideStyle(
            # rc defaults map to the backend theme, as for panel titles.
            font_size_px=None if float(title.get_fontsize()) == default_pt else font_size_px,
            bold=bold,
            color_rgba=None if color == to_rgba(rcParamsDefault["text.color"]) else color,
        ),
    )
    return ImportedFigureTitle(guide, band)


def below_band(
    allocation: tuple[float, float, float, float], band_fraction: float
) -> tuple[float, float, float, float]:
    """Scale a top-left normalized allocation into the area under the title band."""
    x, y, w, h = allocation
    scale = 1.0 - band_fraction
    top, bottom = band_fraction + y * scale, band_fraction + (y + h) * scale
    return x, top, w, touching_extent(top, bottom)


def touching_extent(start: float, end: float) -> float:
    """Largest extent with ``start + extent <= end`` in float arithmetic.

    Rounding would otherwise make panels that share an edge overlap by one ulp
    in GSP's strict allocation-overlap check.
    """
    extent = end - start
    while start + extent > end:
        extent = float(np.nextafter(extent, 0.0))
    return extent
