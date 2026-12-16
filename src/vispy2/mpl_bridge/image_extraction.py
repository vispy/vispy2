"""Resolve image data, per-pixel alpha and interpolation before scene compilation."""

from __future__ import annotations
from typing import TYPE_CHECKING, Any
import numpy as np
from ._arrays import _frozen, MAX_PROJECTION_ERROR_PX, float32_projection_error_px

MAX_IMAGE_SIDE = 4096
if TYPE_CHECKING:
    from matplotlib.axes import Axes


def _resolved_auto_interpolation(artist: Any) -> str:
    """Resolve Matplotlib's ``'auto'``/``'antialiased'`` image interpolation exactly.

    This mirrors ``matplotlib.image._resample`` (3.11): the image is drawn with
    ``'nearest'`` when both display sides are upsampled by more than 3x or by exactly
    1x or 2x, and with a Hanning anti-aliasing filter otherwise. The display size is
    taken from the drawn figure's own data transform, so the decision is Matplotlib's.
    """
    data = artist.get_array()
    if data is None or data.ndim < 2 or data.size == 0:
        return "hanning"
    rows, columns = data.shape[:2]
    left, right, bottom, top = (float(v) for v in artist.get_extent())
    corners = np.array([[left, bottom], [right, top]])
    disp = artist.get_transform().transform(corners)
    dispx = float(np.abs(np.diff(disp[:, 0]))[0])
    dispy = float(np.abs(np.diff(disp[:, 1]))[0])
    if (dispx > 3 * columns or dispx == columns or dispx == 2 * columns) and (
        dispy > 3 * rows or dispy == rows or dispy == 2 * rows
    ):
        return "nearest"
    return "hanning"


def image_alpha_refusal(artist: Any) -> str | None:
    """Fail before Matplotlib tries to combine or resample invalid alpha arrays."""
    import matplotlib

    alpha = artist.get_alpha()
    if alpha is None or np.ndim(alpha) == 0:
        return None
    data = artist.get_array()
    if data is None or alpha.shape != data.shape[:2]:
        return "per-pixel alpha must match the image rows and columns"
    if (
        np.ma.is_masked(alpha)
        or alpha.dtype.kind not in "buif"
        or not np.isfinite(alpha).all()
        or np.any((alpha < 0) | (alpha > 1))
    ):
        return "per-pixel alpha must be finite and unmasked in [0, 1]"
    # In 3.10, and for scalar data-stage images, Matplotlib passes alpha
    # directly to the image sampler. Other array dtypes can fail at draw time.
    separate = matplotlib.__version_info__[:2] < (3, 11) or (
        data.ndim == 2 and artist.get_interpolation_stage() != "rgba"
    )
    if separate and alpha.dtype not in (
        np.uint8,
        np.int8,
        np.uint16,
        np.int16,
        np.float32,
        np.float64,
    ):
        return "unsupported per-pixel alpha dtype for separate alpha sampling"
    return None


def _texel_scale(artist: Any, data: Any) -> float:
    """Minimum display pixels per source texel, as in Matplotlib's auto stage."""
    rows, columns = data.shape[:2]
    left, right, bottom, top = artist.get_extent()
    disp = artist.get_transform().transform(np.array([[left, bottom], [right, top]]))
    return float(min(abs(disp[1, 0] - disp[0, 0]) / columns, abs(disp[1, 1] - disp[0, 1]) / rows))


def _data_stage(artist: Any, data: Any) -> bool:
    if data.ndim != 2:
        return False
    stage: str = artist.get_interpolation_stage()
    if stage in ("auto", "antialiased"):
        return _texel_scale(artist, data) >= 3
    return stage == "data"


def _data_stage_texels(artist: Any, data: Any) -> Any:
    """Match the scalar sampler's input precision without resampling the grid."""
    from matplotlib.colors import NoNorm

    if data.dtype.kind == "f":
        double = data.dtype.itemsize > 4
    else:
        double = not np.ma.getmaskarray(data).all() and (
            float(data.max()) - float(data.min()) > 1e8
        )
    values = data.astype(np.float64 if double else np.float32, copy=False)
    return values.astype(data.dtype) if isinstance(artist.norm, NoNorm) else values


