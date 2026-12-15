"""Authenticate stock fixed and scalable plot tracks before layout is resolved."""

from __future__ import annotations

import functools
from importlib import import_module
from typing import TYPE_CHECKING, Literal
from collections.abc import Callable, Sequence

if TYPE_CHECKING:
    from matplotlib.artist import Artist
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    from matplotlib.text import Text
    from matplotlib.font_manager import FontProperties
    from matplotlib.spines import Spine
    from matplotlib.patches import Patch
    from matplotlib.transforms import Transform
    from gsp import Scene
    from gsp.protocol import AxisGuide, Panel
    from gsp.protocol.plot_tracks import TrackBoxV1, TrackRequestV1

import math
import types
from dataclasses import astuple, dataclass, replace

from gsp._plot_track_profile import request_for
from gsp.protocol import (
    AxisGuideStyle,
    AxisSide,
    NormalizedRenderTargetRect,
    TickSpec,
    TickSpecKind,
)
from gsp.protocol.plot_tracks import (
    PlotTrackLayoutV1,
    TrackCellV1,
    TrackKind,
    TrackV1,
    resolve_track_plots,
)

_Track = tuple[Literal["fixed-pt", "weight"], float]
_Cell = tuple[int, int, int, int]
_Shape = tuple[
    tuple[float, float, float, float], tuple[_Track, ...], tuple[_Track, ...], tuple[_Cell, ...]
]


def _stock(cls: type, name: str) -> object:
    return next((base.__dict__[name] for base in cls.__mro__ if name in base.__dict__), None)


@dataclass(frozen=True)
class _PaintTypes:
    """Matplotlib identities retained only after explicit backend activation."""

    spine: type
    spines: type
    rectangle: type
    path: type
    text: type
    font_properties: type
    font_manager: types.ModuleType


