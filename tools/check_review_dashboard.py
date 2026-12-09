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
from urllib.parse import quote
from http.server import ThreadingHTTPServer

try:
    from .review_web import Workspace, handler_for
    from .review_upstream import PeerLauncher
except ImportError:
    from review_web import Workspace, handler_for
    from review_upstream import PeerLauncher


class InertLauncher:
    """Windowless stand-in for browser QA: the dashboard's own identifier/status
    allowlist runs first; the child is an inert sleep, never the script."""

    def __init__(self, _ready: Path) -> None:
        pass

    def plan(self, example_id: str, figure_id: str, mode: str) -> list:
        from types import SimpleNamespace

        names = ("reference", "native") if mode == "both" else (mode,)
        return [
            SimpleNamespace(example_id=example_id, figure_id=figure_id, mode=name) for name in names
        ]

    def start(self, plan):
        import os
        import signal
        import subprocess

        log = Path(tempfile.mkdtemp(prefix="upstream-qa-")) / "child.log"
        log.write_text(f"inert QA child for {plan.example_id} {plan.figure_id} {plan.mode}\n")
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(120)"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.started = getattr(self, "started", 0) + 1
        return process, log, (process, log, os, signal)

    def stop(self, handle, keep_log):
        process, log, os, signal = handle
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=5)
        if keep_log is not None:
            shutil.copy2(log, keep_log)
        shutil.rmtree(log.parent, ignore_errors=True)


