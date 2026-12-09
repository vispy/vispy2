"""Browser regression for autosave: no page replacement, races, session renewal and drafts.

Runs the review server in-process on an isolated temporary state directory (removed
afterwards) with an inert launcher: no windows open and no maintainer feedback is
read or written. A server restart is real: the server is shut down and a new
``Workspace`` (with a new session token) is served on the same port.
"""

from __future__ import annotations

import argparse
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from urllib.parse import quote

try:
    from .check_review_dashboard import InertLauncher
    from .review_web import Workspace, handler_for
except ImportError:
    from check_review_dashboard import InertLauncher
    from review_web import Workspace, handler_for

# Records any replacement of #main's children (except the run panel, which process
# polling rebuilds), and any removal of an image, video,
# the note editor or the screenshot grid anywhere below #main.
OBSERVE = """() => {
  const main = document.querySelector('#main');
  window.__violations = [];
  window.__observer?.disconnect();
  window.__observer = new MutationObserver(records => {
    for (const record of records) for (const node of record.removedNodes) {
      // Process polling may replace the run panel alone; nothing else under #main.
      if (record.target === main && !node.classList?.contains('run-panel')) window.__violations.push('main child replaced: ' + (node.className || node.nodeName));
      else if (node.nodeType === 1 && (node.matches('img,video,textarea,.screenshot-grid,.media-grid') || node.querySelector('img,video,textarea'))) window.__violations.push('removed ' + node.nodeName + '.' + node.className);
    }
  });
  window.__observer.observe(main, {childList: true, subtree: true});
  window.__nodes = {main, imgs: [...main.querySelectorAll('img,video')], ta: document.querySelector('#review-note'), details: [...main.querySelectorAll('details')].map(d => [d, d.open])};
}"""
SAME = """() => {
  const n = window.__nodes, main = document.querySelector('#main');
  const imgs = [...main.querySelectorAll('img,video')];
  return {
    main: n.main === main,
    images: n.imgs.length > 0 ? n.imgs.length === imgs.length && n.imgs.every((x, i) => x === imgs[i] && x.isConnected) : imgs.length === 0,
    image_count: imgs.length,
    textarea: n.ta === document.querySelector('#review-note') && !!n.ta?.isConnected,
    details: n.details.every(([d, open]) => d.isConnected && d.open === open),
    violations: window.__violations,
  };
}"""


