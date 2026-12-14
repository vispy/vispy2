"""Per-figure rendering analysis for an existing frozen bundle, by verified replay.

Each example is re-executed with the bundle's own candidate interpreter (the exact
installed product bytes, checked against the run's recorded runtime), the same
child environment and the unchanged harness, run under analysis.py. A replay describes a
saved capture only when it reproduces it: identical Agg and native screenshot
bytes (or the identical native refusal) and identical plotted-data digests in both
modes. Otherwise the figure's analysis is reported unavailable and no replayed
geometry is attached.

The bundle also gets, per example, the pinned original script, an explicit
standalone VisPy2 variant (backend selected before pyplot is imported) and the
exact unified diff between them. The runner itself executes the original bytes
unchanged, so the executed-versus-original diff is empty.
"""

from __future__ import annotations

import ast
import difflib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from .manifest import contained, sha256_file
from . import composition
from .runner import GPU_LOCK, HERE, gpu_lock, probe_runtime, run_child

ANALYSIS = HERE / "analysis.py"
HARNESS = HERE / "harness.py"
BUNDLE_SCHEMA = "vispy2.figure-analysis-bundle.v1"
RECORD_SCHEMA = "vispy2.figure-analysis-record.v1"
NATIVE_BACKEND = "module://vispy2.mpl_native"
STANDALONE_LINES = (
    "import matplotlib  # VisPy2: select the native backend before pyplot is imported\n",
    f'matplotlib.use("{NATIVE_BACKEND}")\n',
)
EXECUTION_POLICY = (
    "The runner executes the original script bytes unchanged. Its harness selects the "
    "backend before the script runs (vispy2.use_matplotlib_backend(), i.e. "
    f"{NATIVE_BACKEND} with default line rendering), treats pyplot.show() as a capture "
    "boundary, sandboxes process spawning, network access and file writes, and (since "
    "the seeded harness) sets the standard-library random module and NumPy's legacy "
    "global generator to one recorded seed just before the script runs. A script's own "
    "explicit seed still applies; unseeded numpy.random.default_rng() is not controlled."
)


def _imports_pyplot(node: ast.stmt) -> bool:
    if isinstance(node, ast.Import):
        return any(a.name in ("matplotlib.pyplot", "pylab") for a in node.names)
    if isinstance(node, ast.ImportFrom):
        return (node.module == "matplotlib" and any(a.name == "pyplot" for a in node.names)) or (
            node.module in ("matplotlib.pyplot", "pylab")
        )
    return False


def standalone_variant(source: str) -> tuple[str, int] | None:
    """The original with two lines selecting the VisPy2 backend before pyplot.

    Returns the variant and the 1-based line the lines were inserted before, or
    None when no top-level statement imports pyplot (no faithful insertion point).
    """
    tree = ast.parse(source)
    target = next((n for n in tree.body if _imports_pyplot(n)), None)
    if target is None:
        return None
    lines = source.splitlines(keepends=True)
    if target.col_offset != 0:
        return None
    index = target.lineno - 1
    return "".join(lines[:index] + list(STANDALONE_LINES) + lines[index:]), target.lineno


def unified_diff(original: str, variant: str, name: str) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            variant.splitlines(keepends=True),
            fromfile=f"a/{name}",
            tofile=f"b/{name}",
        )
    )


def write_sources(example: dict, corpus_root: Path, target: Path) -> dict[str, Any]:
    """Pinned original, standalone variant and diff files for one example."""
    source_path = contained(corpus_root, example["source_file"])
    data = source_path.read_bytes()
    if sha256_file(source_path) != example["source_sha256"]:
        raise ValueError(f"{example['id']}: corpus source bytes differ from the manifest")
    target.mkdir(parents=True, exist_ok=True)
    original = target / "original.py"
    original.write_bytes(data)
    name = Path(example["source_file"]).name
    record: dict[str, Any] = {
        "original": {"file": "original.py", "sha256": sha256_file(original), "name": name},
        "executed": {
            "identical_to_original": True,
            "diff": "",
            "policy": EXECUTION_POLICY,
        },
        "standalone": None,
    }
    text = data.decode("utf-8")
    made = standalone_variant(text)
    if made is None:
        record["standalone_unavailable"] = (
            "no top-level pyplot import to place the backend selection before"
        )
        return record
    variant, line = made
    (target / "vispy2_native.py").write_text(variant, encoding="utf-8")
    diff = unified_diff(text, variant, name)
    (target / "vispy2_native.diff").write_text(diff, encoding="utf-8")
    record["standalone"] = {
        "file": "vispy2_native.py",
        "sha256": sha256_file(target / "vispy2_native.py"),
        "diff_file": "vispy2_native.diff",
        "diff_sha256": sha256_file(target / "vispy2_native.diff"),
        "inserted_before_line": line,
        "backend": NATIVE_BACKEND,
        "note": "Generated for running outside the runner; the runner did not execute this file.",
    }
    return record


