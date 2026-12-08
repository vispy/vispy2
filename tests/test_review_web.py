from __future__ import annotations

import json
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from tools import review_web as web
from tools import review_cases
from tools.review_media import digest


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    runtime = {
        "fingerprint": "runtime-one",
        "native_sha256": "native-one",
        "platform": "test-platform",
        "packages": {"datoviz": {"version": "0.4.0rc3"}},
    }
    media = tmp_path / "media"
    capture = media / "bundles/test/measurements/matplotlib"
    capture.mkdir(parents=True)
    image = capture / "image.png"
    image.write_bytes(b"review-image-content")
    sources = {"example.py": "one"}
    cases = (review_cases.get_case("measurements"), review_cases.get_case("scope"))
    monkeypatch.setattr(web, "CASES", cases)
    monkeypatch.setattr(web, "source_inputs", lambda: dict(sources))
    (media / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "vispy2.review-media.v1",
                "runtime": runtime,
                "sources": sources,
                "cases": {
                    "measurements": {
                        backend: {
                            "directory": "bundles/test/measurements/matplotlib",
                            "artifacts": {"image.png": {"sha256": digest(image)}},
                        }
                        for backend in ("matplotlib", "datoviz")
                    }
                },
            }
        )
    )
    state = web.Workspace(
        python=Path("/unused/python"),
        media=media,
        state=tmp_path / "state",
        runtime_probe=lambda _: dict(runtime),
        focus=None,
    )
    yield state, image, sources, runtime
    state.close()


def submit(state, data):
    snapshot = state.snapshot()
    case = next((item for item in snapshot["cases"] if item["id"] == data.get("case_id")), {})
    return state.save_feedback(
        {
            **data,
            "observed_candidate": snapshot["candidate"]["fingerprint"],
            "observed_case": case.get("fingerprint"),
        }
    )


def test_stale_tab_cannot_approve_unseen_inputs(workspace):
    state, _, _, runtime = workspace
    observed = state.snapshot()
    action = {
        "case_id": "scope",
        "verdict": "accept",
        "note": "old view",
        "observed_candidate": observed["candidate"]["fingerprint"],
        "observed_case": observed["cases"][1]["fingerprint"],
    }
    runtime["fingerprint"] = "runtime-two"
    with pytest.raises(ValueError, match="inputs changed"):
        state.save_feedback(action)
    assert state.snapshot()["cases"][1]["feedback"]["verdict"] == "pending"


def test_feedback_survives_restart_and_changed_artifact_invalidates_it(workspace):
    state, image, _, runtime = workspace
    submit(state, {"case_id": "measurements", "verdict": "accept", "note": "looks correct"})
    restarted = web.Workspace(
        python=state.python,
        media=state.media,
        state=state.directory,
        runtime_probe=lambda _: dict(runtime),
        focus=None,
    )
    assert restarted.snapshot()["cases"][0]["feedback"]["verdict"] == "accept"
    image.write_bytes(b"changed capture")
    current = restarted.snapshot()["cases"][0]
    assert current["automated"]["status"] == "pending"
    assert current["feedback"]["stale"]
    assert current["feedback"]["verdict"] == "pending"
    assert current["feedback"]["note"] == "looks correct"
    with pytest.raises(ValueError, match="regenerate"):
        submit(restarted, {"case_id": "measurements", "verdict": "accept"})
    submit(restarted, {"case_id": "measurements", "verdict": "issue", "note": "capture changed"})
    assert restarted.snapshot()["cases"][0]["feedback"]["history"][0]["verdict"] == "accept"


def test_runtime_change_and_source_change_invalidate_media(workspace):
    state, _, sources, runtime = workspace
    assert state.snapshot()["cases"][0]["automated"]["status"] == "passed"
    sources["example.py"] = "two"
    assert state.snapshot()["cases"][0]["automated"]["status"] == "pending"
    sources["example.py"] = "one"
    runtime["fingerprint"] = "runtime-two"
    state.current_runtime(force=True)
    assert state.snapshot()["cases"][0]["automated"]["status"] == "pending"


def test_feedback_validation_and_reading_cases(workspace):
    state, _, _, _ = workspace
    submit(state, {"case_id": "scope", "verdict": "accept", "note": "scope accepted"})
    assert state.snapshot()["cases"][1]["feedback"]["verdict"] == "accept"
    for data in (
        {"case_id": "missing", "verdict": "accept"},
        {"case_id": "scope", "verdict": "unknown"},
        {"case_id": "scope", "verdict": "issue", "note": "x" * 16001},
    ):
        with pytest.raises(ValueError):
            submit(state, data)


