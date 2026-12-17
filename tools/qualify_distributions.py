"""Build supplied sdists and qualify isolated installs (requires uv on PATH).

All commands have hard timeouts. Results, command logs, rebuilt wheels and PNGs
are retained in --output-dir; install environments and working directories are
created outside the source checkout and removed on completion.
"""

from __future__ import annotations

import argparse
import ast
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

PROJECTS = ("gsp_core", "gsp_matplotlib", "gsp_datoviz", "vispy2")


def artifact(path: Path) -> dict:
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def inputs(directory: Path, runtime: Path) -> dict:
    if not directory.is_dir():
        raise ValueError(f"distribution directory does not exist: {directory}")
    if not runtime.is_file() or runtime.suffix != ".whl" or not runtime.name.startswith("datoviz-"):
        raise ValueError(f"expected an existing Datoviz runtime wheel: {runtime}")
    selected = {}
    for project in PROJECTS:
        selected[project] = {}
        for suffix in (".tar.gz", ".whl"):
            matches = sorted(directory.glob(f"{project}-*{suffix}"))
            if len(matches) != 1:
                raise ValueError(f"expected exactly one {project} {suffix}, found {len(matches)}")
            selected[project][suffix] = matches[0].resolve()
    return selected


def wheel_metadata(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        metadata_names = [
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        ]
        if len(metadata_names) != 1:
            raise ValueError(f"expected one wheel METADATA: {path}")
        metadata = BytesParser().parsebytes(archive.read(metadata_names[0]))
        licenses = [name for name in archive.namelist() if ".dist-info/licenses/" in name]
        if metadata.get("License-Expression") != "BSD-3-Clause" or not licenses:
            raise ValueError(f"missing BSD-3-Clause license metadata/files: {path}")
        for name in licenses:
            if not archive.read(name).strip():
                raise ValueError(f"empty license file: {name}")
        requires = metadata.get_all("Requires-Dist", [])
        forbidden = ("gsp_matplotlib", "gsp_datoviz", "matplotlib", "datoviz")
        if metadata["Name"] == "gsp-core":
            forbidden += ("vispy2", "pydantic", "requests", "httpx")
        if metadata["Name"] in ("gsp-core", "vispy2"):
            for requirement in requires:
                base = requirement.split(";")[0].lower().replace("-", "_")
                if "extra ==" not in requirement and any(
                    base.startswith(item) for item in forbidden
                ):
                    raise ValueError(f"adapter coupling in dependency: {requirement}")
            for name in archive.namelist():
                if not name.endswith(".py"):
                    continue
                tree = ast.parse(archive.read(name), filename=name)
                # The optional bridge consumes Matplotlib artists. Concrete GSP
                # adapters remain forbidden everywhere, including these modules.
                optional_mpl = metadata["Name"] == "vispy2" and (
                    name.startswith("vispy2/mpl_bridge/")
                    or name
                    in {
                        "vispy2/_matplotlib.py",
                        "vispy2/mpl_native.py",
                        "vispy2/mpl_native_inline.py",
                    }
                )
                blocked = set(forbidden)
                if optional_mpl:
                    blocked.remove("matplotlib")
                for node in ast.walk(tree):
                    names = (
                        [alias.name for alias in node.names]
                        if isinstance(node, ast.Import)
                        else [node.module or ""]
                        if isinstance(node, ast.ImportFrom)
                        else []
                    )
                    if any(value.split(".")[0] in blocked for value in names):
                        raise ValueError(f"forbidden import in {name}: {names}")
    return {
        "name": metadata["Name"],
        "version": metadata["Version"],
        "requires_python": metadata["Requires-Python"],
        "requires_dist": requires,
        "license_expression": metadata["License-Expression"],
        "license_files": licenses,
    }


PROBE = r"""
import importlib, importlib.metadata as md, importlib.util, json, pathlib, sys
mode, output = sys.argv[1:]
modules = ['gsp', 'vispy2']
packages = ['gsp-core', 'vispy2']
backends = [] if mode == 'producer' else ['matplotlib', 'datoviz'] if mode == 'combined' else [mode]
for backend in ('matplotlib', 'datoviz'):
    if backend in backends:
        modules += ['gsp_' + backend, backend]
        packages += ['gsp-' + backend, backend]
    else:
        for name in ('gsp_' + backend, backend):
            assert importlib.util.find_spec(name) is None, name
result = {'prefix': sys.prefix, 'imports': {}, 'versions': {}, 'pngs': []}
for name in modules:
    module = importlib.import_module(name)
    if name == 'vispy2':
        for optional in ('matplotlib', 'datoviz', 'gsp_matplotlib', 'gsp_datoviz'):
            assert optional not in sys.modules, f'eager import of {optional}'
    path = pathlib.Path(module.__file__).resolve()
    assert path.is_relative_to(pathlib.Path(sys.prefix).resolve()), (name, str(path))
    result['imports'][name] = str(path)
result['versions'] = {name: md.version(name) for name in packages}
import vispy2 as vp
from gsp.protocol import CanvasSize
fig, ax = vp.subplots(canvas_size=CanvasSize.pixel_exact(320, 240))
ax.scatter([0.0, 0.5, 1.0], [0.0, 1.0, 0.0], color=[230, 60, 30, 255])
assert fig.to_scene().visuals
if 'datoviz' in backends:
    import datoviz._ctypes as ct
    library = pathlib.Path(ct.dvz._name).resolve()
    assert library.is_relative_to(pathlib.Path(sys.prefix).resolve()), library
    with vp.open_session('datoviz') as native:
        caps = native.capabilities
        key = 'view3d.navigation.orbit_pan_zoom.v1'
        assert caps.supports_view3d_capability(key), caps.metadata
        assert caps.supports_navigation_capability(key), caps.metadata
        result['native'] = dict(library=str(library), snapshot=caps.snapshot_id,
                                navigation=list(caps.navigation_capabilities),
                                view3d=list(caps.view3d_capabilities))
    # More labels than separate native text objects can hold. This exercises
    # actual batching, including the installed binding's DvzTextItem layout.
    labels, panel = vp.subplots(canvas_size=CanvasSize.pixel_exact(640, 480))
    panel.text([i % 12 for i in range(144)], [i // 12 for i in range(144)],
               [str(i) for i in range(144)])
    panel.set_xlim(-1, 12)
    panel.set_ylim(-1, 12)
    target = pathlib.Path(output) / (mode + '-labels.png')
    labels.savefig(target, backend='datoviz')
    assert target.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
    result['pngs'].append(str(target))
if mode == 'datoviz':
    # Exercise default session selection and display without entering an unbounded GUI loop.
    from unittest.mock import patch
    with vp.open_session('datoviz') as native:
        with patch.object(type(native), 'run', autospec=True) as loop:
            fig.show()
            loop.assert_called_once()
    result['default_display'] = True
if backends:
    for backend in backends:
        target = pathlib.Path(output) / (mode + '-' + backend + '.png')
        with vp.open_session(backend, require={'output.file'}) as session:
            session.render(fig.to_scene(), target=target)
        assert target.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
        if mode == 'datoviz':
            # The standalone native installation does not depend on Pillow.
            import struct
            assert struct.unpack_from('>II', target.read_bytes(), 16) == (320, 240)
            result['pngs'].append(str(target))
            continue
        from PIL import Image
        with Image.open(target) as image:
            image.load()
            assert image.size == (320, 240), image.size
            assert any(low != high for low, high in image.convert('RGB').getextrema())
        result['pngs'].append(str(target))
print(json.dumps(result))
"""


def run(command: list[str], cwd: Path, log: Path, records: list, timeout: int = 300) -> str:
    started = time.monotonic()
    record = {"command": command, "cwd": str(cwd), "log": str(log), "timeout_seconds": timeout}
    records.append(record)
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "MATPLOTLIBRC")
        and not key.startswith(("GSP_", "VISPY2_", "DATOVIZ_", "DVZ_"))
    }
    record["removed_overrides"] = sorted(os.environ.keys() - env.keys())
    env["MPLBACKEND"] = "Agg"
    with log.open("w") as stream:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            record["returncode"] = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            record["timed_out"] = True
            raise RuntimeError(f"command timed out after {timeout}s; see {log}") from None
        finally:
            record["elapsed_seconds"] = round(time.monotonic() - started, 3)
    if record["returncode"]:
        raise RuntimeError(f"command failed ({record['returncode']}); see {log}")
    return log.read_text()


