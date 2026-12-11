"""Child-process harness for one unchanged upstream gallery script.

Run as ``python -I harness.py SPEC.json`` with the candidate interpreter. This
file is standalone: it imports nothing from the repository.

Declared harness behaviour (the only differences from ``python example.py``):
- the backend is selected before the script runs (Agg, the native VisPy2
  backend, or QtAgg/native for user-launched interactive review);
- ``pyplot.show`` is a capture boundary emulating a blocking show: every open
  figure is captured, then closed as if its window had been dismissed; figures
  still open when the script ends are captured at the ``end`` boundary; a figure
  the script closes itself is captured just before it is destroyed;
- ``Figure.show`` (a non-blocking show) does nothing, as on Agg, so both
  backends capture the figure at the next boundary instead of opening a window;
- the script runs in a fresh ``__main__`` namespace inside a temporary working
  directory, with an audit hook that refuses process spawning, network access
  and file writes/removals outside the declared writable roots;
- the global random state is set to one recorded seed immediately before the
  script runs (after backend selection, so setup consumes no draws): the
  standard library ``random`` module and NumPy's legacy global generator
  (``np.random.rand``/``seed``/...). Scripts that seed explicitly keep their own
  seed. Not controlled: unseeded ``np.random.default_rng()``/``Generator``,
  ``os.urandom``/``secrets`` and other libraries' generators. The state hash of
  both generators just before the script runs is recorded in the result.
No artist, style, geometry, legend or data is altered.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import sys
import traceback
from pathlib import Path
from typing import Any

AGG = "agg"
NATIVE = "native"
INTERACTIVE_REFERENCE = "interactive-reference"
INTERACTIVE_NATIVE = "interactive-native"
MODES = (AGG, NATIVE, INTERACTIVE_REFERENCE, INTERACTIVE_NATIVE)
NATIVE_CAPTURE_METHOD = "gsp_session_capture"
FIRST_PARTY = {"numpy", "matplotlib", "mpl_toolkits", "vispy2", "gsp", "gsp_datoviz", "datoviz"}


class HarnessViolation(PermissionError):
    """A gallery script attempted an action outside the declared sandbox."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def runtime_probe() -> dict[str, Any]:
    """Exact installed product bytes, including the native library."""
    packages = {}
    for project in (
        "gsp-core",
        "gsp-matplotlib",
        "gsp-datoviz",
        "vispy2",
        "datoviz",
        "matplotlib",
        "numpy",
        "pillow",
    ):
        try:
            distribution = importlib.metadata.distribution(project)
        except importlib.metadata.PackageNotFoundError:
            packages[project] = None
            continue
        digest = hashlib.sha256()
        for item in sorted(distribution.files or (), key=str):
            path = Path(str(distribution.locate_file(item)))
            if path.is_file() and path.suffix in {".py", ".so", ".typed"}:
                digest.update(str(item).encode() + b"\0" + sha256(path.read_bytes()).encode())
        packages[project] = {"version": distribution.version, "payload_sha256": digest.hexdigest()}
    native = None
    try:
        import datoviz._ctypes as ct

        library = Path(ct.dvz._name).resolve()
        native = {"library": library.name, "sha256": sha256(library.read_bytes())}
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        native = {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "executable": sys.executable,
        "packages": packages,
        "native_library": native,
    }


def install_sandbox(writable: list[Path]) -> None:
    roots = [str(p.resolve()) for p in writable]

    def allowed(path: object) -> bool:
        if isinstance(path, int):
            return True
        try:
            resolved = os.path.realpath(os.fsdecode(path))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False
        return resolved == os.devnull or any(
            resolved == r or resolved.startswith(r + os.sep) for r in roots
        )

    blocked_events = {
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.posix_spawn",
        "os.spawn",
        "os.fork",
        "os.forkpty",
        "pty.spawn",
        "socket.connect",
        "socket.bind",
        "socket.getaddrinfo",
        "socket.sendto",
        "urllib.Request",
        "webbrowser.open",
    }

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event in blocked_events:
            raise HarnessViolation(f"sandbox refused {event}")
        if event == "open" and len(args) >= 2:
            path, mode = args[0], args[1]
            flags = args[2] if len(args) > 2 else 0
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
            )
            if writing and not allowed(path):
                raise HarnessViolation(f"sandbox refused write outside work dirs: {path!r}")
        elif event in {"os.remove", "os.rename", "os.rmdir", "shutil.rmtree", "os.mkdir"}:
            if args and not allowed(args[0]):
                raise HarnessViolation(f"sandbox refused {event} outside work dirs: {args[0]!r}")

    sys.addaudithook(hook)


