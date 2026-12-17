"""Assemble a local static browser lab from sibling checkouts and a Pyodide distribution."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = "314.0.8"


def copy_python(runtime: Path, target: Path, wheel: Path | None = None) -> None:
    target.mkdir()
    if json.loads((runtime / "package.json").read_text())["version"] != VERSION:
        raise ValueError(f"Install pyodide@{VERSION}")
    for name in (
        "pyodide.mjs",
        "pyodide.asm.mjs",
        "pyodide.asm.wasm",
        "python_stdlib.zip",
        "pyodide-lock.json",
    ):
        shutil.copyfile(runtime / name, target / name)
    lock = json.loads((runtime / "pyodide-lock.json").read_text())
    records = lock["packages"]
    if wheel:
        expected = "matplotlib-3.11.2-cp314-cp314-pyemscripten_2026_0_wasm32.whl"
        if wheel.name != expected:
            raise ValueError(f"Expected {expected}")
        records["matplotlib"].update(
            file_name=wheel.name,
            version="3.11.2",
            sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
        )
        (target / "pyodide-lock.json").write_text(json.dumps(lock))
    todo = ["matplotlib", "numpy", "platformdirs", "requests"]
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        info = records[key]
        todo.extend(info["depends"])
        name = info["file_name"]
        cache = wheel if wheel and key == "matplotlib" else runtime / name
        if not cache.exists():
            url = f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/{name}"
            with urllib.request.urlopen(url, timeout=90) as response:
                data = response.read()
        else:
            data = cache.read_bytes()
        if hashlib.sha256(data).hexdigest() != info["sha256"]:
            raise ValueError(f"Invalid digest for {name}")
        (target / name).write_bytes(data)


def bundle(dest: Path, dvz: Path, gsp: Path) -> None:
    with (
        tempfile.TemporaryDirectory() as tmp,
        zipfile.ZipFile(dest / "packages.zip", "w", zipfile.ZIP_DEFLATED) as archive,
    ):
        # Keep identical inputs cacheable across rebuilds, regardless of checkout mtimes.
        def add(name: str, data: bytes) -> None:
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)

        for root in (HERE.parents[1], gsp / "packages/gsp-core", gsp / "packages/gsp-datoviz"):
            subprocess.run(["uv", "build", "--wheel", "--out-dir", tmp, str(root)], check=True)
        for wheel in sorted(Path(tmp).glob("*.whl")):
            with zipfile.ZipFile(wheel) as package:
                for name in sorted(package.namelist()):
                    add(name, package.read(name))
        for path in sorted((dvz / "datoviz").rglob("*.py")):
            add(path.relative_to(dvz).as_posix(), path.read_bytes())
        for module in ("lab_backend.py", "lab_pyplot.py"):
            add(module, (HERE / module).read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pyodide", "datoviz", "gsp", "library", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--matplotlib-wheel", type=Path)
    parser.add_argument("--bytecode-profile", type=Path, help="JSON list of startup module paths")
    args = parser.parse_args()
    dest = args.out
    dest.mkdir(parents=True)
    copy_python(args.pyodide, dest / "pyodide", args.matplotlib_wheel)
    bundle(dest, args.datoviz, args.gsp)
    if args.bytecode_profile:
        from precompile import precompile

        precompile(dest, args.bytecode_profile)
    shutil.copyfile(args.library, dest / "libdatoviz.so")
    (dest / "drp2").mkdir()
    for path in (args.datoviz / "web/drp2").glob("*.js"):
        shutil.copy(path, dest / "drp2")
    for name in (
        "index.html",
        "style.css",
        "runtime.js",
        "motion.js",
        "worker.js",
        "editor.js",
        "templates.json",
    ):
        shutil.copyfile(HERE / name, dest / name)


if __name__ == "__main__":
    main()
