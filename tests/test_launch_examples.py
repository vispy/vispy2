"""Exercise the launch scripts as headless commands with installed adapters."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SCENARIOS = (
    "measurements",
    "distribution",
    "scalar_image",
    "linked_grid",
    "geometry3d",
    "retained_points",
)
BACKENDS = os.environ.get("VISPY2_TEST_LAUNCH_BACKENDS", "matplotlib").split(",")


def launch(scenario: str, backend: str, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(EXAMPLES / f"launch_{scenario}.py"),
            "--backend",
            backend,
            "--output",
            str(output),
        ],
        env={**os.environ, "MPLBACKEND": "Agg"},
        text=True,
        capture_output=True,
        timeout=60,
    )


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_launch_png(scenario: str, backend: str, tmp_path: Path) -> None:
    pytest.importorskip(f"gsp_{backend}")
    Image = pytest.importorskip("PIL.Image")
    target = tmp_path / "nested" / f"{scenario}.png"
    process = launch(scenario, backend, target)
    assert process.returncode == 0, process.stdout + process.stderr
    with Image.open(target) as image:
        assert image.size == (800, 600)
        pixels = np.asarray(image.convert("RGB"))
    # Check rendered content as well as file creation.
    assert np.count_nonzero(pixels.max(axis=2) - pixels.min(axis=2) > 40) > 100
    if scenario == "retained_points":
        before = target.with_name(f"{target.stem}-before.png")
        with Image.open(before) as image:
            previous = np.asarray(image.convert("RGB"))
        assert np.count_nonzero(np.any(previous != pixels, axis=2)) > 100


@pytest.mark.parametrize("suffix", ("svg", "pdf"))
def test_launch_matplotlib_vector_output(suffix: str, tmp_path: Path) -> None:
    pytest.importorskip("gsp_matplotlib")
    target = tmp_path / f"measurements.{suffix}"
    process = launch("measurements", "matplotlib", target)
    assert process.returncode == 0, process.stdout + process.stderr
    data = target.read_bytes()
    assert b"<svg" in data if suffix == "svg" else data.startswith(b"%PDF")


def test_launch_rejects_datoviz_vector_output(tmp_path: Path) -> None:
    target = tmp_path / "measurements.svg"
    process = launch("measurements", "datoviz", target)
    assert process.returncode == 2
    assert "datoviz output must use" in process.stderr
    assert not target.exists()