def _rgba_array_alpha(values: Any, alpha: Any) -> Any:
    """Apply array alpha to source texels using _ImageBase._make_image semantics."""
    import matplotlib

    if matplotlib.__version_info__[:2] < (3, 11):
        # Matplotlib 3.10 assigns the replacement channel in the RGB dtype,
        # including the direct float-to-byte cast for uint8 RGB(A).
        result = np.empty((*values.shape[:2], 4), dtype=values.dtype)
        result[..., :3] = values[..., :3]
        result[..., 3] = alpha
        return result if result.dtype == np.uint8 else (result * 255).astype(np.uint8)

    if values.dtype == np.uint8:
        values = np.divide(values, 255, dtype=np.float32)
    if values.shape[2] == 4:
        alpha = values[..., 3] * alpha
    result = np.dstack((values[..., :3], alpha))
    # Nearest sampling preserves each texel. Follow 3.11's premultiplied
    # round trip, including zero RGB at zero opacity and byte rounding.
    opacity = result[..., 3:]
    result[..., :3] *= opacity
    np.divide(result[..., :3], opacity, out=result[..., :3], where=opacity != 0)
    result *= 255
    return result.astype(np.uint8)


def _image(artist: Any, ax: Axes) -> tuple[list[str], dict[str, Any]]:
    from matplotlib.colors import Colormap

    reasons = []
    if artist.get_transform() is not ax.transData:
        reasons.append("image is not in data coordinates")
    interpolation = artist.get_interpolation()
    if interpolation in ("auto", "antialiased"):
        interpolation = _resolved_auto_interpolation(artist)
    bilinear = interpolation == "bilinear"
    hanning = interpolation == "hanning"
    if not (bilinear or hanning) and interpolation not in ("nearest", "none"):
        reasons.append(f"unsupported interpolation: {artist.get_interpolation()}")
        if interpolation != artist.get_interpolation():
            reasons[-1] += f" (resolves to {interpolation})"
    if artist.origin not in ("upper", "lower"):
        reasons.append("unknown origin")
    extent = tuple(float(v) for v in artist.get_extent())
    left, right, bottom, top = extent
    if not np.all(np.isfinite(extent)) or left >= right or bottom == top:
        reasons.append("degenerate, nonfinite or horizontally flipped extent")
    else:
        for name, limits, pixels, corners in (
            ("x", ax.get_xlim(), ax.bbox.width, (left, right)),
            ("y", ax.get_ylim(), ax.bbox.height, (bottom, top)),
        ):
            if float32_projection_error_px(limits, pixels, *corners) > MAX_PROJECTION_ERROR_PX:
                reasons.append(f"{name} extent exceeds float32 precision")

    data = artist.get_array()
    if data is None or data.size == 0:
        return [*reasons, "empty image"], {}
    if max(data.shape[:2]) > MAX_IMAGE_SIDE:
        return [*reasons, f"image side exceeds {MAX_IMAGE_SIDE}"], {}
    alpha = artist.get_alpha()
    array_alpha = alpha is not None and np.ndim(alpha) != 0
    if array_alpha and (reason := image_alpha_refusal(artist)):
        return [*reasons, reason], {}
    if reasons:
        return reasons, {}

    uniform_opacity = False
    if data.ndim == 2:
        if not isinstance(artist.get_cmap(), Colormap):
            return ["unsupported colormap type"], {}
        if artist.norm.vmin is None or artist.norm.vmax is None:
            return ["norm limits are unresolved"], {}  # to_rgba would autoscale the source.
        if array_alpha and not _data_stage(artist, data):
            rgba = _rgba_array_alpha(artist.to_rgba(data), alpha)
        else:
            values = _data_stage_texels(artist, data) if array_alpha else data
            rgba = np.array(artist.to_rgba(values, bytes=True, norm=True), dtype=np.uint8)
            if alpha is not None:
                # A single artist opacity commutes with bilinear filtering of
                # opaque RGBA texels, including Agg's premultiplied sampler.
                # Check before byte scaling can hide differences in the alpha map.
                uniform_opacity = bilinear and not array_alpha and bool(np.all(rgba[..., 3] == 255))
                # The data stage scales the colormap's *byte* alpha via a float32 mask.
                opacity = alpha.astype(np.float32) if array_alpha else alpha
                rgba[..., 3] = (rgba[..., 3].astype(np.float32) * opacity).astype(np.uint8)
    elif data.ndim == 3 and data.shape[2] in (3, 4):
        values = np.ma.getdata(data)
        if np.ma.is_masked(data) or not np.all(np.isfinite(values)):
            return ["masked or nonfinite RGB(A) image"], {}
        if values.dtype == np.uint8:
            unit = None
        elif values.dtype.kind == "f" and values.min() >= 0 and values.max() <= 1:
            unit = values
        else:
            return ["unsupported RGB(A) dtype or range"], {}
        if array_alpha:
            rgba = _rgba_array_alpha(values, alpha)
        else:
            rgba = np.full((*values.shape[:2], 4), 255, dtype=np.uint8)
            rgba[..., : values.shape[2]] = values if unit is None else (unit * 255).astype(np.uint8)
            if alpha is not None:
                # Scalar alpha replaces missing alpha and multiplies an existing channel.
                base: Any = 1.0
                if values.shape[2] == 4:
                    base = values[..., 3] / 255.0 if unit is None else unit[..., 3]
                rgba[..., 3] = (base * alpha * 255).astype(np.uint8)
    else:
        return ["unsupported image shape"], {}
    if bilinear:
        refusal = _bilinear_refusal(artist, data, rgba, uniform_opacity=uniform_opacity)
        if refusal:
            return [refusal], {}
    if hanning:
        refusal = _hanning_refusal(artist, data, rgba)
        if refusal:
            return [refusal], {}
    return [], {
        "image": _frozen(rgba, np.uint8),
        "extent": extent,
        "origin": artist.origin,
        "interpolation": "linear" if bilinear else ("hanning" if hanning else "nearest"),
    }