@dataclass(frozen=True)
class StockMethods:
    """Capture original method objects and code before evaluating the source program."""

    classes: tuple[type, type, type, type, type]
    methods: tuple[tuple[type, str, object, types.CodeType], ...]
    descriptors: tuple[tuple[type, str, object], ...]
    faces: tuple[str, ...]
    findfont: Callable[..., str]
    paint_types: _PaintTypes

    @classmethod
    def before_source(cls) -> StockMethods:
        from matplotlib.spines import Spine, Spines
        from matplotlib.patches import Rectangle
        from matplotlib.path import Path
        from matplotlib.text import Text
        from matplotlib import font_manager
        from matplotlib.axes import Axes
        from matplotlib.figure import Figure

        grid = import_module("mpl_toolkits.axes_grid1")
        Divider, Size = grid.Divider, grid.Size

        classes = (Figure, Axes, Divider, Size.Fixed, Size.Scaled)
        methods: list[tuple[type, str, object, types.CodeType]] = []
        for name in ("_calc_k", "_calc_offsets"):
            descriptor = _stock(Divider, name)
            if type(descriptor) is not staticmethod:
                raise ValueError("unsupported stock calculation")
            wrapped = descriptor.__func__
            methods.append((Divider, name, descriptor, wrapped.__code__))
        names: tuple[str, ...]
        for owner, names in (
            (Figure, ("get_axes",)),
            (Axes, ("get_axes_locator", "set_axes_locator")),
            (
                Divider,
                (
                    "_locate",
                    "get_subplotspec",
                    "get_horizontal_sizes",
                    "get_vertical_sizes",
                    "get_position_runtime",
                    "get_position",
                    "get_anchor",
                    "get_aspect",
                    "get_horizontal",
                    "get_vertical",
                ),
            ),
            (Size.Fixed, ("get_size",)),
            (Size.Scaled, ("get_size",)),
        ):
            for name in names:
                fn = _stock(owner, name)
                if type(fn) is not types.FunctionType:
                    raise ValueError("unsupported stock method")
                methods.append((owner, name, fn, fn.__code__))
        # Save the paint protocol before source code has an opportunity to
        # replace getters. Use raw descriptors, never an artist attribute lookup.
        descriptors: list[tuple[type, str, object]] = []
        for owner in (Rectangle, Spine, Text, Path, font_manager.FontProperties):
            keys = {key for base in owner.__mro__ for key in vars(base)}
            for key in sorted(keys):
                if key.startswith("get_") or key in (
                    "draw",
                    "__getattribute__",
                    "_adjust_location",
                    "_get_layout",
                    "vertices",
                    "codes",
                    "unit_rectangle",
                ):
                    desc = _stock(owner, key)
                    descriptors.append((owner, key, desc))
                    if type(desc) is types.FunctionType:
                        methods.append((owner, key, desc, desc.__code__))
        fields = (
            (),
            ("_axes_locator",),
            (
                "_anchor",
                "_aspect",
                "_fig",
                "_horizontal",
                "_locator",
                "_pos",
                "_vertical",
                "_xrefindex",
                "_yrefindex",
            ),
            ("fixed_size",),
            ("_scalable_size",),
        )
        for owner, names in zip(classes, fields):
            for name in ("__dict__", "__getattribute__", "__getattr__", *names):
                descriptors.append((owner, name, _stock(owner, name)))
        from matplotlib import get_data_path
        from pathlib import Path as FilePath

        directory = FilePath(get_data_path()) / "fonts" / "ttf"
        faces = tuple(str(directory / name) for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"))
        paint_types = _PaintTypes(
            Spine,
            Spines,
            Rectangle,
            Path,
            Text,
            font_manager.FontProperties,
            font_manager,
        )
        return cls(
            classes, tuple(methods), tuple(descriptors), faces, font_manager.findfont, paint_types
        )

    def verify(self) -> None:
        for owner, name, descriptor in self.descriptors:
            if _stock(owner, name) is not descriptor:
                raise ValueError("changed stock attribute")
        for owner, name, fn, code in self.methods:
            if (
                _stock(owner, name) is not fn
                or getattr(fn.__func__ if type(fn) is staticmethod else fn, "__code__") is not code
            ):
                raise ValueError("changed stock method")


def _attributes(record: object, expected: tuple[str, ...]) -> dict[str, object]:
    fields = vars(record)
    if (
        type(fields) is not dict
        or len(fields) != len(expected)
        or not all(type(k) is str for k in fields)
        or set(fields) != set(expected)
    ):
        raise ValueError("unexpected locator or owner attributes")
    return fields


def _real(value: object) -> float:
    if type(value) is int:
        try:
            if value.bit_length() > 1024 or int(float(value)) != value:
                raise ValueError("invalid integer")
            value = float(value)
        except OverflowError as exc:
            raise ValueError("integer overflow") from exc
    if type(value) is not float or not math.isfinite(value):
        raise ValueError("nonfinite or untrusted source scalar")
    return value


def _track(methods: StockMethods, size: object) -> _Track:
    fixed = type(size) is methods.classes[3]
    if not fixed and type(size) is not methods.classes[4]:
        raise ValueError("custom track size")
    field = "fixed_size" if fixed else "_scalable_size"
    value = _real(_attributes(size, (field,))[field])
    if value <= 0 or (fixed and not math.isfinite(value * 72)):
        raise ValueError("invalid track length")
    return ("fixed-pt", value * 72) if fixed else ("weight", value)


def _bound(fn: object, owner: object, func: object) -> bool:
    return type(fn) is types.MethodType and fn.__self__ is owner and fn.__func__ is func


def inspect_shape(methods: StockMethods, figure: Figure, axes: tuple[Axes, ...]) -> _Shape:
    if type(methods) is not StockMethods:
        raise ValueError("trusted pre-source identities unavailable")
    methods.verify()
    Figure, Axes, Divider, _, _ = methods.classes
    if type(figure) is not Figure or type(axes) is not tuple or not 1 <= len(axes) <= 31:
        raise ValueError("unsupported source figure")
    owner = None
    positions: list[_Cell] = []
    occupied: set[tuple[int, int]] = set()
    for ax in axes:
        if (
            type(ax) is not Axes
            or type(vars(ax)) is not dict
            or not all(type(k) is str for k in vars(ax))
            or "get_axes_locator" in vars(ax)
            or "set_axes_locator" in vars(ax)
        ):
            raise ValueError("custom axes")
        locator = vars(ax).get("_axes_locator")
        if type(locator) is not functools.partial or type(locator.func) is not types.MethodType:
            raise ValueError("unrecognized source locator")
        if owner is None:
            owner = locator.func.__self__
            if type(owner) is not Divider:
                raise ValueError("unknown Divider")
            fields = _attributes(
                owner,
                (
                    "_anchor",
                    "_aspect",
                    "_fig",
                    "_horizontal",
                    "_locator",
                    "_pos",
                    "_vertical",
                    "_xrefindex",
                    "_yrefindex",
                ),
            )
            if (
                fields["_fig"] is not figure
                or fields["_aspect"] is not False
                or fields["_locator"] is not None
                or type(fields["_anchor"]) is not str
                or fields["_anchor"] != "C"
                or any(
                    type(fields[key]) is not int or fields[key] != 0
                    for key in ("_xrefindex", "_yrefindex")
                )
            ):
                raise ValueError("unsupported Divider owner")
            position = fields["_pos"]
            if type(position) is not tuple or len(position) != 4:
                raise ValueError("unsupported Divider bounds")
            x, y, w, h = map(_real, position)
            if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1):
                raise ValueError("outside source bounds")
            horizontal, vertical = fields["_horizontal"], fields["_vertical"]
            if (
                type(horizontal) is not list
                or not 1 <= len(horizontal) <= 32
                or type(vertical) is not list
                or not 1 <= len(vertical) <= 32
            ):
                raise ValueError("track limits")
            columns = tuple(_track(methods, size) for size in horizontal)
            rows = tuple(_track(methods, size) for size in reversed(vertical))
        if not _bound(locator.func, owner, getattr(Divider, "_locate")) or not _bound(
            _attributes(locator, ("get_subplotspec",))["get_subplotspec"],
            owner,
            getattr(Divider, "get_subplotspec"),
        ):
            raise ValueError("wrong stock locator binding")
        if (
            type(locator.keywords) is not dict
            or locator.keywords
            or type(locator.args) is not tuple
            or len(locator.args) != 4
            or any(type(value) is not int for value in locator.args)
        ):
            raise ValueError("invalid locator offsets")
        a, b, c, d = locator.args
        if not (0 <= a < c <= len(columns) and 0 <= b < d <= len(rows)):
            raise ValueError("locator out of range")
        slots = {(i, j) for i in range(a, c) for j in range(b, d)}
        if slots & occupied:
            raise ValueError("overlapping slots")
        occupied.update(slots)
        positions.append((len(rows) - d, len(rows) - b, a, c))
    return (x, 1 - (y + h), w, h), columns, rows, tuple(positions)


