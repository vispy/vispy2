"""Post-capture observations for authenticated, axis-free figures.

The native producer never calls this module. Reference measurements are derived
from stock artists only after completion of the independent original capture.
"""

import hashlib
from importlib import metadata
from io import BytesIO
import json
from pathlib import Path
import sys

import numpy as np
from gsp._composition.evidence import array_record, require, sha

from ._figure_source import _Authority, _Source


def _seal(value):
    return sha(
        json.dumps(
            value, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    )


def _identity():
    records = {}
    for name in ("vispy2", "gsp-core", "gsp-datoviz", "datoviz", "matplotlib", "numpy", "Pillow"):
        dist = metadata.distribution(name)
        (record,) = [
            Path(item.locate())
            for item in dist.files or ()
            if item.name == "RECORD" and item.parent.name.endswith(".dist-info")
        ]
        records[name] = [dist.version, sha(record.read_bytes())]
    with Path(sys.executable).open("rb") as binary:
        records["python"] = [sys.version, hashlib.file_digest(binary, "sha256").hexdigest()]
    return records


def _stock_image(artist, item, w, h):
    """Measure all material and the actually clipped rows separately."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    a = np.asarray(artist.get_array())
    ny, nx = a.shape[:2]
    # The clone has a target exactly as large as the uncut source. Unit
    # scale is important even when the real viewport clips the entire item.
    original = Figure(figsize=(nx / 128, ny / 128), dpi=128)
    FigureCanvasAgg(original)
    kw = {"origin": artist.origin, "alpha": artist.get_alpha()}
    if a.ndim == 2:
        kw.update(vmin=float(a.min()), vmax=float(a.max()), cmap="viridis")
    clone = original.figimage(a, **kw)
    texels, x, y, _ = clone.make_image(original.canvas.get_renderer())
    require(x == y == 0 and texels.shape == (ny, nx, 4), "stock full material dimensions")
    normalized = texels if artist.origin == "lower" else texels[::-1]
    require(np.array_equal(item.rgba8, normalized), "source material mismatch")
    clip = Figure(figsize=(w / 128, h / 128), dpi=128)
    FigureCanvasAgg(clip)
    cropped = clip.figimage(a, xo=artist.ox, yo=artist.oy, **kw)
    visible, x, y, _ = cropped.make_image(clip.canvas.get_renderer())
    left, bottom = max(0, artist.ox), max(0, artist.oy)
    right, top = min(w, artist.ox + nx), min(h, artist.oy + ny)
    out = dict(
        id=item.id,
        raw=array_record(a),
        submitted=array_record(np.ascontiguousarray(texels[::-1])),
        full=array_record(np.ascontiguousarray(normalized)),
        crop=None,
        edges=None,
    )
    if right <= left or top <= bottom:
        require(visible is None, "empty source clip")
    else:
        require(
            (left, bottom) == (x, y)
            and np.array_equal(
                visible,
                texels[bottom - artist.oy : top - artist.oy, left - artist.ox : right - artist.ox],
            ),
            "stock clipped material mismatch",
        )
        out.update(
            crop=array_record(np.ascontiguousarray(visible[::-1])),
            edges=[left, h - top, right, h - bottom],
        )
    return out


def _stock_text(artist, item, w, h, dpi):
    from matplotlib.backends.backend_agg import RendererAgg

    if not item.visible:
        return dict(id=item.id, hidden=True)
    renderer = RendererAgg(w, h, dpi)
    artist.draw(renderer)
    rgba = np.asarray(renderer.buffer_rgba())
    ys, xs = np.where(rgba[:, :, 3] != 0)
    require(len(xs) > 0, "empty source glyph ink")
    box = list(map(int, (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)))
    require(min(box[0], box[1], w - box[2], h - box[3]) >= 2, "partial source ink")
    x, y = artist.get_transform().transform(artist.get_position())
    (line,) = artist._get_layout(renderer)[1]
    _, (advance, asc, desc), (dx, dy) = line
    return dict(
        id=item.id,
        utf8=sha(artist.get_text().encode()),
        ink=box,
        anchor=[float(x), float(h - y)],
        baseline=[float(x + dx), float(h - y - dy)],
        advance=float(advance),
        ascent=float(asc),
        descent=float(desc),
        rgba=sha(rgba),
    )


class Observer:
    """One trusted startup and one source identity namespace per original."""

    def __init__(self, mode, script):
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        if mode == "native":
            from ..mpl_native import FigureCanvasNative

            canvas = FigureCanvasNative
        else:
            canvas = FigureCanvasAgg
        from gsp._composition.discovery import _ExecutionFiles, _core_files
        from gsp._composition.authority import Dispatch
        from . import _figure_source

        modules = (sys.modules[__name__], _figure_source)
        self.inputs = (_core_files(), _ExecutionFiles("vispy2", modules), Dispatch(*modules))
        self.mode = mode
        self.script = script
        self.authority = _Authority(canvas)
        self.installed = _identity()
        self.namespace = {}

    def describe(self, figure, index, record, png):
        from PIL import Image

        for authority in self.inputs:
            authority.verify()
        require(self.mode in ("agg", "native") and record["status"] == "passed", "capture role")
        require(_identity() == self.installed, "changed installed inputs")
        key = id(figure)
        if key not in self.namespace:
            self.namespace[key] = _Source(self.authority, figure)
        source = self.namespace[key]
        require(source.figure is figure, "reused owner")
        role = self.mode
        observed = None
        session_type = None
        revision = 0
        if role == "native":
            from ._figure_capture import observe

            published, wire = observe(figure.canvas)
            observed = json.loads(wire)
            session = figure.canvas._session
            session_type = type(session).__module__ + "." + type(session).__qualname__
            revision = observed["revision"]
            require(
                session_type == record["session_type"]
                and sha(png) == observed["png"]
                and record["compile_count"] == observed["generation"] + 1,
                "unpaired native capture",
            )
        ticket = source.extract(revision)
        proof = ticket.witness
        if observed is not None:
            require(
                published.key == ticket.key
                and published.program == ticket.program
                and observed["semantic"] == proof["semantic"],
                "observed program differs from current source",
            )
        w, h = proof["width"], proof["height"]
        with Image.open(BytesIO(png), formats=["PNG"]) as image:
            require(
                image.size == (w, h) and image.mode in ("RGB", "RGBA"),
                "unpaired screenshot dimensions",
            )
            raw = array_record(np.asarray(image.convert("RGBA")))
        independent = []
        if figure.images:
            for artist, item in zip(figure.images, ticket.program.program.items, strict=True):
                independent.append(_stock_image(artist, item, w, h))
        elif role == "agg":
            for artist, item in zip(figure.texts, ticket.program.program.items, strict=True):
                independent.append(_stock_text(artist, item, w, h, proof["dpi"]))
        source.verify(ticket)
        result = dict(
            schema="vispy2.figure-composition-observation.v1",
            role=role,
            script=self.script,
            index=index,
            owner=proof["program_id"],
            installed=self.installed,
            source=proof,
            source_key=ticket.key,
            png=sha(png),
            rgba=raw,
            oracle=independent,
            session_type=session_type,
            publication=observed,
        )
        return dict(result, seal=_seal(result))
