"""Detach Matplotlib's drawn UV arrow polygons without baking in a data view."""

from __future__ import annotations

from typing import Any

import numpy as np

from ._arrays import _frozen
from .patches import fill_triangles


def restore_quiver(artist: Any, saved: Any) -> None:
    """Undo lazy geometry and autoscale initialization after a temporary draw."""
    for name in (
        "scale",
        "width",
        "span",
        "_dpi_at_last_init",
        "_trans_scale",
        "_transform",
        "_transforms",
        "_paths",
    ):
        if name in vars(saved):
            vars(artist)[name] = vars(saved)[name]
        else:
            vars(artist).pop(name, None)


def extract_quiver(artist: Any, ax: Any) -> tuple[list[str], dict[str, Any]]:
    """Keep local glyph offsets separate unless the view guarantees uniform scaling."""
    from matplotlib.transforms import Affine2D
    from .extraction import _positive_contour_faces

    if (
        ax.name != "rectilinear"
        or not ax.transData.is_affine
        or artist.get_offset_transform() is not ax.transData
        or type(artist.get_transform()) is not Affine2D
        or len(artist.get_transforms())
    ):
        return ["quiver requires standard Cartesian data anchors"], {}
    if not isinstance(artist.angles, str) or artist.angles != "uv":
        return ["quiver requires display directions (angles='uv')"], {}
    data_units = artist.units == "xy" and artist.scale_units is None
    if data_units:
        if ax.get_aspect() != 1 or ax.xaxis_inverted() or ax.yaxis_inverted():
            return ["xy quiver units require equal aspect and increasing limits"], {}
    elif artist.units not in ("width", "height", "dots", "inches") or artist.scale_units not in (
        None,
        "width",
        "height",
        "dots",
        "inches",
    ):
        return ["quiver lengths or widths depend on the data view"], {}
    if artist.colorbar is not None or artist.get_hatch() or artist.get_snap():
        return ["quiver colorbars, hatches and forced snapping are unsupported"], {}
    if len(artist.get_edgecolors()) and np.any(np.asarray(artist.get_linewidths()) != 0):
        return ["stroked quiver edges are unsupported"], {}
    paths = artist.get_paths()
    anchors = np.ma.asarray(artist.get_offsets(), dtype=np.float64).filled(np.nan)
    faces = np.asarray(artist.get_facecolors(), dtype=np.float64)
    if not 1 <= len(paths) <= 4096 or anchors.shape != (len(paths), 2):
        return ["quiver requires 1 to 4096 drawn paths with matching anchors"], {}
    if not len(faces) or not np.all(np.isfinite(faces) & (faces >= 0) & (faces <= 1)):
        return ["invalid quiver face paint"], {}
    transform = artist.get_transform().get_matrix()
    if not np.allclose(transform, np.diag([artist._trans_scale, artist._trans_scale, 1])):
        return ["nonstandard quiver glyph transform"], {}
    if data_units and not np.allclose(transform[:2, :2], ax.transData.get_matrix()[:2, :2]):
        return ["quiver requires equal data scales"], {}

    positions, offsets, colors = [], [], []
    for i, (path, anchor) in enumerate(zip(paths, anchors, strict=True)):
        face = faces[i % len(faces)]
        if not face[3] or not np.isfinite(anchor).all():
            continue
        if path.codes is not None or path.vertices.shape != (8, 2):
            return ["unexpected quiver arrow path"], {}
        vertices = path.vertices
        if np.isnan(vertices).all():
            continue  # Masked velocity or scalar, retaining original colour ordinals.
        if not np.isfinite(vertices).all():
            return ["nonfinite quiver polygon"], {}
        if np.array_equal(vertices[0], vertices[-1]):
            ring = vertices[:-1]
        elif np.allclose(vertices[:2], vertices[-2:], atol=1e-14, rtol=1e-12):
            # Below minlength Matplotlib repeats the first two hexagon points.
            ring = vertices[:-2]
        else:
            return ["unrecognized quiver polygon closure"], {}
        errors, triangles = fill_triangles([ring])
        if errors:
            return errors, {}
        if not len(triangles):
            continue
        if data_units:
            geometry = anchor + triangles
            positions.append(geometry)
        else:
            # Pixel offsets are measured at the drawn plot allocation. Unlike
            # DATA displacements, display directions and lengths survive zoom.
            geometry = triangles * transform[0, 0]
            if np.max(np.abs(geometry)) > 8192:
                return ["quiver exceeds the pixel offset budget"], {}
            offsets.append(geometry)
            positions.append(np.tile(anchor, (len(triangles), 1)))
        colors.append(np.tile(face, (len(triangles), 1)))
    if not positions:
        return ["quiver has no painted arrows"], {}
    points = np.concatenate(positions)
    glyphs = np.concatenate(offsets) if offsets else None
    vertices = points if glyphs is None else glyphs
    with np.errstate(over="ignore", invalid="ignore"):
        if not _positive_contour_faces(vertices.astype(np.float32).astype(np.float64)):
            return ["quiver triangles collapse at float32 precision"], {}
    return [], dict(
        positions=_frozen(points, np.float64),
        colors=_frozen(np.concatenate(colors), np.float64),
        quiver_offsets_px=_frozen(glyphs, np.float64) if glyphs is not None else None,
    )