def test_launch_accepts_only_catalogued_actions(workspace):
    state, _, _, _ = workspace
    for data in (
        {"case_id": "../../evil", "backend": "both"},
        {"case_id": "scope", "backend": "matplotlib"},
        {"case_id": "measurements", "backend": "; sh"},
    ):
        with pytest.raises(ValueError):
            state.launch(data)
    with pytest.raises(ValueError):
        state.stop("not-owned")


def test_shutdown_prevents_late_launches(workspace):
    state, _, _, _ = workspace
    state.close()
    with pytest.raises(RuntimeError, match="closed"):
        state.launch({"case_id": "measurements", "backend": "matplotlib"})


def test_files_cannot_escape_bundle(tmp_path):
    (tmp_path / "asset").mkdir()
    (tmp_path / "secret").write_text("not a review asset")
    (tmp_path / "asset/link").symlink_to(tmp_path / "secret")
    for name in ("../secret", "link", "/etc/passwd"):
        with pytest.raises(ValueError):
            web.contained(tmp_path / "asset", name)


def test_http_origin_token_range_export_and_path_controls(workspace):
    state, _, _, _ = workspace
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.handler_for(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"

    def request(path, data=None, headers=None):
        body = json.dumps(data).encode() if data is not None else None
        return urlopen(Request(origin + path, data=body, headers=headers or {}), timeout=5)

    try:
        with request("/api/review") as response:
            value = json.load(response)
        assert value["csrf_token"] == state.token
        action = {
            "case_id": "scope",
            "verdict": "issue",
            "note": "review note",
            "observed_candidate": value["candidate"]["fingerprint"],
            "observed_case": value["cases"][1]["fingerprint"],
        }
        for headers in (
            {"Content-Type": "application/json"},
            {
                "Content-Type": "application/json",
                "X-Review-Token": state.token,
                "Origin": "https://elsewhere.invalid",
            },
        ):
            with pytest.raises(HTTPError) as error:
                request("/api/feedback", action, headers)
            assert error.value.code == 403
        headers = {
            "Content-Type": "application/json",
            "X-Review-Token": state.token,
            "Origin": origin,
        }
        with request("/api/feedback", action, headers) as response:
            assert json.load(response)["cases"][1]["feedback"]["note"] == "review note"
        with request("/api/export") as response:
            assert json.load(response)["cases"]["scope"]["verdict"] == "issue"
        with request(
            "/media/bundles/test/measurements/matplotlib/image.png", headers={"Range": "bytes=0-5"}
        ) as response:
            assert response.status == 206
            assert response.read() == b"review"
        with pytest.raises(HTTPError) as error:
            request("/media/%2e%2e/secret")
        assert error.value.code == 400
        with pytest.raises(HTTPError) as error:
            request("/api/review", headers={"Host": "elsewhere.invalid"})
        assert error.value.code == 403
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def _focus_file(path: Path, cases: list[str]) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema": "vispy2.review-focus.v1",
                "id": "test-focus",
                "title": "Test focus",
                "changes": ["Changed"],
                "inspect": ["Inspect"],
                "cases": cases,
            }
        )
    )
    return path


def test_default_focus_is_the_latest_increment_and_keeps_earlier_ones():
    focus = web.load_focus(web.DEFAULT_FOCUS)
    assert focus["cases"] == ["mpl-gallery-markers", "mpl-gallery-line-markers"]
    assert focus["changes"] and focus["inspect"]
    batches = focus["batches"]
    assert [b["id"] for b in batches][-1] == focus["default"] == focus["id"]
    assert ["mpl-gallery-errorbars", "mpl-gallery-segments"] in [b["cases"] for b in batches]
    assert all(1 <= len(b["cases"]) <= 3 for b in batches)


def test_focus_v2_batches_count_unreviewed_and_validate(workspace, tmp_path):
    state = workspace[0]
    path = tmp_path / "focus.json"
    path.write_text(
        json.dumps(
            {
                "schema": "vispy2.review-focus.v2",
                "default": "first",
                "batches": [
                    {"id": "first", "title": "First", "cases": ["scope"]},
                    {"id": "second", "title": "Second", "cases": ["measurements"]},
                ],
            }
        )
    )
    state.focus_path = path
    snapshot = state.snapshot()
    assert snapshot["focus"]["id"] == "first" and snapshot["focus"]["cases"] == ["scope"]
    assert [(b["id"], b["unreviewed"]) for b in snapshot["batches"]] == [
        ("first", 1),
        ("second", 1),
    ]
    for bad in (
        {"default": "missing"},
        {"batches": [{"id": "x", "cases": ["scope"]}, {"id": "x", "cases": ["scope"]}]},
        {"batches": []},
    ):
        path.write_text(
            json.dumps(
                {
                    "schema": "vispy2.review-focus.v2",
                    "batches": [{"id": "first", "cases": ["scope"]}],
                    **bad,
                }
            )
        )
        with pytest.raises(ValueError):
            web.load_focus(path)