_authority: StockMethods | None = None


def _stock_methods() -> StockMethods:
    if _authority is None:
        raise ValueError("trusted pre-source identities unavailable")
    return _authority


def activate() -> None:
    """Capture identities during backend selection, before application figure creation."""
    global _authority
    if _authority is None:
        _authority = StockMethods.before_source()


def need(value: object, why: str) -> None:
    if not value:
        raise ValueError(why)


def inspect(figure: Figure) -> _Shape:
    methods = _stock_methods()
    paint = methods.paint_types
    methods.verify()
    axes = tuple(figure.axes)
    _paint_owners(figure, axes)
    shape = inspect_shape(methods, figure, axes)
    _patch(figure.patch, figure.transFigure, False)
    need(
        not figure.subfigs and figure.get_layout_engine() is None and figure.get_visible(),
        "layout engine",
    )
    title: Text = getattr(figure, "_suptitle")
    need(
        type(title) is paint.text and title.get_visible() and len(figure.texts) == 1,
        "one visible title",
    )

    _text_paint(title)

    def children(obj: Artist, expected: list[Artist]) -> None:
        actual = obj.get_children()
        need(
            len(actual) == len(expected) and set(map(id, actual)) == set(map(id, expected)),
            "unexpected children",
        )

    children(figure, [figure.patch, title, *axes])
    from vispy2.mpl_bridge.style_fidelity import _spine_reasons

    for ax in axes:
        need(
            ax.axison
            and ax.get_frame_on()
            and ax.get_visible()
            and ax.get_aspect() == "auto"
            and ax.get_box_aspect() is None,
            "invalid axes",
        )
        need(
            len(ax.texts) == 1 and len(getattr(ax, "_children")) == 1 and ax.patch.get_visible(),
            "extra axes data",
        )
        for group in ax.get_shared_x_axes(), ax.get_shared_y_axes():
            need(len(group.get_siblings(ax)) == 1, "shared axes")
        _patch(ax.patch, ax.transAxes, True)
        (text,) = ax.texts
        _text_paint(text)
        need(
            type(text) is paint.text
            and text.get_visible()
            and text.get_transform() is ax.transAxes
            and text.get_position() == (0.5, 0.5)
            and getattr(text, "get_ha")() == getattr(text, "get_va")() == "center"
            and not text.get_clip_on()
            and not text.get_rotation()
            and text.get_zorder() == 3,
            "invalid text",
        )
        children(
            ax,
            [
                text,
                ax.patch,
                ax.xaxis,
                ax.yaxis,
                *ax.spines.values(),
                ax.title,
                getattr(ax, "_left_title"),
                getattr(ax, "_right_title"),
            ],
        )
        for owner in ax.xaxis, ax.yaxis:
            need(
                owner.get_visible()
                and not owner.label.get_text()
                and not owner.get_offset_text().get_text(),
                "extra axis labels",
            )
            for tick in (*owner.get_major_ticks(), *owner.get_minor_ticks()):
                need(
                    not any(
                        t.get_visible()
                        for t in (
                            tick.label1,
                            tick.label2,
                            tick.tick1line,
                            tick.tick2line,
                            tick.gridline,
                        )
                    ),
                    "painted tick",
                )
        for side, spine in ax.spines.items():
            _spine_geometry(ax, side, spine)
            need(
                type(spine) is paint.spine
                and not _spine_reasons(ax, side)
                and spine.get_visible()
                and spine.get_linestyle() in ("-", "solid")
                and spine.get_linewidth() > 0
                and spine.get_edgecolor()[-1] == 1
                and spine.get_zorder() == 2.5,
                "spine profile",
            )
    return shape


