from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import pytest

from tools.upstream_gallery import corpus as corpus_mod
from tools.upstream_gallery import harness, runner
from tools.upstream_gallery.__main__ import write_ready
from tools.upstream_gallery.launch import LaunchRefused, LaunchRegistry
from tools.upstream_gallery.manifest import (
    RUN_SCHEMA,
    ManifestError,
    contained,
    sha256_bytes,
    validate_corpus,
    validate_run,
)

PY = Path(sys.executable)
HAS_NATIVE = all(
    importlib.util.find_spec(module) is not None for module in ("gsp_datoviz", "datoviz")
)


def write_corpus(root: Path, scripts: dict[str, str], *, blocked: bool = False) -> dict:
    """A minimal corpus.v1 with the given sources (static audit cleared on request)."""
    examples = []
    for key, text in scripts.items():
        data = text.encode()
        relative = f"sources/{key}.py"
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        audit = corpus_mod.audit_source(data)
        if not blocked:
            audit["execution_blocked"] = []
        examples.append(
            {
                "id": key,
                "category": key.split("/")[0],
                "source_url": f"test:{key}",
                "source_sha256": sha256_bytes(data),
                "source_file": relative,
                "eligible": True,
                "exclusion_reason": None,
                "complexity_tier": 1,
                "required_features": [],
                "dependencies": [],
                "audit": audit,
            }
        )
    corpus = {
        "schema": "vispy2.upstream-gallery-corpus.v1",
        "matplotlib_version": "test",
        "source_revision": "test",
        "corpus_digest": "test",
        "examples": examples,
        "pilot": {"examples": list(scripts)},
    }
    (root / "corpus.json").write_text(json.dumps(corpus))
    return corpus


def agg_run(tmp_path: Path, scripts: dict[str, str], **kwargs) -> tuple[dict, Path]:
    corpus_root, run_root = tmp_path / "corpus", tmp_path / "run"
    write_corpus(corpus_root, scripts)
    run = runner.run_corpus(
        corpus_root,
        run_root,
        PY,
        list(scripts),
        timeout_s=60,
        lock=None,
        backends=("matplotlib",),
        **kwargs,
    )
    return run, run_root


def test_containment_rejects_escapes(tmp_path):
    (tmp_path / "ok").mkdir()
    assert contained(tmp_path, "ok/file.png") == (tmp_path / "ok/file.png").resolve()
    for bad in ("../x.png", "/etc/passwd", "a/../../b", "", "~/x", "a\\..\\b"):
        with pytest.raises(ManifestError):
            contained(tmp_path, bad)
    os.symlink("/tmp", tmp_path / "link")
    with pytest.raises(ManifestError):
        contained(tmp_path, "link/escape.png")


def test_static_audit_tags_and_blocks():
    audit = corpus_mod.audit_source(
        b'"""doc"""\nimport subprocess\nimport scipy.stats\nimport matplotlib\n'
        b"import matplotlib.pyplot as plt\nmatplotlib.use('QtAgg')\n"
        b"fig, ax = plt.subplots(subplot_kw={'projection': 'polar'})\nax.bar([1], [2])\n"
    )
    assert audit["dependencies"] == ["scipy"]
    assert "polar" in audit["required_features"] and "bar" in audit["required_features"]
    assert any("subprocess" in b for b in audit["execution_blocked"])
    assert any("backend selection" in b for b in audit["execution_blocked"])
    style = corpus_mod.audit_source(b"import matplotlib.pyplot as plt\nplt.style.use('ggplot')\n")
    assert style["execution_blocked"] == [] and "style_sheet" in style["required_features"]


def test_pilot_selection_is_rule_based_and_ignores_outcomes():
    def entry(key, lines, imports=("numpy", "matplotlib.pyplot"), tier=1, **extra):
        return {
            "id": key,
            "category": key.split("/")[0],
            "eligible": True,
            "complexity_tier": tier,
            "dependencies": [],
            "audit": {"code_lines": lines, "imports": list(imports), "execution_blocked": []},
            **extra,
        }

    examples = [entry(f"statistics/e{i:02d}", 30 - i) for i in range(12)]
    examples += [
        entry("statistics/zz_short_hard", 1, tier=2),
        entry("statistics/aa_ticker", 1, imports=("matplotlib.ticker",)),
        entry("mplot3d/tiny", 1),
        entry("statistics/known_failure", 5, last_status="failed"),
    ]
    selected = corpus_mod.select_pilot(examples)
    assert len(selected) == 10
    assert selected[0] == "statistics/known_failure"  # outcomes are not a criterion
    assert "statistics/zz_short_hard" not in selected and "mplot3d/tiny" not in selected
    assert "statistics/aa_ticker" not in selected
    assert selected == corpus_mod.select_pilot(list(reversed(examples)))