def check_upstream(
    *, python: Path, media: Path, ready: Path, output: Path, chromium: str | None
) -> dict:
    """Upstream figure review: navigation, media, verdicts, launch/Stop and viewports.

    Uses an isolated state directory and an inert launcher: no windows open and
    no maintainer feedback is touched.
    """
    from playwright.sync_api import sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix="upstream-qa-", dir=output))
    workspace = Workspace(
        python=python, media=media, state=state, upstream=ready, upstream_launcher=InertLauncher
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    errors: list[str] = []
    result: dict = {}
    try:
        with sync_playwright() as playwright:
            options = {"executable_path": chromium} if chromium else {}
            browser = playwright.chromium.launch(headless=True, **options)
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            snapshot = page.request.get(url + "/api/review").json()["upstream"]
            figures = snapshot["figures"]
            assert workspace.upstream.launcher is not None, snapshot["launch_reason"]
            page.goto(url + "/", wait_until="networkidle")
            page.get_by_role("heading", name="Upstream Matplotlib gallery", exact=True).wait_for()
            page.goto(url + "/#upstream", wait_until="networkidle")
            page.get_by_role("heading", name="Original gallery scripts", exact=True).wait_for()
            assert 0 < page.locator(".upstream-card").count() == len(snapshot["batch"]) <= 5
            assert page.locator(".figure-select option[value]").count() == len(figures)
            assert page.locator(".figure-tree .chip").count() == len(figures)
            assert not any(d.evaluate("n => n.open") for d in page.locator("details").all())
            page.screenshot(path=str(output / "upstream-overview.png"), full_page=True)
            result["overview"] = {"batch": snapshot["batch"], "figures": len(figures)}
            seen = []
            for figure in figures:
                page.goto(
                    url + "/#" + quote("upstream:" + figure["key"], safe=""),
                    wait_until="networkidle",
                )
                page.locator(".media-grid .media-card").nth(1).wait_for()
                cards = page.locator(".media-grid .media-card")
                assert cards.count() == 2
                page.wait_for_function(
                    "() => [...document.querySelectorAll('.media-grid img')].every(i => i.complete)"
                )
                loaded = page.evaluate(
                    "() => [...document.querySelectorAll('.media-grid img')].map(i => i.complete && i.naturalWidth > 0)"
                )
                native_ok = figure["native"]["status"] == "passed"
                assert all(loaded) and len(loaded) == (2 if native_ok else 1), (
                    figure["key"],
                    loaded,
                )
                assert (cards.nth(1).locator(".media-diagnostic").count() == 1) == (not native_ok)
                approve = page.locator(".verdicts button[data-value=approve]")
                assert approve.is_enabled() == figure["approvable"] == native_ok
                native_run = page.get_by_role("button", name="Run Datoviz native", exact=True)
                assert native_run.is_enabled() == native_ok
                if figure["figure_count"] > 1:
                    assert page.locator(".figure-tabs button").count() == figure["figure_count"]
                seen.append(figure["key"])
            result["figures_rendered"] = len(seen)
            passed = next(
                f
                for f in figures
                if f["native"]["status"] == "passed" and f["section"] == "original"
            )
            unsupported = next(f for f in figures if f["native"]["status"] != "passed")
            # Desktop figure pages, side by side.
            for name, figure in (
                ("upstream-passed.png", passed),
                ("upstream-unsupported.png", unsupported),
            ):
                page.goto(
                    url + "/#" + quote("upstream:" + figure["key"], safe=""),
                    wait_until="networkidle",
                )
                page.locator(".media-grid").wait_for()
                page.screenshot(path=str(output / name), full_page=True)
            # Verdicts: Reject on an unsupported figure persists with history.
            page.goto(
                url + "/#" + quote("upstream:" + unsupported["key"], safe=""),
                wait_until="networkidle",
            )
            page.get_by_role("button", name="Reject", exact=True).click()
            page.wait_for_function(
                "() => document.querySelector('#save-status')?.textContent === 'Saved assessment'"
            )
            page.get_by_role("textbox").fill("QA note, isolated state")
            page.wait_for_function(
                "() => document.querySelector('#save-status')?.textContent === 'Saved assessment' && document.querySelector('#review-note').value === 'QA note, isolated state'"
            )
            page.wait_for_timeout(300)
            page.reload(wait_until="networkidle")
            assert page.get_by_role("textbox").input_value() == "QA note, isolated state"
            saved = page.request.get(url + "/api/review").json()["upstream"]
            record = next(f for f in saved["figures"] if f["key"] == unsupported["key"])["feedback"]
            assert record["verdict"] == "reject" and len(record["history"]) >= 1, record
            assert unsupported["key"] not in saved["batch"]
            # Launch through the real allowlist, then Stop both.
            page.goto(
                url + "/#" + quote("upstream:" + passed["key"], safe=""), wait_until="networkidle"
            )
            page.get_by_role("button", name="Run both", exact=True).click()
            page.get_by_role("button", name="Stop both", exact=True).wait_for()
            running = [
                p
                for p in page.request.get(url + "/api/review").json()["processes"]
                if p["status"] == "running"
            ]
            assert len(running) == 2 and {p["backend"] for p in running} == {
                "reference",
                "native",
            }, running
            page.get_by_role("button", name="Stop both", exact=True).click()
            page.wait_for_function("""async () => {
                const state = await (await fetch('api/review')).json();
                return state.processes.every(process => process.status === 'exited');
            }""")
            temp_dirs = [Path(r["_log"]).parent for r in workspace.processes.values()]
            assert all(r.get("_handle") is None for r in workspace.processes.values())
            assert all(path == state for path in temp_dirs), temp_dirs
            result["launch_stop"] = (
                "pass (dashboard allowlist, inert children, temporary directories removed)"
            )
            try:
                PeerLauncher(ready).plan(passed["example_id"], passed["id"], "both")
                result["runner_registry"] = "accepts the frozen figure"
            # Recorded, not hidden: launches stay refused on the real page.
            except Exception as exc:
                result["runner_registry"] = f"refuses: {exc}"
            # Server refuses a native launch for an unsupported figure.
            refused = page.request.post(
                url + "/api/launch",
                data=json.dumps({"figure_key": unsupported["key"], "mode": "native"}),
                headers={"Content-Type": "application/json", "X-Review-Token": workspace.token},
            )
            assert refused.status == 400 and "unsupported" in refused.json()["error"]
            # Short laptop viewport: sidebar links reachable; narrow phone: no overflow.
            page.set_viewport_size({"width": 1440, "height": 760})
            page.goto(url + "/#upstream", wait_until="networkidle")
            links = page.locator("#navigation a")
            for index in range(links.count()):
                link = links.nth(index)
                if not link.is_visible():
                    continue
                link.scroll_into_view_if_needed()
                box = link.bounding_box()
                assert box is not None and box["y"] >= 0 and box["y"] + box["height"] <= 760
            page.set_viewport_size({"width": 390, "height": 844})
            for name, target in (
                ("narrow-upstream-overview.png", "#upstream"),
                ("narrow-upstream-passed.png", "#" + quote("upstream:" + passed["key"], safe="")),
                (
                    "narrow-upstream-unsupported.png",
                    "#" + quote("upstream:" + unsupported["key"], safe=""),
                ),
            ):
                page.goto(url + "/" + target, wait_until="networkidle")
                page.screenshot(path=str(output / name), full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
                    name
                )
            assert not errors, errors
            browser.close()
            result.update(
                status="pass",
                javascript_errors=errors,
                feedback_state="isolated automated test state, not maintainer feedback",
                windows_opened=0,
            )
            (output / "upstream-results.json").write_text(json.dumps(result, indent=2) + "\n")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        workspace.close()
    return result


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
        "--upstream-ready",
        type=Path,
        help="check only the upstream figure review for this frozen pilot-ready.json",
    )
    parser.add_argument(
        "--chromium", default=shutil.which("google-chrome") or shutil.which("chromium")
    )
    args = parser.parse_args()
    if args.upstream_ready:
        print(
            json.dumps(
                check_upstream(
                    python=args.python.absolute(),
                    media=args.media_dir,
                    ready=args.upstream_ready,
                    output=args.output_dir,
                    chromium=args.chromium,
                )
            )
        )
        return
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