def build(
    source: Figure, shape: _Shape, panels: Sequence[Panel], guides: Sequence[AxisGuide], dpi: float
) -> tuple[PlotTrackLayoutV1, list[AxisGuide]]:
    from vispy2.mpl_bridge.semantic import _opposite_label_guide

    rect, columns, rows, assignments = shape

    def tracks(xl: tuple[_Track, ...]) -> tuple[TrackV1, ...]:
        return tuple(
            TrackV1(TrackKind.FIXED_PT if k == "fixed-pt" else TrackKind.WEIGHT, w) for k, w in xl
        )

    cells = tuple(
        TrackCellV1(p.id, *cell, p.id) for p, cell in zip(panels, assignments, strict=True)
    )
    layout = PlotTrackLayoutV1(
        "mpl:divider", 1, NormalizedRenderTargetRect(*rect), tracks(columns), tracks(rows), cells
    )
    result = []
    need(len(guides) == len(panels) * 2, "unexpected guides")
    for i, ax in enumerate(source.axes):
        x, y = guides[i * 2 : i * 2 + 2]
        need(x.side is AxisSide.BOTTOM and y.side is AxisSide.LEFT, "unexpected sides")
        for g in (
            x,
            y,
            _opposite_label_guide(ax, ax.xaxis, x, AxisSide.TOP, dpi, spine_only=True),
            _opposite_label_guide(ax, ax.yaxis, y, AxisSide.RIGHT, dpi, spine_only=True),
        ):
            spine = ax.spines[g.side.value]
            r, green, b, a = map(float, getattr(spine, "get_edgecolor")())
            style = AxisGuideStyle(
                spine_width_px=float(spine.get_linewidth()) * dpi / 72,
                spine_rgba=(r, green, b, a),
            )
            result.append(
                replace(g, tick_spec=TickSpec(TickSpecKind.NONE, target_count=None), style=style)
            )
    return layout, result


def check(source: Figure, scene: Scene) -> None:
    request: Callable[[Scene, int], tuple[TrackRequestV1, object]] = request_for
    resolve: Callable[[TrackRequestV1], tuple[TrackBoxV1, ...]] = resolve_track_plots
    req, _ = request(scene, 1)
    target = req.target
    height = target.logical_height_px
    for box, ax in zip(resolve(req), source.axes, strict=True):
        left, t, r, b = ax.bbox.extents
        need(
            astuple(box) == tuple(math.floor(z + 0.5) for z in (left, height - b, r, height - t)),
            "displaced source edges",
        )


