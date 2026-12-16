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


def copy_python(runtime: Path, target: Path) -> None:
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
    records = json.loads((runtime / "pyodide-lock.json").read_text())["packages"]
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
        cache = runtime / name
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
        for root in (HERE.parents[1], gsp / "packages/gsp-core", gsp / "packages/gsp-datoviz"):
            subprocess.run(["uv", "build", "--wheel", "--out-dir", tmp, str(root)], check=True)
        for wheel in sorted(Path(tmp).glob("*.whl")):
            with zipfile.ZipFile(wheel) as package:
                for name in package.namelist():
                    archive.writestr(name, package.read(name))
        for path in (dvz / "datoviz").rglob("*.py"):
            archive.write(path, path.relative_to(dvz))
        archive.write(HERE / "lab_backend.py", "lab_backend.py")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pyodide", "datoviz", "gsp", "library", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    dest = args.out
    dest.mkdir(parents=True)
    copy_python(args.pyodide, dest / "pyodide")
    bundle(dest, args.datoviz, args.gsp)
    shutil.copyfile(args.library, dest / "libdatoviz.so")
    (dest / "drp2").mkdir()
    for path in (args.datoviz / "web/drp2").glob("*.js"):
        shutil.copy(path, dest / "drp2")
    for name in ("index.html", "style.css", "runtime.js", "worker.js", "editor.js"):
        shutil.copyfile(HERE / name, dest / name)


if __name__ == "__main__":
    main()
