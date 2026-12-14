"""Run unchanged gallery scripts under Agg and the native candidate, in bounded children."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .manifest import (
    NATIVE_CAPTURE_METHOD,
    RUN_SCHEMA,
    contained,
    sha256_bytes,
    sha256_file,
    validate_corpus,
    validate_run,
)

HERE = Path(__file__).resolve().parent
HARNESS = HERE / "harness.py"
ANALYSIS = HERE / "analysis.py"
GPU_LOCK = Path("/tmp/datoviz-rc4-gpu.lock")
MODES = {"matplotlib": "agg", "datoviz": "native"}
DEFAULT_TIMEOUT_S = 120.0
SCRUBBED_ENV = (
    "PYTHONPATH",
    "PYTHONHOME",
    "PYTHONSTARTUP",
    "DATOVIZ_LIBRARY",
    "DVZ_WHEEL_RUNTIME_DIRS",
    "LD_LIBRARY_PATH",
    "LD_PRELOAD",
    "DYLD_LIBRARY_PATH",
    "DVZ_SHADERC_RUNTIME_LIBRARY",
    "GSP_TEST",
    "MPLBACKEND",
    "MPLCONFIGDIR",
    "http_proxy",
    "https_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
)


@dataclass(frozen=True)
class ChildOutcome:
    returncode: int | None
    timed_out: bool
    elapsed_s: float
    result: dict[str, Any] | None


def child_environment(work: Path, *, headless: bool = True) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in SCRUBBED_ENV}
    env.update(
        GSP_DATOVIZ_SOURCE="none",
        PYTHONNOUSERSITE="1",
        PYTHONHASHSEED="0",
        PYTHONDONTWRITEBYTECODE="1",
        SOURCE_DATE_EPOCH="0",
        MPLCONFIGDIR=str(work / "mplconfig"),
        HOME=str(work / "home"),
    )
    if headless:
        # Batch capture is offscreen; never open attended windows.
        env.pop("DISPLAY", None)
        env.pop("WAYLAND_DISPLAY", None)
    return env


def kill_group(process: subprocess.Popen[Any], grace_s: float = 3.0) -> None:
    """Terminate the child's whole process group, escalating to SIGKILL."""
    if process.poll() is not None:
        return
    for sig, wait in ((signal.SIGTERM, grace_s), (signal.SIGKILL, grace_s)):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue


@contextmanager
def gpu_lock(path: Path = GPU_LOCK) -> Iterator[None]:
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def run_child(
    python: Path,
    spec: dict[str, Any],
    work: Path,
    log: Path,
    timeout_s: float,
    *,
    harness: Path = HARNESS,
) -> ChildOutcome:
    """Run the harness in a new session; always reap the whole group."""
    spec_path = work / "spec.json"
    spec_path.write_text(json.dumps(spec, sort_keys=True))
    start = time.monotonic()
    with log.open("wb") as stream:
        process = subprocess.Popen(
            [str(python), "-I", str(harness), str(spec_path)],
            cwd=work,
            env=child_environment(work),
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        timed_out = False
        try:
            process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            kill_group(process)
    elapsed = time.monotonic() - start
    result_file = Path(spec["out_dir"]) / "result.json"
    result = json.loads(result_file.read_text()) if result_file.is_file() else None
    return ChildOutcome(process.returncode, timed_out, elapsed, result)


def probe_runtime(python: Path, timeout_s: float = 60.0) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="upstream-gallery-probe-") as tmp:
        work = Path(tmp)
        (work / "mplconfig").mkdir()
        process = subprocess.run(
            [str(python), "-I", str(HARNESS), "probe"],
            cwd=work,
            env=child_environment(work),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=True,
        )
    return json.loads(process.stdout.strip().splitlines()[-1])


