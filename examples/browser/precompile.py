"""Add checked startup bytecode to a trusted, freshly staged browser engine."""

import argparse
import hashlib
import importlib.util
import json
import platform
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PYTHON = "3.14.2"
STDLIB = "/lib/python314.zip/"
HOME = "/home/pyodide/"
SITE = "/lib/python3.14/site-packages/"
OVERLAY = "startup-bytecode.zip"


def precompile(engine: Path, profile: Path) -> int:
    runtime = engine / "pyodide"
    lock = json.loads((runtime / "pyodide-lock.json").read_text())
    if (
        sys.implementation.name != "cpython"
        or platform.python_version() != PYTHON
        or lock["info"]["python"] != PYTHON
    ):
        raise ValueError(f"Compiler and Pyodide must both use CPython {PYTHON}")
    if sys.pycache_prefix is not None:
        raise ValueError("Unset PYTHONPYCACHEPREFIX before building")
    paths = json.loads(profile.read_text())
    if not isinstance(paths, list):
        raise ValueError("Expected a JSON array of module paths")
    selected = {path for path in paths if isinstance(path, str) and path.endswith(".py")}
    packages = engine / "packages.zip"
    wheels = sorted(runtime.glob("*.whl"))
    hashes = {p["file_name"]: p["sha256"] for p in lock["packages"].values()}
    with tempfile.TemporaryDirectory(dir=engine) as tmp:
        folder = Path(tmp)
        overlay = folder / OVERLAY
        source, cache = folder / "module.py", folder / "module.pyc"
        # CPython loads the standard library from a zip before /home is mounted.
        # zipimport expects adjacent module.pyc entries, not __pycache__ paths.
        stdlib = runtime / "python_stdlib.zip"
        compiled = folder / stdlib.name
        if stdlib.exists() and any(path.startswith(STDLIB) for path in selected):
            with zipfile.ZipFile(stdlib) as inputs, zipfile.ZipFile(compiled, "w") as archive:
                names = set(inputs.namelist())
                for name in sorted(names):
                    data = inputs.read(name)
                    archive.writestr(
                        zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED
                    )
                    if STDLIB + name in selected and name + "c" not in names:
                        source.write_bytes(data)
                        py_compile.compile(
                            str(source),
                            str(cache),
                            STDLIB + name,
                            doraise=True,
                            optimize=0,
                            invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
                        )
                        archive.writestr(
                            zipfile.ZipInfo(name + "c"),
                            cache.read_bytes(),
                            compress_type=zipfile.ZIP_DEFLATED,
                        )
        with zipfile.ZipFile(overlay, "w", zipfile.ZIP_DEFLATED) as out:
            for archive in [packages, *wheels]:
                if archive != packages and hashlib.sha256(
                    archive.read_bytes()
                ).hexdigest() != hashes.get(archive.name):
                    raise ValueError(f"Invalid digest for {archive.name}")
                prefix = HOME if archive == packages else SITE
                with zipfile.ZipFile(archive) as inputs:
                    if OVERLAY in inputs.namelist():
                        raise ValueError("Already compiled. Start from a fresh engine.")
                    for name in sorted(inputs.namelist()):
                        path = prefix + name
                        if (
                            path not in selected
                            or ".." in PurePosixPath(name).parts
                            or name.startswith("/")
                        ):
                            continue
                        source.write_bytes(inputs.read(name))
                        py_compile.compile(
                            str(source),
                            str(cache),
                            path,
                            doraise=True,
                            optimize=0,
                            invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
                        )
                        target = importlib.util.cache_from_source(path[1:], optimization="")
                        if target in out.namelist():
                            raise ValueError(f"Duplicate cache entry {target}")
                        entry = zipfile.ZipInfo(target)
                        out.writestr(entry, cache.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
            count = len(out.filelist)
        if not count:
            raise ValueError("No matching startup modules")
        staged = folder / packages.name
        staged.write_bytes(packages.read_bytes())
        with zipfile.ZipFile(staged, "a") as bundle:
            bundle.writestr(zipfile.ZipInfo(OVERLAY), overlay.read_bytes())
        if compiled.exists():
            compiled.replace(stdlib)
        staged.replace(packages)
        print(f"Compiled {count} modules ({overlay.stat().st_size:,} bytes)")
        return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path)
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    precompile(args.engine, args.profile)
