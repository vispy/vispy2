"""Optional per-figure rendering analysis, observed inside a harness child process.

Loaded by ``harness.py`` by file path when a spec requests analysis; standalone
like the harness (imports nothing from the repository). Every hook is a
call-through observer: no argument, return value or rendering state is changed.

What is observed, and how:
- Matplotlib: the figure's actual artists (``ax.get_children()``), with roles taken
  only from what a public Axes plotting method returned for that artist (for
  example ``bxp`` -> ``boxes``/``medians``; ``stem`` -> its StemContainer fields).
- VisPy2 extraction: the ``FigureSnapshot`` returned by the real
  ``extract_figure`` call made while compiling the captured figure.
- GSP: the exact ``CompiledFigure`` scene held by the native canvas after capture.
- Datoviz adapter: the ``dvz_*`` constructor and data-upload calls the GSP
  Datoviz adapter made while lowering each GSP visual (a recording proxy around
  the adapter's Datoviz API object).
GPU draw calls are not instrumented and are reported as not measured.

Entry point: ``python -I analysis.py spec.json``. The spec names the unchanged
``harness.py`` with its SHA-256; this module loads it by path, installs the
observers when the harness creates its capture (the same moment as a plain run)
and appends each figure's analysis after the harness has captured it. The harness
bytes, and so the capture identity, stay those of an ordinary run.
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = "vispy2.figure-analysis.v1"
ANALYZER_VERSION = 2
MAX_TEXT = 120
MAX_COLORS = 6

# Public Axes plotting methods whose returned artists name an evidence-based role.
TRACED_METHODS = (
    "plot",
    "scatter",
    "bar",
    "barh",
    "hist",
    "stem",
    "errorbar",
    "boxplot",
    "bxp",
    "broken_barh",
    "eventplot",
    "fill",
    "fill_between",
    "fill_betweenx",
    "imshow",
    "pcolormesh",
    "pcolor",
    "stairs",
    "step",
    "vlines",
    "hlines",
    "axhline",
    "axvline",
    "axhspan",
    "axvspan",
    "axline",
    "violinplot",
    "violin",
    "pie",
    "contour",
    "contourf",
    "hexbin",
    "hist2d",
    "text",
    "annotate",
    "legend",
    "add_collection",
    "add_patch",
    "add_line",
    "add_image",
    "cohere",
    "csd",
    "psd",
    "magnitude_spectrum",
    "angle_spectrum",
    "phase_spectrum",
    "specgram",
    "xcorr",
    "acorr",
    "quiver",
    "tripcolor",
    "triplot",
    "tricontour",
    "tricontourf",
    "stackplot",
    "bar_label",
    "matshow",
    "spy",
    "loglog",
    "semilogx",
    "semilogy",
    "streamplot",
    "ecdf",
)
VISUAL_CONSTRUCTORS = {
    "dvz_point",
    "dvz_pixel",
    "dvz_sphere",
    "dvz_vector",
    "dvz_primitive",
    "dvz_marker",
    "dvz_segment",
    "dvz_path",
    "dvz_image",
    "dvz_mesh",
    "dvz_text",
    "dvz_surface_quads",
    "stock_marker_v1",
    "dvz_stock_symbol_v1",
}
GUIDE_CONSTRUCTORS = {"dvz_panel_axis", "dvz_colorbar", "dvz_axis", "dvz_text"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Compact descriptions ------------------------------------------------------------


def _array_stats(value: Any) -> dict[str, Any]:
    import numpy as np

    array = np.asarray(value)
    out: dict[str, Any] = {"shape": list(array.shape), "dtype": str(array.dtype)}
    if array.size and array.dtype.kind in "fiu":
        finite = array[np.isfinite(array)] if array.dtype.kind == "f" else array
        out["finite"] = int(finite.size)
        if finite.size:
            out["min"] = _num(finite.min())
            out["max"] = _num(finite.max())
        if array.ndim == 2 and array.shape[1] in (2, 3) and array.dtype.kind == "f":
            columns = []
            for column in array.T:
                good = column[np.isfinite(column)]
                columns.append([_num(good.min()), _num(good.max())] if good.size else None)
            out["extent"] = columns
        if array.ndim == 2 and array.shape[1] == 4 and array.dtype == np.uint8:
            unique = np.unique(array, axis=0)
            out["unique_colors"] = int(len(unique))
            out["colors"] = [
                "#%02x%02x%02x%02x" % tuple(int(c) for c in row) for row in unique[:MAX_COLORS]
            ]
    return out


def _num(value: Any) -> float | int:
    number = value.item() if hasattr(value, "item") else value
    return round(number, 6) if isinstance(number, float) else number


def _value(value: Any) -> Any:
    """A JSON-safe compact description of one dataclass field value."""
    import numpy as np

    if isinstance(value, np.ndarray):
        return _array_stats(value)
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (bool, int, str)) or value is None:
        return value if not isinstance(value, str) else value[:MAX_TEXT]
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, tuple) and all(isinstance(v, int) for v in value):
        return {"count": len(value), "sum": sum(value)} if len(value) > 8 else list(value)
    if isinstance(value, tuple) and all(isinstance(v, (int, float)) for v in value):
        return [round(float(v), 6) for v in value][:16]
    if dataclasses.is_dataclass(value):
        return {"type": type(value).__name__}
    return {"type": type(value).__name__}


def _color(value: Any) -> str | None:
    try:
        from matplotlib.colors import to_hex

        return to_hex(value, keep_alpha=True)
    except (ValueError, TypeError):
        return None


def _colors(values: Any) -> dict[str, Any]:
    import numpy as np

    array = np.asarray(values, dtype=float).reshape(-1, 4) if np.size(values) else np.zeros((0, 4))
    unique = np.unique(np.round(array, 6), axis=0)
    return {
        "count": int(len(array)),
        "unique": [_color(c) for c in unique[:MAX_COLORS]],
        "unique_count": int(len(unique)),
    }


# Matplotlib side -----------------------------------------------------------------


class RoleTracer:
    """Records which public Axes method returned each artist, and under which key."""

    def __init__(self) -> None:
        self.roles: dict[int, list[tuple[str, str]]] = {}
        self.keep: list[Any] = []  # keep returned artists alive so ids stay unique
        self.depth = 0

    def install(self) -> None:
        from matplotlib.axes import Axes

        for name in TRACED_METHODS:
            original = getattr(Axes, name, None)
            if original is None or getattr(original, "_figure_analysis", False):
                continue
            setattr(Axes, name, self._wrap(name, original))

    def _wrap(self, name: str, original: Any) -> Any:
        tracer = self

        def traced(*args: Any, **kwargs: Any) -> Any:
            tracer.depth += 1
            try:
                result = original(*args, **kwargs)
            finally:
                tracer.depth -= 1
            try:
                tracer.record(name, result)
            except Exception:  # noqa: BLE001 - observation never affects the script
                pass
            return result

        traced._figure_analysis = True  # type: ignore[attr-defined]
        traced.__wrapped__ = original  # type: ignore[attr-defined]
        traced.__name__ = getattr(original, "__name__", name)
        traced.__doc__ = getattr(original, "__doc__", None)
        return traced

    def record(self, method: str, result: Any) -> None:
        for artist, key in _returned_artists(result):
            entries = self.roles.setdefault(id(artist), [])
            entries.append((method, key))
            self.keep.append(artist)

    def role(self, artist: Any) -> dict[str, Any] | None:
        entries = self.roles.get(id(artist))
        if not entries:
            return None
        # The innermost call that returned the artist under a named key (bxp ->
        # "medians", stem -> "stemlines"); otherwise the outermost (user's) call.
        keyed = [entry for entry in entries if entry[1]]
        method, key = keyed[0] if keyed else entries[-1]
        return {
            "label": f"{method}: {key}" if key else method,
            "method": method,
            "key": key,
            "call_chain": [m for m, _ in entries],
            "evidence": "returned by Axes."
            + " via Axes.".join(dict.fromkeys(m for m, _ in reversed(entries))),
        }


def _returned_artists(result: Any, key: str = "") -> list[tuple[Any, str]]:
    from matplotlib.artist import Artist
    from matplotlib.container import BarContainer, Container, ErrorbarContainer, StemContainer

    found: list[tuple[Any, str]] = []
    if isinstance(result, Artist):
        found.append((result, key))
    elif isinstance(result, StemContainer):
        found += _returned_artists(result.markerline, "markerline")
        found += _returned_artists(result.stemlines, "stemlines")
        found += _returned_artists(result.baseline, "baseline")
    elif isinstance(result, ErrorbarContainer):
        data_line, caplines, barlinecols = result.lines
        found += _returned_artists(data_line, "data line")
        found += _returned_artists(list(caplines), "caps")
        found += _returned_artists(list(barlinecols), "error bars")
    elif isinstance(result, BarContainer):
        found += _returned_artists(list(result.patches), key or "bars")
        if result.errorbar is not None:
            found += _returned_artists(result.errorbar, "bar error")
    elif isinstance(result, Container):
        found += _returned_artists(list(result), key)
    elif isinstance(result, dict):
        for name, value in result.items():
            found += _returned_artists(value, f"{key}.{name}" if key else str(name))
    elif isinstance(result, (list, tuple)):
        for item in result:
            if isinstance(item, (Artist, Container, list, tuple, dict)):
                found += _returned_artists(item, key)
    return found


def _infrastructure(ax: Any) -> set[int]:
    ids = {id(a) for a in (ax.patch, ax.xaxis, ax.yaxis, *ax.spines.values())}
    ids |= {
        id(t)
        for t in (ax.title, getattr(ax, "_left_title", None), getattr(ax, "_right_title", None))
        if t is not None
    }
    return ids


def _artist_geometry(artist: Any) -> dict[str, Any]:
    """Compact public-API geometry/style of one Matplotlib artist."""
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text

    out: dict[str, Any] = {}
    if isinstance(artist, Line2D):
        xy = np.ma.asarray(artist.get_xydata(), dtype=float).filled(np.nan)
        out.update(
            vertices=int(len(xy)),
            finite_vertices=int(np.all(np.isfinite(xy), axis=1).sum()) if len(xy) else 0,
            data=_array_stats(xy) if len(xy) else None,
            linestyle=str(artist.get_linestyle()),
            linewidth_pt=round(float(artist.get_linewidth()), 4),
            color=_color(artist.get_color()),
            marker=str(artist.get_marker()),
            drawstyle=str(artist.get_drawstyle()),
        )
        if str(artist.get_marker()) not in ("None", "none", "", " "):
            out.update(
                markersize_pt=round(float(artist.get_markersize()), 4),
                markerfacecolor=_color(artist.get_markerfacecolor()),
                markeredgecolor=_color(artist.get_markeredgecolor()),
                markeredgewidth_pt=round(float(artist.get_markeredgewidth()), 4),
                fillstyle=str(artist.get_fillstyle()),
            )
    elif isinstance(artist, Collection):
        paths = artist.get_paths()
        offsets = np.ma.asarray(artist.get_offsets(), dtype=float)
        out.update(
            paths=int(len(paths)),
            path_vertices=int(sum(len(p.vertices) for p in paths)),
            offsets=int(len(offsets)),
            finite_offsets=int(
                (
                    ~np.ma.getmaskarray(offsets).any(axis=1)
                    & np.all(np.isfinite(offsets.data), axis=1)
                ).sum()
            )
            if len(offsets)
            else 0,
            facecolors=_colors(artist.get_facecolor()),
            edgecolors=_colors(artist.get_edgecolor()),
            linewidths_pt=sorted(
                {round(float(w), 4) for w in np.atleast_1d(artist.get_linewidth())}
            )[:6],
        )
        if len(offsets) and offsets.ndim == 2 and offsets.shape[1] == 2:
            out["offset_data"] = _array_stats(offsets.filled(np.nan))
        sizes = getattr(artist, "get_sizes", None)
        if callable(sizes) and np.size(sizes()):
            out["sizes_pt2"] = _array_stats(np.asarray(sizes(), dtype=float))
        if paths:
            out["vertex_data"] = _array_stats(np.concatenate([p.vertices for p in paths]))
    elif isinstance(artist, Patch):
        path = artist.get_path()
        out.update(
            vertices=int(len(path.vertices)),
            facecolor=_color(artist.get_facecolor()),
            edgecolor=_color(artist.get_edgecolor()),
            linewidth_pt=round(float(artist.get_linewidth()), 4),
            fill=bool(artist.get_fill()),
            data=_array_stats(artist.get_patch_transform().transform(path.vertices)),
        )
    elif isinstance(artist, AxesImage):
        array = artist.get_array()
        out.update(
            array=_array_stats(array) if array is not None else None,
            interpolation=str(artist.get_interpolation()),
        )
    elif isinstance(artist, Text):
        out.update(text=artist.get_text()[:MAX_TEXT])
    return out


def _data_bytes(artist: Any) -> bytes:
    """Stable bytes of an artist's plotted data (for replay correspondence)."""
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.image import AxesImage
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.text import Text

    parts = [type(artist).__name__.encode()]
    if isinstance(artist, Line2D):
        parts.append(
            np.ascontiguousarray(
                np.ma.asarray(artist.get_xydata(), dtype=float).filled(np.nan)
            ).tobytes()
        )
    elif isinstance(artist, Collection):
        offsets = np.ma.asarray(artist.get_offsets(), dtype=float)
        parts.append(np.ascontiguousarray(offsets.filled(np.nan)).tobytes())
        if type(artist).__module__ == "mpl_toolkits.mplot3d.art3d" and type(artist).__name__ in {
            "QuadContourSet3D",
            "TriContourSet3D",
        }:
            # Agg replaces get_paths() with camera projections at draw time.
            # The native transaction restores those paths. Compare the full
            # source XYZ and subpath topology in both cases, including empty levels.
            parts.append(np.ascontiguousarray(artist.levels, dtype=float).tobytes())
            for vertices, codes in artist._3dverts_codes:
                parts.append(str(vertices.shape).encode())
                parts.append(np.ascontiguousarray(vertices, dtype=float).tobytes())
                parts.append(b"none" if codes is None else np.ascontiguousarray(codes).tobytes())
        else:
            for path in artist.get_paths():
                parts.append(np.ascontiguousarray(path.vertices, dtype=float).tobytes())
    elif isinstance(artist, Patch):
        parts.append(np.ascontiguousarray(artist.get_path().vertices, dtype=float).tobytes())
        parts.append(np.ascontiguousarray(artist.get_patch_transform().get_matrix()).tobytes())
    elif isinstance(artist, AxesImage):
        array = artist.get_array()
        if array is not None:
            parts.append(np.ascontiguousarray(np.ma.asarray(array).filled(0)).tobytes())
    elif isinstance(artist, Text):
        parts.append(artist.get_text().encode())
    return b"\0".join(parts)


