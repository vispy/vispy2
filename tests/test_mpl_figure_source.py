import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from vispy2.mpl_bridge._figure_source import _Authority, _Source


@pytest.fixture(scope="module")
def auth():
    return _Authority()


def fresh(auth):
    f = Figure(figsize=(4.8, 2.4), dpi=100)
    FigureCanvasAgg(f)
    return f, _Source(auth, f)


@pytest.mark.parametrize("role", ["left", "center", "right"])
def test_text(auth, role):
    f, s = fresh(auth)
    f.text(0.5, 0.4, "−12 gy", ha=role)
    x = s.extract(0)
    f.canvas.draw()
    s.verify(x)


@pytest.mark.parametrize("channels", [1, 3, 4])
@pytest.mark.parametrize("origin", ["upper", "lower"])
@pytest.mark.parametrize("alpha", [None, 0.0, 0.5, 0.8])
def test_image(auth, channels, origin, alpha):
    f, s = fresh(auth)
    data = np.arange(360).reshape(18, 20)
    if channels > 1:
        data = np.stack([data.astype("uint8")] * channels, axis=-1)
    artist = f.figimage(data, xo=42, yo=70, origin=origin, alpha=alpha)
    x = s.extract(0)
    f.canvas.draw()
    pixels, left, t, _ = artist.make_image(f.canvas.get_renderer())
    assert np.array_equal(
        x.program.program.items[0].rgba8, pixels if origin == "lower" else pixels[::-1]
    )
    s.verify(x)


def test_reorder(auth):
    f, s = fresh(auth)
    a = f.text(0.3, 0.3, "one")
    f.text(0.6, 0.6, "two")
    first = s.extract(0)
    f.texts.reverse()
    with pytest.raises(ValueError):
        s.verify(first)
    assert s.extract(1).witness["order"] == ["item:1", "item:0"]
    a.remove()
    f.text(0.6, 0.6, "three")
    assert s.extract(2).witness["order"] == ["item:1", "item:2"]


@pytest.mark.parametrize(
    "case",
    [
        "visibility",
        "image_getter",
        "alpha",
        "file",
        "rotation",
        "clip",
        "mask",
        "nonfinite",
        "cmap",
        "range",
        "layout",
        "effect",
        "hook",
        "patch",
        "child",
        "adjusted",
    ],
)
def test_negative(auth, case, monkeypatch):
    f, s = fresh(auth)

    def trap(*a, **kw):
        raise AssertionError("unapproved getter")

    if case in ("mask", "nonfinite", "cmap", "range", "image_getter"):
        artist = f.figimage(np.arange(20, dtype=np.float32).reshape(4, 5))
        if case == "mask":
            artist._A.mask = np.ones((4, 5), bool)
        elif case == "nonfinite":
            artist._A[1, 2] = np.nan
        elif case == "cmap":
            artist.set_cmap("plasma")
        elif case == "range":
            artist.set_clim(vmin=0, vmax=40)
        else:
            artist.get_alpha = trap
    else:
        artist = f.text(0.5, 0.4, "probe")
        if case == "visibility":
            artist.set_visible(False)
        elif case == "alpha":
            artist.set_alpha(0.5)
        elif case == "file":
            artist.set_fontfamily("monospace")
        elif case == "rotation":
            artist.set_rotation(40)
        elif case == "clip":
            artist.set_clip_box(f.bbox)
        elif case == "layout":
            f.set_layout_engine("constrained")
        elif case == "effect":
            artist.set_wrap(True)
        elif case == "hook":
            artist.get_fontsize = trap
        elif case == "patch":
            f.patch.set_height(0.95)
        elif case == "child":
            f.add_subplot()
        elif case == "adjusted":
            monkeypatch.setattr(type(artist), "get_position", trap)
    with pytest.raises((TypeError, ValueError)):
        s.extract(0)


@pytest.mark.parametrize(
    "bad",
    [
        "draw",
        "image_shadow",
        "lut",
        "family",
        "scalar",
        "color",
        "asset",
        "extraneous",
        "device",
        "alpha",
        "offset",
    ],
)
def test_storage_and_callback_rejection(auth, bad):
    class Trap:
        def __array__(self, *args, **kwargs):
            raise AssertionError

        def __eq__(self, value):
            raise AssertionError

        def __iter__(self):
            raise AssertionError

        def __float__(self):
            raise AssertionError

    f, s = fresh(auth)
    if bad in ("family", "color", "asset"):
        b = f.text(0.2, 0.3, "probe")
        if bad == "family":
            b._fontproperties._family = (Trap(),)
        elif bad == "color":
            b._color = Trap()
        elif bad == "asset":
            b._fontproperties.set_file("missing.ttf")
    else:
        a = f.figimage(np.arange(20).reshape(4, 5))
        if bad == "draw":
            f.canvas.mpl_connect("draw_event", lambda event: None)
        elif bad == "image_shadow":
            a._get_scalar_alpha = lambda: 0
        elif bad == "lut":
            a.cmap.colors = [Trap()] * 256
        elif bad == "scalar":
            a.norm._vmin = Trap()
        elif bad == "extraneous":
            f.figbbox = f.bbox_inches
        elif bad == "device":
            f.canvas._device_pixel_ratio = 2
        elif bad == "alpha":
            a._alpha = np.array([0])
        else:
            a.ox = 0.1
    with pytest.raises(ValueError):
        s.extract(0)


@pytest.mark.parametrize("mode", ["xtick", "ytick"])
def test_tick_specific_rotation_refused(auth, mode):
    figure, source = fresh(auth)
    figure.text(0.3, 0.4, "painted", rotation_mode=mode)
    with pytest.raises(ValueError):
        source.extract(0)