def image_check(path: Path) -> dict[str, Any]:
    """Basic validity: decodes, has a size, and is not a uniform/blank frame."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.float32)
    background = np.median(rgb.reshape(-1, 3), axis=0)
    ink = np.abs(rgb - background).max(axis=2) > 24
    return {
        "width": int(rgb.shape[1]),
        "height": int(rgb.shape[0]),
        "ink_fraction": round(float(ink.mean()), 5),
        "valid": bool(rgb.size and ink.mean() > 0.001),
    }


def compare_images(reference: Path, native: Path) -> dict[str, Any]:
    """Coarse, informative similarity of ink maps; never a pass/fail gate."""
    import numpy as np
    from PIL import Image

    def ink(path: Path) -> Any:
        with Image.open(path) as image:
            grey = np.asarray(image.convert("L").resize((48, 36), Image.BOX), np.float32)
        return 255.0 - grey

    a, b = ink(reference), ink(native)
    if a.std() == 0 or b.std() == 0:
        return {"ink_correlation": None}
    return {
        "ink_correlation": round(float(np.corrcoef(a.ravel(), b.ravel())[0, 1]), 4),
        "mean_abs_difference": round(float(np.abs(a - b).mean() / 255.0), 4),
    }


def semantic_differences(a: dict[str, Any] | None, b: dict[str, Any] | None) -> list[str]:
    if not a or not b:
        return ["semantic summary unavailable"]
    out = []
    for key in ("size_inches", "suptitle"):
        if a.get(key) != b.get(key):
            out.append(key)
    axes_a, axes_b = a.get("axes", []), b.get("axes", [])
    if len(axes_a) != len(axes_b):
        return out + [f"axes count {len(axes_a)} != {len(axes_b)}"]
    for i, (x, y) in enumerate(zip(axes_a, axes_b)):
        out += [f"axes[{i}].{k}" for k in sorted(x) if x.get(k) != y.get(k)]
    return out


def _backend_record(
    example_status: str | None,
    example_diagnostic: str | None,
    figure: dict[str, Any] | None,
    run_root: Path,
    artifact_dir: str,
    log: str,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "status": "failed",
        "native_render_verified": False,
        "screenshot": None,
        "diagnostic": None,
        "log": log,
        "capture_method": None,
    }
    if figure is None:
        record["status"] = example_status if example_status not in (None, "completed") else "failed"
        record["diagnostic"] = example_diagnostic or "figure was not produced by this backend"
        return record
    record.update(
        status=figure["status"],
        native_render_verified=bool(figure["native_render_verified"]),
        diagnostic=figure.get("diagnostic"),
        capture_method=figure["capture_method"],
        boundary=figure["boundary"],
        boundary_seq=figure["boundary_seq"],
        native_diagnostics=figure.get("diagnostics", []),
    )
    if figure.get("session_type", "").endswith("FigureCompositionSession"):
        record["composition_session"] = figure["session_type"]
        record["composition_count"] = figure.get("compile_count")
    if figure.get("analysis"):
        # Capture-time rendering analysis observed in the same child process.
        relative = f"{artifact_dir}/{figure['analysis']}"
        record["analysis"] = relative
        record["analysis_sha256"] = sha256_file(contained(run_root, relative))
    if figure["screenshot"]:
        relative = f"{artifact_dir}/{figure['screenshot']}"
        record["screenshot"] = relative
        record["screenshot_sha256"] = sha256_file(contained(run_root, relative))
        check = image_check(contained(run_root, relative))
        record["image"] = check
        if record["status"] == "passed" and not check["valid"]:
            record["status"] = "failed"
            record["diagnostic"] = "captured frame is blank or uniform"
    if example_status not in (None, "completed") and record["status"] == "passed":
        # The script stopped early: the captured figure is partial evidence only.
        record["status"] = example_status
        record["diagnostic"] = f"script did not complete: {example_diagnostic}"
    return record


def run_example(
    example: dict[str, Any],
    corpus_root: Path,
    run_root: Path,
    python: Path,
    timeout_s: float,
    *,
    lock: Path | None = GPU_LOCK,
    backends: tuple[str, ...] = tuple(MODES),
    analysis: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one example under both backends; return figure rows and an example summary."""
    source = contained(corpus_root, example["source_file"])
    actual = sha256_file(source)
    safe_id = example["id"].replace("/", "__")
    outcomes: dict[str, dict[str, Any]] = {}
    summary: dict[str, Any] = {"example_id": example["id"], "backends": {}}
    for backend, mode in MODES.items():
        artifact_dir = f"artifacts/{safe_id}/{backend}"
        target = contained(run_root, artifact_dir)
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        log_rel = f"{artifact_dir}/child.log"
        if actual != example["source_sha256"]:
            contained(run_root, log_rel).write_text(
                f"source drift: expected {example['source_sha256']}, found {actual}\n"
            )
            outcomes[backend] = {
                "result": {
                    "status": "source_changed",
                    "figures": [],
                    "diagnostic": "retained source bytes drifted",
                },
                "artifact_dir": artifact_dir,
                "log": log_rel,
            }
            continue
        if backend not in backends:
            contained(run_root, log_rel).write_text("not run: backend not selected\n")
            outcomes[backend] = {
                "result": {
                    "status": "not_run",
                    "figures": [],
                    "diagnostic": "backend not selected for this run",
                },
                "artifact_dir": artifact_dir,
                "log": log_rel,
            }
            continue
        if (example.get("audit") or {}).get("execution_blocked"):
            contained(run_root, log_rel).write_text("not executed: blocked by static audit\n")
            outcomes[backend] = {
                "result": {
                    "status": "not_run",
                    "figures": [],
                    "diagnostic": "; ".join(example["audit"]["execution_blocked"]),
                },
                "artifact_dir": artifact_dir,
                "log": log_rel,
            }
            continue
        tmp = Path(tempfile.mkdtemp(prefix="upstream-gallery-"))
        try:
            work, out = tmp / "work", tmp / "out"
            for path in (work, out, tmp / "mplconfig", tmp / "home"):
                path.mkdir()
            # Sibling helper modules the gallery imports from the example directory
            # (sphinx-gallery puts that directory on sys.path), copied unchanged and
            # hash-checked against the corpus; the harness adds the work directory.
            helpers = []
            for helper in example.get("helpers") or ():
                helper_source = contained(corpus_root, helper["file"])
                if sha256_file(helper_source) != helper["sha256"]:
                    raise ValueError(f"{example['id']}: helper {helper['file']} hash differs")
                shutil.copy2(helper_source, work / Path(helper["file"]).name)
                helpers.append(Path(helper["file"]).name)
            spec = {
                "mode": mode,
                "source": str(source),
                "expected_sha256": example["source_sha256"],
                "out_dir": str(out),
                "work_dir": str(work),
            }
            if helpers:
                spec["helpers"] = helpers
            # With analysis, the child entry point is analysis.py, which runs the
            # unchanged harness (same bytes, same capture identity) and observes it.
            entry = HARNESS
            if analysis:
                entry = ANALYSIS
                spec.update(
                    analysis_harness=str(HARNESS), analysis_harness_sha256=sha256_file(HARNESS)
                )
            log = contained(run_root, log_rel)
            if mode == "native" and lock is not None:
                with gpu_lock(lock):
                    outcome = run_child(python, spec, tmp, log, timeout_s, harness=entry)
            else:
                outcome = run_child(python, spec, tmp, log, timeout_s, harness=entry)
            result = outcome.result
            if outcome.timed_out:
                result = {
                    "status": "failed",
                    "figures": [],
                    "diagnostic": f"timed out after {timeout_s:.0f} s; process group killed",
                }
            elif result is None:
                result = {
                    "status": "failed",
                    "figures": [],
                    "diagnostic": f"child exited {outcome.returncode} without a result",
                }
            for figure in result.get("figures", []):
                if figure.get("screenshot"):
                    shutil.copy2(out / figure["screenshot"], target / figure["screenshot"])
                if figure.get("analysis"):
                    shutil.copy2(out / figure["analysis"], target / figure["analysis"])
            (target / "result.json").write_text(json.dumps(result, indent=1, sort_keys=True))
            outcomes[backend] = {"result": result, "artifact_dir": artifact_dir, "log": log_rel}
            summary["backends"][backend] = {
                "status": result["status"],
                "diagnostic": result.get("diagnostic"),
                "elapsed_s": round(outcome.elapsed_s, 2),
                "returncode": outcome.returncode,
                "timed_out": outcome.timed_out,
                "figures_registered": result.get("figures_registered"),
                "figures_captured": len(result.get("figures", [])),
            }
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    for backend, data in outcomes.items():
        summary["backends"].setdefault(
            backend,
            {"status": data["result"]["status"], "diagnostic": data["result"].get("diagnostic")},
        )
        registered = data["result"].get("figures_registered")
        if registered is not None and registered != len(data["result"]["figures"]):
            summary["backends"][backend]["accounting_error"] = (
                f"{registered} figures registered, {len(data['result']['figures'])} captured"
            )
    source_changed = any(d["result"]["status"] == "source_changed" for d in outcomes.values())
    by_index = {
        backend: {f["index"]: f for f in data["result"]["figures"]}
        for backend, data in outcomes.items()
    }
    # Every figure either backend registered or captured gets a row, so a registered
    # but uncaptured figure is reported as missing rather than silently dropped.
    registered = max([d["result"].get("figures_registered") or 0 for d in outcomes.values()] + [1])
    indices = sorted(set(range(registered)).union(*(v.keys() for v in by_index.values())))
    rows = []
    for index in indices:
        row: dict[str, Any] = {
            "id": f"{example['id']}#fig{index:02d}",
            "example_id": example["id"],
            "figure_index": index,
            "kind": example.get("kind", "original_unchanged"),
            "source_changed": source_changed,
            "source_sha256": example["source_sha256"],
            "expected_differences": [],
        }
        for backend, data in outcomes.items():
            result = data["result"]
            status = result["status"]
            if status == "source_changed":
                status = "not_run"
            row[backend] = _backend_record(
                status,
                result.get("diagnostic"),
                by_index[backend].get(index),
                run_root,
                data["artifact_dir"],
                data["log"],
            )
            if result.get("random_state"):
                row[backend]["random_state"] = result["random_state"]
        native = row["datoviz"]
        row["expected_differences"] = list(native.get("native_diagnostics", []))
        ref_fig = by_index["matplotlib"].get(index)
        nat_fig = by_index["datoviz"].get(index)
        if ref_fig and nat_fig:
            row["semantic_differences"] = semantic_differences(
                ref_fig.get("semantic"), nat_fig.get("semantic")
            )
        if row["matplotlib"]["screenshot"] and native["screenshot"]:
            row["comparison"] = compare_images(
                contained(run_root, row["matplotlib"]["screenshot"]),
                contained(run_root, native["screenshot"]),
            )
        if native["status"] == "passed" and (analysis or "composition_session" in native):
            from .composition import applies, saved_documents, validate

            try:
                docs = saved_documents(run_root, row)
                if applies(row, docs, nat_fig.get("session_type") if nat_fig else None):
                    validate(row, docs)
                    row["composition_verified"] = True
            except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
                native["status"] = "failed"
                native["diagnostic"] = f"unauthenticated capture analysis: {exc}"
        rows.append(row)
    return rows, summary