def test_focus_manifest_selects_default_cases_without_code_changes(workspace, tmp_path):
    state = workspace[0]
    state.focus_path = _focus_file(tmp_path / "focus.json", ["scope"])
    snapshot = state.snapshot()
    assert snapshot["focus"]["cases"] == ["scope"]
    assert [c["id"] for c in snapshot["cases"]] == ["scope", "measurements"]
    assert [c["in_focus"] for c in snapshot["cases"]] == [True, False]
    _focus_file(state.focus_path, ["measurements"])
    assert state.snapshot()["cases"][0]["id"] == "measurements"
    state.focus_path = None
    assert state.snapshot()["focus"] == {} and not any(
        c["in_focus"] for c in state.snapshot()["cases"]
    )


def test_unknown_focus_cases_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="catalogued"):
        web.load_focus(_focus_file(tmp_path / "focus.json", ["not-a-case"]))


def test_older_judgment_keeps_identity_and_unreviewed_is_explicit(workspace):
    state, _, _, runtime = workspace
    first = state.snapshot()
    assert all(c["feedback"]["recorded"] is None for c in first["cases"])
    submit(state, {"case_id": "measurements", "verdict": "accept", "note": "ok"})
    before = state.feedback_path.read_bytes()
    original = state.snapshot()["cases"][0]["feedback"]["recorded"]
    runtime["fingerprint"] = "runtime-two"
    state.current_runtime(force=True)
    item = next(c for c in state.snapshot()["cases"] if c["id"] == "measurements")
    # The new candidate is not passed by the old acceptance, but the judgment is kept.
    assert item["feedback"]["stale"] and item["feedback"]["verdict"] == "pending"
    assert item["feedback"]["recorded"] == original
    assert original["verdict"] == "accept" and original["case_fingerprint"] != item["fingerprint"]
    assert item["automated"]["status"] == "pending"
    assert state.feedback_path.read_bytes() == before


def test_state_captures_are_served_only_while_artifacts_match(workspace):
    state, image, _, _ = workspace
    directory = image.parent
    manifest_path = state.media / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    for name in ("pan.png", "update.png"):
        (directory / name).write_bytes(name.encode())
    for record in manifest["cases"]["measurements"].values():
        record["states"] = {"initial": "image.png", "pan": "pan.png", "update": "update.png"}
        record["state_checks"] = {"native_handles_retained": True}
        for name in ("pan.png", "update.png"):
            record["artifacts"][name] = {"sha256": digest(directory / name)}
    manifest_path.write_text(json.dumps(manifest))
    item = state.snapshot()["cases"][0]
    states = item["media"]["datoviz"]["states"]
    assert set(states) == {"initial", "pan", "update"}
    assert states["pan"].endswith("/pan.png") and item["automated"]["status"] == "passed"
    (directory / "update.png").write_bytes(b"stale or replaced capture")
    item = state.snapshot()["cases"][0]
    assert item["media"]["datoviz"]["states"] == {}
    assert item["media"]["datoviz"]["image"] is None
    assert item["automated"]["status"] == "pending"


def test_installed_wheel_provenance_is_compared_with_checkouts(tmp_path, monkeypatch):
    root = tmp_path / "src"
    (root / "pkg").mkdir(parents=True)
    module = root / "pkg/__init__.py"
    module.write_text("x = 1\n")
    monkeypatch.setattr(web, "SOURCE_ROOTS", {"vispy2": root})
    runtime = {
        "packages": {
            "vispy2": {
                "payload": {
                    "pkg/__init__.py": digest(module),
                    "vispy2-0.dist-info/x.py": "ignored",
                }
            }
        }
    }
    assert web.installed_matches_checkout(runtime) == {"vispy2": True}
    module.write_text("x = 2\n")
    assert web.installed_matches_checkout(runtime) == {"vispy2": False}
    assert web.installed_matches_checkout({"packages": {}}) == {"vispy2": None}


def test_dashboard_assets_keep_history_collapsed_and_states_selectable():
    source = (web.ASSETS / "app.js").read_text()
    for text in (
        "History and all examples",
        "CURRENT REVIEW FOCUS",
        "Unreviewed",
        "No saved judgment",
        "state-${name}",
        "earlier candidate",
        "Open full size",
        "Retained update",
        "details','technical'",
    ):
        assert text in source
