"""Static IPython/Jupyter output of native GPU PNG captures for pyplot figures.

Select before creating figures: ``matplotlib.use('module://vispy2.mpl_native_inline')``,
or ``%matplotlib module://vispy2.mpl_native_inline`` in IPython. Figures compile with
the same semantic importer and own one GSP session each, exactly as with
``module://vispy2.mpl_native``. Display reads back one offscreen native frame
through ``capture_png_bytes``; it never opens a native window, never calls
``print_figure`` and never draws an Agg image. Unsupported figures raise the
importer's refusal instead of producing any image. See
docs/matplotlib-native-notebook.md for the contract.

IPython is optional. Importing this module outside a running IPython shell
installs nothing. Inside one, it registers ``pre_execute``/``post_execute``
callbacks and a dispatching ``Figure`` formatter that only claims native
figures; both are removed when another backend is selected.
"""

from __future__ import annotations

import base64
from dataclasses import replace
import math
import struct
import sys
from typing import Any
import weakref

from matplotlib._pylab_helpers import Gcf
from matplotlib.backend_bases import _Backend
from matplotlib.figure import Figure

from .mpl_bridge.semantic import CompiledFigure
from .mpl_native import FigureCanvasNative, FigureManagerNative

__all__ = ["FigureCanvas", "FigureManager", "configure", "flush_figures", "show"]
_BACKEND_NAME = "module://vispy2.mpl_native_inline"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_DEVICE_SCALES = (1, 2)

_close_figures = True
_device_scale = 1
# Figures already displayed during the current cell; cleared when a cell starts/ends.
_displayed: dict[int, Figure] = {}
# Figures whose native display failed; automatic flushes skip them until an
# explicit display (plt.show(), fig.show(), display(fig)) succeeds.
_refused: weakref.WeakSet[Figure] = weakref.WeakSet()
_shell_installed: Any = None


def configure(*, close_figures: bool = True, device_scale: int = 1) -> None:
    """Configure inline display, without opening sessions or selecting pyplot.

    ``close_figures`` closes every figure (and its GSP session) after each cell's
    automatic display, as matplotlib-inline does by default. ``device_scale=2``
    captures twice as many framebuffer pixels per canvas pixel for HiDPI output;
    the PNG metadata keeps the logical size. The scale applies to figures created
    afterwards. Session and path-rendering policy is configured with
    ``vispy2.mpl_native.configure``.
    """
    global _close_figures, _device_scale
    if type(close_figures) is not bool:
        raise TypeError("close_figures must be a bool")
    if type(device_scale) is not int or device_scale not in _DEVICE_SCALES:
        raise ValueError("device_scale must be 1 or 2")
    _close_figures, _device_scale = close_figures, device_scale


class FigureCanvasNativeInline(FigureCanvasNative):
    """Native canvas whose only presentation is an offscreen PNG readback."""

    def __init__(self, figure: Any = None) -> None:
        super().__init__(figure)
        self._device_scale = _device_scale

    def _scaled(self, compiled: CompiledFigure) -> CompiledFigure:
        if self._device_scale == 1:
            return compiled
        size = compiled.scene.canvas_size
        if size is None:
            raise RuntimeError("a device scale requires a compiled canvas size")
        size = size.with_requested_device_scale(float(self._device_scale))
        return replace(compiled, scene=replace(compiled.scene, canvas_size=size))

    def _start(self, compiled: CompiledFigure) -> None:
        super()._start(self._scaled(compiled))

    def _update(self, compiled: CompiledFigure) -> None:
        super()._update(self._scaled(compiled))

    def _show(self) -> None:
        raise RuntimeError(
            "inline native figures never open windows; display them with "
            "plt.show(), figure.show() or IPython's display(figure)"
        )


class FigureManagerNativeInline(FigureManagerNative):
    """Pyplot manager whose ``show`` publishes one native PNG to IPython."""

    def __init__(self, canvas: FigureCanvasNativeInline, num: int | str) -> None:
        super().__init__(canvas, num)
        _install()

    def show(self) -> None:
        _display_figure(self.canvas.figure)

    @classmethod
    def start_main_loop(cls) -> None:
        """Inline figures have no event loop to run."""


