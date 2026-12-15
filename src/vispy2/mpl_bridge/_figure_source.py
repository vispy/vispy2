"""Private source compiler for authenticated zero-axes figure artists."""

from __future__ import annotations

import inspect
from types import ModuleType
from typing import TYPE_CHECKING, TypedDict
from numpy.typing import NDArray

if TYPE_CHECKING:
    from matplotlib.artist import Artist
    from matplotlib.figure import Figure
    from matplotlib.image import FigureImage
    from matplotlib.text import Text
    from matplotlib.colors import ListedColormap
    from matplotlib.backend_bases import FigureCanvasBase
import locale
import math
import weakref
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from gsp.protocol import figure_composition as fc

from gsp._composition.evidence import (
    REGULAR_SHA,
    array_record as array_record,
    digest as digest,
    require as require,
    sha as sha,
)
from gsp._composition.session import _profile
from threading import current_thread
from os import getpid


_Item = fc.FigureImageV1 | fc.FigureTextV1
_Header = tuple[str, float, int, bool]
_Ref = tuple[weakref.ReferenceType[object], str]
_Pixels = NDArray[np.int64 | np.float32 | np.float64 | np.uint8]
_Lut = NDArray[np.float64]
_Mask = NDArray[np.bool_] | np.bool_


class _Row(TypedDict, total=False):
    id: str
    z: float
    ordinal: int
    visible: bool
    source: str
    proof: dict[str, object]
    normalized: str
    sorted_index: int
    owner: str
    transform: str
    outcome: str


class _Witness(TypedDict):
    schema: str
    program_id: str
    revision: int
    width: int
    height: int
    dpi: float
    locale: str
    font: str
    packages: dict[str, str]
    background: list[float]
    items: list[_Row]
    order: list[str]
    required: list[str]
    semantic: str