def data_digest(figure: Any) -> str:
    """SHA-256 of every non-infrastructure artist's plotted data, in figure order."""
    digest = hashlib.sha256()
    digest.update(
        repr((list(figure.get_size_inches()), float(figure.dpi), len(figure.axes))).encode()
    )
    for index, ax in enumerate(figure.axes):
        infra = _infrastructure(ax)
        for child_index, child in enumerate(ax.get_children()):
            if id(child) in infra:
                continue
            digest.update(f"|{index}:{child_index}|".encode())
            digest.update(_data_bytes(child))
    for artist in (*figure.texts, *figure.legends, *figure.images, *figure.lines, *figure.patches):
        digest.update(b"|figure|" + _data_bytes(artist))
    return digest.hexdigest()


def matplotlib_inventory(figure: Any, tracer: RoleTracer | None) -> dict[str, Any]:
    from matplotlib.text import Text

    axes = []
    for index, ax in enumerate(figure.axes):
        infra = _infrastructure(ax)
        rows = []
        for child_index, child in enumerate(ax.get_children()):
            if id(child) in infra:
                continue
            if isinstance(child, Text) and not child.get_text():
                continue
            label = child.get_label() if hasattr(child, "get_label") else ""
            rows.append(
                {
                    "source_id": f"artist:{index}:{child_index}",
                    "type": type(child).__name__,
                    "label": label
                    if isinstance(label, str) and label and not label.startswith("_")
                    else None,
                    "visible": bool(child.get_visible()),
                    "zorder": float(child.get_zorder()),
                    "role": tracer.role(child) if tracer is not None else None,
                    "geometry": _artist_geometry(child),
                }
            )
        axes.append(
            {
                "index": index,
                "title": ax.get_title()[:MAX_TEXT],
                "xlabel": ax.get_xlabel()[:MAX_TEXT],
                "ylabel": ax.get_ylabel()[:MAX_TEXT],
                "xlim": [round(float(v), 6) for v in ax.get_xlim()],
                "ylim": [round(float(v), 6) for v in ax.get_ylim()],
                "xscale": ax.get_xscale(),
                "yscale": ax.get_yscale(),
                "artists": rows,
                "guides": {
                    "title": bool(ax.get_title()),
                    "xlabel": bool(ax.get_xlabel()),
                    "ylabel": bool(ax.get_ylabel()),
                    "xticks": len(ax.get_xticks()),
                    "yticks": len(ax.get_yticks()),
                    "legend": ax.get_legend() is not None,
                    "grid": any(
                        line.get_visible()
                        for line in ax.xaxis.get_gridlines() + ax.yaxis.get_gridlines()
                    ),
                },
            }
        )
    width, height = figure.get_size_inches()
    suptitle = getattr(figure, "_suptitle", None)
    return {
        "size_inches": [round(float(width), 4), round(float(height), 4)],
        "dpi": float(figure.dpi),
        "axes": axes,
        "figure_artists": [
            {
                "type": type(a).__name__,
                "text": a.get_text()[:MAX_TEXT] if hasattr(a, "get_text") else None,
            }
            for a in (
                *figure.texts,
                *figure.legends,
                *figure.images,
                *figure.lines,
                *figure.patches,
            )
            if a is not suptitle or a.get_text()
        ]
        + (
            [{"type": "suptitle", "text": suptitle.get_text()[:MAX_TEXT]}]
            if suptitle is not None and suptitle.get_text() and suptitle not in figure.texts
            else []
        ),
    }