FigureCanvasNativeInline.manager_class = FigureManagerNativeInline  # type: ignore[assignment]


def _shell() -> Any:
    # Never import IPython: a running shell has already imported it.
    ipython = sys.modules.get("IPython")
    get_ipython = getattr(ipython, "get_ipython", None)
    return None if get_ipython is None else get_ipython()


def _require_shell() -> Any:
    shell = _shell()
    if shell is None:
        raise RuntimeError(
            "module://vispy2.mpl_native_inline displays figures in a running IPython "
            "or Jupyter session; use module://vispy2.mpl_native for native windows or "
            "figure.canvas.capture_png_bytes() for PNG bytes"
        )
    _install(shell)
    return shell


def _png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != _PNG_SIGNATURE or data[12:16] != b"IHDR":
        raise RuntimeError("native capture did not return a PNG image")
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def _capture(figure: Any) -> tuple[bytes, dict[str, int]]:
    """Return native PNG bytes and their logical-size metadata.

    A figure whose native canvas was closed (for instance by the automatic
    close after the cell that created it) is captured through a temporary
    inline canvas with its own session, closed again before returning.
    """
    canvas = figure.canvas
    if not isinstance(canvas, FigureCanvasNative):
        raise TypeError("only figures with a native canvas have a native PNG")
    if canvas._closed:
        detached = FigureCanvasNativeInline(figure)
        try:
            data = detached.capture_png_bytes()
        finally:
            detached.close()
        canvas = detached
    else:
        data = canvas.capture_png_bytes()
    scale = getattr(canvas, "_device_scale", 1)
    width, height = _png_size(data)
    return data, {"width": math.ceil(width / scale), "height": math.ceil(height / scale)}


def _display_figure(figure: Any) -> None:
    """Explicitly publish one native PNG of ``figure`` (show/fig.show path)."""
    _require_shell()
    try:
        data, size = _capture(figure)
    except Exception:
        _refused.add(figure)
        raise
    from importlib import import_module

    display = import_module("IPython.display").display
    bundle = {"image/png": base64.b64encode(data).decode("ascii"), "text/plain": repr(figure)}
    display(bundle, raw=True, metadata={"image/png": size})
    _mark_displayed(figure)


def _mark_displayed(figure: Any) -> None:
    _displayed[id(figure)] = figure
    _refused.discard(figure)


def _dirty(canvas: FigureCanvasNative) -> bool:
    return canvas._compiled is None or canvas._pending_draw or bool(canvas.figure.stale)


class _NativePNG:
    """``image/png`` Figure formatter: native capture for native figures only."""

    def __init__(self, prior: Any) -> None:
        self.prior = prior

    def __call__(self, figure: Any) -> Any:
        if not isinstance(figure.canvas, FigureCanvasNative):
            return None if self.prior is None else self.prior(figure)
        try:
            data, size = _capture(figure)
        except Exception:
            _refused.add(figure)
            raise
        _mark_displayed(figure)
        return base64.b64encode(data).decode("ascii"), size


class _NativeOnlyPNG:
    """Other Figure formatters (SVG, PDF, JPEG...): never render native figures."""

    def __init__(self, prior: Any) -> None:
        self.prior = prior

    def __call__(self, figure: Any) -> Any:
        if isinstance(figure.canvas, FigureCanvasNative):
            return None
        return self.prior(figure)


def _lookup(formatter: Any) -> Any:
    try:
        return formatter.lookup_by_type(Figure)
    except KeyError:
        return None


def _claim_formatters(shell: Any) -> None:
    """Dispatch Figure formatters so native figures only ever produce native PNGs.

    Formatters registered later (for example by ``%matplotlib`` calling
    IPython's ``select_figure_formats``) become the delegate for other figures.
    """
    for mime, formatter in shell.display_formatter.formatters.items():
        if mime == "text/plain":
            continue
        current = _lookup(formatter)
        if mime == "image/png":
            if not isinstance(current, _NativePNG):
                formatter.for_type(Figure, _NativePNG(current))
        elif current is not None and not isinstance(current, _NativeOnlyPNG):
            formatter.for_type(Figure, _NativeOnlyPNG(current))


