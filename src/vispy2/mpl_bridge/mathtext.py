"""PLAN-MATH-1 stage M5: Matplotlib mathtext as GSP ``TextMarkup`` (leaf module).

VisPy2 reads each visible source ``Text`` exactly as Matplotlib 3.11 draws it
(``Text._preprocess_math`` applied to each ``\\n``-separated line, with
``cbook.is_math_text``), first from the ORIGINAL string and its ``usetex``/``parse_math``
flags, and records the result as a detached display string plus the GSP markup:

- ``usetex`` is out of scope: refused with ``mpl.text.usetex.unsupported``.
- ``parse_math=False``: ``PLAIN``, the string verbatim (backslashes and dollars literal).
- No line holds math (an even, positive count of unescaped ``$``): Matplotlib draws plain
  text with every ``\\$`` shown as ``$``. VisPy2 sends ``PLAIN`` and a display copy with
  exactly that normalization (``str.replace(r"\\$", "$")``), e.g. ``r"Price \\$5 $"`` is
  displayed ``"Price $5 $"``. The copy is never re-read as math, even when it now holds two
  dollars, so ordinary price text needs no formula engine.
- A single line holding math: ``MATHTEXT`` with the original string unchanged. Math on
  several lines is refused (MC1), as GSP does; mathtext fonts the native theme would lose
  are refused.

The source artist and its string are never modified; only the semantic display copy of a
plain reading differs from the source string. Tick labels never take markup: they keep the
approved Unicode decade path (U-05), refuse math, and get the same plain normalization.
Which formulas a renderer can draw is the renderer's decision: VisPy2 never pre-judges
constructs, glyphs or layout. A session without ``text.markup.mathtext.v1`` is refused at
start by capability name, and a provider's formula refusal (check or measure) is reported
with the source context as ``mpl.text.mathtext.<construct>.unsupported``. Nothing is drawn
as dollars, raster or substituted Unicode instead.
"""

from __future__ import annotations

import re
from typing import Any

from gsp.protocol import TextMarkup

from .diagnostics import SemanticImportError

USETEX = "mpl.text.usetex.unsupported"
CAPABILITY_MISSING = "mpl.text.mathtext.capability.missing"
UNCLOSED = "mpl.text.mathtext.unclosed_math.unsupported"
MULTILINE = "mpl.text.mathtext.multiline.unsupported"
FONTSET = "mpl.text.mathtext.fontset.unsupported"
DEFAULT_STYLE = "mpl.text.mathtext.default_style.unsupported"
DATA_ANCHOR = "mpl.text.mathtext.data_anchor.unsupported"
TICK_LABEL = "mpl.text.mathtext.tick_label.unsupported"

# The native engine lays out letters in the role font with Noto Sans Math for symbols, as
# Matplotlib's default ``dejavusans`` fontset mixes DejaVu Sans with its math faces, and
# ``mathtext.default: normal`` sets Latin letters in italic as TeX does. Other fontsets or
# default styles would be lost, like other source fonts the native theme cannot show.
SUPPORTED_FONTSETS = ("dejavusans",)
SUPPORTED_DEFAULT_STYLE = "normal"

_CONSTRUCT = re.compile(r"construct '([^']*)' at byte (\d+)")
_OWNER = re.compile(r"GSP_TEXT_MARKUP_[A-Z_]+: (\w+) '([^']*)'")
_SAFE = re.compile(r"[^a-z0-9_]+")


class MathTextImportError(SemanticImportError):
    """A refused source string, with a stable ``mpl.text.*`` code first in the message."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def _refuse(code: str, message: str) -> None:
    raise MathTextImportError(code, message)


def unescaped_dollars(value: str) -> int:
    """Matplotlib's ``is_math_text`` count: ``$`` not written ``\\$``."""
    return value.count("$") - value.count(r"\$")


def holds_math(value: str) -> bool:
    count = unescaped_dollars(value)
    return count > 0 and count % 2 == 0


def plain_display(value: str) -> str:
    """Matplotlib's plain reading of a parsed string: each ``\\$`` is shown as ``$``."""
    return value.replace(r"\$", "$")


def source_text(text: Any, context: str, value: str | None = None) -> tuple[str, TextMarkup]:
    """Display string and GSP markup reproducing how Matplotlib draws one source ``Text``.

    Refuses usetex, math on several lines and mathtext fonts the native theme would lose.
    A MATHTEXT string is the source string unchanged; a PLAIN one is a detached copy with
    Matplotlib's escaped-dollar normalization (none under ``parse_math=False``).
    """
    value = str(text.get_text()) if value is None else value
    if not value:
        return value, TextMarkup.PLAIN
    if text.get_usetex():
        _refuse(USETEX, f"{context}: usetex text is out of scope ({value!r})")
    if not text.get_parse_math():
        return value, TextMarkup.PLAIN
    lines = value.split("\n")  # Text._get_layout and Text.draw read each line separately.
    if not any(holds_math(line) for line in lines):
        return plain_display(value), TextMarkup.PLAIN
    if len(lines) > 1 or "\r" in value:
        _refuse(MULTILINE, f"{context}: math on several lines is refused (MC1): {value!r}")
    _check_math_fonts(text, context, value)
    return value, TextMarkup.MATHTEXT