def test_inventory_eligibility_keeps_hard_plotting_pages():
    assert corpus_mod.eligibility("widgets/slider_demo")[0] is False
    assert corpus_mod.eligibility("misc/multipage_pdf")[0] is False
    for hard in (
        "mplot3d/voxels",
        "axisartist/demo_curvelinear_grid",
        "units/radian_demo",
        "text_labels_and_annotations/tex_demo",
        "showcase/xkcd",
    ):
        assert corpus_mod.eligibility(hard) == (True, None)


def test_retained_source_drift_is_detected(tmp_path):
    corpus = write_corpus(tmp_path / "corpus", {"t/a": "x = 1\n"})
    validate_corpus(corpus, tmp_path / "corpus")
    (tmp_path / "corpus/sources/t/a.py").write_text("x = 2\n")
    with pytest.raises(ManifestError, match="drifted"):
        validate_corpus(corpus, tmp_path / "corpus")
    rows, summary = runner.run_example(
        corpus["examples"][0], tmp_path / "corpus", tmp_path / "run", PY, 30, lock=None
    )
    assert rows[0]["source_changed"] is True
    assert {rows[0][b]["status"] for b in ("matplotlib", "datoviz")} == {"not_run"}
    assert summary["backends"]["matplotlib"]["status"] == "source_changed"


def test_multi_figure_fixture_accounts_for_every_figure(tmp_path):
    root = tmp_path / "fixtures"
    fixture = corpus_mod.build_fixture_corpus(root, "test")
    run = runner.run_corpus(
        root,
        tmp_path / "run",
        PY,
        [e["id"] for e in fixture["examples"]],
        timeout_s=60,
        lock=None,
        backends=("matplotlib",),
    )
    figures = run["figures"]
    assert [f["figure_index"] for f in figures] == [0, 1, 2, 3]
    assert [f["matplotlib"]["boundary"] for f in figures] == [
        "show",
        "show",
        "closed_by_script",
        "end",
    ]
    titles = [
        json.loads(
            (tmp_path / "run" / f["matplotlib"]["screenshot"])
            .parent.joinpath("result.json")
            .read_text()
        )["figures"][f["figure_index"]]["semantic"]["axes"][0]["title"]
        for f in figures
    ]
    assert [t[0] for t in titles] == ["A", "B", "C", "D"]
    assert all(f["matplotlib"]["status"] == "passed" for f in figures)
    assert all(f["datoviz"]["status"] == "not_run" for f in figures)
    backend = run["examples"][0]["backends"]["matplotlib"]
    assert backend["figures_registered"] == backend["figures_captured"] == 4
    assert "accounting_error" not in backend
    validate_run(run, tmp_path / "run")


def test_dependency_missing_and_failures_are_classified(tmp_path):
    run, _ = agg_run(
        tmp_path,
        {
            "t/dep": "import not_a_real_dependency_xyz\n",
            "t/boom": "import matplotlib.pyplot as plt\nplt.plot([1, 2])\nraise ValueError('x')\n",
        },
    )
    by_id = {f["example_id"]: f for f in run["figures"]}
    assert by_id["t/dep"]["matplotlib"]["status"] == "dependency_missing"
    assert by_id["t/dep"]["matplotlib"]["screenshot"] is None
    boom = by_id["t/boom"]["matplotlib"]
    assert boom["status"] == "failed" and "did not complete" in boom["diagnostic"]
    assert boom["screenshot"] is not None  # partial evidence is kept, never a pass