def semantic_summary(figure: Any) -> dict[str, Any]:
    """Backend-independent scientific content of a captured figure."""
    axes = []
    for ax in figure.axes:
        legend = ax.get_legend()
        axes.append(
            {
                "title": ax.get_title(),
                "xlabel": ax.get_xlabel(),
                "ylabel": ax.get_ylabel(),
                "xlim": [round(float(v), 6) for v in ax.get_xlim()],
                "ylim": [round(float(v), 6) for v in ax.get_ylim()],
                "lines": len(ax.lines),
                "collections": len(ax.collections),
                "patches": len(ax.patches),
                "images": len(ax.images),
                "texts": len(ax.texts),
                "legend_entries": len(legend.get_texts()) if legend is not None else 0,
                "xticklabels": [t.get_text() for t in ax.get_xticklabels()],
                "yticklabels": [t.get_text() for t in ax.get_yticklabels()],
            }
        )
    width, height = figure.get_size_inches()
    return {
        "size_inches": [round(float(width), 4), round(float(height), 4)],
        "dpi": float(figure.dpi),
        "suptitle": figure._suptitle.get_text() if figure._suptitle is not None else "",
        "axes": axes,
    }


class Capture:
    def __init__(self, mode: str, out: Path) -> None:
        self.mode, self.out = mode, out
        self.order: dict[int, int] = {}
        # Strong references keep id() unique: a freed figure's id can be reused by the
        # next one, which would merge two output figures into one index.
        self.seen: list[Any] = []
        self.figures: dict[int, dict[str, Any]] = {}
        self.boundary_seq = 0
        self.closing = False

    def register(self, manager: Any) -> None:
        key = id(manager.canvas.figure)
        if key not in self.order:
            self.order[key] = len(self.order)
            self.seen.append(manager.canvas.figure)

    def capture(self, figure: Any, boundary: str) -> None:
        key = id(figure)
        if key not in self.order:
            self.order[key] = len(self.order)
            self.seen.append(figure)
        index = self.order[key]
        record: dict[str, Any] = {
            "index": index,
            "boundary": boundary,
            "boundary_seq": self.boundary_seq,
            "screenshot": None,
            "capture_method": None,
            "native_render_verified": False,
            "status": "failed",
            "diagnostic": None,
            "diagnostics": [],
        }
        try:
            record["semantic"] = semantic_summary(figure)
        except Exception as exc:  # noqa: BLE001
            record["semantic"] = {"error": f"{type(exc).__name__}: {exc}"}
        name = f"figure-{index:02d}.png"
        try:
            if self.mode == AGG:
                figure.savefig(self.out / name, format="png")
                record.update(capture_method="agg_savefig", status="passed")
            else:
                self._capture_native(figure, record, name)
        except Exception as exc:  # noqa: BLE001
            record["status"] = classify(exc)
            record["diagnostic"] = f"{type(exc).__name__}: {exc}"
            record["traceback"] = traceback.format_exc()
        if (self.out / name).is_file():
            record["screenshot"] = name
        self.figures[index] = record

    def _capture_native(self, figure: Any, record: dict[str, Any], name: str) -> None:
        canvas = figure.canvas
        if type(canvas).__module__ != "vispy2.mpl_native":
            raise RuntimeError(f"figure canvas is {type(canvas).__module__}, not native")
        png = canvas.capture_png_bytes()  # completed adapter-native offscreen frame
        session = canvas._session
        backend = getattr(session, "backend_name", None)
        if backend != "datoviz":
            raise RuntimeError(f"native capture came from backend {backend!r}")
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("native capture did not return PNG bytes")
        (self.out / name).write_bytes(png)
        record["diagnostics"] = list(canvas.diagnostics)
        record["compile_count"] = canvas.compile_count
        record.update(
            capture_method=NATIVE_CAPTURE_METHOD,
            native_render_verified=True,
            status="passed",
            session_type=f"{type(session).__module__}.{type(session).__qualname__}",
        )

    def boundary(self, name: str) -> None:
        from matplotlib._pylab_helpers import Gcf

        self.boundary_seq += 1
        managers = sorted(
            Gcf.get_all_fig_managers(), key=lambda m: self.order.get(id(m.canvas.figure), 1 << 30)
        )
        for manager in managers:
            self.capture(manager.canvas.figure, name)
        self.closing = True
        try:
            for manager in managers:
                Gcf.destroy(manager)
        finally:
            self.closing = False


def _is_coded_adapter_refusal(exc: BaseException) -> bool:
    """A GSP adapter refusal carrying a stable ``GSP_*`` diagnostic code.

    For example ``GSP_VIEW2D_UNSUPPORTED_SCALE`` when the runtime does not realize a log
    view. Uncoded adapter errors (such as a native allocation failure) stay "failed".
    """
    module = type(exc).__module__
    return (
        module.split(".")[0] == "gsp_datoviz"
        and type(exc).__name__.endswith("Unsupported")
        and str(exc).startswith("GSP_")
    )


