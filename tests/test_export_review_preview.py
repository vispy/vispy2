from __future__ import annotations

import copy
import json

import pytest

from tools.export_review_preview import export


def test_static_preview_copies_assets_without_writable_or_executable_api(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    (media / "image.png").write_bytes(b"checked-image")
    evidence = tmp_path / "evidence.json"
    evidence.write_text('{"status":"passed"}')
    snapshot = {
        "summary": {"machine_passed": 20},
        "candidate": {"fingerprint": "candidate"},
        "csrf_token": "private-session-token",
        "processes": [{"id": "local-process"}],
        "cases": [{"runnable": True, "media": {"datoviz": {"image": "/media/image.png"}}}],
        "evidence": [{"url": "/evidence/report"}],
    }

    class Workspace:
        def snapshot(self):
            return copy.deepcopy(snapshot)

        def evidence_file(self, name):
            assert name == "report"
            return evidence

    workspace = Workspace()
    workspace.media = media
    output = tmp_path / "preview"
    result = export(workspace, output)
    exported = json.loads((output / "api/review").read_text())
    assert exported["read_only"]
    assert exported["csrf_token"] is None
    assert exported["processes"] == []
    assert exported["cases"][0]["runnable"] is False
    assert (output / "media/image.png").read_bytes() == b"checked-image"
    assert json.loads((output / "evidence/report").read_text())["status"] == "passed"
    assert {p.name for p in (output / "api").iterdir()} == {"review"}
    assert result["media_files"] == 1
    assert "./app.js" in (output / "index.html").read_text()
    with pytest.raises(ValueError, match="new or empty"):
        export(workspace, output)
    snapshot["summary"]["machine_passed"] = 0
    with pytest.raises(ValueError, match="current validated media"):
        export(workspace, tmp_path / "stale-preview")
