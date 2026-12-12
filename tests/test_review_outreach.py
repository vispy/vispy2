"""Outreach storyboard review: plan validation, private feedback and HTTP controls."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from tools import review_outreach as outreach
from tools import review_web as web


def plan_value(tmp_path: Path) -> dict:
    (tmp_path / "notes.md").write_text("# Private notes\n")
    shots = [
        {"id": "s1", "start": 0, "end": 4, "title": "Open", "shot": "Drag.", "narration": "Hook?"},
        {"id": "s2", "start": 4, "end": 8, "title": "Edit", "shot": "Diff.", "narration": "Rerun."},
    ]
    return {
        "schema": outreach.PLAN_SCHEMA,
        "campaign": {
            "id": "test-campaign",
            "title": "Launch video",
            "question": "Which plot?",
            "label": "Storyboard review",
            "revision": 1,
            "date": "2026-12-12",
        },
        "status": {
            "production_authorized": False,
            "publication_authorized": False,
            "verified_plot_fps": None,
            "verified_ratio": None,
            "public_install_verified": False,
            "voice_auditioned": False,
            "audio_generated": False,
            "footage_recorded": False,
        },
        "stories": [
            {
                "id": story,
                "letter": letter,
                "title": f"Story {letter}",
                "hook": "Hook",
                "tradeoff": "Tradeoff",
                "summary": "Summary",
                "dataset": "Candidate only",
                "sketch": sketch,
                "suggested_first_view": letter == "A",
                "shots": copy.deepcopy(shots),
            }
            for story, letter, sketch in (
                ("map", "A", "rim"),
                ("depth", "B", "section"),
                ("chirp", "C", "chirp"),
            )
        ],
        "shared_cut": {
            "context": ["import matplotlib.pyplot as plt"],
            "added": ["import vispy2", "vispy2.use_matplotlib_backend()"],
            "command": "python plot.py",
            "rerun_label": "Rerun · startup skipped",
            "note": "Rerun, not hot swap.",
        },
        "proof": {
            "dial_label": "Plot FPS —",
            "dial_status": "Awaiting measurement",
            "dial_definition": "Distinct plot updates per second.",
            "ratio_card": {
                "title": "Isolated pan test",
                "rows": [{"label": "Ratio", "value": "pending"}],
            },
            "rules": [{"title": "Metric", "text": "Count plot updates."}],
            "fixed_rules": ["Rerun is shown."],
        },
        "choices": [
            {
                "id": "reveal",
                "label": "Reveal",
                "options": [
                    {"id": "hard_cut", "label": "Hard cut"},
                    {"id": "per_line", "label": "Per line"},
                ],
            }
        ],
        "voice": {
            "sample": "Sample.",
            "status": "No audio generated",
            "process": "Later.",
            "disclosure": "AI narration.",
            "candidates": [
                {
                    "name": "Voice",
                    "direction": "Calm",
                    "caveat": "Unlistened",
                    "links": [{"label": "Docs", "url": "https://example.org/docs"}],
                }
            ],
        },
        "music": {"summary": "Tempo change.", "notes": ["Voice only fallback."], "links": []},
        "sources": [
            {
                "name": "Catalog",
                "used_for": "A",
                "credit": "Credit.",
                "links": [{"label": "Catalog", "url": "https://example.org/catalog"}],
            }
        ],
        "release_facts": ["No verified ratio."],
        "steps": [{"title": "Review", "text": "Review here.", "pass_when": "Saved."}],
        "documents": [
            {
                "id": "notes",
                "label": "Notes",
                "file": "notes.md",
                "sha256": hashlib.sha256(b"# Private notes\n").hexdigest(),
            }
        ],
    }


def write_plan(tmp_path: Path, value: dict | None = None) -> Path:
    path = tmp_path / "outreach-plan.json"
    path.write_text(json.dumps(value if value is not None else plan_value(tmp_path)))
    return path


FEEDBACK = {
    "story": "combine",
    "combine": "A opening with B section",
    "shots": {
        "map": {"s1": {"decision": "keep", "comment": "good"}},
        "depth": {"s2": {"decision": "cut"}},
    },
    "choices": {"reveal": "per_line"},
    "change_one": "Shorter ending",
    "decision": "ready_for_production_planning",
}


def test_unconfigured_and_invalid_plans_are_unavailable_and_refuse_saves(tmp_path):
    review = outreach.OutreachReview(tmp_path, None)
    assert review.view() == {"status": "unavailable", "reason": outreach.UNCONFIGURED}
    with pytest.raises(outreach.OutreachError):
        review.save({"base_revision": 0, "feedback": {}})
    assert not (tmp_path / outreach.FEEDBACK_FILE).exists()

    for mutate in (
        lambda p: p["sources"][0]["links"][0].update(url="javascript:alert(1)"),
        lambda p: p["sources"][0]["links"][0].update(url="https://user:pw@example.org/"),
        lambda p: p["stories"][1].update(id="map"),
        lambda p: p["status"].update(verified_ratio=3.2),
        lambda p: p["status"].update(production_authorized=True),
        lambda p: p["proof"]["ratio_card"]["rows"][0].update(value="4.1x"),
        lambda p: p["shared_cut"]["added"].append("import extra"),
        lambda p: p["documents"][0].update(file="../outside.md"),
        lambda p: p.update(extra=True),
    ):
        value = plan_value(tmp_path)
        mutate(value)
        review = outreach.OutreachReview(tmp_path, write_plan(tmp_path, value))
        view = review.view()
        assert view["status"] == "unavailable" and "outreach plan" in view["reason"]
    assert (
        outreach.OutreachReview(tmp_path, tmp_path / "missing.json").view()["status"]
        == "unavailable"
    )


def test_feedback_saves_revisions_history_and_survives_restart(tmp_path):
    plan = write_plan(tmp_path)
    state = tmp_path / "state"
    state.mkdir()
    review = outreach.OutreachReview(state, plan)
    view = review.view()
    assert view["status"] == "available" and view["authorizes_production"] is False
    assert view["saved"]["revision"] == 0 and view["saved"]["current"] is None
    assert "_path" not in json.dumps(view)

    first = review.save({"base_revision": 0, "feedback": FEEDBACK})
    assert first["saved"]["revision"] == 1
    assert "Story: Combine — A opening with B section" in first["saved"]["summary"]
    assert "Decision: Ready for production planning" in first["saved"]["summary"]
    assert "Shot A 0–4 s (Open): Keep — good" in first["saved"]["summary"]
    second = review.save(
        {"base_revision": 1, "feedback": {**FEEDBACK, "decision": "hold", "story": "depth"}}
    )
    assert second["saved"]["revision"] == 2
    assert [item["revision"] for item in second["saved"]["history"]] == [1]

    reloaded = outreach.OutreachReview(state, plan).view()["saved"]
    assert reloaded["revision"] == 2
    assert reloaded["current"]["feedback"]["decision"] == "hold"
    assert reloaded["current"]["feedback"]["shots"]["depth"]["s2"] == {
        "decision": "cut",
        "comment": "",
    }
    assert reloaded["history"][0]["decision"] == "ready_for_production_planning"
    stored = json.loads((state / outreach.FEEDBACK_FILE).read_text())
    assert stored["schema"] == outreach.FEEDBACK_SCHEMA and stored["revision"] == 2
    assert not list(state.glob("*.tmp"))


def test_feedback_retains_every_revision_beyond_two_hundred(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    plan = write_plan(tmp_path)
    review = outreach.OutreachReview(state, plan)
    for revision in range(205):
        review.save({"base_revision": revision, "feedback": FEEDBACK})
    reloaded = outreach.OutreachReview(state, plan).view()["saved"]
    assert reloaded["revision"] == 205
    assert [item["revision"] for item in reversed(reloaded["history"])] == list(range(1, 205))


def test_bad_feedback_and_stale_revisions_write_nothing(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    review = outreach.OutreachReview(state, write_plan(tmp_path))
    for request in (
        {"base_revision": 0, "feedback": {**FEEDBACK, "story": "other"}},
        {"base_revision": 0, "feedback": {**FEEDBACK, "decision": "publish"}},
        {"base_revision": 0, "feedback": {**FEEDBACK, "choices": {"reveal": "slow_motion"}}},
        {"base_revision": 0, "feedback": {**FEEDBACK, "choices": {"unknown": None}}},
        {
            "base_revision": 0,
            "feedback": {**FEEDBACK, "shots": {"map": {"zz": {"decision": "keep"}}}},
        },
        {
            "base_revision": 0,
            "feedback": {**FEEDBACK, "shots": {"map": {"s1": {"decision": "maybe"}}}},
        },
        {"base_revision": 0, "feedback": {**FEEDBACK, "change_one": "x" * 4001}},
        {"base_revision": 0, "feedback": {**FEEDBACK, "extra": 1}},
        {"base_revision": 0, "feedback": []},
        {"base_revision": "0", "feedback": FEEDBACK},
        {"base_revision": True, "feedback": FEEDBACK},
        {"feedback": FEEDBACK},
    ):
        with pytest.raises(outreach.OutreachError):
            review.save(request)
    assert not (state / outreach.FEEDBACK_FILE).exists()

    review.save({"base_revision": 0, "feedback": FEEDBACK})
    before = (state / outreach.FEEDBACK_FILE).read_bytes()
    with pytest.raises(outreach.OutreachConflict):
        review.save({"base_revision": 0, "feedback": {**FEEDBACK, "decision": "hold"}})
    assert (state / outreach.FEEDBACK_FILE).read_bytes() == before


def test_concurrent_saves_from_the_same_revision_have_one_winner(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    review = outreach.OutreachReview(state, write_plan(tmp_path))
    results: list[str] = []

    def attempt(decision):
        try:
            review.save({"base_revision": 0, "feedback": {**FEEDBACK, "decision": decision}})
            results.append("saved")
        except outreach.OutreachConflict:
            results.append("conflict")

    threads = [threading.Thread(target=attempt, args=(d,)) for d in ("hold", "revise") * 4]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["conflict"] * 7 + ["saved"]
    assert review.view()["saved"]["revision"] == 1


def test_write_failure_and_unreadable_store_are_reported_honestly(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    plan = write_plan(tmp_path)
    review = outreach.OutreachReview(state, plan)

    def broken(path, value):
        raise OSError("disk full")

    monkeypatch.setattr(outreach, "atomic_json", broken)
    with pytest.raises(OSError):
        review.save({"base_revision": 0, "feedback": FEEDBACK})
    assert review.view()["saved"]["revision"] == 0
    monkeypatch.undo()

    (state / outreach.FEEDBACK_FILE).write_text("{not json")
    unreadable = outreach.OutreachReview(state, plan)
    view = unreadable.view()
    assert (
        view["persistence"]["available"] is False
        and "left untouched" in view["persistence"]["reason"]
    )
    with pytest.raises(outreach.OutreachError):
        unreadable.save({"base_revision": 0, "feedback": FEEDBACK})
    assert (state / outreach.FEEDBACK_FILE).read_text() == "{not json"


def test_documents_are_served_by_id_and_hash_checked(tmp_path):
    review = outreach.OutreachReview(tmp_path, write_plan(tmp_path))
    assert review.document("notes") == b"# Private notes\n"
    with pytest.raises(outreach.OutreachError):
        review.document("../outreach-plan.json")
    (tmp_path / "notes.md").write_text("changed")
    with pytest.raises(outreach.OutreachError):
        review.document("notes")


@pytest.fixture
def served(tmp_path: Path):
    runtime = {
        "fingerprint": "runtime-one",
        "native_sha256": "native-one",
        "platform": "test-platform",
        "packages": {"datoviz": {"version": "0.4.0rc3"}},
    }
    state_dir = tmp_path / "state"
    (state_dir).mkdir()
    gallery = {
        "schema": "vispy2.review-feedback.v1",
        "cases": {"measurements": {"verdict": "issue"}},
    }
    (state_dir / "feedback.json").write_text(json.dumps(gallery))
    workspace = web.Workspace(
        python=Path("/unused/python"),
        media=tmp_path / "media",
        state=state_dir,
        runtime_probe=lambda _: dict(runtime),
        outreach_plan=write_plan(tmp_path),
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield workspace, server, state_dir
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)
    workspace.close()


def test_http_routes_share_host_origin_and_token_checks(served):
    workspace, server, state_dir = served
    origin = f"http://127.0.0.1:{server.server_port}"
    gallery_before = (state_dir / "feedback.json").read_bytes()

    def request(path, data=None, headers=None):
        body = json.dumps(data).encode() if data is not None else None
        return urlopen(Request(origin + path, data=body, headers=headers or {}), timeout=5)

    def refused(path, data=None, headers=None) -> HTTPError:
        with pytest.raises(HTTPError) as error:
            request(path, data, headers)
        return error.value

    with request("/api/outreach") as response:
        view = json.load(response)
    assert view["status"] == "available" and view["csrf_token"] == workspace.token
    good = {"Content-Type": "application/json", "X-Review-Token": workspace.token, "Origin": origin}
    action = {"base_revision": 0, "feedback": FEEDBACK}
    assert refused("/api/outreach", headers={"Host": "elsewhere.invalid"}).code == 403
    assert (
        refused("/api/outreach-feedback", action, {**good, "Host": "elsewhere.invalid"}).code == 403
    )
    assert (
        refused("/api/outreach-feedback", action, {**good, "Origin": "https://evil.invalid"}).code
        == 403
    )
    missing = refused("/api/outreach-feedback", action, {"Content-Type": "application/json"})
    assert missing.code == 403 and json.load(missing)["code"] == "session_missing"
    assert (
        refused("/api/outreach-feedback", action, {**good, "X-Review-Token": "stale"}).code == 403
    )
    assert (
        refused("/api/outreach-feedback", action, {**good, "Content-Type": "text/plain"}).code
        == 400
    )
    bad = refused("/api/outreach-feedback", {"base_revision": 0, "feedback": {"story": "zz"}}, good)
    assert bad.code == 400 and json.load(bad)["code"] == "invalid"
    assert not (state_dir / outreach.FEEDBACK_FILE).exists()

    with request("/api/outreach-feedback", action, good) as response:
        saved = json.load(response)
    assert saved["saved"]["revision"] == 1 and saved["csrf_token"] == workspace.token
    conflict = refused("/api/outreach-feedback", action, good)
    assert conflict.code == 409 and json.load(conflict)["code"] == "revision_conflict"
    with request("/api/outreach") as response:
        assert json.load(response)["saved"]["current"]["feedback"]["change_one"] == "Shorter ending"

    # Gallery feedback and its export are untouched by outreach saves.
    assert (state_dir / "feedback.json").read_bytes() == gallery_before
    with request("/api/export") as response:
        assert "outreach" not in json.dumps(json.load(response)).lower()

    with request("/outreach-doc/notes") as response:
        assert (
            response.headers["Content-Type"].startswith("text/plain")
            and response.read() == b"# Private notes\n"
        )
    assert refused("/outreach-doc/..%2Foutreach-plan.json").code == 400
    for asset in ("/outreach.html", "/outreach.js", "/outreach.css", "/outreach-nav.js"):
        with request(asset) as response:
            assert response.status == 200
            assert "script-src 'self'" in response.headers["Content-Security-Policy"]


def test_unconfigured_server_states_unavailable(tmp_path):
    workspace = web.Workspace(
        python=Path("/unused/python"),
        media=tmp_path / "media",
        state=tmp_path / "state",
        runtime_probe=lambda _: {"fingerprint": "x", "packages": {}},
    )
    try:
        view = workspace.outreach_view()
        assert view["status"] == "unavailable" and "plan" not in view
        with pytest.raises(outreach.OutreachError):
            workspace.save_outreach({"base_revision": 0, "feedback": {}})
        assert not (tmp_path / "state" / outreach.FEEDBACK_FILE).exists()
    finally:
        workspace.close()


def test_page_assets_render_text_safely_and_link_back():
    html = (web.ASSETS / "index.html").read_text()
    assert 'id="outreach-entry"' in html and "hidden" in html and "outreach-nav.js" in html
    page = (web.ASSETS / "outreach.html").read_text()
    assert "./#gallery" in page and "outreach.js" in page
    script = (web.ASSETS / "outreach.js").read_text()
    for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert forbidden not in script, forbidden
    for text in ("noopener noreferrer", "revision_conflict", "Copy review summary", "Not saved"):
        assert text in script, text
