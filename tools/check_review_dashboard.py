"""Browser acceptance in a fresh test state; never write maintainer assessments."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

try:
    from .review_web import Workspace, handler_for
except ImportError:
    from review_web import Workspace, handler_for


def check(*, python: Path, media: Path, output: Path, chromium: str | None) -> dict:
    from playwright.sync_api import sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix="browser-qa-", dir=output))
    workspace = Workspace(python=python, media=media, state=state, launch_frames=2)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    errors = []
    result = {}
    try:
        with sync_playwright() as playwright:
            options = {"executable_path": chromium} if chromium else {}
            browser = playwright.chromium.launch(headless=True, **options)
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url, wait_until="networkidle")
            page.get_by_role("heading", name="Release review", exact=True).wait_for()
            snapshot = page.request.get(url + "/api/review").json()
            if snapshot["summary"]["machine_passed"] != sum(
                bool(case["runnable"]) for case in snapshot["cases"]
            ):
                raise RuntimeError("prepare current media before browser acceptance")
            assert snapshot["summary"]["human_accepted"] == 0
            page.screenshot(path=str(output / "overview.png"), full_page=True)
            page.goto(url + "/#camera-motion", wait_until="networkidle")
            assert page.locator("video").count() == 2
            for video in page.locator("video").all():
                video.evaluate("v => v.play()")
                page.wait_for_timeout(500)
                assert video.evaluate("v => v.videoWidth") == 800
                assert video.evaluate("v => v.currentTime") > 0
                video.evaluate("v => v.pause()")
            page.screenshot(path=str(output / "video.png"), full_page=True)
            page.goto(url + "/#retained-points", wait_until="networkidle")
            page.get_by_role("button", name="Before", exact=True).first.click()
            page.get_by_role("button", name="Enlarge Matplotlib image").click()
            assert "before" in page.locator("#full-image").get_attribute("src")
            page.get_by_role("button", name="Close image", exact=True).click()
            page.goto(url + "/#scope", wait_until="networkidle")
            assert page.locator(".media-grid").count() == 0
            page.get_by_role("heading", name="First alpha scope", exact=True).wait_for()
            page.goto(url + "/#measurements", wait_until="networkidle")
            page.get_by_role("button", name="Run both", exact=True).click()
            deadline = time.monotonic() + 40
            runs = []
            while time.monotonic() < deadline:
                runs = page.request.get(url + "/api/review").json()["processes"]
                if len(runs) == 2 and all(run["status"] == "exited" for run in runs):
                    break
                page.wait_for_timeout(250)
            assert len(runs) == 2 and all(run["returncode"] == 0 for run in runs), runs
            page.get_by_role("button", name="Approve", exact=True).click()
            page.get_by_text("Saved assessment", exact=True).wait_for()
            page.evaluate("""() => {
                window.originalFetch = window.fetch;
                window.fetch = async (...args) => {
                    const response = await window.originalFetch(...args);
                    if (String(args[0]).includes('/api/feedback'))
                        await new Promise(resolve => setTimeout(resolve, 900));
                    return response;
                };
            }""")
            with page.expect_response(lambda response: "/api/feedback" in response.url):
                page.get_by_role("textbox").fill("QA submitted note, isolated test state only")
            page.get_by_role("textbox").fill("QA edit typed while save was pending")
            page.wait_for_function("""() =>
                document.querySelector('#save-status')?.textContent === 'Saved assessment' &&
                document.querySelector('#review-note')?.value === 'QA edit typed while save was pending'
            """)
            assert (
                page.get_by_role("textbox").input_value() == "QA edit typed while save was pending"
            )
            snapshot = page.request.get(url + "/api/review").json()
            assert (
                snapshot["cases"][0]["feedback"]["note"] == "QA edit typed while save was pending"
            )
            page.reload(wait_until="networkidle")
            assert (
                page.get_by_role("textbox").input_value() == "QA edit typed while save was pending"
            )
            page.goto(url + "/#mpl-controller", wait_until="networkidle")
            page.get_by_role("heading", name="Matplotlib live controller", exact=True).wait_for()
            assert (
                page.get_by_role("button", name="Run both", exact=True).bounding_box()["y"]
                < page.locator(".media-grid").bounding_box()["y"]
            )
            page.screenshot(path=str(output / "case.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(output / "mobile.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors, errors
            browser.close()
            result = {
                "status": "pass",
                "cases": len(snapshot["cases"]),
                "machine_cases": snapshot["summary"]["machine_passed"],
                "videos_played": 2,
                "native_launches": runs,
                "before_after_zoom": True,
                "draft_save_race": "pass",
                "mobile_overflow": False,
                "javascript_errors": errors,
                "feedback_state": "isolated automated test state, not maintainer feedback",
            }
            (output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        workspace.close()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--media-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--chromium", default=shutil.which("google-chrome") or shutil.which("chromium")
    )
    args = parser.parse_args()
    print(
        json.dumps(
            check(
                python=args.python.absolute(),
                media=args.media_dir,
                output=args.output_dir,
                chromium=args.chromium,
            )
        )
    )


if __name__ == "__main__":
    main()