def test_sandbox_refuses_process_network_and_outside_writes(tmp_path):
    outside = tmp_path / "outside.txt"
    run, _ = agg_run(
        tmp_path,
        {
            "t/proc": "import subprocess\nsubprocess.run(['true'])\n",
            "t/net": "import socket\nsocket.create_connection(('127.0.0.1', 9))\n",
            "t/write": f"open({str(outside)!r}, 'w').write('x')\n",
            "t/local": "open('inside.txt', 'w').write('ok')\n",
        },
    )
    statuses = {f["example_id"]: f["matplotlib"]["status"] for f in run["figures"]}
    assert statuses["t/proc"] == statuses["t/net"] == statuses["t/write"] == "failed"
    assert not outside.exists()
    diagnostics = {
        e["example_id"]: e["backends"]["matplotlib"]["diagnostic"] for e in run["examples"]
    }
    assert "sandbox refused" in diagnostics["t/proc"]
    assert diagnostics["t/local"] is None


def test_statically_blocked_examples_are_not_executed(tmp_path):
    root = tmp_path / "corpus"
    corpus = write_corpus(root, {"t/b": "import subprocess\n"}, blocked=True)
    rows, _ = runner.run_example(corpus["examples"][0], root, tmp_path / "run", PY, 30, lock=None)
    assert rows[0]["matplotlib"]["status"] == "not_run"


def test_timeout_kills_the_whole_process_group(tmp_path):
    fake = tmp_path / "fake_harness.py"
    pidfile = tmp_path / "grandchild.pid"
    fake.write_text(
        "import subprocess, sys, time\n"
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
        "time.sleep(60)\n"
    )
    work = tmp_path / "work"
    (work / "out").mkdir(parents=True)
    spec = {"out_dir": str(work / "out")}
    start = time.monotonic()
    outcome = runner.run_child(PY, spec, work, tmp_path / "log", 2.0, harness=fake)
    assert outcome.timed_out and outcome.result is None
    assert time.monotonic() - start < 20
    grandchild = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("grandchild survived the timeout cleanup")


def test_harness_classification():
    semantic = type("SemanticImportError", (ValueError,), {"__module__": "vispy2.mpl_bridge"})
    assert harness.classify(semantic("x")) == "unsupported"
    assert harness.classify(NotImplementedError("timers")) == "unsupported"
    assert harness.classify(ImportError("no", name="scipy")) == "dependency_missing"
    assert harness.classify(ImportError("no", name="matplotlib.foo")) == "failed"
    assert harness.classify(harness.HarnessViolation("x")) == "failed"
    assert harness.classify(ValueError("x")) == "failed"
    refusal = type("DatovizV04Unsupported", (ValueError,), {"__module__": "gsp_datoviz._state"})
    coded = "GSP_VIEW2D_UNSUPPORTED_SCALE: the Datoviz runtime does not realize View2D scales"
    assert harness.classify(refusal(coded)) == "unsupported"
    # Uncoded adapter errors, such as a native allocation failure, remain failures.
    assert harness.classify(refusal("Datoviz text object allocation failed")) == "failed"
    assert harness.classify(ValueError(coded)) == "failed"


def _figure(native: dict) -> dict:
    base = {
        "status": "passed",
        "native_render_verified": False,
        "screenshot": None,
        "diagnostic": None,
        "log": None,
    }
    return {
        "id": "e#fig00",
        "example_id": "e",
        "figure_index": 0,
        "source_changed": False,
        "expected_differences": [],
        "matplotlib": {**base, "screenshot": "reference.png"},
        "datoviz": {**base, **native},
    }


@pytest.mark.parametrize(
    "native",
    [
        {"capture_method": "agg_savefig", "native_render_verified": True},
        {"capture_method": "print_figure"},
        {"capture_method": None},
        {"capture_method": "gsp_session_capture", "native_render_verified": False},
    ],
)
def test_cpu_output_is_never_accepted_as_native(native):
    run = {
        "schema": "vispy2.upstream-gallery-run.v1",
        "candidate_id": "c",
        "corpus_digest": "d",
        "provenance": {},
        "figures": [_figure(native)],
    }
    with pytest.raises(ManifestError):
        validate_run(run, Path("/nonexistent"), check_files=False)