def qualify(directory: Path, runtime: Path, output: Path, python: str) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {"status": "failed", "commands": [], "inputs": {}, "builds": {}, "installs": {}}
    try:
        selected = inputs(directory.resolve(), runtime.resolve())
        uv = shutil.which("uv")
        if uv is None:
            raise ValueError("uv is required on PATH")
        wheels = output / "rebuilt-wheels"
        if wheels.exists() and any(wheels.iterdir()):
            raise ValueError(f"rebuilt wheel directory must be empty: {wheels}")
        wheels.mkdir(exist_ok=True)
        report["runtime"] = artifact(runtime)
        report["qualifier"] = artifact(Path(__file__))
        with tempfile.TemporaryDirectory(prefix="sdist-qualification-") as temporary:
            work = Path(temporary)
            report["toolchain"] = run(
                [uv, "--version"], work, output / "uv.log", report["commands"]
            ).strip()
            report["python"] = run(
                [python, "-I", "-c", "import sys; print(sys.version); print(sys.executable)"],
                work,
                output / "python.log",
                report["commands"],
            ).strip()
            built = {}
            for project, files in selected.items():
                report["inputs"][project] = {
                    suffix: artifact(path) for suffix, path in files.items()
                }
                build_work = work / project
                build_work.mkdir()
                run(
                    [
                        uv,
                        "build",
                        "--wheel",
                        "--python",
                        python,
                        "--out-dir",
                        str(wheels),
                        str(files[".tar.gz"]),
                    ],
                    build_work,
                    output / f"build-{project}.log",
                    report["commands"],
                )
                matches = list(wheels.glob(f"{project}-*.whl"))
                if len(matches) != 1:
                    raise ValueError(f"expected one rebuilt wheel for {project}")
                built[project] = matches[0]
                metadata = wheel_metadata(matches[0])
                if metadata != wheel_metadata(files[".whl"]):
                    raise ValueError(f"rebuilt/supplied wheel metadata mismatch: {project}")
                report["builds"][project] = {
                    **artifact(matches[0]),
                    "metadata": metadata,
                    "source_sha256": artifact(files[".tar.gz"])["sha256"],
                }
            for mode in ("producer", "matplotlib", "datoviz", "combined"):
                environment = work / f"venv-{mode}"
                run(
                    [uv, "venv", "--python", python, str(environment)],
                    work,
                    output / f"venv-{mode}.log",
                    report["commands"],
                )
                interpreter = str(environment / "bin/python")
                packages = [built["gsp_core"], built["vispy2"]]
                if mode in ("matplotlib", "combined"):
                    packages.append(built["gsp_matplotlib"])
                if mode in ("datoviz", "combined"):
                    packages += [built["gsp_datoviz"], runtime.resolve()]
                run(
                    [uv, "pip", "install", "--python", interpreter, *map(str, packages)],
                    work,
                    output / f"install-{mode}.log",
                    report["commands"],
                )
                run(
                    [uv, "pip", "check", "--python", interpreter],
                    work,
                    output / f"check-{mode}.log",
                    report["commands"],
                )
                result = run(
                    [interpreter, "-I", "-c", PROBE, mode, str(output)],
                    work,
                    output / f"probe-{mode}.log",
                    report["commands"],
                    timeout=120,
                )
                report["installs"][mode] = json.loads(result.strip().splitlines()[-1])
                report["installs"][mode]["artifacts"] = [
                    artifact(Path(path)) for path in report["installs"][mode]["pngs"]
                ]
                run(
                    [uv, "pip", "freeze", "--python", interpreter],
                    work,
                    output / f"freeze-{mode}.log",
                    report["commands"],
                )
        report["status"] = "passed"
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distributions-dir", type=Path, required=True)
    parser.add_argument("--datoviz-runtime-wheel", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--python", default=sys.executable)
    args = parser.parse_args()
    report = qualify(
        args.distributions_dir, args.datoviz_runtime_wheel, args.output_dir, args.python
    )
    print(
        json.dumps(
            {
                "status": report["status"],
                "error": report.get("error"),
                "report": str(args.output_dir.resolve() / "results.json"),
            }
        )
    )
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