# Below this many display pixels per texel, the Datoviz Hanning kernel was not measured
# within a few levels of Agg (7.5x downsampling reached 8/255 on edge rows).
MIN_HANNING_PIXELS_PER_TEXEL = 0.25


def _hanning_refusal(artist: Any, data: Any, rgba: Any) -> str | None:
    """Qualify Matplotlib Hanning as GSP-VIS-021 HANNING (opaque, rgba stage).

    'auto'/'antialiased' resolve to Hanning only below 3x upsampling, where the 'auto'
    stage is rgba. An explicit 'hanning' with a data stage (scalar values filtered
    before colour mapping) differs and stays refused, as do translucent texels (Agg
    blends straight alpha) and very strong downsampling.
    """
    if np.any(rgba[..., 3] != 255):
        return "Hanning sampling of translucent images is unsupported"
    if _texel_scale(artist, data) < MIN_HANNING_PIXELS_PER_TEXEL:
        return "Hanning images downsampled more than 4x are unsupported"
    if _data_stage(artist, data):
        return (
            "Hanning interpolation of scalar data before colour mapping "
            "(interpolation_stage 'data') is unsupported"
        )
    return None


def _bilinear_refusal(artist: Any, data: Any, rgba: Any, *, uniform_opacity: bool) -> str | None:
    """Qualify Matplotlib bilinear as GSP LINEAR (rgba-stage, texel-centre, clamped edges).

    When upsampling, Agg's rgba-stage bilinear matches clamped texel-centre bilinear
    sampling of the colour-mapped RGBA texture (within rounding), which is what both
    GSP adapters do for ``ImageInterpolation.LINEAR``. Downsampling (Agg area-filters),
    blending with spatially varying opacity and the ``'data'`` stage for scalar
    images (interpolate values, then colour-map) differ, so they stay refused. The stage
    is resolved like ``matplotlib.image._ImageBase._make_image`` (3.11).
    """
    if not uniform_opacity and np.any(rgba[..., 3] != 255):
        return "bilinear sampling of translucent images is unsupported"
    if _texel_scale(artist, data) < 1:
        return "bilinear images must be upsampled (each texel at least 1 display pixel)"
    if _data_stage(artist, data):
        return (
            "bilinear interpolation of scalar data before colour mapping "
            "(interpolation_stage 'data') is unsupported"
        )
    return None
