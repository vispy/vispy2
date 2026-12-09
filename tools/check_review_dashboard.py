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
            snapshot = page.request.get(url + "/api/review").json()
            focus = snapshot["focus"]["cases"]
            page.get_by_role("heading", name=snapshot["focus"]["title"], exact=True).wait_for()
            if snapshot["summary"]["machine_passed"] != sum(
                bool(case["runnable"]) for case in snapshot["cases"]
            ):
                raise RuntimeError("prepare current media before browser acceptance")
            assert snapshot["summary"]["human_accepted"] == 0
            # Default view: only the current increment; history and evidence stay collapsed.
            assert page.locator(".focus-case").count() == len(focus)
            batches = snapshot.get("batches", [])
            listed = len(batches) if len(batches) > 1 else 0
            assert page.locator("#navigation > a").count() == len(focus) + 1 + listed
            assert page.locator(".increment-list li").count() == listed
            assert not page.locator("#history").evaluate("node => node.open")
            assert not page.locator("main details.technical").evaluate("node => node.open")
            assert not page.locator(".nav-history").evaluate("node => node.open")
            page.screenshot(path=str(output / "overview.png"), full_page=True)
            # Short laptop viewport: every sidebar link scrolls into view uncovered.
            page.set_viewport_size({"width": 1440, "height": 760})
            links = page.locator("#navigation > a")
            for index in range(links.count()):
                link = links.nth(index)
                link.scroll_into_view_if_needed()
                box = link.bounding_box()
                assert box is not None and box["y"] >= 0 and box["y"] + box["height"] <= 760
                hit = page.evaluate(
                    "([x, y]) => document.elementFromPoint(x, y)?.closest('#navigation > a') !== null",
                    [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
                )
                assert hit, f"sidebar link {index} is covered"
            result["sidebar_links_reachable"] = links.count()
            page.screenshot(path=str(output / "short-viewport-sidebar.png"))
            page.set_viewport_size({"width": 1500, "height": 1000})
            page.locator("#history > summary").click()
            others = len(snapshot["cases"]) - len(focus)
            assert page.locator(".history-table tbody tr").count() == others
            assert page.locator(".history-table .badge", has_text="Unreviewed").count() == others
            result["history_rows"] = others
            page.screenshot(path=str(output / "overview-history.png"), full_page=True)
            # Every unreviewed increment stays reachable; selecting one is navigation only.
            for batch in batches if listed else []:
                page.goto(url + "/#batch=" + batch["id"], wait_until="networkidle")
                page.get_by_role("heading", name=batch["title"], exact=True).wait_for()
                assert page.locator(".focus-case").count() == len(batch["cases"])
                assert page.locator(".increment-list li.selected").count() == 1
                first = batch["cases"][0]
                page.locator(".focus-case").first.click()
                page.wait_for_url("**#" + first)
                assert page.locator(".history-note").count() == 0
                label = page.locator(".case-navigation .muted").inner_text()
                expected = (
                    "current focus" if batch["id"] == snapshot["focus"]["id"] else "this increment"
                )
                assert label.endswith(f"of {len(batch['cases'])} in {expected}"), label
                if batch["id"] != snapshot["focus"]["id"]:
                    page.screenshot(path=str(output / "earlier-increment-case.png"), full_page=True)
            if listed:
                result["increments_checked"] = [b["id"] for b in batches]
                page.goto(url + "/", wait_until="networkidle")
                page.get_by_role("heading", name=snapshot["focus"]["title"], exact=True).wait_for()
            page.goto(url + "/#" + focus[0], wait_until="networkidle")
            assert not page.get_by_role("button", name="Previous case").is_enabled()
            images = page.locator(".media-grid img")
            assert images.count() == 2
            for label, name in (
                ("Pan first panel", "pan.png"),
                ("Retained update", "update.png"),
                ("Initial", "image.png"),
            ):
                page.get_by_role("button", name=label, exact=True).click()
                sources = [image.get_attribute("src") for image in images.all()]
                assert all(source.endswith(name) for source in sources), sources
                links = [link.get_attribute("href") for link in page.locator("a.full-size").all()]
                assert links == sources, links
                assert all(page.request.get(link).ok for link in links)
            page.get_by_role("button", name="Retained update", exact=True).click()
            assert page.evaluate("document.activeElement.id") == "state-update"
            page.get_by_role("button", name="Enlarge datoviz image").click()
            assert page.locator("#full-image").get_attribute("src").endswith("update.png")
            page.get_by_role("button", name="Close image", exact=True).click()
            assert not page.locator("details.technical").evaluate("node => node.open")
            page.locator("details.technical > summary").click()
            assert page.locator(".code-card").count() == 2
            page.screenshot(path=str(output / "focus-case.png"), full_page=True)
            page.get_by_role("button", name="Next case").click()
            page.wait_for_url("**#" + focus[1])
            result["state_controls"] = "pass"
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
            assert page.locator(".history-note").count() == 1
            assert (
                page.locator(".run-actions button").first.get_attribute("aria-label") == "Run both"
            )
            assert (
                page.get_by_role("heading", name="Run locally", exact=True).bounding_box()["y"]
                < page.get_by_role("heading", name="Your assessment", exact=True).bounding_box()[
                    "y"
                ]
            )
            page.locator("details.technical > summary").click()
            assert page.locator(".code-card").count() == 2
            assert page.locator(".syntax-keyword").count() > 0
            assert page.locator(".code-changed").count() >= 2
            for code in page.locator(".comparison-code").all_text_contents():
                assert "tools.review" not in code and "launch_common" not in code
                assert "axes.scatter" in code
            page.get_by_role("button", name="Next case").click()
            page.get_by_role("heading", name="Distribution and uncertainty", exact=True).wait_for()
            page.get_by_role("button", name="Previous case").click()
            page.get_by_role("heading", name="Measured signal", exact=True).wait_for()
            # Interactive controls and feedback are exercised on the focused case.
            page.goto(url + "/#" + focus[0], wait_until="networkidle")
            page.get_by_role("button", name="Run both", exact=True).click()
            deadline = time.monotonic() + 40
            runs = []
            while time.monotonic() < deadline:
                runs = page.request.get(url + "/api/review").json()["processes"]
                if len(runs) == 2 and all(run["status"] == "exited" for run in runs):
                    break
                page.wait_for_timeout(250)
            assert len(runs) == 2 and all(run["returncode"] == 0 for run in runs), runs
            # Exercise the actual Stop both path on unbounded isolated children.
            workspace.launch_frames = 0
            page.get_by_role("button", name="Run both", exact=True).click()
            page.get_by_role("button", name="Stop both", exact=True).wait_for()
            try:
                from .review_windows import desktop_area, find_windows
            except ImportError:
                from review_windows import desktop_area, find_windows
            area = desktop_area()
            if area is not None:
                pids = [
                    record["_process"].pid
                    for record in workspace.processes.values()
                    if record["_process"].poll() is None
                ]
                deadline = time.monotonic() + 15
                positioned = False
                while time.monotonic() < deadline:
                    windows = find_windows(pids)
                    if len(windows) == 2:
                        left, right = sorted((window.rect for window in windows.values()))
                        pair_center = (left[0] + right[0] + right[2]) / 2
                        if (
                            left[0] + left[2] <= right[0]
                            and abs(pair_center - (area[0] + area[2] / 2)) <= 20
                        ):
                            positioned = True
                            break
                    page.wait_for_timeout(200)
                assert positioned, {"windows": windows, "area": area}
                result["side_by_side_windows"] = {"area": area, "rectangles": [left, right]}
            page.get_by_role("button", name="Stop both", exact=True).click()
            page.wait_for_function("""async () => {
                const response = await fetch('api/review');
                const state = await response.json();
                return state.processes.every(process => process.status === 'exited');
            }""")
            stopped = page.request.get(url + "/api/review").json()["processes"]
            assert all(run["status"] == "exited" for run in stopped), stopped
            workspace.launch_frames = 2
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
            assert snapshot["cases"][0]["id"] == focus[0]
            assert (
                snapshot["cases"][0]["feedback"]["note"] == "QA edit typed while save was pending"
            )
            page.reload(wait_until="networkidle")
            assert (
                page.get_by_role("textbox").input_value() == "QA edit typed while save was pending"
            )
            page.goto(url + "/#mpl-native", wait_until="networkidle")
            page.get_by_role(
                "heading", name="Matplotlib one-line native backend", exact=True
            ).wait_for()
            assert (
                page.get_by_role("button", name="Run both", exact=True).bounding_box()["y"]
                < page.locator(".media-grid").bounding_box()["y"]
            )
            page.screenshot(path=str(output / "case.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(url + "/", wait_until="networkidle")
            page.screenshot(path=str(output / "mobile-overview.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if listed:
                page.goto(url + "/#batch=" + batches[0]["id"], wait_until="networkidle")
                page.screenshot(path=str(output / "mobile-increment.png"), full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.goto(url + "/#" + focus[0], wait_until="networkidle")
            page.get_by_role("button", name="Retained update", exact=True).click()
            page.screenshot(path=str(output / "mobile-focus-case.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.goto(url + "/#mpl-native", wait_until="networkidle")
            page.locator("details.technical > summary").click()
            page.locator(".code-comparison").scroll_into_view_if_needed()
            page.evaluate(
                "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
            )
            page.screenshot(path=str(output / "mobile.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors, errors
            browser.close()
            result = {
                **result,
                "status": "pass",
                "cases": len(snapshot["cases"]),
                "machine_cases": snapshot["summary"]["machine_passed"],
                "videos_played": 2,
                "native_launches": runs,
                "before_after_zoom": True,
                "draft_save_race": "pass",
                "stop_both": "pass",
                "user_scripts_and_syntax": "pass",
                "case_navigation": "pass",
                "default_focus": focus,
                "batch_navigation": "pass" if listed else "single increment",
                "history_collapsed_by_default": True,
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