def test_reference_cannot_claim_native_rendering():
    figure = _figure({"status": "unsupported"})
    figure["matplotlib"]["native_render_verified"] = True
    run = {
        "schema": "vispy2.upstream-gallery-run.v1",
        "candidate_id": "c",
        "corpus_digest": "d",
        "provenance": {},
        "figures": [figure],
    }
    with pytest.raises(ManifestError):
        validate_run(run, Path("/nonexistent"), check_files=False)


def test_launch_registry_allowlists_frozen_ids(tmp_path):
    script = "import matplotlib.pyplot as plt\nplt.plot([1, 2])\nplt.show()\n"
    run, run_root = agg_run(tmp_path, {"t/one": script})
    ready_path = tmp_path / "pilot-ready.json"
    write_ready(ready_path, [("original_unchanged", tmp_path / "corpus", run_root)])
    registry = LaunchRegistry.load(ready_path)
    (plan,) = registry.plan("t/one", "t/one#fig00", "reference")
    assert plan.mode == "interactive-reference" and plan.argv[1] == "-I"
    assert plan.source == (tmp_path / "corpus/sources/t/one.py").resolve()
    with pytest.raises(LaunchRefused, match="datoviz status is not_run"):
        registry.plan("t/one", "t/one#fig00", "native")
    with pytest.raises(LaunchRefused):
        registry.plan("t/one", "t/one#fig00", "both")
    for example, figure, mode in (
        ("t/one", "t/one#fig01", "reference"),
        ("t/other", "t/one#fig00", "reference"),
        ("t/one", "../../etc/passwd", "reference"),
        ("t/one", "t/one#fig00", "reference; rm -rf /"),
    ):
        with pytest.raises(LaunchRefused):
            registry.plan(example, figure, mode)
    (tmp_path / "corpus/sources/t/one.py").write_text(script + "# edited\n")
    with pytest.raises(LaunchRefused, match="drifted"):
        registry.plan("t/one", "t/one#fig00", "reference")


def test_ready_manifest_detects_tampering(tmp_path):
    run, run_root = agg_run(tmp_path, {"t/one": "import matplotlib.pyplot as plt\nplt.plot([1])\n"})
    ready_path = tmp_path / "pilot-ready.json"
    write_ready(ready_path, [("original_unchanged", tmp_path / "corpus", run_root)])
    data = json.loads((run_root / "run.json").read_text())
    data["figures"][0]["matplotlib"]["screenshot"] = "../../outside.png"
    (run_root / "run.json").write_text(json.dumps(data))
    with pytest.raises(ManifestError):
        LaunchRegistry.load(ready_path)


def test_unreferenced_sequential_figures_keep_distinct_indices(tmp_path):
    # Figures without a script reference are freed after show; id() reuse must not
    # merge them into one output index.
    script = (
        "import gc\nimport matplotlib.pyplot as plt\n"
        "for i in range(4):\n"
        "    plt.figure().gca().set_title(str(i))\n"
        "    plt.show()\n"
        "    gc.collect()\n"
    )
    run, run_root = agg_run(tmp_path, {"t/seq": script})
    assert [f["figure_index"] for f in run["figures"]] == [0, 1, 2, 3]
    shots = [(run_root / f["matplotlib"]["screenshot"]).read_bytes() for f in run["figures"]]
    assert len(set(shots)) == 4
    backend = run["examples"][0]["backends"]["matplotlib"]
    assert backend["figures_registered"] == backend["figures_captured"] == 4


def test_registered_but_uncaptured_figures_still_get_rows(tmp_path, monkeypatch):
    corpus = write_corpus(tmp_path / "corpus", {"t/a": "x = 1\n"})
    fake = {
        "status": "completed",
        "figures_registered": 2,
        "figures": [
            {
                "index": 0,
                "boundary": "end",
                "boundary_seq": 1,
                "screenshot": None,
                "capture_method": None,
                "native_render_verified": False,
                "status": "failed",
                "diagnostic": "capture failed",
            }
        ],
    }

    def child(python, spec, work, log, timeout_s, **kwargs):
        Path(spec["out_dir"], "result.json").write_text(json.dumps(fake))
        return runner.ChildOutcome(0, False, 0.1, fake)

    monkeypatch.setattr(runner, "run_child", child)
    rows, summary = runner.run_example(
        corpus["examples"][0], tmp_path / "corpus", tmp_path / "run", PY, 30, lock=None
    )
    assert [r["figure_index"] for r in rows] == [0, 1]
    assert rows[1]["matplotlib"]["status"] == "failed"
    assert "not produced" in rows[1]["matplotlib"]["diagnostic"]
    assert "accounting_error" in summary["backends"]["matplotlib"]


