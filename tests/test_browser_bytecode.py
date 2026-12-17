"""Checked startup bytecode for the static browser worker."""

import hashlib
import importlib.util
import io
import json
import platform
import zipfile
from pathlib import Path
from types import ModuleType

import pytest


@pytest.fixture
def compiler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    path = Path(__file__).parents[1] / "examples/browser/precompile.py"
    spec = importlib.util.spec_from_file_location("precompile", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Exercise checked hashes on the test runner's Python too.
    monkeypatch.setattr(module, "PYTHON", platform.python_version())
    runtime = tmp_path / "pyodide"
    runtime.mkdir()
    with zipfile.ZipFile(tmp_path / "packages.zip", "w") as archive:
        archive.writestr("lab_backend.py", "answer = 41")
        archive.writestr("unused.py", "pass")
    wheel = runtime / "demo.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("demo/__init__.py", "pass")
    record = {"file_name": wheel.name, "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}
    lock = {"info": {"python": module.PYTHON}, "packages": {"demo": record}}
    (runtime / "pyodide-lock.json").write_text(json.dumps(lock))
    paths = [None, module.HOME + "lab_backend.py", module.SITE + "demo/__init__.py"]
    (tmp_path / "profile").write_text(json.dumps(paths))
    return module


def test_checked_overlay(tmp_path: Path, compiler: ModuleType) -> None:
    assert compiler.precompile(tmp_path, tmp_path / "profile") == 2
    with zipfile.ZipFile(tmp_path / "packages.zip") as archive:
        assert archive.read("lab_backend.py") == b"answer = 41"
        data = archive.read(compiler.OVERLAY)
    with zipfile.ZipFile(io.BytesIO(data)) as overlay:
        assert len(overlay.namelist()) == 2
        for path in [compiler.HOME + "lab_backend.py", compiler.SITE + "demo/__init__.py"]:
            bytecode = overlay.read(importlib.util.cache_from_source(path[1:]))
            assert bytecode[:8] == importlib.util.MAGIC_NUMBER + (3).to_bytes(4, "little")
        overlay.extractall(tmp_path)
    source = tmp_path / compiler.HOME[1:] / "lab_backend.py"
    source.write_text("answer = 42")
    spec = importlib.util.spec_from_file_location("lab_backend", source)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.answer == 42
    with pytest.raises(ValueError, match="Already compiled"):
        compiler.precompile(tmp_path, tmp_path / "profile")


@pytest.mark.parametrize("error", ["Compiler", "Invalid digest", "No matching"])
def test_failed_build_preserves_source(tmp_path: Path, compiler: ModuleType, error: str) -> None:
    packages = tmp_path / "packages.zip"
    before = packages.read_bytes()
    if error == "Compiler":
        compiler.PYTHON = "0.0.0"
    elif error == "Invalid digest":
        (tmp_path / "pyodide/demo.whl").write_bytes(b"modified")
    else:
        (tmp_path / "profile").write_text("[]")
    with pytest.raises(ValueError, match=error):
        compiler.precompile(tmp_path, tmp_path / "profile")
    assert packages.read_bytes() == before


def test_stdlib_uses_checked_adjacent_zip_bytecode(tmp_path: Path, compiler: ModuleType) -> None:
    profile = tmp_path / "profile"
    profile.write_text(json.dumps([compiler.HOME + "lab_backend.py", compiler.STDLIB + "demo.py"]))
    stdlib = tmp_path / "pyodide/python_stdlib.zip"
    with zipfile.ZipFile(stdlib, "w") as archive:
        archive.writestr("demo.py", "answer = 123")
        archive.writestr("other.py", "pass")
    compiler.precompile(tmp_path, profile)
    with zipfile.ZipFile(stdlib) as archive:
        assert set(archive.namelist()) == {"demo.py", "demo.pyc", "other.py"}
        assert archive.read("demo.pyc")[:8] == importlib.util.MAGIC_NUMBER + (3).to_bytes(
            4, "little"
        )
        assert archive.read("demo.py") == b"answer = 123"