def _release_formatters(shell: Any) -> None:
    for formatter in shell.display_formatter.formatters.values():
        current = _lookup(formatter)
        if isinstance(current, (_NativePNG, _NativeOnlyPNG)):
            if current.prior is None:
                formatter.pop(Figure, None)
            else:
                formatter.for_type(Figure, current.prior)


def _selected() -> bool:
    import matplotlib

    return bool(matplotlib.rcParams._get("backend") == _BACKEND_NAME)


def _install(shell: Any = None) -> None:
    """Idempotently connect to the running IPython shell, if any."""
    global _shell_installed
    shell = _shell() if shell is None else shell
    if shell is None:
        return
    if _shell_installed is not shell:
        if _shell_installed is not None:
            _uninstall()
        shell.events.register("pre_execute", _pre_execute)
        shell.events.register("post_execute", _post_execute)
        _shell_installed = shell
    _claim_formatters(shell)


def _uninstall() -> None:
    """Disconnect from IPython and restore the Figure formatters this module wrapped."""
    global _shell_installed
    shell, _shell_installed = _shell_installed, None
    _displayed.clear()
    if shell is None:
        return
    for event, callback in (("pre_execute", _pre_execute), ("post_execute", _post_execute)):
        try:
            shell.events.unregister(event, callback)
        except ValueError:
            pass
    _release_formatters(shell)


def _pre_execute() -> None:
    _displayed.clear()
    if not _selected():
        _uninstall()
    elif _shell_installed is not None:
        _claim_formatters(_shell_installed)


def _post_execute() -> None:
    if not _selected():
        _uninstall()
        return
    try:
        flush_figures()
    finally:
        if _shell_installed is not None:
            _claim_formatters(_shell_installed)


def _native_managers() -> list[FigureManagerNativeInline]:
    return [m for m in Gcf.get_all_fig_managers() if isinstance(m, FigureManagerNativeInline)]


def flush_figures() -> None:
    """Display the cell's new or changed native figures once, then close if configured.

    Called after every IPython cell. Figures already displayed during the cell and
    unchanged since are skipped. With ``close_figures=False``, figures unchanged
    since an earlier cell are skipped too. A refusal is shown as that figure's
    error output and other figures still display.
    """
    shell = _shell()
    try:
        for manager in _native_managers():
            canvas = manager.canvas
            assert isinstance(canvas, FigureCanvasNativeInline)
            figure = canvas.figure
            if canvas._closed or figure in _refused:
                continue
            dirty = _dirty(canvas)
            if not dirty and (id(figure) in _displayed or not _close_figures):
                continue
            try:
                _display_figure(figure)
            except Exception:
                if shell is None:
                    raise
                shell.showtraceback()
    finally:
        _displayed.clear()
        if _close_figures and Gcf.get_all_fig_managers():
            Gcf.destroy_all()


@_Backend.export
class _BackendNativeInline(_Backend):
    FigureCanvas = FigureCanvasNativeInline
    FigureManager = FigureManagerNativeInline
    mainloop = None

    @classmethod
    def show(cls, close: bool | None = None, block: bool | None = None) -> None:
        """Display every native figure once, in pyplot order, then close if configured.

        Every figure is attempted; the first refusal is raised after the others
        were displayed and, with ``close_figures``, after all figures closed.
        """
        del block
        _require_shell()
        close = _close_figures if close is None else close
        errors: list[BaseException] = []
        try:
            for manager in _native_managers():
                try:
                    manager.show()
                except Exception as exc:
                    errors.append(exc)
        finally:
            if close and Gcf.get_all_fig_managers():
                Gcf.destroy_all()
        if errors:
            for other in errors[1:]:
                errors[0].add_note(f"another figure also failed: {other!r}")
            raise errors[0]


show = _BackendNativeInline.show
FigureCanvas = FigureCanvasNativeInline
FigureManager = FigureManagerNativeInline
_install()