def source_markup(text: Any, context: str, value: str | None = None) -> TextMarkup:
    """GSP markup of one source ``Text`` (see ``source_text``)."""
    return source_text(text, context, value)[1]


def _check_math_fonts(text: Any, context: str, value: str) -> None:
    import matplotlib

    fontset = text.get_fontproperties().get_math_fontfamily()
    if fontset not in SUPPORTED_FONTSETS:
        _refuse(
            FONTSET,
            f"{context}: mathtext fontset {fontset!r} would be lost by the native formula "
            f"fonts (supported: {', '.join(SUPPORTED_FONTSETS)}): {value!r}",
        )
    style = matplotlib.rcParams["mathtext.default"]
    if style != SUPPORTED_DEFAULT_STYLE:
        _refuse(
            DEFAULT_STYLE,
            f"{context}: mathtext.default {style!r} is unsupported (supported: "
            f"{SUPPORTED_DEFAULT_STYLE!r}): {value!r}",
        )


def plain_tick_label(text: Any, context: str) -> str:
    """Tick labels always take the plain path: refuse a math reading, return the display."""
    value = str(text.get_text())
    if value and (text.get_usetex() or (text.get_parse_math() and holds_math(value))):
        _refuse(TICK_LABEL, f"{context}: math tick labels are unsupported ({value!r})")
    return plain_display(value) if text.get_parse_math() else value


def plain_tick_labels(labels: tuple[str, ...], artists: Any, context: str) -> tuple[str, ...]:
    """Formatter tick strings as Matplotlib's tick ``Text`` artists draw them (plain path).

    The caller has already refused math labels. The tick artists' ``parse_math`` decides
    whether ``\\$`` is shown as ``$``; mixed flags have no single reading and are refused.
    """
    flags = {bool(artist.get_parse_math()) for artist in artists}
    if len(flags) > 1:
        _refuse(TICK_LABEL, f"{context}: tick labels mix parse_math on and off")
    parse = flags.pop() if flags else True
    return tuple(plain_display(label) if parse else label for label in labels)


def require_text_markup(host: Any, scene: Any) -> None:
    """Refuse, before drawing, MATHTEXT items a session does not advertise (GSP-SCENE-057)."""
    from gsp.protocol import negotiate_text_markup, scene_uses_text_markup

    if not scene_uses_text_markup(scene):
        return
    font = getattr(getattr(host, "capabilities", None), "font_layout_capability", None)
    missing = negotiate_text_markup(scene, tuple(getattr(font, "text_markups", ()) or ()))
    if missing:
        _refuse(
            CAPABILITY_MISSING,
            "the session cannot draw Matplotlib mathtext: " + "; ".join(missing),
        )


def provider_refusal(error: BaseException) -> MathTextImportError | None:
    """The source-context refusal for a provider's GSP text-markup diagnostic, if any.

    Providers report through the stable GSP message (``GSP_TEXT_MARKUP_*: kind 'owner':
    code construct 'name' at byte n (detail)``) whatever their exception type, so this reads
    the message and never imports an adapter.
    """
    message = str(error)
    start = message.find("GSP_TEXT_MARKUP_")
    if start < 0:
        return None
    message = message[start:]
    owner = _OWNER.match(message)
    where = f"{owner.group(1)} {owner.group(2)}" if owner else "text"
    if message.startswith("GSP_TEXT_MARKUP_FORMULA_REFUSED"):
        found = _CONSTRUCT.search(message)
        construct = _SAFE.sub("_", found.group(1).lower()).strip("_") if found else "formula"
        return MathTextImportError(
            f"mpl.text.mathtext.{construct or 'formula'}.unsupported", f"{where}: {message}"
        )
    if message.startswith("GSP_TEXT_MARKUP_DATA_ANCHOR_UNSUPPORTED"):
        return MathTextImportError(DATA_ANCHOR, message)
    if message.startswith("GSP_TEXT_MARKUP_UNSUPPORTED"):
        return MathTextImportError(CAPABILITY_MISSING, message)
    if message.startswith("GSP_TEXT_MARKUP_UNCLOSED_MATH"):
        return MathTextImportError(UNCLOSED, message)
    if message.startswith("GSP_TEXT_MARKUP_MULTILINE_MATH"):
        return MathTextImportError(MULTILINE, message)
    return MathTextImportError("mpl.text.mathtext.markup.unsupported", message)


__all__ = [
    "CAPABILITY_MISSING",
    "DATA_ANCHOR",
    "DEFAULT_STYLE",
    "FONTSET",
    "MULTILINE",
    "MathTextImportError",
    "TICK_LABEL",
    "UNCLOSED",
    "USETEX",
    "holds_math",
    "plain_display",
    "plain_tick_label",
    "plain_tick_labels",
    "provider_refusal",
    "require_text_markup",
    "source_markup",
    "source_text",
    "unescaped_dollars",
]
