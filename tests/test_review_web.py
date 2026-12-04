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