def regular_path() -> Path:
    import matplotlib as mpl

    font = Path(mpl.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
    require(sha(font.read_bytes()) == REGULAR_SHA, "untrusted regular face")
    return font


def _real(v: object) -> float:
    if not (type(v) is float or type(v) is int) or not math.isfinite(v):
        raise ValueError("private figure composition: plain finite numeric source")
    return float(v)


def _plain(obj: object, kind: type) -> None:
    require(type(obj) is kind, "unsupported source class")
    fields = vars(obj)
    require(all(type(k) is str for k in fields), "unexpected source field")
    for k in fields:
        if (
            any(callable(vars(c).get(k)) for c in kind.__mro__)
            or k.startswith("get_")
            or k
            in (
                "draw",
                "make_image",
                "_make_image",
                "to_rgba",
                "_get_layout",
                "_get_renderer",
                "_get_draw_artists",
                "_get_wrapped_text",
                "_layout",
                "_prepare_font",
                "_init",
                "__call__",
                "transform",
                "transform_affine",
                "transform_non_affine",
                "_preprocess_math",
            )
        ):
            raise ValueError(f"source method replaced: {k}")


def _clean(item: Artist) -> None:
    require(
        item.get_alpha() is None or type(item.get_alpha()) in (int, float),
        "unsupported alpha",
    )
    require(
        not item.get_animated()
        and not item.get_rasterized()
        and not item.get_path_effects()
        and item.get_clip_box() is None
        and item.get_clip_path() is None
        and item.get_agg_filter() is None
        and item.get_snap() is None
        and item.get_sketch_params() is None
        and item.get_url() is None,
        "custom source paint",
    )
    require(type(item.get_visible()) is bool, "invalid visibility")


def _package_pins() -> dict[str, str]:
    from matplotlib import _image
    from matplotlib import colorizer
    from matplotlib import colors
    from matplotlib import font_manager
    import matplotlib as mpl

    def pin(module: ModuleType) -> str:
        if module.__file__ is None:
            raise ValueError("missing source module path")
        return sha(Path(module.__file__).read_bytes())

    return {
        f.__name__: pin(f)
        for f in (
            mpl,
            _image,
            colors,
            colorizer,
            font_manager,
            mpl.image,
            mpl.text,
            mpl.figure,
            np,
        )
    }


def _lut() -> _Lut:
    import matplotlib as mpl

    known = mpl.colormaps["viridis"]
    known(np.array((0.0, 1.0)))
    lut: _Lut = getattr(known, "_lut")
    return lut.copy()


def _image_input(
    o: FigureImage,
) -> tuple[_Pixels, _Mask, list[float] | None, float | None, ListedColormap]:
    from matplotlib.transforms import IdentityTransform
    from matplotlib import colorizer
    from matplotlib import colors

    _plain(getattr(o, "_colorizer"), colorizer.Colorizer)
    norm = getattr(o, "_colorizer")._norm
    cmap = getattr(o, "_colorizer")._cmap
    _plain(norm, colors.Normalize)
    _plain(cmap, colors.ListedColormap)
    for value in (norm._vmin, norm._vmax):
        if value is not None:
            _real(value)
    require(
        type(cmap.colors) is list
        and len(cmap.colors) == 256
        and all(
            type(row) is list and len(row) == 3 and all(type(value) is float for value in row)
            for row in cmap.colors
        ),
        "palette storage",
    )
    require(
        type(cmap.name) is str
        and type(cmap.N) is int
        and type(getattr(cmap, "_isinit")) is bool
        and type(getattr(cmap, "_rgba_bad")) is tuple
        and all(type(v) is float for v in getattr(cmap, "_rgba_bad")),
        "palette state",
    )
    if getattr(cmap, "_isinit"):
        require(
            type(getattr(cmap, "_lut")) is np.ndarray
            and getattr(cmap, "_lut").dtype == np.float64
            and getattr(cmap, "_lut").shape == (259, 4),
            "palette LUT",
        )
    for value in (cmap._i_bad, cmap._i_under, cmap._i_over):
        require(type(value) is int, "palette sentinel")
    require(
        (cmap._i_bad, cmap._i_under, cmap._i_over) == (258, 256, 257),
        "palette extremes",
    )
    require(
        norm._clip is False
        and norm._scale is None
        and o.magnification == 1
        and getattr(o, "_transformSet") is False
        and (
            getattr(o, "_transform") is None or type(getattr(o, "_transform")) is IdentityTransform
        ),
        "image transform",
    )
    if getattr(o, "_transform") is not None:
        _plain(getattr(o, "_transform"), IdentityTransform)
    require(type(getattr(o, "_A")) is np.ma.MaskedArray, "ordinary source image required")
    require(
        type(o.ox) is int
        and type(o.oy) is int
        and type(o.origin) is str
        and o.origin in ("upper", "lower"),
        "image placement",
    )
    require(
        getattr(o, "_interpolation") == "auto"
        and getattr(o, "_interpolation_stage") == "auto"
        and getattr(o, "_filternorm") is True
        and getattr(o, "_filterrad") == 4
        and getattr(o, "_resample") is False,
        "unsupported sampling",
    )
    alpha = o.get_alpha()
    require(alpha is None or _real(alpha) in (0.0, 0.5, 0.8), "unsupported image opacity")
    a = np.asarray(getattr(o, "_A"))
    scalar = a.ndim == 2
    require(scalar or a.ndim == 3 and a.shape[-1] in (3, 4), "unsupported channels")
    require(
        a.dtype.isnative
        and a.flags.c_contiguous
        and a.flags.aligned
        and a.dtype.metadata is None
        and a.dtype
        in (
            [np.dtype("int64"), np.dtype("float32")]
            if scalar
            else [np.dtype("uint8"), np.dtype("float32"), np.dtype("float64")]
        ),
        "unsupported array storage",
    )
    require(
        0 < min(a.shape[:2]) and max(a.shape[:2]) <= 8192 and math.prod(a.shape[:2]) <= 4_000_000,
        "source side/pixel budget",
    )
    mask = getattr(o, "_A")._mask
    require(
        mask is np.ma.nomask
        or type(mask) is np.ndarray
        and mask.dtype == np.bool_
        and mask.shape == a.shape
        and not mask.any(),
        "masked source",
    )
    require(np.isfinite(a).all(), "nonfinite source")
    limits = None
    if scalar:
        low, high = float(a.min()), float(a.max())
        require(
            (a.dtype != np.int64 or int(a.min()) >= -(2**53) and int(a.max()) <= 2**53)
            and low < high
            and (
                (norm._vmin is None and norm._vmax is None)
                or (norm._vmin == low and norm._vmax == high)
            ),
            "unsupported normalization limits",
        )
        limits = [low, high]
    else:
        require(
            norm._vmin is None
            and norm._vmax is None
            and (a.dtype == np.uint8 or 0 <= a.min() <= a.max() <= 1),
            "direct color range",
        )
    return a, mask, limits, alpha, cmap


def _unit_convert(
    raw: _Pixels, alpha: float | None, limits: list[float] | None, lut: _Lut
) -> NDArray[np.uint8]:
    # Reproduce the pinned compiled unit-scale conversion on source texels.
    # No figure, output screenshot, artist raster or reference readback enters.
    from matplotlib.transforms import Affine2D
    from matplotlib import _image
    from matplotlib import colors

    a = raw.copy(order="C")
    if limits is not None:
        cm = colors.ListedColormap(lut[:-3])
        a = cm(colors.Normalize(limits[0], limits[1])(a))
    if a.dtype == np.uint8:
        a = np.divide(a, 255, dtype=np.float32)
    post = alpha is not None and a.shape[2] == 4
    if a.shape[2] == 3:
        plane = (
            np.ones(a.shape[:2]) if alpha is None else np.full(a.shape[:2], alpha, dtype=np.float32)
        )
        a = np.dstack((a, plane))
    al = a[:, :, 3].copy()
    if (al != 1).any():
        a = a * al[..., None]
        a[:, :, 3] = al
    result = np.zeros_like(a)
    getattr(_image, "resample")(
        a, result, Affine2D(), getattr(_image, "NEAREST"), True, 1.0, True, 4.0
    )
    np.divide(result, np.where(al != 0, al, 1)[..., None], out=result)
    result[:, :, 3] = al
    if post and alpha is not None:
        np.multiply(result[:, :, 3], alpha, out=result[:, :, 3])
    return (result * 255).astype(np.uint8)


def _material(
    art: FigureImage, header: _Header, lut: _Lut
) -> tuple[fc.FigureImageV1, dict[str, object]]:
    a, mask, limits, alpha, cmap = _image_input(art)
    require(
        cmap.name == "viridis"
        and cmap.N == 256
        and type(getattr(cmap, "colors")) is list
        and np.array_equal(cmap.colors, lut[:256, :3])
        and getattr(cmap, "_rgba_under") is None
        and getattr(cmap, "_rgba_over") is None
        and getattr(cmap, "_rgba_bad") == (0.0, 0.0, 0.0, 0.0)
        and (not getattr(cmap, "_isinit") or np.array_equal(getattr(cmap, "_lut"), lut)),
        "modified palette",
    )
    record: dict[str, object] = dict(
        source=array_record(a),
        mask=array_record(mask) if isinstance(mask, np.ndarray) else None,
        norm="linear" if limits is not None else "bypass",
        limits=limits,
        clip=False,
        lut=array_record(lut) if limits is not None else None,
        alpha=alpha,
        origin=art.origin,
        offset=[art.ox, art.oy],
        stage="rgba",
        sampling="nearest-identity",
    )
    rgba = _unit_convert(a, alpha, limits, lut)
    ox, oy = art.ox, art.oy
    if type(ox) is not int or type(oy) is not int:
        raise ValueError("private figure composition: image placement")
    item = fc.FigureImageV1(*header, ox, oy, fc.Origin(art.origin), rgba)
    record["material"] = array_record(item.rgba8)
    return item, record


def _text(artist: Text, header: _Header, fig: Figure) -> tuple[fc.FigureTextV1, dict[str, object]]:
    from matplotlib import colors
    from matplotlib import font_manager

    prop = getattr(artist, "_fontproperties")
    _plain(prop, font_manager.FontProperties)
    require(
        type(prop._family) is tuple
        and len(prop._family) == 1
        and type(prop._family[0]) is str
        and type(prop._size) is float
        and all(
            type(t) is str
            for t in (prop._slant, prop._variant, prop._stretch, prop._math_fontfamily)
        )
        and (type(prop._weight) is str or type(prop._weight) is int),
        "font storage",
    )
    require(
        type(getattr(artist, "_color")) is str
        or type(getattr(artist, "_color")) is tuple
        and len(getattr(artist, "_color")) in (3, 4)
        and all(type(v) is int or type(v) is float for v in getattr(artist, "_color")),
        "text color",
    )
    require(
        prop.get_file() is None
        and prop.get_style() == prop.get_variant() == prop.get_stretch() == "normal"
        and prop.get_family() == ["sans-serif"]
        and prop.get_weight() in ("normal", 400),
        "non-regular font",
    )
    require(
        font_manager.findfont(prop, fallback_to_default=False, rebuild_if_missing=False)
        == str(regular_path()),
        "substituted source face",
    )
    require(
        getattr(artist, "_transform") is fig.transFigure
        and type(getattr(artist, "_rotation_mode")) is str
        and artist.get_rotation_mode() == "default"
        and not artist.get_rotation()
        and not artist.get_transform_rotates_text()
        and not artist.get_usetex()
        and not artist.get_wrap()
        and artist.get_bbox_patch() is None
        and artist.get_antialiased() is True
        and getattr(artist, "_language") is None
        and getattr(artist, "_features") is None,
        "unsupported text style",
    )
    value = artist.get_text()
    require(
        type(value) is str and (not artist.get_parse_math() or "$" not in value),
        "nonliteral label",
    )
    red, green, blue, opacity = map(float, colors.to_rgba(artist.get_color(), artist.get_alpha()))
    color = red, green, blue, opacity
    x, y = artist.get_position()
    anchor = _real(x), _real(y)
    size = _real(prop.get_size_in_points())
    item = fc.FigureTextV1(
        *header,
        anchor,
        value,
        fc.Markup.PLAIN,
        fc.Font.DEJAVU_SANS_REGULAR,
        size,
        fc.Horizontal(getattr(artist, "get_ha")()),
        fc.Vertical(getattr(artist, "get_va")()),
        color,
    )
    return item, dict(
        utf8=sha(value.encode("utf8")),
        codepoints=list(map(ord, value)),
        size=size,
        anchor=list(anchor),
        rgba=list(color),
        ha=item.horizontal.value,
        va=item.vertical.value,
        font=sha(regular_path().read_bytes()),
    )


@dataclass(frozen=True)
class _Extraction:
    program: fc.FigureCompositionV1
    witness: _Witness
    key: str


class _Authority:
    """Capture only in the trusted pre-source phase."""

    def __init__(self, canvas_type: type[FigureCanvasBase] | None = None) -> None:
        from matplotlib.transforms import Affine2D
        from matplotlib.transforms import Bbox
        from matplotlib.transforms import BboxTransformTo
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.image import FigureImage
        from matplotlib.transforms import IdentityTransform
        from matplotlib.path import Path as MplPath
        from matplotlib.patches import Rectangle
        from matplotlib.backends.backend_agg import RendererAgg
        from matplotlib.text import Text
        from matplotlib.transforms import TransformedBbox
        from matplotlib import _image
        from matplotlib import colorizer
        from matplotlib import colors
        from matplotlib import font_manager
        import matplotlib as mpl

        canvas_type = canvas_type or FigureCanvasAgg
        self.canvas_type = canvas_type
        self.creator = current_thread()
        self.process = getpid()
        require(mpl.__version__ == "3.11.2", "source implementation")
        self.pins = _package_pins()
        self.regular = regular_path()
        self.lut = _lut()
        self.lut.flags.writeable = False
        self.modules = [
            (font_manager, "findfont"),
            (colors, "to_rgba"),
            (_image, "resample"),
        ]
        self.fns: list[tuple[ModuleType | type, str, object, object]] = []
        for mod, name in self.modules:
            op = vars(mod)[name]
            self.fns.append((mod, name, op, getattr(op, "__code__", None)))
        for cls in (
            canvas_type,
            FigureCanvasAgg,
            RendererAgg,
            Figure,
            Rectangle,
            Text,
            FigureImage,
            font_manager.FontProperties,
            colors.Normalize,
            colors.ListedColormap,
            colorizer.Colorizer,
            IdentityTransform,
            Affine2D,
            TransformedBbox,
            Bbox,
            BboxTransformTo,
            MplPath,
        ):
            names = {key for parent in cls.__mro__ for key in vars(parent)}
            for name in sorted(names):
                # Neither show nor any GUI registry management hook is a paint authority.
                if cls is Figure and name == "show":
                    continue
                fn = inspect.getattr_static(cls, name)
                if callable(fn) or type(fn) in (property, classmethod, staticmethod):
                    self.fns.append((cls, name, fn, getattr(fn, "__code__", None)))

    def check(self) -> None:
        require(
            self.creator is current_thread() and self.process == getpid(),
            "inherited or foreign source authority",
        )
        for owner, name, op, code in self.fns:
            actual = inspect.getattr_static(owner, name)
            require(
                actual is op and getattr(actual, "__code__", None) is code,
                "changed source authority: " + name,
            )
        require(
            regular_path() == self.regular and np.array_equal(self.lut, _lut()),
            "changed source assets",
        )


class _Source:
    """One trusted authority and one stable local namespace per logical figure."""

    def __init__(self, authority: _Authority, figure: Figure, ident: str = "figure") -> None:
        from matplotlib.figure import Figure

        require(
            type(authority) is _Authority and type(figure) is Figure,
            "pre-source authority and stock Figure required",
        )
        self.authority = authority
        self.figure = figure
        self.ident = ident
        self.refs: dict[int, _Ref] = {}
        self.next = 0

    def _identity(self, artist: Artist) -> str:
        found = self.refs.get(id(artist))
        if found is not None and found[0]() is artist:
            return found[1]
        name = f"item:{self.next}"
        self.next += 1
        self.refs[id(artist)] = (weakref.ref(artist), name)
        return name

    def extract(self, revision: int) -> _Extraction:
        from matplotlib.transforms import Affine2D
        from matplotlib.transforms import Bbox
        from matplotlib.transforms import BboxTransformTo
        from matplotlib.figure import Figure
        from matplotlib.image import FigureImage
        from matplotlib.path import Path as MplPath
        from matplotlib.patches import Rectangle
        from matplotlib.text import Text
        from matplotlib.transforms import TransformedBbox
        import matplotlib as mpl

        self.authority.check()
        f = self.figure
        _plain(f, Figure)
        attrs = vars(f)
        for k in (
            "_localaxes",
            "lines",
            "artists",
            "patches",
            "legends",
            "subfigs",
            "texts",
            "images",
        ):
            require(
                type(attrs[k]) is list and (not attrs[k] or k in ("texts", "images")),
                "unexpected root content",
            )
        require(
            not getattr(f, "_layout_engine")
            and getattr(f, "_suptitle")
            is getattr(f, "_supxlabel")
            is getattr(f, "_supylabel")
            is None,
            "layout authority",
        )
        require(
            f.suppressComposite is not False and type(f.canvas) is self.authority.canvas_type,
            "source canvas",
        )
        require(
            len(f.images) + len(f.texts) <= 16 and not (f.images and f.texts),
            "supported root families",
        )
        require(getattr(f, "_root_figure") is f and f.get_visible(), "invalid root")
        _plain(f.canvas, self.authority.canvas_type)
        require(
            f.canvas.figure is f and f.canvas.device_pixel_ratio == 1 and f.figbbox is f.bbox,
            "source target basis",
        )
        require(
            type(getattr(f, "_canvas_callbacks")) is mpl.cbook.CallbackRegistry
            and type(getattr(f, "_canvas_callbacks").callbacks) is dict
            and not getattr(f, "_canvas_callbacks").callbacks.get("draw_event"),
            "custom draw callback",
        )
        _plain(f.patch, Rectangle)
        _plain(f.transFigure, BboxTransformTo)
        _plain(f.bbox, TransformedBbox)
        _plain(f.bbox_inches, Bbox)
        _plain(f.dpi_scale_trans, Affine2D)
        require(
            f.transFigure is f.transSubfigure
            and getattr(f.transFigure, "_boxout") is f.bbox
            and getattr(f.bbox, "_bbox") is f.bbox_inches
            and getattr(f.bbox, "_transform") is f.dpi_scale_trans,
            "invalid transform hierarchy",
        )
        width, height = f.canvas.get_width_height()
        require(
            type(width) is int
            and type(height) is int
            and 0 < width * height <= 16_777_216
            and max(width, height) <= 16384,
            "canvas budget",
        )
        require(
            tuple(f.bbox.extents) == (0.0, 0.0, width, height)
            and np.array_equal(f.transFigure.get_matrix(), np.diag([width, height, 1.0])),
            "changed source basis",
        )
        require(
            f.get_frameon()
            and f.patch.get_visible()
            and getattr(f.patch, "_transform") is f.transFigure
            and f.patch.get_fill()
            and f.patch.get_width() == f.patch.get_height() == 1
            and f.patch.get_xy() == (0, 0)
            and f.patch.angle == 0
            and f.patch.get_linewidth() == 0
            and f.patch.get_hatch() is None
            and not f.patch.get_antialiased(),
            "background paint",
        )
        path = f.patch.get_path()
        require(
            type(path) is MplPath
            and np.array_equal(path.vertices, ((0, 0), (1, 0), (1, 1), (0, 1), (0, 0)))
            and path.codes is not None
            and np.array_equal(path.codes, [1, 2, 2, 2, 79]),
            "patch shape",
        )
        _clean(f)
        _clean(f.patch)
        raws: list[Artist] = [*f.texts, *f.images]
        pixels = 0
        nbytes = 0
        for o in raws:
            _plain(o, Text if f.texts else FigureImage)
            if type(o) is FigureImage:
                require(type(getattr(o, "_A")) is np.ma.MaskedArray, "untrusted image storage")
                pixels += math.prod(getattr(o, "_A").shape[:2])
            else:
                require(type(getattr(o, "_text")) is str, "untrusted text")
                nbytes += len(getattr(o, "_text").encode("utf8"))
        require(pixels <= 4_000_000 and nbytes <= 1024, "aggregate source budget")
        # No conversion before validating every stored array, including hidden nodes.
        for value in f.images:
            if type(value) is not FigureImage:
                raise ValueError("private figure composition: unsupported source class")
            _image_input(value)
        require(
            len(set(map(id, raws))) == len(raws)
            and list(map(id, f.get_children())) == list(map(id, [f.patch, *raws])),
            "source order or extra artists",
        )
        red, green, blue, opacity = map(float, getattr(f.patch, "get_facecolor")())
        bg = red, green, blue, opacity
        dims = fc.FigureCanvasV1(width, height, _real(f.dpi))
        drawn: list[_Row] = []
        items: list[_Item] = []
        for i, art in enumerate(raws):
            require(
                art.get_figure() is f and art.get_figure(root=True) is f and art.axes is None,
                "wrong figure owner",
            )
            _clean(art)
            header = (
                self._identity(art),
                _real(art.get_zorder()),
                i,
                art.get_visible(),
            )
            item: _Item
            if type(art) is FigureImage:
                item, detail = _material(art, header, self.authority.lut)
                h, w, _ = item.rgba8.shape
                x, y = art.ox, height - art.oy - h
                left, t, r, b = (
                    max(0, x),
                    max(0, y),
                    min(width, x + w),
                    min(height, y + h),
                )
                detail.update(visible_edges=None, visible_sha256=None)
                if item.visible and left < r and t < b:
                    rows = item.rgba8 if art.origin == "upper" else item.rgba8[::-1]
                    detail.update(
                        visible_edges=[left, t, r, b],
                        visible_sha256=sha(
                            np.ascontiguousarray(rows[t - y : b - y, left - x : r - x])
                        ),
                    )
            elif type(art) is Text:
                item, detail = _text(art, header, f)
            else:
                raise ValueError("private figure composition: unsupported source class")
            items.append(item)
            drawn.append(
                dict(
                    id=item.id,
                    z=item.z,
                    ordinal=i,
                    visible=item.visible,
                    source=type(art).__name__,
                    proof=detail,
                    normalized=digest(item),
                )
            )
        comp = fc.FigureCompositionV1(
            fc.FigureProgramV1(self.ident, revision, dims, bg, tuple(items)), None
        )
        caps = _profile(comp)
        ordered = fc._paint_order(comp.program)
        if any(isinstance(o, fc.FigurePanelV1) for o in ordered):
            raise ValueError("detached figure requires independent artists")
        identities = [o.id for o in ordered if not isinstance(o, fc.FigurePanelV1)]
        for row in drawn:
            row.update(
                _Row(
                    sorted_index=identities.index(row["id"]),
                    owner=self.ident,
                    transform="transFigure" if row["source"] == "Text" else "device_pixels",
                    outcome="hidden"
                    if not row["visible"]
                    else "empty-clip"
                    if row["source"] == "FigureImage" and not row["proof"]["visible_edges"]
                    else "painted",
                )
            )
        record: _Witness = dict(
            schema="figure-private-source-1",
            program_id=self.ident,
            revision=revision,
            width=width,
            height=height,
            dpi=float(f.dpi),
            locale=locale.setlocale(locale.LC_CTYPE),
            font=sha(regular_path().read_bytes()),
            packages=self.authority.pins.copy(),
            background=list(bg),
            items=drawn,
            order=identities,
            required=list(caps),
            semantic=digest(comp),
        )
        self.authority.check()
        return _Extraction(comp, record, digest(record))

    def verify(self, prior: _Extraction) -> None:
        now = self.extract(prior.program.program.revision)
        require(
            now.key == prior.key == digest(prior.witness)
            and now.program == prior.program
            and digest(prior.program) == prior.witness["semantic"],
            "source changed before commitment",
        )