def before_getters(figure: Figure) -> _Shape | None:
    """Check stock divider partials directly, before any possible locator evaluation."""

    Size = import_module("mpl_toolkits.axes_grid1").Size

    if _authority is None:
        return None
    _authority.verify()
    Figure, Axes, Divider, Fixed, Scaled = _authority.classes
    if type(figure) is not Figure:
        return None
    members = vars(figure)
    need(
        all(type(k) is str for k in members) and type(members.get("_localaxes")) is list,
        "untrusted axes storage",
    )
    axes = tuple(members["_localaxes"])
    found = False
    for ax in axes:
        if type(ax) is not Axes:
            continue
        need(all(type(k) is str for k in vars(ax)), "untrusted axis attributes")
        need(
            "get_axes_locator" not in vars(ax) and "set_axes_locator" not in vars(ax),
            "axis locator override",
        )
        loc = vars(ax).get("_axes_locator")
        if type(loc) is not functools.partial:
            continue
        if type(loc.func) is not types.MethodType:
            continue
        owner = loc.func.__self__
        if type(owner) is not Divider:
            continue
        state = vars(owner)
        need(all(type(k) is str for k in state), "untrusted locator attributes")
        need(
            type(state.get("_horizontal")) is list and type(state.get("_vertical")) is list,
            "unsafe source tracks",
        )
        sizes = (*state["_horizontal"], *state["_vertical"])
        # Existing relative axes-reference layouts keep their current route.
        if any(type(size) is Size.AxesX or type(size) is Size.AxesY for size in sizes):
            continue
        found = True
    if found:
        _paint_owners(figure, axes)
        return inspect_shape(_authority, figure, axes)
    return None


def _spine_geometry(ax: Axes, side: str, spine: Spine) -> None:
    # The source transaction has already resolved positions. A stock transform
    # and the actual path must both describe this exact side of the drawn plot.
    paint = _stock_methods().paint_types
    from matplotlib.transforms import BlendedGenericTransform
    import numpy as np

    need(
        type(spine) is paint.spine and spine.spine_type == side and spine.axes is ax,
        "unexpected spine owner",
    )
    horizontal = side in ("bottom", "top")
    source_transform = (
        getattr(ax, "_xaxis_transform") if horizontal else getattr(ax, "_yaxis_transform")
    )
    need(
        spine.axis is (ax.xaxis if horizontal else ax.yaxis)
        and type(source_transform) is BlendedGenericTransform
        and getattr(spine, "_transform") is source_transform,
        "spine transform",
    )
    path = getattr(spine, "_path")
    need(
        type(path) is paint.path
        and path is spine.get_path()
        and path.codes is None
        and type(path.vertices) is np.ndarray
        and path.vertices.dtype == np.float64
        and path.vertices.shape == (2, 2)
        and all(
            name not in vars(path)
            for name in ("iter_segments", "transformed", "get_extents", "vertices", "codes")
        ),
        "spine path",
    )
    anchor = float(side in ("right", "top"))
    endpoints = np.array([[0.0, anchor], [1.0, anchor]])
    if not horizontal:
        endpoints = endpoints[:, ::-1]
    need(np.array_equal(path.vertices, endpoints), "displaced spine vertices")
    expected = ax.transAxes.transform(endpoints)
    actual = source_transform.transform(path.vertices)
    need(
        np.isfinite(actual).all() and np.allclose(actual, expected, rtol=0.0, atol=1.0e-9),
        "displaced spine endpoints",
    )
    need(
        spine.get_clip_on() is True
        and spine.get_clip_box() is None
        and spine.get_clip_path() is None,
        "spine clip",
    )
    need(
        spine.get_capstyle() == "projecting"
        and spine.get_joinstyle() == "miter"
        and spine.get_snap() is None
        and spine.get_antialiased() is True
        and not spine.get_animated()
        and not spine.get_rasterized()
        and spine.get_hatch() is None
        and spine.get_agg_filter() is None
        and not spine.get_path_effects()
        and spine.get_sketch_params() is None
        and spine.get_facecolor()[-1] == 0
        and getattr(spine, "_dash_pattern") == (0.0, None),
        "spine paint",
    )