def test_fixture_figures_keep_the_fixture_kind(tmp_path):
    root = tmp_path / "fixtures"
    fixture = corpus_mod.build_fixture_corpus(root, "test")
    run = runner.run_corpus(
        root,
        tmp_path / "run",
        PY,
        [e["id"] for e in fixture["examples"]],
        timeout_s=60,
        lock=None,
        backends=("matplotlib",),
    )
    assert {f["kind"] for f in run["figures"]} == {"harness_fixture"}
    with pytest.raises(ValueError, match="declared"):
        write_ready(tmp_path / "ready.json", [("original_unchanged", root, tmp_path / "run")])
    write_ready(tmp_path / "ready.json", [("harness_fixture", root, tmp_path / "run")])


def test_launch_uses_the_frozen_source_hash_and_unique_ids(tmp_path, monkeypatch):
    from tools.upstream_gallery import launch

    script = "import matplotlib.pyplot as plt\nplt.plot([1, 2])\nplt.show()\n"
    run, run_root = agg_run(tmp_path, {"t/one": script})
    ready_path = tmp_path / "pilot-ready.json"
    write_ready(ready_path, [("original_unchanged", tmp_path / "corpus", run_root)])
    (plan,) = LaunchRegistry.load(ready_path).plan("t/one", "t/one#fig00", "reference")
    assert plan.expected_sha256 == run["figures"][0]["source_sha256"]
    # Bytes changing after planning are not re-blessed by start().
    (tmp_path / "corpus/sources/t/one.py").write_text(script + "# edited\n")
    captured = {}

    class Recorder:
        def __init__(self, argv, **kwargs):
            captured["spec"] = json.loads(Path(argv[-1]).read_text())
            self.pid = -1

    monkeypatch.setattr(launch.subprocess, "Popen", Recorder)
    started = launch.start(plan)
    assert captured["spec"]["expected_sha256"] == plan.expected_sha256
    launch.shutil.rmtree(started.work)
    duplicate = json.loads(ready_path.read_text())
    duplicate["runs"] = duplicate["runs"] * 2
    ready_path.write_text(json.dumps(duplicate))
    (tmp_path / "corpus/sources/t/one.py").write_text(script)
    with pytest.raises(ManifestError, match="more than one run"):
        LaunchRegistry.load(ready_path)


def test_passed_backend_requires_a_screenshot():
    native = {
        "status": "unsupported",
        "native_render_verified": False,
        "screenshot": None,
        "diagnostic": "x",
        "log": None,
    }
    figure = _figure(native)
    figure["matplotlib"]["screenshot"] = None
    with pytest.raises(ManifestError, match="without a screenshot"):
        validate_run(
            {
                "schema": RUN_SCHEMA,
                "candidate_id": "c",
                "corpus_digest": "d",
                "provenance": {},
                "figures": [figure],
            },
            Path("."),
            check_files=False,
        )


@pytest.mark.skipif(not HAS_NATIVE, reason="native candidate runtime not installed")
def test_native_fixture_captures_every_figure_through_the_session(tmp_path):
    root = tmp_path / "fixtures"
    fixture = corpus_mod.build_fixture_corpus(root, "test")
    run = runner.run_corpus(
        # GPU suites run under an outer `flock /tmp/datoviz-rc4-gpu.lock`; re-locking deadlocks.
        root,
        tmp_path / "run",
        PY,
        [e["id"] for e in fixture["examples"]],
        timeout_s=120,
        lock=None,
    )
    natives = [f["datoviz"] for f in run["figures"]]
    assert len(natives) == 4
    for record in natives:
        assert record["capture_method"] == "gsp_session_capture"
        assert record["status"] == "passed" and record["native_render_verified"]
        assert record["image"]["valid"]
    assert [r["boundary"] for r in natives] == ["show", "show", "closed_by_script", "end"]