class Server:
    """The review server on a fixed port, restartable with a new session token."""

    def __init__(self, make_workspace):
        self.make_workspace, self.port, self.server = make_workspace, 0, None
        self.start()

    def start(self) -> None:
        self.workspace = self.make_workspace()
        ThreadingHTTPServer.allow_reuse_address = True
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), handler_for(self.workspace))
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def restart(self) -> None:
        old = self.workspace.token
        self.stop()
        self.start()
        assert self.workspace.token != old

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def check_autosave(*, python: Path, media: Path, ready: Path, output: Path, chromium: str | None):
    from playwright.sync_api import sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix="autosave-qa-"))
    control = {"delay": 0.0, "fail": 0}

    def make_workspace():
        workspace = Workspace(
            python=python, media=media, state=state, upstream=ready, upstream_launcher=InertLauncher
        )
        original = workspace.save_feedback

        def save_feedback(value):
            # Server-side latency and failures, so requests are genuinely in flight.
            if control["fail"]:
                control["fail"] -= 1
                raise OSError("injected QA failure")
            time.sleep(control["delay"])
            return original(value)

        workspace.save_feedback = save_feedback
        return workspace

    server = Server(make_workspace)
    url = f"http://127.0.0.1:{server.port}"
    posts: list[dict] = []
    errors: list[str] = []
    result: dict = {}

    def stored(name="upstream-feedback.json"):
        path = state / name
        return json.loads(path.read_text()) if path.exists() else {}

    def upstream_note(key):
        return stored().get("figures", {}).get(key, {})

    try:
        with sync_playwright() as playwright:
            options = {"executable_path": chromium} if chromium else {}
            browser = playwright.chromium.launch(headless=True, **options)
            page = browser.new_page(viewport={"width": 1500, "height": 1000})
            page.on("pageerror", lambda error: errors.append(str(error)))

            def on_response(response):
                if response.request.method == "POST":
                    try:
                        body = response.json()
                    except Exception:  # noqa: BLE001
                        body = {}
                    posts.append(
                        {
                            "path": response.url.split(str(server.port), 1)[1],
                            "status": response.status,
                            "code": body.get("code"),
                            "data": response.request.post_data,
                        }
                    )

            page.on("response", on_response)
            snapshot = page.request.get(url + "/api/review").json()["upstream"]
            keys = list(snapshot["queue"])
            assert len(keys) >= 3, keys
            k1, k2, k3 = keys[:3]
            figure_hash = lambda key: url + "/#" + quote("upstream:" + key, safe="")  # noqa: E731

            def settle(timeout=15000):
                page.wait_for_function(
                    "() => ['Saved assessment','Not saved · draft kept in this browser'].includes(document.querySelector('#save-status')?.textContent)",
                    timeout=timeout,
                )
                page.wait_for_timeout(250)

            def same(label):
                value = page.evaluate(SAME)
                ok = value["main"] and value["images"] and value["textarea"] and value["details"]
                assert ok and not value["violations"], (label, value)
                return value

            # 1. Typing with several autosaves, edits while a save is in flight.
            page.goto(figure_hash(k1), wait_until="networkidle")
            page.locator(".rendering-analysis > summary").click()
            page.get_by_role("button", name="Add note").click()
            page.evaluate("window.scrollTo(0, 120)")
            page.evaluate(OBSERVE)
            scroll = page.evaluate("scrollY")
            note = page.locator("#review-note")
            note.click()
            note.press_sequentially("First note", delay=40)
            page.wait_for_timeout(900)
            control["delay"] = 0.6
            note.press_sequentially(" plus more", delay=120)  # spans debounce + in-flight saves
            page.evaluate("document.querySelector('#review-note').setSelectionRange(5, 5)")
            note.press_sequentially("X", delay=50)
            settle()
            control["delay"] = 0.0
            expected = "FirstX note plus more"
            value = same("typing")
            caret = page.evaluate("document.querySelector('#review-note').selectionStart")
            saved = upstream_note(k1)
            k1_posts = [p for p in posts if p["path"] == "/api/feedback" and p["status"] == 200]
            assert page.input_value("#review-note") == expected and saved["note"] == expected, saved
            assert caret == 6, caret
            assert page.evaluate("document.activeElement.id") == "review-note"
            assert page.evaluate("scrollY") == scroll
            # Every successful save appends exactly one history entry after the first.
            assert len(saved["history"]) == len(k1_posts) - 1, (
                len(saved["history"]),
                len(k1_posts),
            )
            result["typing"] = {
                "autosaves": len(k1_posts),
                "images_kept": value["image_count"],
                "caret": caret,
                "scroll_kept": scroll,
                "history_entries": len(saved["history"]),
            }

            # 2. Verdict button: navigation counts and next link update in place.
            before = page.locator(".nav-category.active .nav-count").inner_text()
            page.locator(".review-bar .verdicts button[data-value=approve]").click()
            page.wait_for_function(
                "(before) => document.querySelector('.nav-category.active .nav-count')?.textContent !== before",
                arg=before,
            )
            settle()
            same("verdict")
            after = page.locator(".nav-category.active .nav-count").inner_text()
            assert upstream_note(k1)["verdict"] == "approve" and int(after) == int(before) - 1
            assert page.locator(".figure-header .focus-badges").inner_text().count("Approved") == 1
            next_href = page.locator(".review-bar .next-figure").get_attribute("href")
            assert quote("upstream:" + k1, safe="") not in next_href
            result["verdict"] = {"nav_count": [before, after], "next": next_href}

            # 3. A failed save keeps the draft and recovers by explicit retry.
            control["fail"] = 1
            note.click()
            page.keyboard.press("End")
            note.press_sequentially(" E", delay=40)
            page.wait_for_function(
                "() => document.querySelector('#save-status')?.textContent.startsWith('Not saved')"
            )
            assert page.locator("#retry-figure-feedback").is_visible()
            page.locator("#retry-figure-feedback").click()
            settle()
            same("retry")
            assert upstream_note(k1)["note"] == expected + " E"
            result["error_retry"] = "pass"

            # 4. Navigating away while a save is in flight never touches the next page.
            control["delay"] = 1.2
            note.click()
            page.keyboard.press("End")
            note.press_sequentially(" N", delay=30)
            page.wait_for_timeout(750)  # debounce elapsed: request in flight
            page.goto(figure_hash(k2))
            page.wait_for_selector(".review-bar")
            page.evaluate(OBSERVE)
            page.wait_for_timeout(1600)
            control["delay"] = 0.0
            assert page.locator("#save-status").inner_text() == "Saved assessment"
            assert page.evaluate("location.hash").endswith(quote("upstream:" + k2, safe=""))
            same("navigate-away")
            assert upstream_note(k1)["note"] == expected + " E N"
            assert not upstream_note(k2)
            result["navigate_away"] = "pass"

            # 5. Server restart between page load and POST: renewed once, saved once.
            page.get_by_role("button", name="Add note").click()
            page.evaluate(OBSERVE)
            server.restart()
            mark = len(posts)
            note.click()
            note.press_sequentially("R1", delay=40)
            settle()
            same("restart")
            phase = [p for p in posts[mark:] if p["path"] == "/api/feedback"]
            assert [(p["status"], p["code"]) for p in phase] == [
                (403, "session_expired"),
                (200, None),
            ], phase
            assert phase[0]["data"] == phase[1]["data"]
            assert upstream_note(k2)["note"] == "R1" and upstream_note(k2)["history"] == []
            result["restart_renewal"] = [(p["status"], p["code"]) for p in phase]

            # 6. Restart and changed inputs: no retry, draft kept, explicit recovery.
            server.restart()
            mark = len(posts)

            def altered(route):
                response = route.fetch()
                data = response.json()
                for item in data["upstream"]["figures"]:
                    if item["key"] == k2:
                        item["fingerprint"] = "changed-" + item["fingerprint"]
                route.fulfill(response=response, json=data)

            page.route("**/api/review", altered)
            note.click()
            page.keyboard.press("End")
            note.press_sequentially("R2", delay=40)
            page.wait_for_function(
                "() => !document.querySelector('#notice').hidden && document.querySelector('#notice').textContent.includes('inputs changed')"
            )
            page.unroute("**/api/review")
            phase = [p for p in posts[mark:] if p["path"] == "/api/feedback"]
            assert [(p["status"], p["code"]) for p in phase] == [(403, "session_expired")], phase
            assert upstream_note(k2)["note"] == "R1"
            drafts = page.evaluate(
                "() => Object.keys(localStorage).filter(k => k.startsWith('vispy2.upstream.draft.'))"
            )
            assert any(k.endswith("|" + k2) for k in drafts), drafts
            page.locator("#refresh").click()
            page.wait_for_selector("#retry-figure-feedback:not([hidden])")
            assert page.input_value("#review-note") == "R1R2"
            page.locator("#retry-figure-feedback").click()
            settle()
            assert upstream_note(k2)["note"] == "R1R2" and len(upstream_note(k2)["history"]) == 1
            result["restart_changed_inputs"] = "no retry; draft kept; saved after explicit retry"

            # 7. Drafts left in this browser are restored after reload, saved only on click.
            k3_figure = next(f for f in snapshot["figures"] if f["key"] == k3)
            page.evaluate(
                """([key, stale]) => { localStorage.setItem('vispy2.upstream.draft.' + key, JSON.stringify({verdict: 'issue', note: 'restored note'}));
                   localStorage.setItem('vispy2.upstream.draft.' + stale, JSON.stringify({verdict: 'approve', note: ''})); }""",
                [f"{k3_figure['fingerprint']}|{k3}", "0000-earlier|original:retired#fig00"],
            )
            mark = len(posts)
            page.goto(url + "/#gallery", wait_until="networkidle")
            page.wait_for_timeout(1500)
            assert len(posts) == mark, posts[mark:]
            banner = page.locator(".restored-drafts").inner_text()
            assert "1 review from this browser is not saved" in banner and "1 other draft" in banner
            assert not upstream_note(k3)
            page.screenshot(path=str(output / "restored-drafts-1500.png"), full_page=False)
            page.locator("#save-restored").click()
            page.wait_for_function("() => !document.querySelector('#save-restored')")
            saved = upstream_note(k3)
            assert saved["verdict"] == "issue" and saved["note"] == "restored note"
            left = page.evaluate("() => Object.keys(localStorage)")
            assert not any(k.endswith("|" + k3) for k in left) and any(
                "0000-earlier" in k for k in left
            )
            result["restored_drafts"] = (
                "banner, no automatic save, saved on click, earlier draft kept"
            )

            # 8. Launch actions are never retried automatically after a restart.
            page.goto(figure_hash(k1), wait_until="networkidle")
            server.restart()
            mark = len(posts)
            page.get_by_role("button", name="Run both").click()
            page.wait_for_function(
                "() => document.querySelector('#notice').textContent.includes('not performed')"
            )
            page.wait_for_timeout(500)
            launches = [p for p in posts[mark:] if p["path"] == "/api/launch"]
            assert [(p["status"], p["code"]) for p in launches] == [(403, "session_expired")]
            assert not server.workspace.processes
            result["launch_not_retried"] = "pass"

            # 9. Process polling rebuilds only the run panel.
            page.get_by_role("button", name="Run both").click()
            page.wait_for_selector(".run-panel .process")
            page.wait_for_selector("#review-note:visible")  # the saved note keeps it open
            page.evaluate(OBSERVE)
            note.click()
            page.keyboard.press("End")
            note.press_sequentially(" P", delay=40)
            settle()
            snapshot_now = page.request.get(url + "/api/review").json()
            for process in snapshot_now.get("processes", []):
                if process.get("status") == "running":
                    server.workspace.stop(process["id"])
            page.wait_for_function(
                "() => ![...document.querySelectorAll('.run-panel .process')].some(n => n.textContent.includes('running'))",
                timeout=10000,
            )
            same("polling")
            result["polling"] = "run panel updated; editor and screenshots kept"

            # 10. Direct API example notes.
            case = snapshot_now["cases"][0]["id"]
            page.goto(url + "/#" + quote(case, safe=""), wait_until="networkidle")
            page.evaluate(OBSERVE)
            api_note = page.locator("#review-note")
            api_note.click()
            api_note.press_sequentially("api note", delay=50)
            page.wait_for_timeout(900)
            api_note.press_sequentially(" two", delay=50)
            page.wait_for_function(
                "() => document.querySelector('#save-status')?.textContent === 'Saved assessment'"
            )
            page.wait_for_timeout(300)
            value = same("api")
            api_saved = stored("feedback.json")
            text = json.dumps(api_saved)
            assert "api note two" in text, text[:400]
            result["api_notes"] = {"images_kept": value["image_count"]}
            page.screenshot(path=str(output / "api-note-1500.png"), full_page=False)

            # 11. Narrow layout: same guarantees while typing.
            narrow = browser.new_page(viewport={"width": 390, "height": 844})
            narrow.on("pageerror", lambda error: errors.append(str(error)))
            narrow.goto(figure_hash(k3), wait_until="networkidle")
            narrow.wait_for_selector("#review-note:visible")  # an issue with a note stays open
            narrow.evaluate(OBSERVE)
            small = narrow.locator("#review-note")
            small.click()
            narrow.keyboard.press("End")
            small.press_sequentially(" narrow", delay=40)
            narrow.wait_for_function(
                "() => document.querySelector('#save-status')?.textContent === 'Saved assessment'"
            )
            narrow.wait_for_timeout(300)
            value = narrow.evaluate(SAME)
            assert (
                value["main"] and value["images"] and value["textarea"] and not value["violations"]
            )
            assert narrow.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            narrow.screenshot(path=str(output / "narrow-note-390.png"), full_page=False)
            page.goto(figure_hash(k3), wait_until="networkidle")
            page.screenshot(path=str(output / "figure-note-1500.png"), full_page=False)
            assert upstream_note(k3)["note"] == "restored note narrow"
            result["narrow"] = "pass"

            assert not errors, errors
            browser.close()
        result.update(
            status="pass",
            posts=len(posts),
            javascript_errors=errors,
            feedback_state="isolated temporary state, removed after the check",
        )
    finally:
        for process in list(getattr(server.workspace, "processes", {}) or {}):
            try:
                server.workspace.stop(process)
            except Exception:  # noqa: BLE001
                pass
        server.stop()
        shutil.rmtree(state, ignore_errors=True)
    (output / "autosave-results.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--media-dir", type=Path, required=True)
    parser.add_argument("--upstream-ready", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args = parser.parse_args()
    print(
        json.dumps(
            check_autosave(
                python=args.python.absolute(),
                media=args.media_dir,
                ready=args.upstream_ready,
                output=args.output_dir,
                chromium=args.chromium,
            )
        )
    )


if __name__ == "__main__":
    main()