def _paint_owners(figure: Figure, axes: tuple[Axes, ...]) -> None:
    paint = _stock_methods().paint_types

    def stock(value: object, kind: type) -> None:
        need(type(value) is kind, "unsupported painted artist")
        fields = vars(value)
        need(
            all(type(k) is str for k in fields)
            and not any(
                k.startswith("get_")
                or k in ("draw", "_adjust_location", "_get_layout", "vertices", "codes")
                for k in fields
            ),
            "paint method override",
        )

    stock(vars(figure).get("patch"), paint.rectangle)
    title = vars(figure).get("_suptitle")
    if title is not None:
        stock(title, paint.text)
        prop = vars(title).get("_fontproperties")
        stock(prop, paint.font_properties)
        _title_face(prop)
    for ax in axes:
        stock(vars(ax).get("patch"), paint.rectangle)
        spines = vars(ax).get("spines")
        need(type(spines) is paint.spines, "unexpected spines")
        sides = vars(spines).get("_dict")
        need(
            type(sides) is dict
            and all(type(k) is str for k in sides)
            and set(sides) == {"left", "right", "top", "bottom"},
            "unexpected sides",
        )
        assert isinstance(sides, dict)
        for spine in sides.values():
            stock(spine, paint.spine)
            stock(vars(spine).get("_path"), paint.path)
        for obj in vars(ax)["_children"]:
            if type(obj) is paint.text:
                stock(obj, paint.text)


def _plain(artist: Artist) -> None:
    need(
        artist.get_visible()
        and not artist.get_animated()
        and not artist.get_rasterized()
        and artist.get_agg_filter() is None
        and not artist.get_path_effects()
        and artist.get_snap() is None
        and artist.get_sketch_params() is None
        and artist.get_clip_path() is None
        and (not artist.get_clip_on() or artist.get_clip_box() is None),
        "custom paint or clip",
    )


def _text_paint(text: Text) -> None:
    _plain(text)
    need(
        text.get_antialiased() is True and text.get_bbox_patch() is None and not text.get_wrap(),
        "custom text paint",
    )


def _patch(value: Patch, transform: Transform, antialiased: bool) -> None:
    paint = _stock_methods().paint_types
    import numpy as np

    from matplotlib.patches import Rectangle

    if type(value) is not Rectangle:
        raise ValueError("unsupported painted artist")
    _plain(value)
    need(
        getattr(value, "_transform") is transform
        and value.get_xy() == (0, 0)
        and value.get_width() == value.get_height() == 1
        and value.angle == 0,
        "patch geometry",
    )
    path = value.get_path()
    need(
        type(path) is paint.path
        and np.array_equal(path.vertices, ((0, 0), (1, 0), (1, 1), (0, 1), (0, 0)))
        and path.codes is not None
        and np.array_equal(path.codes, (1, 2, 2, 2, 79)),
        "patch vertices",
    )
    need(
        value.get_fill()
        and value.get_facecolor() == (1.0, 1.0, 1.0, 1.0)
        and value.get_linewidth() == 0
        and value.get_antialiased() is antialiased
        and value.get_hatch() is None
        and value.get_clip_on()
        and value.get_capstyle() == "butt"
        and value.get_joinstyle() == "miter",
        "patch paint",
    )


def _title_face(prop: FontProperties) -> None:
    # Family names and defaults cannot prove the selected physical face.
    # An explicit file bypasses all family, stretch and weight matching.
    from .figure_title import BOLD_WEIGHTS

    methods = _stock_methods()
    paint = methods.paint_types
    fields = vars(prop)
    need(
        type(fields.get("_family")) is tuple
        and all(type(x) is str for x in fields["_family"])
        and all(
            type(fields.get(k)) is str
            for k in ("_slant", "_variant", "_stretch", "_math_fontfamily")
        )
        and type(fields.get("_weight")) in (str, int, float)
        and type(fields.get("_size")) in (float, int)
        and fields.get("_file") is None
        and paint.font_manager.findfont is methods.findfont,
        "unsupported title font properties",
    )
    need(
        prop.get_file() is None
        and prop.get_style() == "normal"
        and prop.get_variant() == "normal"
        and prop.get_stretch() == "normal"
        and prop.get_family() == ["sans-serif"],
        "non-stock title face",
    )
    weight = prop.get_weight()
    bold = weight in BOLD_WEIGHTS if isinstance(weight, str) else weight >= 600
    need(
        methods.findfont(prop, fallback_to_default=False, rebuild_if_missing=False)
        == methods.faces[int(bold)],
        "unavailable title face",
    )
