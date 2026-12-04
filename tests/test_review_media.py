from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from tools import review_media as media
from tools.review_cases import get_case


def test_cli_preserves_virtual_environment_executable(tmp_path, monkeypatch):
    executable = tmp_path / "venv-python"
    executable.symlink_to(sys.executable)
    calls = []
    monkeypatch.setattr(media, "prepare", lambda *args: calls.append(args))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "review_media.py",
            "prepare",
            "--python",
            str(executable),
            "--output-dir",
            str(tmp_path / "media"),
        ],
    )
    media.main()
    assert calls[0][0] == executable
    assert calls[0][0] != executable.resolve()


@pytest.mark.parametrize("timeout", (False, True))
def test_failed_capture_preserves_manifest_and_reaps_timed_out_child(
    tmp_path, monkeypatch, timeout
):
    output = tmp_path / "media"
    output.mkdir()
    manifest = output / "manifest.json"
    manifest.write_text('{"previous": true}')
    monkeypatch.setattr(media, "probe", lambda _: {"fingerprint": "test"})
    monkeypatch.setattr(media, "source_inputs", lambda: {"source": "test"})
    monkeypatch.setattr(media, "CASES", (get_case("measurements"),))
    monkeypatch.setattr(media.shutil, "which", lambda _: "available")
    signals = []

    class Process:
        pid = 123456
        calls = 0

        def wait(self, timeout=None):
            self.calls += 1
            if self.calls == 1 and timeout and should_timeout:
                raise subprocess.TimeoutExpired("capture", timeout)
            return 1

        def kill(self):
            signals.append("kill")

    should_timeout = timeout
    monkeypatch.setattr(media.subprocess, "Popen", lambda *a, **k: Process())
    monkeypatch.setattr(media.os, "killpg", lambda *args: signals.append(args))
    with pytest.raises(RuntimeError, match="capture (timed out|failed)"):
        media.prepare(Path(sys.executable), output, 3, 12)
    assert manifest.read_text() == '{"previous": true}'
    assert bool(signals) is should_timeout
    assert list(output.glob("bundles/*/measurements/matplotlib/capture.log"))


def test_child_environment_disables_runtime_overrides(monkeypatch):
    for key in ("PYTHONPATH", "DATOVIZ_LIBRARY", "DVZ_WHEEL_RUNTIME_DIRS", "LD_LIBRARY_PATH"):
        monkeypatch.setenv(key, "unrelated-source")
    monkeypatch.setenv("GSP_DATOVIZ_SOURCE", "unrelated-source")
    environment = media.clean_environment()
    assert environment["GSP_DATOVIZ_SOURCE"] == "none"
    assert environment["MPLBACKEND"] == "Agg"
    assert all(
        key not in environment
        for key in ("PYTHONPATH", "DATOVIZ_LIBRARY", "DVZ_WHEEL_RUNTIME_DIRS", "LD_LIBRARY_PATH")
    )