# VisPy2 / GSP side ---------------------------------------------------------------


def _legend_summary(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """Legend guide record: location, title and each entry's source artists."""
    if record is None:
        return None
    return {
        "location": record.get("location"),
        "title": record.get("title"),
        "entries": [
            {
                "label": entry["label"][:MAX_TEXT],
                "handle": entry["handle"]["kind"],
                "source_artists": list(entry["artist_ids"]),
            }
            for entry in record.get("entries", ())
        ],
    }


def extraction_record(snapshot: Any) -> dict[str, Any]:
    import numpy as np

    axes = []
    for axis in snapshot.axes:
        artists = []
        for artist in axis.artists:
            row: dict[str, Any] = {
                "source_id": artist.id,
                "kind": artist.kind,
                "status": "omitted"
                if artist.invisible
                else ("extracted" if artist.eligible else "refused"),
                "reasons": list(artist.reasons),
                "draw_index": artist.draw_index,
            }
            if artist.invisible:
                row["note"] = (
                    "paints nothing in Matplotlib (no line style and no markers, or no vertices)"
                )
            for name in (
                "positions",
                "marker_positions",
                "outline",
                "image",
                "sizes",
                "marker_sizes",
            ):
                value = getattr(artist, name, None)
                if value is not None:
                    row[name] = _array_stats(np.asarray(value))
            if artist.path_lengths:
                row["path_lengths"] = _value(tuple(artist.path_lengths))
            if artist.marker is not None or artist.marker_positions is not None:
                row["marker"] = artist.marker or "disc"
            artists.append(row)
        for legend in getattr(axis, "legends", ()):
            if not legend.get("artist_id"):
                continue
            artists.append(
                {
                    "source_id": legend["artist_id"],
                    "kind": "legend",
                    "status": "guide",
                    "reasons": [],
                    "note": "became a GSP guide.legend.v1 legend guide, not a visual",
                }
            )
        axes.append(
            {
                "id": axis.id,
                "eligible": axis.eligible,
                "reasons": list(axis.reasons),
                "artists": artists,
                "legend": _legend_summary(getattr(axis, "legend", None)),
            }
        )
    return {
        "width_px": snapshot.width_px,
        "height_px": snapshot.height_px,
        "dpi": snapshot.dpi,
        "axes": axes,
    }


ITEM_UNITS = {
    "PointVisual": ("points", "positions"),
    "MarkerVisual": ("markers", "positions"),
    "StockMarkerBatchV1": ("stock markers", "positions"),
    "PathVisual": ("paths", "path_lengths"),
    "SegmentVisual": ("segments", None),
    "PixelVisual": ("pixels", "positions"),
    "ImageVisual": ("images", None),
    "MeshVisual": ("triangles", None),
    "PrimitiveVisual": ("primitives", None),
    "TextVisual": ("text items", None),
}


def visual_record(visual: Any) -> dict[str, Any]:
    import numpy as np

    name = type(visual).__name__
    fields = (
        {f.name: getattr(visual, f.name) for f in dataclasses.fields(visual)}
        if dataclasses.is_dataclass(visual)
        else {}
    )
    params = {key: _value(value) for key, value in fields.items() if key != "id"}
    positions = fields.get("positions")
    vertices = int(len(positions)) if isinstance(positions, np.ndarray) else None
    unit, field = ITEM_UNITS.get(name, ("items", None))
    items: int | None = None
    if name == "SurfaceQuadVisual":
        unit, items = "quads", vertices
        vertices = 4 * items if items is not None else None
    elif name == "PathVisual":
        items = len(fields.get("path_lengths") or ())
    elif name == "PrimitiveVisual":
        topology = fields.get("topology")
        topology_name = getattr(topology, "value", str(topology))
        per = {"triangle_list": 3, "line_list": 2, "point_list": 1}.get(str(topology_name).lower())
        if per and vertices is not None:
            unit, items = {3: "triangles", 2: "line segments", 1: "points"}[per], vertices // per
        else:
            unit, items = f"{topology_name} vertices", vertices
    elif name == "ImageVisual":
        items = 1
    elif name == "MeshVisual":
        indices = fields.get("indices")
        if isinstance(indices, np.ndarray):
            items = int(indices.size // 3)
        elif vertices is not None:
            items = vertices // 3
    elif field and isinstance(fields.get(field), np.ndarray):
        items = int(len(fields[field]))
    elif vertices is not None:
        items = vertices
    record = {
        "id": visual.id,
        "type": name,
        "item_unit": unit,
        "items": items,
        "vertices": vertices,
        "coordinate_space": _value(fields.get("coordinate_space")),
        "params": params,
    }

    if name in ("PointVisual", "MarkerVisual") and fields.get("source_indices") is not None:
        record["source_indices"] = visual.source_indices.tolist()
    if name == "MarkerVisual" and getattr(visual, "symbol", None) is not None:
        # The renderer chooses the pipeline. Record the geometry separately from
        # observed native calls so an adapter fallback is visible in the report.
        symbol = visual.symbol
        params["symbol"] = {
            "kind": symbol.kind,
            "vertices": len(symbol.vertices),
            "contours": symbol.codes.count(1),
            "join": symbol.join,
            "cap": symbol.cap,
            "split": symbol.split,
            "alternate_rgba": _value(symbol.alternate_rgba),
            "edge_matches_face": symbol.edge_matches_face,
        }
        params.pop("shape", None)
    if name == "StockMarkerBatchV1":
        record["coordinate_space"] = _value(visual.coordinate_space)
        record["source_indices"] = visual.source_indices.tolist()
        # The generic dataclass summary keeps only a type name and rounds floats.
        # Keep exact semantic paint alongside the independently observed call.
        params["style"] = {
            "profile": visual.style.profile.value,
            "quarter_turns": visual.style.quarter_turns,
            "stroke_width_px": visual.style.stroke_width_px,
        }
        record["stock_arrays"] = {
            name: DatovizRecorder._surface_array(data) if data is not None else None
            for name, data in fields.items()
            if name
            in {"positions", "source_indices", "nominal_sizes_px", "face_rgba8", "edge_rgba8"}
        }
    if name == "SurfaceQuadVisual" and items is not None:
        record.update(quads=items, source_corners=4 * items, expanded_rows=6 * items)
    return record


_SOURCE = re.compile(r"^mpl:(?:(bars):)?(artist:\d+:\d+)(?::(.+))?$")


def map_visuals(scene: Any, snapshot: Any | None) -> list[dict[str, Any]]:
    """Source artists for each scene visual, verified by data identity for batches."""
    import numpy as np

    by_id = {}
    order = []
    if snapshot is not None:
        for axis in snapshot.axes:
            for artist in axis.artists:
                by_id[artist.id] = artist
                order.append(artist)
    mapping = []
    for visual in scene.visuals:
        match = _SOURCE.match(visual.id)
        if match is None:
            mapping.append(
                {
                    "visual": visual.id,
                    "sources": [],
                    "relation": "unmapped",
                    "evidence": "visual id names no source artist",
                }
            )
            continue
        batch, first, part = match.groups()
        if not batch:
            mapping.append(
                {
                    "visual": visual.id,
                    "sources": [first],
                    "part": part or "primary",
                    "relation": "artist part" if part else "one artist",
                    "evidence": "compiler visual id names the source artist",
                }
            )
            continue
        # A batched fill (or edge path): consume painter-adjacent rectangles and
        # patches whose fill triangles (or edge vertices) concatenate exactly into
        # this visual's positions; members without that part are skipped.
        field = "outline" if part == "outline" else "positions"
        target = np.asarray(visual.positions)
        start = next((i for i, a in enumerate(order) if a.id == first), None)
        members, used, verified = [], 0, False
        if start is not None:
            for artist in order[start:]:
                if artist.kind not in ("bar", "patch"):
                    break
                if getattr(artist, field) is None:
                    continue
                block = np.asarray(getattr(artist, field))
                if used + len(block) > len(target) or not np.allclose(
                    target[used : used + len(block)], block, rtol=0, atol=1e-9
                ):
                    break
                members.append(artist.id)
                used += len(block)
                if used == len(target):
                    verified = True
                    break
        mapping.append(
            {
                "visual": visual.id,
                "sources": members,
                "relation": "batched rectangles" if len(members) > 1 else "one artist",
                "verified": verified,
                "evidence": (
                    "edge vertices equal the concatenated rectangle and patch edges of these artists"
                    if part
                    else "fill vertices equal the concatenated rectangle fills of these artists"
                )
                if verified
                else "batch membership could not be verified by data identity",
            }
        )
    # Legend guides: the axes legend artist realizes as one composed guide.
    legends = {}
    if snapshot is not None:
        for axis in snapshot.axes:
            for i, record in enumerate(getattr(axis, "legends", ())):
                name = f"mpl:legend:{axis.source_index}" + (f":{i}" if i else "")
                legends[name] = record.get("artist_id")
    for guide in getattr(scene, "legend_guides", ()) or ():
        source = legends.get(guide.id)
        mapping.append(
            {
                "visual": guide.id,
                "sources": [source] if source else [],
                "relation": "guide" if source else "unmapped",
                "evidence": "the axes legend became this legend guide on the same panel"
                if source
                else "no extracted legend on this guide's panel",
            }
        )
    return mapping


def gsp_record(compiled: Any, snapshot: Any | None) -> dict[str, Any]:
    scene = compiled.scene
    attachments = [
        {k: _value(v) for k, v in dataclasses.asdict(a).items()}
        if dataclasses.is_dataclass(a)
        else {"type": type(a).__name__}
        for a in getattr(scene, "attachments", ())
    ]
    guides = []
    for name in (
        "guides",
        "panel_text_guides",
        "colorbar_guides",
        "legend_guides",
        "figure_title_guides",
        "color_scales",
    ):
        for guide in getattr(scene, name, ()) or ():
            fields = (
                {f.name: getattr(guide, f.name) for f in dataclasses.fields(guide)}
                if dataclasses.is_dataclass(guide)
                else {}
            )
            guides.append(
                {
                    "group": name,
                    "id": getattr(guide, "id", None),
                    "type": type(guide).__name__,
                    "params": {k: _value(v) for k, v in fields.items() if k != "id"},
                }
            )
    return {
        "scene_id": scene.id,
        "panels": len(getattr(scene, "panels", ()) or ()),
        "views2d": [
            {
                "id": v.id,
                "x_range": [round(float(x), 6) for x in v.x_range],
                "y_range": [round(float(y), 6) for y in v.y_range],
            }
            for v in getattr(scene, "views2d", ()) or ()
        ],
        "visuals": [visual_record(v) for v in scene.visuals],
        "attachments": attachments,
        "guides": guides,
        "mapping": map_visuals(scene, snapshot),
        "diagnostics": [{"code": d.code, "message": d.message} for d in compiled.report],
    }


# Datoviz adapter side --------------------------------------------------------------


class _RecordingCall:
    """Observe calls while forwarding native function metadata, including ctypes ABI fields."""

    __slots__ = ("_function", "_name", "_recorder")

    def __init__(self, function: Any, name: str, recorder: DatovizRecorder) -> None:
        object.__setattr__(self, "_function", function)
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_recorder", recorder)

    @property
    def __wrapped__(self) -> Any:
        return self._function

    def __getattr__(self, name: str) -> Any:
        return getattr(self._function, name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._function, name, value)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        result = self._function(*args, **kwargs)
        try:
            if kwargs:
                self._recorder.observe(self._name, args, result, kwargs)
            else:
                self._recorder.observe(self._name, args, result)
        except Exception:  # noqa: BLE001 - observation never affects lowering
            pass
        return result


class _RecordingApi:
    """Call-through proxy for the adapter's Datoviz API object."""

    def __init__(self, real: Any, recorder: DatovizRecorder) -> None:
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_recorder", recorder)

    def __getattr__(self, name: str) -> Any:
        value = getattr(self._real, name)
        if not (name.startswith("dvz_") or name == "stock_marker_v1") or not callable(value):
            return value
        return _RecordingCall(value, name, self._recorder)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._real, name, value)


class DatovizRecorder:
    """Observes visual lowering in the GSP Datoviz adapter of this process."""

    def __init__(self) -> None:
        # Visual ids repeat across figures, so entries are keyed by adapter instance.
        self.visuals: dict[tuple[int, str], dict[str, Any]] = {}
        self.order: list[tuple[int, str]] = []
        self.context: list[tuple[int, str]] = []
        self.handles: dict[int, tuple[int, str]] = {}
        self.keep: list[Any] = []
        self.other: dict[str, int] = {}
        self.installed = False
        self.error: str | None = None
        self.surface_attempts: list[dict[str, Any]] = []

    def install(self) -> None:
        try:
            import gsp_datoviz.protocol_renderer as renderer
            import gsp_datoviz.session as session
            import gsp_datoviz.visual_lowering as lowering
        except Exception as exc:  # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"
            return
        recorder = self
        for module in (session, renderer):
            original_import = module.import_datoviz_v04

            def recording_import(
                *args: Any, _original: Any = original_import, **kwargs: Any
            ) -> Any:
                api = _original(*args, **kwargs)
                # The adapter owns forwarding. A proxy carrying __wrapped__ metadata
                # does not establish that the real constructor was invoked.
                from types import ModuleType
                import sys

                observer = getattr(stock, "_LiveObserver", None)
                if (
                    observer is not None
                    and type(api) is ModuleType
                    and api is sys.modules.get("datoviz")
                ):
                    return observer(api, recorder.observe)
                return _RecordingApi(api, recorder)

            module.import_datoviz_v04 = recording_import
        for name in dir(lowering):
            function = getattr(lowering, name)
            if name.startswith("add_") and name.endswith("_visual") and callable(function):
                setattr(lowering, name, self._context(name, function))
        # Composed guides (legends, figure titles) are attributed to their guide id,
        # like a visual; a figure title creates no visual, only native title calls.
        for name in ("add_legend_guide", "add_figure_title"):
            if callable(getattr(session, name, None)):
                setattr(session, name, self._context(name, getattr(session, name)))
        # These helpers are called directly by session lowering, outside visual_lowering.
        try:
            import gsp_datoviz._surface_quads as surfaces
        except ImportError:
            surfaces = None
        if surfaces is not None:
            if callable(getattr(surfaces, "emit_surface_draw", None)):
                surfaces.emit_surface_draw = self._surface_context(surfaces.emit_surface_draw)
            if callable(getattr(surfaces, "add_surface_quad_visual", None)):
                surfaces.add_surface_quad_visual = self._context(
                    "add_surface_quad_visual", surfaces.add_surface_quad_visual
                )
        try:
            import gsp_datoviz._stock_markers as stock
        except ImportError:
            stock = None
        if stock is not None and callable(getattr(stock, "add_stock_marker_visual", None)):
            stock.add_stock_marker_visual = self._context(
                "add_stock_marker_visual", stock.add_stock_marker_visual
            )
        self.installed = True

    def _context(self, method: str, function: Any) -> Any:
        recorder = self

        def lowered(adapter: Any, visual: Any, *args: Any, **kwargs: Any) -> Any:
            key = (id(adapter), visual.id)
            recorder.keep.append(adapter)
            entry = recorder.visuals.setdefault(
                key,
                {
                    "gsp_type": type(visual).__name__,
                    "adapter_method": method,
                    "calls": [],
                    "uploads": {},
                },
            )
            if key not in recorder.order:
                recorder.order.append(key)
            recorder.context.append(key)
            try:
                result = function(adapter, visual, *args, **kwargs)
            except BaseException:
                if method == "add_surface_quad_visual":
                    entry["surface_status"] = "failed"
                elif method == "add_stock_marker_visual":
                    entry["stock_status"] = "failed"
                raise
            else:
                if method == "add_surface_quad_visual":
                    entry["surface_status"] = "attached" if result else "null_return"
                elif method == "add_stock_marker_visual":
                    entry["stock_status"] = "attached" if result else "null_return"
                return result
            finally:
                recorder.context.pop()
                entry["lowered"] = True

        return lowered

    def _surface_context(self, function: Any) -> Any:
        """Witness the successful emitter separately from observed native API calls."""
        recorder = self

        def emitted(adapter: Any, draw: Any, *args: Any, **kwargs: Any) -> Any:
            ordinal = len(recorder.surface_attempts)
            key = (id(adapter), f"@surface-draw:{ordinal}")
            entry: dict[str, Any] = {
                "adapter": id(adapter),
                "batch_ref": key[1],
                "status": "attempted",
                "calls": [],
                "uploads": {},
            }
            recorder.surface_attempts.append(entry)
            recorder.visuals[key] = entry
            recorder.keep.append(adapter)
            try:
                entry["members"] = [
                    {
                        name: list(member.polygon_ids)
                        if name == "polygon_ids"
                        else getattr(member, name)
                        for name in (
                            "generation",
                            "panel_id",
                            "view_id",
                            "visual_id",
                            "revision",
                            "attachment_index",
                            "rank",
                            "batch",
                            "first",
                            "polygon_ids",
                            "count",
                        )
                    }
                    for member in draw.members
                ]
                entry["prepared_arrays"] = {
                    name: recorder._surface_array(getattr(draw, name))
                    for name in ("positions", "fills", "edges", "widths")
                }
                entry["style"] = {
                    name: getattr(draw.style, name).value
                    if isinstance(getattr(draw.style, name), enum.Enum)
                    else getattr(draw.style, name)
                    for name in ("join", "miter_limit", "order")
                }
                entry["quads"] = len(draw.positions)
                entry["source_corners"] = 4 * entry["quads"]
                entry["expanded_rows"] = 6 * entry["quads"]
            except Exception as exc:  # noqa: BLE001 - malformed metadata must not change emission
                entry["observation_error"] = f"{type(exc).__name__}: {exc}"
            recorder.context.append(key)
            try:
                result = function(adapter, draw, *args, **kwargs)
            except BaseException as exc:
                entry["status"] = "failed"
                entry["diagnostic"] = f"{type(exc).__name__}: {exc}"
                raise
            else:
                entry["status"] = "attached" if result else "null_return"
                if result:
                    recorder.keep.append(result)
                    recorder.handles[id(result)] = key
                return result
            finally:
                recorder.context.pop()

        return emitted

    @staticmethod
    def _surface_array(value: Any) -> dict[str, Any]:
        import numpy as np

        array = np.asarray(value)
        return {
            "shape": list(array.shape),
            "dtype": str(array.dtype),
            "sha256": sha256(array.tobytes(order="C")),
        }

    def observe(
        self,
        name: str,
        args: tuple[Any, ...],
        result: Any,
        kwargs: dict[str, Any] | None = None,
    ) -> None:
        import numpy as np

        current = self.context[-1] if self.context else None
        if current is None and args and id(args[0]) in self.handles:
            current = self.handles[id(args[0])]
        if current is None:
            if name in VISUAL_CONSTRUCTORS or name in GUIDE_CONSTRUCTORS:
                self.other[name] = self.other.get(name, 0) + 1
            return
        entry = self.visuals[current]
        if name == "dvz_stock_symbol_v1":
            # The C constructor returns status and writes its handle through an out parameter.
            desc = args[1]._obj
            entry.setdefault("constructor_attempts", []).append(
                {
                    "name": name,
                    "success": result == 0,
                    "source_count": int(desc.item_count),
                    "topology": int(desc.style.topology),
                    "outline_vertices": int(desc.style.vertex_count),
                }
            )
            if result == 0:
                entry.setdefault("constructors", []).append(name)
                handle = args[2]._obj
                self.handles[id(handle)] = current
                self.keep.append(handle)
            return
        if name == "stock_marker_v1":
            options = kwargs or {}
            trace = {
                "name": name,
                "success": bool(result),
                "source_count": int(args[4]),
                "profile": int(options["profile"]),
                "quarter_turns": options["quarter_turns"],
                "revision": options["revision"],
                "stroke_width_px": options["stroke_width_px"],
                "canvas_to_logical_scale": options["canvas_to_logical_scale"],
            }
            trace["arrays"] = {
                key: self._surface_array(value) if value is not None else None
                for key, value in (
                    ("positions", args[1]),
                    ("source_indices", args[2]),
                    ("nominal_sizes_px", args[3]),
                    ("face_rgba8", options["face_rgba8"]),
                    ("edge_rgba8", options["edge_rgba8"]),
                )
            }
            entry.setdefault("constructor_attempts", []).append(trace)
            if not result:
                return
        if name == "dvz_surface_quads":
            trace = {"name": name, "success": bool(result), "count": (kwargs or {}).get("count")}
            trace["join"] = _value(args[5]) if len(args) > 5 else _value((kwargs or {}).get("join"))
            trace["miter_limit"] = args[6] if len(args) > 6 else (kwargs or {}).get("miter_limit")
            trace["arrays"] = {
                field: self._surface_array(value)
                for field, value in zip(("positions", "fills", "edges", "widths"), args[1:5])
            }
            entry.setdefault("constructor_attempts", []).append(trace)
            if not result:
                return
        if name in VISUAL_CONSTRUCTORS:
            entry.setdefault("constructors", []).append(name)
            if result is not None:
                self.handles[id(result)] = current
                self.keep.append(result)
        elif name in ("dvz_visual_set_data",) and len(args) >= 3:
            attr = args[1].decode() if isinstance(args[1], bytes) else str(args[1])
            data = np.asarray(args[2])
            entry["uploads"][attr] = {"shape": list(data.shape), "dtype": str(data.dtype)}
        elif name == "dvz_visual_set_index_data" and len(args) >= 3:
            entry["uploads"]["index"] = {"count": int(args[2])}
        else:
            calls = entry["calls"]
            if name not in calls:
                calls.append(name)

    def record(self, adapter: Any) -> dict[str, Any]:
        visuals = []
        for key in self.order:
            if key[0] != id(adapter):
                continue
            visual_id = key[1]
            entry = self.visuals[key]
            uploads = entry["uploads"]
            position = uploads.get("position")
            visuals.append(
                {
                    "gsp_visual": visual_id,
                    "gsp_type": entry["gsp_type"],
                    "adapter_method": entry["adapter_method"],
                    "datoviz_visuals": entry.get("constructors", [])
                    if entry.get("surface_status", "attached") == "attached"
                    else [],
                    "native_items": position["shape"][0]
                    if position and position["shape"]
                    else None,
                    "native_item_unit": "uploaded position rows",
                    "uploads": uploads,
                    "other_calls": entry["calls"],
                }
            )
        for visual, key in zip(visuals, (k for k in self.order if k[0] == id(adapter))):
            entry = self.visuals[key]
            if "stock_status" in entry:
                visual["stock_status"] = entry["stock_status"]
                attempts = entry.get("constructor_attempts", [])
                visual["constructor_attempts"] = attempts
                visual["physical_frameplan_trace"] = "unavailable"
                visual["native_constructor_trace"] = "array facade"
                visual["native_item_unit"] = "submitted stock marker rows"
                if (
                    entry["stock_status"] == "attached"
                    and len(attempts) == 1
                    and attempts[0]["success"]
                ):
                    visual["native_items"] = attempts[0]["arrays"]["positions"]["shape"][0]
                else:
                    visual["datoviz_visuals"] = []
            if "surface_status" in entry:
                visual["surface_status"] = entry["surface_status"]
                visual["constructor_attempts"] = entry.get("constructor_attempts", [])
                visual["physical_frameplan_trace"] = "unavailable"
        result = {
            "observed": self.installed and bool(visuals),
            "error": self.error,
            "visuals": visuals,
            "native_visual_objects": sum(len(v["datoviz_visuals"]) for v in visuals),
            "unattributed_constructor_calls": self.other,
            "draw_calls": "not measured",
        }
        attempts = [a for a in self.surface_attempts if a["adapter"] == id(adapter)]
        if attempts:
            batches = []
            for attempt in attempts:
                batch = {k: v for k, v in attempt.items() if k != "adapter"}
                attached = batch["status"] == "attached"
                batch["logical_emitter_witness"] = attached
                batch["native_constructor_trace"] = bool(batch.get("constructor_attempts"))
                batch["constructor_trace_scope"] = "Datoviz array facade call"
                batch["c_constructor_trace"] = "unavailable"
                batch["physical_frameplan_trace"] = "unavailable"
                batch["datoviz_visuals"] = batch.get("constructors", []) if attached else []
                batches.append(batch)
                if attached:
                    for member in batch.get("members", []):
                        visuals.append(
                            {
                                "gsp_visual": member["visual_id"],
                                "gsp_type": "SurfaceQuadVisual",
                                "adapter_method": "emit_surface_draw",
                                "datoviz_visuals": [],
                                "native_items": None,
                                "native_item_unit": "shared batch; see surface_batch_ref",
                                "uploads": {},
                                "other_calls": [],
                                "surface_batch_ref": batch["batch_ref"],
                                "surface_slice": member,
                            }
                        )
            result["surface_batches"] = batches
            result["physical_frameplan_trace"] = {
                "available": False,
                "reason": "ordinary gallery capture has no physical ID trace",
            }
            result["native_visual_objects"] += sum(len(b["datoviz_visuals"]) for b in batches)
            result["observed"] = self.installed and bool(visuals)
        return result


def _scene_adapter(session: Any, scene_id: str) -> Any:
    """The Datoviz protocol renderer that the session built for this scene, if exposed."""
    entry = (getattr(session, "_scene_renderers", None) or {}).get(scene_id)
    return entry[1] if entry else None


# Harness entry points -------------------------------------------------------------


class Analyzer:
    """Installed by the harness before the script runs; one sidecar per figure."""

    def __init__(self, mode: str, script_sha256: str | None = None) -> None:
        self.script_sha256 = script_sha256
        self.composition = None
        self.composition_error = None
        self.mode = mode
        self.tracer = RoleTracer()
        self.datoviz = DatovizRecorder() if mode == "native" else None
        self.snapshots: dict[int, Any] = {}
        self.keep: list[Any] = []

    def install(self) -> None:
        self.tracer.install()
        if self.script_sha256 is not None:
            try:
                from vispy2.mpl_bridge._figure_observation import Observer

                self.composition = Observer(self.mode, self.script_sha256)
            except Exception as exc:  # noqa: BLE001 - unrelated axes retain their analyzer
                self.composition_error = f"{type(exc).__name__}: {exc}"
        if self.mode != "native":
            return
        if self.datoviz is not None:
            self.datoviz.install()
        try:
            import vispy2.mpl_bridge.semantic as semantic
        except Exception:  # noqa: BLE001
            return
        original = semantic.extract_figure
        analyzer = self

        def extract(figure: Any, *args: Any, **kwargs: Any) -> Any:
            snapshot = original(figure, *args, **kwargs)
            analyzer.snapshots[id(figure)] = snapshot
            analyzer.keep.append(figure)
            return snapshot

        semantic.extract_figure = extract

    def figure(self, figure: Any, record: dict[str, Any], out: Path, index: int) -> None:
        analysis: dict[str, Any] = {
            "schema": SCHEMA,
            "analyzer_version": ANALYZER_VERSION,
            "analyzer_sha256": sha256(Path(__file__).read_bytes()),
            "mode": self.mode,
            "figure_index": index,
            "boundary": record.get("boundary"),
            "capture": {
                "status": record.get("status"),
                "diagnostic": record.get("diagnostic"),
                "screenshot": record.get("screenshot"),
            },
        }
        screenshot = record.get("screenshot")
        if screenshot and (out / screenshot).is_file():
            analysis["capture"]["screenshot_sha256"] = sha256((out / screenshot).read_bytes())
        for key, build in (
            ("data_digest", lambda: data_digest(figure)),
            ("matplotlib", lambda: matplotlib_inventory(figure, self.tracer)),
        ):
            try:
                analysis[key] = build()
            except Exception as exc:  # noqa: BLE001
                analysis[key] = {"error": f"{type(exc).__name__}: {exc}"}
        if self.mode == "native":
            snapshot = self.snapshots.get(id(figure))
            analysis["extraction"] = extraction_record(snapshot) if snapshot is not None else None
            canvas = getattr(figure, "canvas", None)
            compiled = getattr(canvas, "_compiled", None)
            analysis["gsp"] = gsp_record(compiled, snapshot) if compiled is not None else None
            analysis["datoviz"] = None
            if self.datoviz is not None and compiled is not None:
                adapter = _scene_adapter(getattr(canvas, "_session", None), compiled.scene.id)
                analysis["datoviz"] = (
                    self.datoviz.record(adapter)
                    if adapter is not None
                    else {
                        "observed": False,
                        "error": "the session's adapter for this scene is not observable",
                        "draw_calls": "not measured",
                    }
                )
        if record.get("status") == "passed" and (
            not figure.axes or getattr(figure.canvas, "_composition", None) is not None
        ):
            try:
                if self.composition is None or not screenshot:
                    raise ValueError(
                        self.composition_error or "pre-source figure observer unavailable"
                    )
                proof = self.composition.describe(
                    figure, index, record, (out / screenshot).read_bytes()
                )
                # Do not let the generic diagnostic serializer coerce evidence.
                json.dumps(proof, allow_nan=False)
                analysis["composition"] = proof
            except Exception as exc:  # noqa: BLE001 - qualification separately rejects missing evidence
                analysis["composition"] = {"error": f"{type(exc).__name__}: {exc}"}
        name = f"figure-{index:02d}.analysis.json"
        (out / name).write_text(json.dumps(analysis, indent=1, sort_keys=True, default=str))
        record["analysis"] = name


def _load_harness(path: str, expected_sha256: str) -> Any:
    """Load the unchanged harness by path after verifying its bytes."""
    import importlib.util

    if sha256(Path(path).read_bytes()) != expected_sha256:
        raise RuntimeError("harness bytes differ from the spec")
    module_spec = importlib.util.spec_from_file_location("upstream_gallery_harness", path)
    if module_spec is None or module_spec.loader is None:
        raise RuntimeError("harness cannot be loaded")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def run_with_analysis(spec: dict[str, Any]) -> dict[str, Any]:
    """Run the harness unchanged, observing each captured figure."""
    harness = _load_harness(spec["analysis_harness"], spec["analysis_harness_sha256"])
    analyzer = Analyzer(spec["mode"], spec.get("expected_sha256"))
    capture_class = harness.Capture
    original_init, original_capture = capture_class.__init__, capture_class.capture

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        original_init(self, *args, **kwargs)
        analyzer.install()

    def capture(self: Any, figure: Any, *args: Any, **kwargs: Any) -> None:
        original_capture(self, figure, *args, **kwargs)
        index = self.order.get(id(figure))
        record = self.figures.get(index)
        if record is None:
            return
        try:
            analyzer.figure(figure, record, self.out, index)
        except Exception as exc:  # noqa: BLE001 - analysis never changes the capture
            record["analysis_error"] = f"{type(exc).__name__}: {exc}"

    capture_class.__init__, capture_class.capture = init, capture
    return harness.run(spec)


def main() -> None:
    spec = json.loads(Path(sys.argv[1]).read_text())
    result = run_with_analysis(spec)
    Path(spec["out_dir"], "result.json").write_text(json.dumps(result, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