def _replay(
    python: Path, source: Path, expected: str, mode: str, lock: Path | None, timeout_s: float
) -> dict[str, Any]:
    tmp = Path(tempfile.mkdtemp(prefix="upstream-analysis-"))
    try:
        work, out = tmp / "work", tmp / "out"
        for path in (work, out, tmp / "mplconfig", tmp / "home"):
            path.mkdir()
        spec = {
            "mode": mode,
            "source": str(source),
            "expected_sha256": expected,
            "out_dir": str(out),
            "work_dir": str(work),
            "analysis_harness": str(HARNESS),
            "analysis_harness_sha256": sha256_file(HARNESS),
        }
        log = tmp / "child.log"
        if mode == "native" and lock is not None:
            with gpu_lock(lock):
                outcome = run_child(python, spec, tmp, log, timeout_s, harness=ANALYSIS)
        else:
            outcome = run_child(python, spec, tmp, log, timeout_s, harness=ANALYSIS)
        result = outcome.result or {"status": "failed", "figures": [], "diagnostic": "no result"}
        if outcome.timed_out:
            result = {"status": "failed", "figures": [], "diagnostic": "replay timed out"}
        for figure in result.get("figures", []):
            name = figure.get("analysis")
            figure["analysis_doc"] = (
                composition.read_document(contained(out, name)) if name else None
            )
            if figure.get("screenshot") and figure["analysis_doc"]:
                png = contained(out, figure["screenshot"])
                if sha256_file(png) != figure["analysis_doc"]["capture"]["screenshot_sha256"]:
                    figure["analysis_doc"] = None
        return result
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _runtime_matches(recorded: dict, probed: dict) -> list[str]:
    problems = []
    for name, info in (recorded.get("packages") or {}).items():
        if (probed.get("packages") or {}).get(name) != info:
            problems.append(f"package {name} differs from the capture runtime")
    if (recorded.get("native_library") or {}).get("sha256") != (
        probed.get("native_library") or {}
    ).get("sha256"):
        problems.append("native library differs from the capture runtime")
    return problems


def correspond(saved: dict, agg: dict | None, native: dict | None) -> dict[str, Any]:
    """Does this replay reproduce the saved capture of one figure?"""
    checks: dict[str, Any] = {}
    reference = saved.get("matplotlib") or {}
    checks["agg_screenshot"] = bool(
        agg
        and reference.get("screenshot_sha256")
        and (agg.get("analysis_doc") or {}).get("capture", {}).get("screenshot_sha256")
        == reference.get("screenshot_sha256")
    )
    recorded = saved.get("datoviz") or {}
    if recorded.get("status") == "passed":
        checks["native_screenshot"] = bool(
            native
            and (native.get("analysis_doc") or {}).get("capture", {}).get("screenshot_sha256")
            == recorded.get("screenshot_sha256")
        )
    else:
        checks["native_status"] = bool(
            native
            and native.get("status") == recorded.get("status")
            and native.get("diagnostic") == recorded.get("diagnostic")
        )
    agg_digest = ((agg or {}).get("analysis_doc") or {}).get("data_digest")
    native_digest = ((native or {}).get("analysis_doc") or {}).get("data_digest")
    checks["data_digest"] = bool(agg_digest and agg_digest == native_digest)
    if recorded.get("status") == "passed":
        try:
            docs = [agg["analysis_doc"], native["analysis_doc"]]
            if composition.applies(saved, docs, native.get("session_type")):
                composition.validate(saved, docs)
                checks[composition.CHECK] = bool(
                    native["compile_count"] == recorded["composition_count"]
                    and native["native_render_verified"] is True
                    and native["capture_method"] == "gsp_session_capture"
                    and agg["capture_method"] == "agg_savefig"
                    and native["status"] == agg["status"] == "passed"
                    and native["index"] == agg["index"] == saved["figure_index"]
                )
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            checks[composition.CHECK] = False
    return checks


