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


def figure_by(figures: list, key: str) -> dict:
    return next(f for f in figures if f["key"] == key)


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
            # The root URL is the Matplotlib gallery; exactly two category links.
            page.goto(url + "/", wait_until="networkidle")
            gallery = "Review next"
            page.get_by_role("heading", name=gallery, exact=True).wait_for()
            assert page.title() == "VisPy2 review"
            assert page.locator("#navigation .nav-category").count() == 2
            assert all(f["section"] == "original" for f in figures)
            assert all(f["approvable"] for f in (figure_by(figures, k) for k in snapshot["batch"]))
            assert 0 < page.locator(".upstream-card").count() == len(snapshot["batch"]) <= 5
            page.goto(url + "/#gallery/all", wait_until="networkidle")
            page.locator(".inventory-table").wait_for()
            assert page.locator(".inventory-table .chip").count() == len(figures)
            page.goto(url + "/", wait_until="networkidle")
            assert not any(d.evaluate("n => n.open") for d in page.locator("details").all())
            for jargon in ("Q0", "R1", "R2", "increment", "provenance", "harness"):
                visible = page.locator("main").evaluate(
                    "(node) => [...node.querySelectorAll(':scope > :not(details)')]"
                    ".map(n => n.innerText).join(' ')"
                )
                assert jargon not in visible, jargon
            for alias in ("#upstream", "#overview", "#gallery"):
                page.goto(url + "/" + alias, wait_until="networkidle")
                page.get_by_role("heading", name=gallery, exact=True).wait_for()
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
                native_run = page.get_by_role("button", name="Run with VisPy2", exact=True)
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
            # Laptop first viewport: verdicts and both screenshots visible without scrolling.
            page.set_viewport_size({"width": 1366, "height": 768})
            for figure in (passed, unsupported):
                page.goto(
                    url + "/#" + quote("upstream:" + figure["key"], safe=""),
                    wait_until="networkidle",
                )
                page.wait_for_function(
                    "() => [...document.querySelectorAll('.media-grid img')].every(i => i.complete)"
                )
                visible = [
                    page.get_by_role("button", name=name, exact=True)
                    for name in ("Approve", "Issue", "Reject", "Defer")
                ] + [page.locator(".media-grid .media-card").nth(i) for i in (0, 1)]
                for locator in visible:
                    box = locator.bounding_box()
                    assert box and box["y"] >= 0 and box["y"] + 40 <= 768, (figure["key"], box)
                for image in page.locator(".media-grid img").all():
                    box = image.bounding_box()
                    assert box["y"] + box["height"] <= 768, (figure["key"], box)
                link = page.get_by_role("link", name="Matplotlib gallery page ↗")
                assert link.get_attribute("href") == figure["example"]["page_url"]
                assert link.get_attribute("target") == "_blank"
                assert "noopener" in link.get_attribute("rel")
                tops = page.evaluate(
                    """() => ['.review-bar', '.media-grid', '.run-panel', 'details.history']
                    .map(s => document.querySelector(s)?.getBoundingClientRect().top ?? null)"""
                )
                assert all(t is not None for t in tops) and tops == sorted(tops), tops
                assert page.locator(".assessment-panel").count() == 0
                assert page.locator("#review-note-row").is_hidden()
                page.screenshot(
                    path=str(output / f"laptop-{figure['native']['status']}.png"), full_page=False
                )
            page.get_by_role("button", name="Add note", exact=True).click()
            assert page.locator("#review-note").is_visible()
            page.get_by_role("button", name="Hide note", exact=True).click()
            page.goto(url + "/#gallery/all", wait_until="networkidle")
            page.locator(".inventory-table").wait_for()
            assert page.locator(".inventory-table .gallery-link").count() == len(
                {f["example_id"] for f in figures}
            )
            page.set_viewport_size({"width": 1500, "height": 1000})
            result["laptop_first_viewport"] = "verdicts and both screenshots visible at 1366x768"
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
            assert saved["counts"]["verdicts"]["reject"] == 1
            # Next figure goes to the next figure still awaiting a verdict.
            page.goto(
                url + "/#" + quote("upstream:" + saved["batch"][0], safe=""),
                wait_until="networkidle",
            )
            if len(saved["batch"]) > 1:
                page.locator("a.next-figure").click()
                page.wait_for_url("**#" + quote("upstream:" + saved["batch"][1], safe=""))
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
            page.goto(url + "/", wait_until="networkidle")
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
                ("narrow-upstream-overview.png", ""),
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
    """GSP / VisPy2 API examples: routing, retirement, media, launches and verdicts."""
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

    def no_overflow(page) -> bool:
        return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    try:
        with sync_playwright() as playwright:
            options = {"executable_path": chromium} if chromium else {}
            browser = playwright.chromium.launch(headless=True, **options)
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url, wait_until="networkidle")
            snapshot = page.request.get(url + "/api/review").json()
            cases = [case["id"] for case in snapshot["cases"]]
            assert 3 <= len(cases) <= 5, cases
            for retired in ("focus", "batches", "requests", "evidence", "limitations"):
                assert retired not in snapshot, retired
            if snapshot["summary"]["machine_passed"] != sum(
                bool(case["runnable"]) for case in snapshot["cases"]
            ):
                raise RuntimeError("prepare current media before browser acceptance")
            assert snapshot["summary"]["human_accepted"] == 0
            # Root: the Matplotlib gallery category; exactly two category links.
            assert page.title() == "VisPy2 review"
            categories = page.locator("#navigation .nav-category")
            assert categories.count() == 2
            assert categories.nth(0).get_attribute("href") == "#gallery"
            assert categories.nth(1).get_attribute("href") == "#api"
            assert categories.nth(0).get_attribute("aria-current") == "page"
            # Retired items are not listed anywhere and old links say so.
            nav_text = page.locator("#navigation").inner_text()
            for retired in snapshot["retired_case_ids"]:
                assert f"#{retired}" not in [
                    link.get_attribute("href") for link in page.locator("#navigation a").all()
                ]
            for old in ("scope", "camera-motion", "mpl-native", "batch=q05", "history"):
                page.goto(url + "/#" + old, wait_until="networkidle")
                page.get_by_role(
                    "heading", name="This review item was retired", exact=True
                ).wait_for()
                assert page.locator("main .category-link").count() == 2
            page.screenshot(path=str(output / "retired.png"), full_page=True)
            page.goto(url + "/#no-such-thing", wait_until="networkidle")
            page.get_by_role(
                "heading", name="This link does not match a review item", exact=True
            ).wait_for()
            result["retired_links"] = "pass"
            result["navigation_text"] = nav_text
            # API overview: one card per curated example, plain-language explanation.
            page.goto(url + "/#api", wait_until="networkidle")
            page.get_by_role(
                "heading", name="Examples written with the VisPy2 API", exact=True
            ).wait_for()
            assert page.locator(".api-cards .focus-case").count() == len(cases)
            assert page.locator("#navigation .nav-category").nth(1).get_attribute("aria-current")
            page.screenshot(path=str(output / "api-overview.png"), full_page=True)
            # Short laptop viewport: every visible sidebar link is reachable and uncovered.
            page.set_viewport_size({"width": 1440, "height": 760})
            links = page.locator("#navigation a")
            for index in range(links.count()):
                link = links.nth(index)
                link.scroll_into_view_if_needed()
                box = link.bounding_box()
                assert box is not None and box["y"] >= 0 and box["y"] + box["height"] <= 760
                hit = page.evaluate(
                    "([x, y]) => document.elementFromPoint(x, y)?.closest('#navigation a') !== null",
                    [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
                )
                assert hit, f"sidebar link {index} is covered"
            result["sidebar_links_reachable"] = links.count()
            page.set_viewport_size({"width": 1500, "height": 1000})
            # Every example page: description, both backend images and the source.
            for case in snapshot["cases"]:
                page.goto(url + "/#" + case["id"], wait_until="networkidle")
                page.get_by_role("heading", name=case["title"], exact=True).wait_for()
                assert page.locator(".api-description").inner_text() == case["api_description"]
                assert page.locator(".media-grid img").count() == 2
                assert "import vispy2 as vp" in page.locator(".api-source").inner_text()
                assert not page.locator("details.technical").evaluate("node => node.open")
            page.goto(url + "/#" + cases[0], wait_until="networkidle")
            assert not page.get_by_role("button", name="Previous example").is_enabled()
            # API examples have no pan/update states; enlarge and full-size links work.
            assert page.locator(".state-toggles").count() == 0
            links = [link.get_attribute("href") for link in page.locator("a.full-size").all()]
            assert len(links) == 2 and all(page.request.get(link).ok for link in links)
            page.get_by_role("button", name="Enlarge datoviz image").click()
            assert page.locator("#full-image").get_attribute("src") == links[1]
            page.get_by_role("button", name="Close image", exact=True).click()
            assert (
                page.get_by_role("heading", name="Run locally", exact=True).bounding_box()["y"]
                < page.get_by_role("heading", name="Your assessment", exact=True).bounding_box()[
                    "y"
                ]
            )
            page.screenshot(path=str(output / "api-example.png"), full_page=True)
            page.locator("details.technical > summary").click()
            assert page.locator(".code-card").count() == 2
            page.get_by_role("button", name="Next example").click()
            page.wait_for_url("**#" + cases[1])
            result["state_controls"] = "pass"
            if "retained-points" in cases:
                page.goto(url + "/#retained-points", wait_until="networkidle")
                page.get_by_role("button", name="Before", exact=True).first.click()
                page.get_by_role("button", name="Enlarge Matplotlib image").click()
                assert "before" in page.locator("#full-image").get_attribute("src")
                page.get_by_role("button", name="Close image", exact=True).click()
            # Run both completes; Stop both stops unbounded isolated children.
            page.goto(url + "/#" + cases[0], wait_until="networkidle")
            page.get_by_role("button", name="Run both", exact=True).click()
            deadline = time.monotonic() + 40
            runs = []
            while time.monotonic() < deadline:
                runs = page.request.get(url + "/api/review").json()["processes"]
                if len(runs) == 2 and all(run["status"] == "exited" for run in runs):
                    break
                page.wait_for_timeout(250)
            assert len(runs) == 2 and all(run["returncode"] == 0 for run in runs), runs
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
                windows = {}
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
                const state = await (await fetch('api/review')).json();
                return state.processes.every(process => process.status === 'exited');
            }""")
            workspace.launch_frames = 2
            # Retired items cannot be launched or judged through the API either.
            headers = {"Content-Type": "application/json", "X-Review-Token": workspace.token}
            for path, body in (
                ("/api/launch", {"case_id": "scope", "backend": "matplotlib"}),
                ("/api/feedback", {"case_id": "scope", "verdict": "accept"}),
            ):
                refused = page.request.post(url + path, data=json.dumps(body), headers=headers)
                assert refused.status == 400 and "retired" in refused.json()["error"], path
            # Verdict save, including an edit typed while the save is pending.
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
            snapshot = page.request.get(url + "/api/review").json()
            assert snapshot["cases"][0]["id"] == cases[0]
            assert (
                snapshot["cases"][0]["feedback"]["note"] == "QA edit typed while save was pending"
            )
            page.reload(wait_until="networkidle")
            assert (
                page.get_by_role("textbox").input_value() == "QA edit typed while save was pending"
            )
            # Narrow phone: no horizontal overflow on any page type.
            page.set_viewport_size({"width": 390, "height": 844})
            for name, target in (
                ("mobile-gallery.png", ""),
                ("mobile-api-overview.png", "#api"),
                ("mobile-api-example.png", "#" + cases[0]),
                ("mobile-retired.png", "#scope"),
            ):
                page.goto(url + "/" + target, wait_until="networkidle")
                page.screenshot(path=str(output / name), full_page=True)
                assert no_overflow(page), name
            assert not errors, errors
            browser.close()
            result = {
                **result,
                "status": "pass",
                "api_examples": cases,
                "retired_case_ids": snapshot["retired_case_ids"],
                "machine_cases": snapshot["summary"]["machine_passed"],
                "native_launches": runs,
                "draft_save_race": "pass",
                "stop_both": "pass",
                "retired_refused": "pass",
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
