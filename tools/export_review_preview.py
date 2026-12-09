"""Export an immutable view-only dashboard, with no executable or writable API."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

try:
    from .review_web import ASSETS, Workspace, contained
except ImportError:
    from review_web import ASSETS, Workspace, contained


def export(workspace: Workspace, output: Path) -> dict:
    if output.exists() and any(output.iterdir()):
        raise ValueError("select a new or empty preview directory")
    snapshot = workspace.snapshot()
    if snapshot["summary"]["machine_passed"] != sum(
        bool(case["runnable"]) for case in snapshot["cases"]
    ):
        raise ValueError("current validated media is required before exporting a preview")
    snapshot.update(read_only=True, csrf_token=None, processes=[])
    output.mkdir(parents=True, exist_ok=True)
    for path in ASSETS.iterdir():
        if path.is_file():
            shutil.copy2(path, output / path.name)
    copied = set()
    for case in snapshot["cases"]:
        case["runnable"] = False
        for backend in case["media"].values():
            for name in ("image", "video", "before"):
                url = backend.get(name)
                if not url:
                    continue
                if not url.startswith("/media/"):
                    raise ValueError("unexpected media URL")
                relative = url[len("/media/") :]
                source = contained(workspace.media, relative)
                target = output / "media" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if relative not in copied:
                    shutil.copy2(source, target)
                    copied.add(relative)
    for item in snapshot.get("evidence", []):
        name = item["url"].removeprefix("/evidence/")
        source = workspace.evidence_file(name)
        target = output / "evidence" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    target = output / "api/review"
    target.parent.mkdir()
    target.write_text(json.dumps(snapshot, ensure_ascii=False) + "\n")
    result = {
        "mode": "read-only",
        "cards": len(snapshot["cases"]),
        "media_files": len(copied),
        "candidate_fingerprint": snapshot["candidate"]["fingerprint"],
    }
    (output / "preview.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--media-dir", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="review-preview-") as temporary:
        workspace = Workspace(
            python=args.python,
            media=args.media_dir,
            state=Path(temporary),
            evidence=args.evidence_dir,
        )
        try:
            print(json.dumps(export(workspace, args.output_dir.resolve())))
        finally:
            workspace.close()


if __name__ == "__main__":
    main()