def analyze_ready(
    ready_path: Path,
    output: Path,
    *,
    python: Path | None = None,
    examples: list[str] | None = None,
    lock: Path | None = GPU_LOCK,
    timeout_s: float = 300.0,
    check_standalone: bool = True,
) -> Path:
    """Write an analysis bundle for every figure of a ready (frozen) manifest."""
    ready = composition.read_document(ready_path)
    if output.exists():
        raise ValueError("analysis output already exists")
    output.mkdir(parents=True)
    figures: dict[str, Any] = {}
    sources: dict[str, Any] = {}
    runs = []
    for run_index, item in enumerate(ready["runs"]):
        run_root, corpus_root = Path(item["run_root"]), Path(item["corpus_root"])
        if sha256_file(run_root / "run.json") != item["run_sha256"]:
            raise ValueError(f"run {run_index}: run.json differs from the ready manifest")
        run = composition.read_document(run_root / "run.json")
        corpus = composition.read_document(corpus_root / "corpus.json")
        provenance = run.get("provenance", {})
        interpreter = python or Path(provenance.get("runtime", {}).get("executable", ""))
        probed = probe_runtime(interpreter)
        runtime_problems = _runtime_matches(provenance.get("runtime", {}), probed)
        runs.append(
            {
                "run_index": run_index,
                "candidate_id": run.get("candidate_id"),
                "run_sha256": item["run_sha256"],
                "capture_harness_sha256": provenance.get("harness_sha256"),
                "interpreter": str(interpreter),
                "runtime_matches_capture": not runtime_problems,
                "runtime_problems": runtime_problems,
            }
        )
        by_example = {e["id"]: e for e in corpus["examples"]}
        for example_id in [e["example_id"] for e in run["examples"]]:
            if examples and example_id not in examples:
                continue
            example = by_example[example_id]
            slug = example_id.replace("/", "__")
            sources[example_id] = write_sources(example, corpus_root, output / "sources" / slug)
            source = contained(corpus_root, example["source_file"])
            saved = [f for f in run["figures"] if f["example_id"] == example_id]
            if runtime_problems:
                replays = {"agg": None, "native": None}
            else:
                replays = {
                    mode: _replay(
                        interpreter, source, example["source_sha256"], mode, lock, timeout_s
                    )
                    for mode in ("agg", "native")
                }
            standalone = None
            variant = sources[example_id].get("standalone")
            if check_standalone and variant and not runtime_problems:
                standalone = _check_standalone(
                    interpreter, output / "sources" / slug / variant["file"], saved, lock, timeout_s
                )
                sources[example_id]["standalone"]["check"] = standalone
            for record in saved:
                figures[record["id"]] = _figure_record(
                    record, run, item, replays, runtime_problems, output, example
                )
    manifest = {
        "schema": BUNDLE_SCHEMA,
        "observation": "replay",
        "analyzer_sha256": sha256_file(ANALYSIS),
        "replay_harness_sha256": sha256_file(HARNESS),
        "ready_sha256": sha256_file(ready_path),
        "runs": runs,
        "figures": figures,
        "sources": sources,
        "draw_calls": "not measured: GPU draw calls are not instrumented",
    }
    (output / "analysis.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return output / "analysis.json"


def _check_standalone(
    python: Path, variant: Path, saved: list[dict], lock: Path | None, timeout_s: float
) -> dict[str, Any]:
    """Execute the standalone variant through the native harness; compare screenshots."""
    from .manifest import sha256_file as file_sha

    tmp = Path(tempfile.mkdtemp(prefix="upstream-standalone-"))
    try:
        work, out = tmp / "work", tmp / "out"
        for path in (work, out, tmp / "mplconfig", tmp / "home"):
            path.mkdir()
        spec = {
            "mode": "native",
            "source": str(variant),
            "expected_sha256": file_sha(variant),
            "out_dir": str(out),
            "work_dir": str(work),
        }
        if lock is not None:
            with gpu_lock(lock):
                outcome = run_child(
                    python, spec, tmp, tmp / "child.log", timeout_s, harness=HARNESS
                )
        else:
            outcome = run_child(python, spec, tmp, tmp / "child.log", timeout_s, harness=HARNESS)
        result = outcome.result or {"status": "failed", "figures": []}
        native = {f["index"]: f for f in result.get("figures", [])}
        figures = {}
        for record in saved:
            index = record.get("figure_index", 0)
            replayed = native.get(index) or {}
            shot = replayed.get("screenshot")
            sha = file_sha(out / shot) if shot and (out / shot).is_file() else None
            expected = (record.get("datoviz") or {}).get("screenshot_sha256")
            figures[record["id"]] = {
                "status": replayed.get("status"),
                "identical_native_screenshot": bool(sha and sha == expected),
            }
        return {
            "method": "executed through the native harness (backend already selected; the "
            "variant's matplotlib.use() call then selects the same backend)",
            "status": result.get("status"),
            "figures": figures,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _figure_record(
    saved: dict,
    run: dict,
    item: dict,
    replays: dict[str, Any],
    runtime_problems: list[str],
    output: Path,
    example: dict,
) -> dict[str, Any]:
    index = saved.get("figure_index", 0)

    def pick(mode: str) -> dict | None:
        result = replays.get(mode)
        if not result:
            return None
        matches = [f for f in result.get("figures", []) if f.get("index") == index]
        return matches[0] if len(matches) == 1 else None

    agg, native = pick("agg"), pick("native")
    if native is None and replays.get("native"):
        # The script failed before this figure's native capture boundary.
        native = {
            "status": replays["native"].get("status"),
            "diagnostic": replays["native"].get("diagnostic"),
            "analysis_doc": None,
        }
    checks = correspond(saved, agg, native) if not runtime_problems else {}
    if (
        checks
        and saved["datoviz"]["status"] == "passed"
        and "run_root" in item
        and (
            saved["datoviz"].get("analysis")
            or composition.CHECK in checks
            or saved.get("composition_verified")
        )
    ):
        try:
            required = composition.verify_replay(
                Path(item["run_root"]), saved, [agg["analysis_doc"], native["analysis_doc"]]
            )
            if required != (composition.CHECK in checks) or required != bool(
                saved.get("composition_verified")
            ):
                checks[composition.CHECK] = False
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            checks[composition.CHECK] = False
    verified = bool(checks) and all(checks.values())
    if not native or native.get("analysis_doc") is None:
        verified = False
    native_passed = (saved.get("datoviz") or {}).get("status") == "passed"
    if runtime_problems:
        status, reason = "unavailable", "; ".join(runtime_problems)
    elif not verified:
        failed = [name for name, ok in checks.items() if not ok] or ["no native analysis"]
        status = "unavailable"
        reason = (
            "replay did not reproduce the saved capture ("
            + ", ".join(failed)
            + "); a fresh replay cannot describe it"
        )
        if "agg_screenshot" in failed:
            reason += (
                ". The script's output changes between runs (for example unseeded random data)."
            )
    else:
        status = "measured" if native_passed else "partial"
        reason = (
            "replay reproduced the saved screenshots byte for byte"
            if native_passed
            else "replay reproduced the saved reference screenshot and the same native refusal"
        )
    record: dict[str, Any] = {
        "schema": RECORD_SCHEMA,
        "figure_id": saved["id"],
        "example_id": saved["example_id"],
        "figure_index": index,
        "status": status,
        "status_reason": reason,
        "observation": "replay",
        "identity": {
            "candidate_id": run.get("candidate_id"),
            "run_sha256": item["run_sha256"],
            "corpus_digest": run.get("corpus_digest"),
            "source_sha256": example.get("source_sha256"),
            "capture_harness_sha256": run.get("provenance", {}).get("harness_sha256"),
            "saved_screenshots": {
                "matplotlib": (saved.get("matplotlib") or {}).get("screenshot_sha256"),
                "datoviz": (saved.get("datoviz") or {}).get("screenshot_sha256"),
            },
        },
        "correspondence": checks,
        "native_capture": {
            "status": (saved.get("datoviz") or {}).get("status"),
            "diagnostic": (saved.get("datoviz") or {}).get("diagnostic"),
        },
    }
    if status != "unavailable":
        doc = native["analysis_doc"]
        record["analysis"] = {
            key: doc.get(key)
            for key in (
                "matplotlib",
                "extraction",
                "gsp",
                "datoviz",
                "data_digest",
                "analyzer_sha256",
            )
        }
    if verified and checks.get(composition.CHECK) is True:
        record["composition_inputs"] = [agg["analysis_doc"], native["analysis_doc"]]
    name = saved["id"].replace("/", "__").replace("#", "--") + ".json"
    target = output / "figures" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=1, sort_keys=True))
    return {
        "status": status,
        "status_reason": reason,
        "file": f"figures/{name}",
        "sha256": sha256_file(target),
    }
