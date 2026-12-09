"""Upstream gallery figures in the review dashboard (fixture-backed, no windows)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from tools import review_upstream as up
from tools import review_web as web
from tools import review_cases


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def backend(
    root: Path, example: str, name: str, index: int, status: str = "passed", salt: str = ""
) -> dict:
    record = {
        "status": status,
        "diagnostic": None if status == "passed" else "SemanticImportError: unsupported thing",
        "native_render_verified": name == "datoviz" and status == "passed",
        "capture_method": ("gsp_session_capture" if name == "datoviz" else "agg_savefig")
        if status == "passed"
        else None,
        "native_diagnostics": [],
        "log": f"artifacts/{example}/{name}/child.log",
        "screenshot": None,
    }
    folder = root / "artifacts" / example / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "child.log").write_text("log\n")
    if status == "passed":
        data = f"png {example} {name} {index}{salt}".encode()
        (folder / f"figure-{index:02d}.png").write_bytes(data)
        record.update(
            screenshot=f"artifacts/{example}/{name}/figure-{index:02d}.png",
            screenshot_sha256=sha(data),
            image={"width": 640, "height": 480},
        )
    return record


def make_run(
    base: Path,
    *,
    kind="original_unchanged",
    candidate="cand-1",
    figures=None,
    name="run",
    native_salt="",
):
    corpus_root, run_root = base / f"{name}-corpus", base / f"{name}-run"
    (corpus_root / "sources").mkdir(parents=True)
    run_root.mkdir()
    examples = []
    specs = figures or [
        ("cat/simple", 1, 5, [("passed", "passed")]),
        ("cat/multi", 1, 9, [("passed", "passed"), ("passed", "unsupported")]),
        ("cat/harder", 2, 3, [("passed", "passed")]),
    ]
    run_figures = []
    for example_id, tier, lines, outputs in specs:
        source = f"sources/{example_id.replace('/', '__')}.py".encode().decode()
        data = f"# {example_id}\nimport matplotlib.pyplot as plt\n".encode()
        (corpus_root / source).write_bytes(data)
        examples.append(
            {
                "id": example_id,
                "category": example_id.split("/")[0],
                "complexity_tier": tier,
                "required_features": ["line"],
                "dependencies": [],
                "eligible": True,
                "exclusion_reason": None,
                "source_file": source,
                "source_sha256": sha(data),
                "source_url": "https://example.invalid/" + example_id,
                "page_url": f"https://matplotlib.org/stable/gallery/{example_id}.html",
                "audit": {"code_lines": lines},
            }
        )
        slug = example_id.replace("/", "__")
        for index, (reference, native) in enumerate(outputs):
            run_figures.append(
                {
                    "id": f"{example_id}#fig{index:02d}",
                    "example_id": example_id,
                    "figure_index": index,
                    "kind": kind,
                    "source_changed": False,
                    "source_sha256": sha(data),
                    "expected_differences": ["theme"],
                    "matplotlib": backend(run_root, slug, "matplotlib", index, reference),
                    "datoviz": backend(run_root, slug, "datoviz", index, native, native_salt),
                }
            )
    corpus = {"schema": up.CORPUS_SCHEMA, "corpus_digest": "digest-1", "examples": examples}
    run = {
        "schema": up.RUN_SCHEMA,
        "candidate_id": candidate,
        "corpus_digest": "digest-1",
        "provenance": {"harness_sha256": "h1", "runtime": {"packages": {}}},
        "figures": run_figures,
    }
    (corpus_root / "corpus.json").write_text(json.dumps(corpus))
    (run_root / "run.json").write_text(json.dumps(run))
    return {
        "kind": kind,
        "candidate_id": candidate,
        "corpus_root": str(corpus_root),
        "run_root": str(run_root),
        "corpus_sha256": sha((corpus_root / "corpus.json").read_bytes()),
        "run_sha256": sha((run_root / "run.json").read_bytes()),
    }


def write_ready(base: Path, runs: list[dict], superseded: list[dict] = ()) -> Path:
    path = base / "pilot-ready.json"
    ready = {"schema": up.READY_SCHEMA, "status": "ready", "runs": runs}
    if superseded:
        ready["superseded_runs"] = list(superseded)
    path.write_text(json.dumps(ready))
    return path


class FakeLauncher:
    """Records plans; children are inert sleeps in their own process group."""

    instances: list = []

    def __init__(self, _ready):
        self.started, self.stopped = [], []
        FakeLauncher.instances.append(self)

    def plan(self, example_id, figure_id, mode):
        names = ("reference", "native") if mode == "both" else (mode,)
        return [SimpleNamespace(example_id=example_id, figure_id=figure_id, mode=n) for n in names]

    def start(self, plan):
        log = Path(self.tmp) / f"{plan.mode}-{len(self.started)}.log"
        log.write_text("child\n")
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True
        )
        self.started.append(plan)
        return process, log, process

    def stop(self, process, keep_log):
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        self.stopped.append(keep_log)
        if keep_log is not None:
            keep_log.write_text("kept\n")


def no_launcher(_ready):
    raise up.LaunchUnavailable("runner launch registry not available")


@pytest.fixture
def pilot(tmp_path):
    ready = write_ready(tmp_path, [make_run(tmp_path)])
    return tmp_path, ready


def review(ready, state, factory=no_launcher):
    state.mkdir(exist_ok=True)
    return up.UpstreamReview(ready, state, launcher_factory=factory)


def figure(snapshot, key):
    return next(f for f in snapshot["figures"] if f["key"] == key)


def save(r, key, verdict, note=""):
    current = figure(r.snapshot([]), key)
    r.save_feedback(
        {
            "figure_key": key,
            "verdict": verdict,
            "note": note,
            "observed_figure": current["fingerprint"],
        }
    )


def test_one_item_per_output_figure_sorted_simplest_first(pilot):
    base, ready = pilot
    snapshot = review(ready, base / "state").snapshot([])
    keys = [f["key"] for f in snapshot["figures"]]
    assert keys == [
        "original:cat/simple#fig00",
        "original:cat/multi#fig00",
        "original:cat/multi#fig01",
        "original:cat/harder#fig00",
    ]
    multi = figure(snapshot, "original:cat/multi#fig01")
    assert multi["figure_count"] == 2 and multi["figure_index"] == 1
    # Unsupported figures stay in the coverage list but never enter the queue.
    assert snapshot["batch"] == [k for k in keys if k != "original:cat/multi#fig01"]
    assert snapshot["counts"]["examples"] == 3 and snapshot["counts"]["figures"] == 4
    assert snapshot["counts"]["native"] == 3 and snapshot["counts"]["not_native"] == 1
    assert snapshot["counts"]["awaiting_verdict"] == 3
    assert multi["automated"]["status"] == "unsupported"
    assert multi["native"]["image_url"] is None and "unsupported" in multi["native"]["diagnostic"]
    assert not multi["approvable"]
    assert multi["launch"]["native"]["allowed"] is False


def test_classification_keeps_least_original_kind(tmp_path):
    fixture_run = make_run(tmp_path, kind="original_unchanged", name="fx")
    fixture_run["kind"] = "harness_fixture"
    changed = make_run(
        tmp_path, name="changed", figures=[("x/changed", 1, 2, [("passed", "passed")])]
    )
    run = json.loads(Path(changed["run_root"], "run.json").read_text())
    run["figures"][0]["source_changed"] = True
    Path(changed["run_root"], "run.json").write_text(json.dumps(run))
    changed["run_sha256"] = sha(Path(changed["run_root"], "run.json").read_bytes())
    r = review(write_ready(tmp_path, [fixture_run, changed]), tmp_path / "s")
    snapshot = r.snapshot([])
    sections = r.figures
    assert all(k.startswith("fixture:") for k in sections if "cat/" in k)
    assert sections["edited:x/changed#fig00"]["kind"] == "edited_demonstration"
    assert any(
        "disagree" in n for n in sections["fixture:cat/simple#fig00"]["classification_notes"]
    )
    # Fixtures and edited figures are hidden entirely: no cards, counts, queue or media.
    assert r.public == set() and snapshot["figures"] == []
    assert snapshot["batch"] == [] and snapshot["counts"]["figures"] == 0
    with pytest.raises(ValueError):
        r.save_feedback(
            {"figure_key": "fixture:cat/simple#fig00", "verdict": "issue", "observed_figure": "x"}
        )


def test_reject_issue_defer_and_approval_rules(pilot):
    base, ready = pilot
    r = review(ready, base / "state")
    with pytest.raises(up.UpstreamError, match="approval"):
        save(r, "original:cat/multi#fig01", "approve")
    save(r, "original:cat/multi#fig01", "reject", "wrong markers")
    save(r, "original:cat/simple#fig00", "approve")
    save(r, "original:cat/harder#fig00", "defer")
    with pytest.raises(up.UpstreamError):
        save(r, "original:cat/simple#fig00", "accept")  # Legacy verdict name is not upstream.
    with pytest.raises(up.UpstreamError):
        r.save_feedback({"figure_key": "original:cat/simple#fig00", "verdict": "issue"})
    snapshot = review(ready, base / "state").snapshot([])  # Survives restart.
    assert figure(snapshot, "original:cat/multi#fig01")["feedback"]["verdict"] == "reject"
    assert snapshot["batch"] == ["original:cat/multi#fig00"]
    save(r, "original:cat/multi#fig01", "issue")
    history = figure(r.snapshot([]), "original:cat/multi#fig01")["feedback"]["history"]
    assert [h["verdict"] for h in history] == ["reject"] and history[0]["note"] == "wrong markers"


def test_new_candidate_with_changed_screenshots_never_inherits_a_verdict(tmp_path):
    first = write_ready(tmp_path, [make_run(tmp_path, candidate="cand-1")])
    r = review(first, tmp_path / "state")
    save(r, "original:cat/simple#fig00", "approve", "looks right")
    second_base = tmp_path / "second"
    second_base.mkdir()
    second = write_ready(
        second_base, [make_run(second_base, candidate="cand-2", native_salt=" changed")]
    )
    snapshot = review(second, tmp_path / "state").snapshot([])
    item = figure(snapshot, "original:cat/simple#fig00")
    assert item["feedback"]["verdict"] == "pending" and item["feedback"]["stale"]
    assert item["feedback"]["note"] == ""
    assert item["feedback"]["recorded"]["verdict"] == "approve"
    assert item["feedback"]["recorded"]["candidate_id"] == "cand-1"
    assert "original:cat/simple#fig00" in snapshot["batch"]


def test_byte_identical_screenshots_carry_the_verdict_under_a_new_candidate(tmp_path):
    first = write_ready(tmp_path, [make_run(tmp_path, candidate="cand-1")])
    save(review(first, tmp_path / "state"), "original:cat/simple#fig00", "approve", "ok")
    base = tmp_path / "second"
    base.mkdir()
    second = write_ready(base, [make_run(base, candidate="cand-2")])
    snapshot = review(second, tmp_path / "state").snapshot([])
    item = figure(snapshot, "original:cat/simple#fig00")
    assert item["feedback"]["verdict"] == "approve" and item["feedback"]["carried"]
    assert not item["feedback"]["stale"] and item["feedback"]["note"] == "ok"
    assert item["feedback"]["recorded"]["candidate_id"] == "cand-1"
    assert "original:cat/simple#fig00" not in snapshot["queue"]


def test_legacy_records_carry_only_through_a_hash_checked_superseded_run(tmp_path):
    old = make_run(tmp_path, candidate="cand-1")
    first = write_ready(tmp_path, [old])
    save(review(first, tmp_path / "state"), "original:cat/simple#fig00", "approve")
    save(review(first, tmp_path / "state"), "original:cat/multi#fig00", "approve")
    path = tmp_path / "state" / "upstream-feedback.json"
    saved = json.loads(path.read_text())
    for record in saved["figures"].values():
        del record["content_fingerprint"]  # Records written before content identities.
    path.write_text(json.dumps(saved))
    base = tmp_path / "second"
    base.mkdir()
    # The native output of cat/multi changes status; cat/simple is byte-identical.
    specs = [
        ("cat/simple", 1, 5, [("passed", "passed")]),
        ("cat/multi", 1, 9, [("passed", "unsupported"), ("passed", "unsupported")]),
        ("cat/harder", 2, 3, [("passed", "passed")]),
    ]
    current = make_run(base, candidate="cand-2", figures=specs)
    without = review(write_ready(base, [current]), tmp_path / "state").snapshot([])
    assert figure(without, "original:cat/simple#fig00")["feedback"]["stale"]
    (base / "pilot-ready.json").unlink()
    ready = write_ready(base, [current], superseded=[old])
    snapshot = review(ready, tmp_path / "state").snapshot([])
    simple = figure(snapshot, "original:cat/simple#fig00")["feedback"]
    assert simple["carried"] and simple["verdict"] == "approve"
    multi = figure(snapshot, "original:cat/multi#fig00")["feedback"]
    assert multi["stale"] and not multi["carried"] and multi["verdict"] == "pending"
    # Superseded runs never become reviewable figures or media.
    assert len(snapshot["figures"]) == 4 and all(f["run"] == 0 for f in snapshot["figures"])
    tampered = json.loads(Path(old["run_root"], "run.json").read_text())
    tampered["candidate_id"] = "forged"
    Path(old["run_root"], "run.json").write_text(json.dumps(tampered))
    with pytest.raises(up.UpstreamError, match="superseded run 0"):
        review(ready, tmp_path / "state")


def test_freeze_keeps_superseded_manifests_without_media(tmp_path):
    old = make_run(tmp_path, candidate="cand-1", name="old")
    current = make_run(tmp_path, candidate="cand-2")
    ready = write_ready(tmp_path, [current], superseded=[old])
    frozen = up.freeze(ready, tmp_path / "bundle")
    manifest = json.loads(frozen.read_text())
    root = Path(manifest["superseded_runs"][0]["run_root"])
    assert root.parent.name == "superseded-0"
    assert sorted(p.name for p in root.parent.rglob("*") if p.is_file()) == [
        "corpus.json",
        "run.json",
    ]


def test_legacy_feedback_is_preserved_and_unknown_upstream_schema_refused(pilot, monkeypatch):
    base, ready = pilot
    state = base / "state"
    state.mkdir()
    legacy = {
        "schema": "vispy2.review-feedback.v1",
        "cases": {"measurements": {"verdict": "accept", "note": "old", "history": []}},
    }
    (state / "feedback.json").write_text(json.dumps(legacy))
    before = (state / "feedback.json").read_bytes()
    runtime = {
        "fingerprint": "r",
        "native_sha256": "n",
        "platform": "p",
        "packages": {"datoviz": {"version": "x"}},
    }
    monkeypatch.setattr(web, "CASES", (review_cases.get_case("measurements"),))
    monkeypatch.setattr(web, "source_inputs", lambda: {})
    workspace = web.Workspace(
        python=Path("/unused"),
        media=base / "media",
        state=state,
        runtime_probe=lambda _: dict(runtime),
        upstream=ready,
        upstream_launcher=no_launcher,
    )
    snapshot = workspace.snapshot()
    assert snapshot["cases"][0]["feedback"]["recorded"]["verdict"] == "accept"
    key = "original:cat/simple#fig00"
    fp = figure(snapshot["upstream"], key)["fingerprint"]
    workspace.save_feedback({"figure_key": key, "verdict": "issue", "observed_figure": fp})
    assert (state / "feedback.json").read_bytes() == before
    assert (
        json.loads((state / "upstream-feedback.json").read_text())["figures"][key]["verdict"]
        == "issue"
    )
    workspace.close()
    (state / "upstream-feedback.json").write_text(json.dumps({"schema": "other"}))
    with pytest.raises(up.UpstreamError, match="unsupported upstream feedback"):
        review(ready, state)


def test_artifacts_are_contained_and_hash_checked(pilot):
    base, ready = pilot
    r = review(ready, base / "state")
    item = figure(r.snapshot([]), "original:cat/simple#fig00")
    relative = item["native"]["image_url"][len("/media/") :]
    assert r.media_file(relative).is_file()
    for bad in (
        "upstream/0/run/../../pilot-ready.json",
        "upstream/0/run/run.json",
        "upstream/9/x.png",
    ):
        with pytest.raises(up.UpstreamError):
            r.media_file(bad)
    for bad in ("../x", "/etc/passwd", "a\\b", "", "~/x"):
        with pytest.raises(up.UpstreamError):
            up.contained(base, bad)
    r.media[relative][0].write_bytes(b"tampered")
    with pytest.raises(up.UpstreamError):
        r.media_file(relative)
    changed = figure(r.snapshot([]), "original:cat/simple#fig00")
    assert changed["automated"]["status"] == "invalid" and changed["native"]["image_url"] is None
    with pytest.raises(up.UpstreamError, match="approval"):
        save(r, "original:cat/simple#fig00", "approve")


def test_escaping_manifest_paths_are_refused(tmp_path):
    run = make_run(tmp_path)
    manifest = json.loads(Path(run["run_root"], "run.json").read_text())
    manifest["figures"][0]["datoviz"]["screenshot"] = "../outside.png"
    Path(run["run_root"], "run.json").write_text(json.dumps(manifest))
    run["run_sha256"] = sha(Path(run["run_root"], "run.json").read_bytes())
    snapshot = review(write_ready(tmp_path, [run]), tmp_path / "s").snapshot([])
    item = figure(snapshot, "original:cat/simple#fig00")
    assert item["automated"]["status"] == "invalid" and item["native"]["image_url"] is None


def test_ready_manifest_must_match_frozen_runs(pilot):
    base, ready = pilot
    data = json.loads(ready.read_text())
    Path(data["runs"][0]["run_root"], "run.json").write_text("{}")
    with pytest.raises(up.UpstreamError, match="differs"):
        review(ready, base / "state")
    data["status"] = "building"
    ready.write_text(json.dumps(data))
    with pytest.raises(up.UpstreamError, match="not marked ready"):
        review(ready, base / "state")


def test_freeze_is_independent_of_later_runner_output(pilot):
    base, ready = pilot
    frozen = up.freeze(ready, base / "frozen")
    original_run = Path(json.loads(ready.read_text())["runs"][0]["run_root"])
    for path in original_run.rglob("*.png"):
        path.write_bytes(b"runner rewrote this later")
    r = review(frozen, base / "state")
    snapshot = r.snapshot([])
    assert figure(snapshot, "original:cat/simple#fig00")["automated"]["status"] == "passed"
    assert all(
        str(base / "frozen") in run
        for run in (json.loads(frozen.read_text())["runs"][0]["run_root"],)
    )
    assert not (frozen.stat().st_mode & 0o222)
    with pytest.raises(up.UpstreamError, match="exists"):
        up.freeze(ready, base / "frozen")


@pytest.fixture
def launch_workspace(pilot, monkeypatch, tmp_path):
    base, ready = pilot
    runtime = {
        "fingerprint": "r",
        "native_sha256": "n",
        "platform": "p",
        "packages": {"datoviz": {"version": "x"}},
    }
    monkeypatch.setattr(web, "CASES", (review_cases.get_case("measurements"),))
    monkeypatch.setattr(web, "source_inputs", lambda: {})
    monkeypatch.setenv("DISPLAY", ":99")
    FakeLauncher.tmp = str(tmp_path)
    workspace = web.Workspace(
        python=Path("/unused"),
        media=base / "media",
        state=base / "state",
        runtime_probe=lambda _: dict(runtime),
        upstream=ready,
        upstream_launcher=FakeLauncher,
    )
    yield workspace, FakeLauncher.instances[-1]
    workspace.close()


def test_launch_allowlist_status_and_stop(launch_workspace):
    workspace, launcher = launch_workspace
    for data in (
        {"figure_key": "original:../../etc#fig00", "mode": "both"},
        {"figure_key": "original:cat/simple#fig00", "mode": "; sh"},
        {"figure_key": "original:cat/multi#fig01", "mode": "native"},
        {"figure_key": "original:cat/multi#fig01", "mode": "both"},
    ):
        with pytest.raises(ValueError):
            workspace.launch(data)
    assert launcher.started == []
    workspace.launch(
        {"figure_key": "original:cat/multi#fig01", "mode": "reference", "argv": ["sh"]}
    )
    workspace.launch({"figure_key": "original:cat/simple#fig00", "mode": "native"})
    assert [p.mode for p in launcher.started] == ["reference", "native"]
    with pytest.raises(ValueError, match="two examples"):
        workspace.launch({"figure_key": "original:cat/harder#fig00", "mode": "reference"})
    processes = workspace.snapshot()["processes"]
    assert {p["figure_key"] for p in processes} == {
        "original:cat/multi#fig01",
        "original:cat/simple#fig00",
    }
    for process in processes:
        workspace.stop(process["id"])
    assert all(r["_process"].poll() is not None for r in workspace.processes.values())
    assert all("_handle" not in r for r in workspace.processes.values())
    assert len(launcher.stopped) == 2 and all(p.read_text() == "kept\n" for p in launcher.stopped)
    assert all(workspace.logs(p["id"]) == "kept\n" for p in processes)


def test_launch_unavailable_is_explicit(pilot):
    base, ready = pilot
    r = review(ready, base / "state")
    item = figure(r.snapshot([]), "original:cat/simple#fig00")
    assert not item["launch"]["reference"]["allowed"]
    assert "not available" in item["launch"]["reference"]["reason"]


def test_http_routes_serve_upstream_media_and_export(launch_workspace):
    workspace, _ = launch_workspace
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        snapshot = json.load(urlopen(origin + "/api/review"))
        item = figure(snapshot["upstream"], "original:cat/simple#fig00")
        assert urlopen(origin + item["native"]["image_url"]).read().startswith(b"png")
        for bad in ("/media/upstream/0/run/run.json", "/media/upstream/0/run/%2e%2e/x"):
            with pytest.raises(HTTPError):
                urlopen(origin + bad)
        body = json.dumps(
            {"figure_key": item["key"], "verdict": "reject", "observed_figure": item["fingerprint"]}
        ).encode()
        with pytest.raises(HTTPError) as denied:
            urlopen(Request(origin + "/api/feedback", body, {"Content-Type": "application/json"}))
        assert denied.value.code == 403
        urlopen(
            Request(
                origin + "/api/feedback",
                body,
                {"Content-Type": "application/json", "X-Review-Token": workspace.token},
            )
        )
        exported = json.load(urlopen(origin + "/api/export"))
        assert exported["schema"] == "vispy2.review-feedback.v1"
        assert exported["upstream"]["figures"][item["key"]]["verdict"] == "reject"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_refusals_distinguish_expired_sessions_from_foreign_origins(launch_workspace):
    """Both checks stay strict; only the refusal codes differ, and nothing is written."""
    workspace, _ = launch_workspace
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        item = figure(
            json.load(urlopen(origin + "/api/review"))["upstream"], "original:cat/simple#fig00"
        )
        body = json.dumps(
            {"figure_key": item["key"], "verdict": "issue", "observed_figure": item["fingerprint"]}
        ).encode()
        feedback = workspace.upstream.feedback_path
        cases = [
            ({}, "session_missing"),
            ({"X-Review-Token": "token-of-an-earlier-server"}, "session_expired"),
            (
                {"X-Review-Token": workspace.token, "Origin": "https://elsewhere.invalid"},
                "origin_rejected",
            ),
            (
                {"X-Review-Token": workspace.token, "Origin": origin.replace("http:", "https:")},
                "origin_rejected",
            ),
            ({"X-Review-Token": "stale", "Origin": "https://elsewhere.invalid"}, "origin_rejected"),
        ]
        for headers, code in cases:
            with pytest.raises(HTTPError) as denied:
                urlopen(
                    Request(
                        origin + "/api/feedback",
                        body,
                        {"Content-Type": "application/json", **headers},
                    )
                )
            assert denied.value.code == 403
            assert json.loads(denied.value.read())["code"] == code
            assert not feedback.exists()
        # A restart issues a new token: the earlier one is refused as expired.
        previous = workspace.token
        workspace.token = "renewed-token"
        with pytest.raises(HTTPError) as denied:
            urlopen(
                Request(
                    origin + "/api/feedback",
                    body,
                    {
                        "Content-Type": "application/json",
                        "X-Review-Token": previous,
                        "Origin": origin,
                    },
                )
            )
        assert json.loads(denied.value.read())["code"] == "session_expired"
        urlopen(
            Request(
                origin + "/api/feedback",
                body,
                {
                    "Content-Type": "application/json",
                    "X-Review-Token": "renewed-token",
                    "Origin": origin,
                },
            )
        )
        saved = json.loads(feedback.read_text())["figures"][item["key"]]
        assert saved["verdict"] == "issue" and saved["history"] == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_client_retries_feedback_once_and_never_launches():
    script = (web.ASSETS / "app.js").read_text()
    channel = script[script.index("function postFeedback(") : script.index("const contentIdentity")]
    # Exactly one retry, only for renewable codes and only for unchanged inputs.
    assert channel.count("request('/api/feedback', payload)") == 2
    assert "if (!renewable(error)) throw error;" in channel and "if (!stillValid(fresh))" in channel
    mutate = script[
        script.index("async function mutate(") : script.index("function updateFeedbackStatus(")
    ]
    assert "request(path, payload)" in mutate and mutate.count("request(path") == 1
    assert "The action was not performed" in mutate
    # Feedback never goes through the page-wide mutate path, which re-renders everything.
    assert "mutate('/api/feedback'" not in script


def test_dashboard_assets_cover_upstream_controls():
    script = (web.ASSETS / "app.js").read_text()
    for text in (
        "['reject','Reject']",
        "media-diagnostic",
        "Entire gallery",
        "Next figure",
        "observed_figure",
        "'/api/stop'",
    ):
        assert text in script
    # Gateway rewrites depend on these exact legacy strings.
    assert "if (!reading && !state.read_only) renderRuns(main,item);" in script
    assert "'Connected locally'" in script and "Run locally" in script


def test_figure_carries_official_gallery_page_link(pilot):
    base, ready = pilot
    item = figure(review(ready, base / "state").snapshot([]), "original:cat/simple#fig00")
    assert item["example"]["page_url"] == "https://matplotlib.org/stable/gallery/cat/simple.html"
    script = (web.ASSETS / "app.js").read_text()
    # Only https links on matplotlib.org, opened in a new tab without an opener.
    assert "url.protocol === 'https:' && url.hostname === 'matplotlib.org'" in script
    assert "a.target = '_blank'; a.rel = 'noopener noreferrer';" in script
    views = (web.ASSETS / "inventory.js").read_text()
    assert "'Matplotlib gallery page ↗'" in script and "'Gallery page ↗'" in views
    assert "a.target = '_blank'; a.rel = 'noopener noreferrer';" in views


def test_figure_page_puts_screenshot_review_before_interactive_runs():
    script = (web.ASSETS / "app.js").read_text()
    body = script[script.index("function renderUpstreamFigure(") :]
    order = [
        body.index("galleryLink(f,'gallery-link'"),
        body.index("upReviewBar(main, f, next);"),
        body.index("upMedia(f,'reference'), upMedia(f,'native')"),
        body.index("upRuns(main, f);"),
        body.index("upHistory(main, f);"),
    ]
    assert order == sorted(order)
    # One verdict control set: no second assessment panel that could double-save.
    assert script.count("setAttribute('aria-label','Human verdict')") == 2  # API + gallery
    assert "'Screenshot review'" in script
    assert "it is not interactive acceptance" in up.VERDICT_HELP["approve"]


def test_saved_approval_persists_with_its_fingerprint_across_restart(pilot):
    base, ready = pilot
    key = "original:cat/simple#fig00"
    save(review(ready, base / "state"), key, "approve", "screenshots match")
    before = (base / "state" / "upstream-feedback.json").read_bytes()
    restarted = review(ready, base / "state").snapshot([])
    item = figure(restarted, key)
    assert item["feedback"]["verdict"] == "approve" and not item["feedback"]["stale"]
    assert item["feedback"]["recorded"]["figure_fingerprint"] == item["fingerprint"]
    assert key not in restarted["queue"]
    assert (base / "state" / "upstream-feedback.json").read_bytes() == before
