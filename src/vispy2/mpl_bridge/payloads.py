"""Source payload revisions independent of Matplotlib's redraw/stale flags."""

from dataclasses import dataclass
from hashlib import sha256
from typing import Any

import numpy as np

from .raster import artist_map


@dataclass(frozen=True, slots=True, eq=False)
class PayloadToken:
    # Hold references, not integer IDs: replacing then freeing an array must not
    # allow address reuse to make a new payload appear unchanged.
    references: tuple[Any, ...]
    values: tuple[Any, ...]

    def matches(self, other: "PayloadToken") -> bool:
        return (
            len(self.references) == len(other.references)
            and all(a is b for a, b in zip(self.references, other.references))
            and self.values == other.values
        )


def _buffer_revision(value: Any) -> Any:
    """Sizes/width setters can retain caller arrays; a draw may clear their stale flag."""
    array = np.ascontiguousarray(value)
    return array.shape, array.dtype.str, sha256(memoryview(array)).digest()


def payload_tokens(
    figure: Any, *, previous: dict[str, PayloadToken] | None = None
) -> dict[str, PayloadToken]:
    """Read source references and scalar metadata, without copying plotting payloads.

    Offset/image/scalar-data setters install new arrays. Colors are copied by
    Matplotlib setters. Sizes/widths can alias caller buffers, so include content
    revisions for those style buffers. In-place offset/image edits still require
    explicit producer invalidation. Mapped face colors are derived, not source.
    """
    from matplotlib.collections import PathCollection
    from matplotlib.image import AxesImage
    from matplotlib.colors import ListedColormap

    result = {}
    for key, artist in artist_map(figure).items():
        if type(artist) not in (PathCollection, AxesImage):
            continue
        data = artist.get_array()
        alpha = artist.get_alpha()
        references = [artist.norm, artist.get_cmap(), data]
        cmap = artist.get_cmap()
        values = [
            artist.norm.vmin,
            artist.norm.vmax,
            artist.norm.clip,
            cmap.N,
            tuple(cmap.get_bad()) if type(cmap) is ListedColormap else None,
            tuple(cmap.get_under()) if type(cmap) is ListedColormap else None,
            tuple(cmap.get_over()) if type(cmap) is ListedColormap else None,
        ]
        if alpha is not None and np.ndim(alpha):
            references.append(alpha)
            values.append(None)
        else:
            values.append(alpha)
        if type(artist) is PathCollection:
            faces, edges = artist.get_facecolor(), artist.get_edgecolor()
            sizes, widths = artist.get_sizes(), artist.get_linewidth()
            references.append(artist.get_offsets())
            # A mapped face color, and an edge that follows it, change object
            # identity during ordinary draws while their semantic source is fixed.
            if data is None:
                references.append(faces)
            follows_face = edges is faces
            prior = None if previous is None else previous.get(key)
            if prior is not None and (
                artist.stale
                or len(references) != len(prior.references)
                or any(a is not b for a, b in zip(references, prior.references))
            ):
                # Already changed: a cache veto needs no O(N) style digest.
                # Publication always calls without 'previous' and records all values.
                result[key] = PayloadToken(tuple(references), ())
                continue
            edge_revision = None if follows_face else _buffer_revision(edges)
            values += [
                follows_face,
                edge_revision,
                _buffer_revision(sizes),
                _buffer_revision(widths),
            ]
        result[key] = PayloadToken(tuple(references), tuple(values))
    return result