def run_corpus(
    corpus_root: Path,
    run_root: Path,
    python: Path,
    example_ids: list[str],
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    provenance_extra: dict[str, Any] | None = None,
    lock: Path | None = GPU_LOCK,
    backends: tuple[str, ...] = tuple(MODES),
    analysis: bool = False,
) -> dict[str, Any]:
    corpus = json.loads((corpus_root / "corpus.json").read_text())
    validate_corpus(corpus, corpus_root)
    examples = {e["id"]: e for e in corpus["examples"]}
    unknown = [i for i in example_ids if i not in examples]
    if unknown:
        raise KeyError(f"unknown example ids: {unknown}")
    not_eligible = [i for i in example_ids if not examples[i]["eligible"]]
    if not_eligible:
        raise ValueError(f"ineligible examples requested: {not_eligible}")
    run_root.mkdir(parents=True, exist_ok=True)
    runtime = probe_runtime(python)
    harness_sha = sha256_file(HARNESS)
    tooling = {p.name: sha256_file(p) for p in sorted(HERE.glob("*.py"))}
    rows: list[dict[str, Any]] = []
    summaries = []
    for example_id in example_ids:
        figures, summary = run_example(
            examples[example_id],
            corpus_root,
            run_root,
            python,
            timeout_s,
            lock=lock,
            backends=backends,
            analysis=analysis,
        )
        rows.extend(figures)
        summaries.append(summary)
    provenance = {
        "python": str(python),
        "runtime": runtime,
        "harness_sha256": harness_sha,
        "analysis_sha256": sha256_file(ANALYSIS) if analysis else None,
        "tooling_sha256": tooling,
        "corpus_root": str(corpus_root),
        "corpus_file_sha256": sha256_file(corpus_root / "corpus.json"),
        "matplotlib_source_revision": corpus["source_revision"],
        "timeout_s": timeout_s,
        "backends": list(backends),
        "reference_backend": "Agg (savefig of each captured figure)",
        "native_capture": f"{NATIVE_CAPTURE_METHOD}: FigureCanvasNative.capture_png_bytes() "
        "completed offscreen frame from the gsp_datoviz session",
        "harness_policy": "backend selection; pyplot.show capture boundary with blocking-show "
        "close semantics; end/closed_by_script capture; sandbox audit hook; "
        "PYTHONHASHSEED=0. No artist/style/geometry edits.",
        "fallback_policy": "VisPy2 semantic importer has no raster fallback; CPU savefig output "
        "is never recorded as native.",
        **(provenance_extra or {}),
    }
    # Candidate identity: installed bytes + harness only; corpus identity stays separate.
    label = (provenance_extra or {}).get("candidate_label", "candidate")
    identity = {"runtime": runtime, "harness": harness_sha, "label": label}
    run = {
        "schema": RUN_SCHEMA,
        "candidate_id": f"{label}-{sha256_bytes(json.dumps(identity, sort_keys=True).encode())[:12]}",
        "corpus_digest": corpus["corpus_digest"],
        "provenance": provenance,
        "examples": summaries,
        "figures": rows,
    }
    validate_run(run, run_root)
    (run_root / "run.json").write_text(json.dumps(run, indent=1, sort_keys=True) + "\n")
    return run