def classify(exc: BaseException) -> str:
    if isinstance(exc, HarnessViolation):
        return "failed"
    if isinstance(exc, ImportError):
        root = (getattr(exc, "name", None) or "").split(".")[0]
        if root and root not in FIRST_PARTY:
            return "dependency_missing"
    module = type(exc).__module__
    if type(exc).__name__ == "SemanticImportError" or module.startswith("vispy2"):
        return "unsupported"
    if isinstance(exc, NotImplementedError):
        return "unsupported"
    if _is_coded_adapter_refusal(exc):
        return "unsupported"
    return "failed"


RANDOM_SEED = 19680801


def seed_random_state(seed: int = RANDOM_SEED) -> dict[str, Any]:
    """Seed the generators a gallery script implicitly uses; return what was set."""
    import random

    random.seed(seed)
    state = hashlib.sha256(repr(random.getstate()).encode())
    record: dict[str, Any] = {"seed": seed, "stdlib_random": True, "numpy_legacy_global": False}
    try:
        import numpy
    except ImportError:
        numpy = None
    if numpy is not None:
        numpy.random.seed(seed)
        kind, keys, pos, has_gauss, cached = numpy.random.get_state()
        state.update(f"{kind}|{pos}|{has_gauss}|{cached}".encode() + keys.tobytes())
        record["numpy_legacy_global"] = True
    record["state_sha256"] = state.hexdigest()
    record["not_controlled"] = (
        "unseeded numpy.random.default_rng()/Generator, os.urandom/secrets and other "
        "libraries' generators"
    )
    return record


def run(spec: dict[str, Any]) -> dict[str, Any]:
    mode = spec["mode"]
    if mode not in MODES:
        raise SystemExit(f"unknown mode {mode!r}")
    source_path = Path(spec["source"])
    out = Path(spec["out_dir"])
    work = Path(spec["work_dir"])
    data = source_path.read_bytes()
    result: dict[str, Any] = {"mode": mode, "source_sha256": sha256(data), "figures": []}
    if result["source_sha256"] != spec["expected_sha256"]:
        result.update(status="source_changed", diagnostic="source bytes differ from the manifest")
        return result

    import matplotlib

    if mode == AGG:
        matplotlib.use("Agg")
    elif mode == INTERACTIVE_REFERENCE:
        matplotlib.use("QtAgg")
    else:
        import vispy2

        vispy2.use_matplotlib_backend()
    import matplotlib.pyplot as plt
    from matplotlib._pylab_helpers import Gcf

    capture = Capture(mode, out)
    interactive = mode in (INTERACTIVE_REFERENCE, INTERACTIVE_NATIVE)
    if not interactive:
        original_new = Gcf._set_new_active_manager.__func__
        original_destroy = Gcf.destroy.__func__

        def set_new(cls: Any, manager: Any) -> None:
            original_new(cls, manager)
            capture.register(manager)

        def destroy(cls: Any, num: Any) -> None:
            manager = num if hasattr(num, "canvas") else cls.figs.get(num)
            if manager is not None and not capture.closing:
                capture.capture(manager.canvas.figure, "closed_by_script")
            original_destroy(cls, num)

        Gcf._set_new_active_manager = classmethod(set_new)
        Gcf.destroy = classmethod(destroy)
        plt.show = lambda *a, **k: capture.boundary("show")  # type: ignore[assignment]
        from matplotlib.figure import Figure

        Figure.show = lambda self, *a, **k: None  # type: ignore[method-assign]

    install_sandbox([work, out, Path(os.environ["MPLCONFIGDIR"])])
    os.chdir(work)
    if spec.get("helpers"):
        # Declared, hash-checked sibling helper modules (see runner): importable as
        # in the gallery build, which runs each example from its own directory.
        sys.path.insert(0, str(work))
    namespace = {"__name__": "__main__", "__file__": source_path.name, "__builtins__": __builtins__}
    # Last step before the script: the same recorded state in every mode.
    result["random_state"] = seed_random_state()
    try:
        exec(compile(data, source_path.name, "exec"), namespace)  # noqa: S102
        if not interactive:
            capture.boundary("end")
        result["status"] = "completed"
    except BaseException as exc:  # noqa: BLE001 - recorded and classified
        result["status"] = classify(exc)
        result["diagnostic"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()
        result["sandbox_violation"] = isinstance(exc, HarnessViolation)
        if not interactive:
            try:
                capture.boundary("after_error")
            except Exception as late:  # noqa: BLE001
                result["after_error_capture"] = f"{type(late).__name__}: {late}"
    result["figures"] = [capture.figures[i] for i in sorted(capture.figures)]
    result["figures_registered"] = len(capture.order)
    return result


def main() -> None:
    if sys.argv[1:] == ["probe"]:
        print(json.dumps(runtime_probe(), sort_keys=True))
        return
    spec = json.loads(Path(sys.argv[1]).read_text())
    result = run(spec)
    Path(spec["out_dir"], "result.json").write_text(json.dumps(result, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