def _agg_values(tmp_path: Path, name: str, body: str) -> dict:
    """Run a script in the Agg harness child; return its printed values and result."""
    script = tmp_path / f"{name}.py"
    script.write_text(
        "import random, sys\nimport numpy as np\nimport matplotlib.pyplot as plt\n" + body
    )
    work = tmp_path / f"{name}-run"
    for sub in ("work", "out", "mplconfig", "home"):
        (work / sub).mkdir(parents=True)
    spec = {
        "mode": "agg",
        "source": str(script),
        "expected_sha256": harness.sha256(script.read_bytes()),
        "out_dir": str(work / "out"),
        "work_dir": str(work / "work"),
    }
    outcome = runner.run_child(Path(sys.executable), spec, work, work / "log", 120)
    assert outcome.result is not None, (work / "log").read_text()
    printed = [line for line in (work / "log").read_text().splitlines() if line.startswith("V ")]
    return {"values": printed, "result": outcome.result}


def test_unseeded_scripts_get_the_same_recorded_random_state(tmp_path):
    body = "print('V', np.random.rand(3).tolist(), random.random())\nplt.plot([1])\n"
    first = _agg_values(tmp_path, "a", body)
    second = _agg_values(tmp_path, "b", body)
    assert first["values"] and first["values"] == second["values"]
    state = first["result"]["random_state"]
    assert state["seed"] == harness.RANDOM_SEED and state["numpy_legacy_global"]
    assert state == second["result"]["random_state"]
    # The recorded state is the actual generator state the script started from.
    import random

    import numpy as np

    np.random.seed(harness.RANDOM_SEED)
    random.seed(harness.RANDOM_SEED)
    assert first["values"][0] == f"V {np.random.rand(3).tolist()} {random.random()}"


def test_a_script_seed_still_wins(tmp_path):
    seeded = _agg_values(
        tmp_path, "s", "np.random.seed(7)\nprint('V', np.random.rand(2).tolist())\n"
    )
    import numpy as np

    np.random.seed(7)
    assert seeded["values"] == [f"V {np.random.rand(2).tolist()}"]


def test_figure_show_is_non_blocking_and_captured_at_the_next_boundary(tmp_path):
    body = (
        "fig = plt.figure()\nfig.add_subplot().plot([1, 2])\nfig.show()\n"
        "print('V', len(plt.get_fignums()))\nplt.show()\n"
    )
    outcome = _agg_values(tmp_path, "fs", body)
    assert outcome["values"] == ["V 1"]
    assert [f["boundary"] for f in outcome["result"]["figures"]] == ["show"]


def test_declared_sibling_helper_modules_are_importable_and_hash_checked(tmp_path):
    corpus_root, run_root = tmp_path / "corpus", tmp_path / "run"
    script = "import helper_units\nimport matplotlib.pyplot as plt\nplt.plot(helper_units.VALUES)\n"
    corpus = write_corpus(corpus_root, {"u/uses": script, "u/plain": script})
    helper = corpus_root / "sources/u/helper_units.py"
    helper.write_bytes(b"VALUES = [1, 2, 3]\n")
    corpus["examples"][0]["helpers"] = [
        {"file": "sources/u/helper_units.py", "sha256": sha256_bytes(helper.read_bytes())}
    ]
    (corpus_root / "corpus.json").write_text(json.dumps(corpus))
    run = runner.run_corpus(
        corpus_root,
        run_root,
        PY,
        ["u/uses", "u/plain"],
        timeout_s=60,
        lock=None,
        backends=("matplotlib",),
    )
    by_id = {f["example_id"]: f for f in run["figures"]}
    assert by_id["u/uses"]["matplotlib"]["status"] == "passed"
    # Undeclared helpers stay unavailable: only the corpus decides.
    assert by_id["u/plain"]["matplotlib"]["status"] == "dependency_missing"
    corpus["examples"][0]["helpers"][0]["sha256"] = "0" * 64
    (corpus_root / "corpus.json").write_text(json.dumps(corpus))
    with pytest.raises(ValueError, match="helper .* hash differs"):
        runner.run_corpus(
            corpus_root,
            tmp_path / "run2",
            PY,
            ["u/uses"],
            timeout_s=60,
            lock=None,
            backends=("matplotlib",),
        )
