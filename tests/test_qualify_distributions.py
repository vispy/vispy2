"""Failure paths of the unattended source-distribution qualification tool."""

from pathlib import Path
import runpy
import sys
import zipfile

import pytest

TOOL = runpy.run_path(str(Path(__file__).parents[1] / "tools/qualify_distributions.py"))


def test_inputs_requires_one_archive_and_wheel_per_distribution(tmp_path):
    runtime = tmp_path / "datoviz-0.4.0rc3-test.whl"
    runtime.touch()
    for project in TOOL["PROJECTS"]:
        for suffix in (".tar.gz", ".whl"):
            version = "2.0.0a1" if project == "vispy2" else "1.0.0a1"
            (tmp_path / f"{project}-{version}{suffix}").touch()
    selected = TOOL["inputs"](tmp_path, runtime)
    assert set(selected) == set(TOOL["PROJECTS"])
    assert all(path.is_absolute() for files in selected.values() for path in files.values())
    (tmp_path / "gsp_core-1.0.0a2.tar.gz").touch()
    with pytest.raises(ValueError, match="exactly one gsp_core .tar.gz, found 2"):
        TOOL["inputs"](tmp_path, runtime)


def test_inputs_reject_missing_runtime_before_build(tmp_path):
    with pytest.raises(ValueError, match="Datoviz runtime wheel"):
        TOOL["inputs"](tmp_path, tmp_path / "missing.whl")


def test_failure_report_written_without_invoking_installer(tmp_path):
    output = tmp_path / "results"
    report = TOOL["qualify"](tmp_path / "missing", tmp_path / "missing.whl", output, sys.executable)
    assert report["status"] == "failed"
    assert "directory does not exist" in report["error"]
    assert report["commands"] == []
    assert (output / "results.json").is_file()


def test_command_failure_retains_exit_code_and_log(tmp_path):
    records = []
    log = tmp_path / "failure.log"
    with pytest.raises(RuntimeError, match="command failed \\(7\\)"):
        TOOL["run"](
            [sys.executable, "-c", "print('failure evidence'); raise SystemExit(7)"],
            tmp_path,
            log,
            records,
        )
    assert records[0]["returncode"] == 7
    assert "failure evidence" in log.read_text()


def test_timeout_records_failure_and_reaps_process(tmp_path):
    records = []
    with pytest.raises(RuntimeError, match="timed out"):
        TOOL["run"](
            [sys.executable, "-c", "import time; time.sleep(60)"],
            tmp_path,
            tmp_path / "timeout.log",
            records,
            timeout=0.05,
        )
    assert records[0]["timed_out"] is True
    assert records[0]["elapsed_seconds"] < 5


def _wheel(path, requires="", source=""):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "gsp_core-1.dist-info/METADATA",
            "Metadata-Version: 2.4\nName: gsp-core\n"
            "Version: 1\nLicense-Expression: BSD-3-Clause\n" + requires + "\n",
        )
        archive.writestr("gsp_core-1.dist-info/licenses/LICENSE", "BSD license")
        archive.writestr("gsp/__init__.py", source)


@pytest.mark.parametrize("requirement", ["matplotlib>=3", "gsp-datoviz==1", "pydantic>=2"])
def test_core_metadata_rejects_forbidden_dependencies(tmp_path, requirement):
    wheel = tmp_path / "core.whl"
    _wheel(wheel, requires=f"Requires-Dist: {requirement}\n")
    with pytest.raises(ValueError, match="adapter coupling"):
        TOOL["wheel_metadata"](wheel)


def test_core_source_import_inspection_does_not_execute_code(tmp_path):
    wheel = tmp_path / "core.whl"
    _wheel(
        wheel, source="raise RuntimeError('must never execute')\nfrom gsp_datoviz import plugin\n"
    )
    with pytest.raises(ValueError, match="forbidden import"):
        TOOL["wheel_metadata"](wheel)


def test_wheel_license_is_mandatory(tmp_path):
    wheel = tmp_path / "core.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("gsp_core-1.dist-info/METADATA", "Name: gsp-core\nVersion: 1\n")
    with pytest.raises(ValueError, match="license metadata/files"):
        TOOL["wheel_metadata"](wheel)


@pytest.mark.parametrize(
    "module,source,allowed",
    [
        ("_matplotlib", "def enable():\n    import matplotlib", True),
        ("mpl_bridge/extraction", "from matplotlib.figure import Figure", True),
        ("mpl_native", "import matplotlib.pyplot", True),
        ("mpl_native_inline", "import matplotlib", True),
        ("__init__", "import matplotlib", False),
        ("mpl_bridge_extra", "import matplotlib", False),
        ("mpl_bridge/extraction", "from gsp_matplotlib import adapter", False),
        ("mpl_native", "import gsp_datoviz", False),
        ("mpl_native_inline", "import datoviz", False),
    ],
)
def test_optional_bridge_import_boundary(tmp_path, module, source, allowed):
    wheel = tmp_path / "producer.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            "vispy2-1.dist-info/METADATA",
            "Metadata-Version: 2.4\nName: vispy2\nVersion: 1\nLicense-Expression: BSD-3-Clause\n\n",
        )
        archive.writestr("vispy2-1.dist-info/licenses/LICENSE", "BSD license")
        archive.writestr(f"vispy2/{module}.py", source)
    if allowed:
        assert TOOL["wheel_metadata"](wheel)["name"] == "vispy2"
    else:
        with pytest.raises(ValueError, match="forbidden import"):
            TOOL["wheel_metadata"](wheel)


def test_probe_removes_development_overrides(tmp_path, monkeypatch):
    keys = (
        "GSP_TEST",
        "GSP_DATOVIZ_SOURCE",
        "DATOVIZ_LIBRARY",
        "DVZ_WHEEL_RUNTIME_DIRS",
        "PYTHONPATH",
    )
    for key in keys:
        monkeypatch.setenv(key, "override")
    records = []
    TOOL["run"](
        [sys.executable, "-c", f"import os; assert not set({keys!r}).intersection(os.environ)"],
        tmp_path,
        tmp_path / "clean.log",
        records,
    )
    assert set(keys) <= set(records[0]["removed_overrides"])
