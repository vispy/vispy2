"""Browser check of the Matplotlib gallery views; fresh state, never maintainer feedback.

Serves a frozen bundle with an optional audit and changes report, then checks the
Review next / Entire gallery / Changes report views at laptop and narrow widths:
no script errors, no horizontal overflow, reconciled counts, filters, empty
states, links to figure pages, and that typing a note on a figure page saves in
place without replacing the page. Screenshots are written for visual inspection.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer

try:
    from .check_review_dashboard import InertLauncher
    from .review_web import Workspace, handler_for
except ImportError:
    from check_review_dashboard import InertLauncher
    from review_web import Workspace, handler_for

VIEWPORTS = {"laptop": (1366, 768), "narrow": (390, 844)}


def overflow(page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def check(
    *,
    python: Path,
    media: Path,
    ready: Path,
    audit: Path | None,
    report: Path | None,
    feedback: Path | None,
    output: Path,
    label: str,
    chromium: str | None,
) -> dict:
    from playwright.sync_api import expect, sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix=f"inventory-qa-{label}-", dir=output))
    if feedback:
        # A copy: verdicts appear as recorded, and the original is never written.
        shutil.copy2(feedback, state / "upstream-feedback.json")
    workspace = Workspace(
        python=python,
        media=media,
        state=state,
        upstream=ready,
        upstream_launcher=InertLauncher,
        gallery_audit=audit,
        changes_report=report,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    errors: list[str] = []
    result: dict = {"label": label, "screenshots": []}
    try:
        with sync_playwright() as playwright:
            options = {"executable_path": chromium} if chromium else {}
            browser = playwright.chromium.launch(headless=True, **options)
            page = browser.new_page(viewport={"width": 1366, "height": 768})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "console",
                lambda m: (
                    errors.append(f"{m.text} {m.location.get('url', '')}")
                    if m.type == "error" and not m.location.get("url", "").endswith("/favicon.ico")
                    else None
                ),
            )
            api = page.request.get(url + "/api/gallery-inventory").json()
            review = page.request.get(url + "/api/review").json()["upstream"]
            summary = api["summary"]
            result["inventory"] = {
                "status": api["status"],
                "reason": api["reason"],
                "rows": len(api["rows"]),
                "summary": {
                    k: summary[k]
                    for k in ("examples", "eligibility", "eligible", "rendering", "assessed")
                }
                | {"figures": summary["figures"], "review": summary["review"]},
            }
            assert sum(summary["eligibility"].values()) == summary["examples"] == len(api["rows"])
            assert sum(summary["rendering"].values()) == summary["eligible"]
            figure_keys = {f["key"] for f in review["figures"]}
            linked = {f["key"] for r in api["rows"] for f in r["rendering"]["figures"]}
            assert linked <= figure_keys
            # Review next: only natively rendered figures without a verdict.
            approvable = {f["key"] for f in review["figures"] if f["approvable"]}
            assert set(review["queue"]) <= approvable
            for name, (width, height) in VIEWPORTS.items():
                page.set_viewport_size({"width": width, "height": height})
                page.goto(url + "/", wait_until="networkidle")
                page.get_by_role("heading", name="Review next", exact=True).wait_for()
                assert page.locator("#navigation .nav-category").count() == 2
                tabs = page.locator("nav.gallery-tabs a")
                assert tabs.all_inner_texts() == ["Review next", "Entire gallery", "Changes report"]
                assert page.locator("nav.gallery-tabs a[aria-current=page]").inner_text() == (
                    "Review next"
                )
                cards = page.locator(".upstream-card").count()
                assert cards == len(review["batch"]) <= 5
                assert overflow(page) <= 0, (name, "review next", overflow(page))
                shot = output / f"{label}-{name}-review-next.png"
                page.screenshot(path=str(shot), full_page=False)
                result["screenshots"].append(shot.name)
                page.goto(url + "/#gallery/all", wait_until="networkidle")
                page.get_by_role("heading", name="Entire gallery", exact=True).wait_for()
                page.locator(".inventory-results .result-count").wait_for()
                assert page.locator("nav.gallery-tabs a[aria-current=page]").inner_text() == (
                    "Entire gallery"
                )
                if api["status"] != "available":
                    page.get_by_text("Inventory pending", exact=True).wait_for()
                assert overflow(page) <= 0, (name, "entire gallery", overflow(page))
                bar = page.locator(".coverage-bar").get_attribute("aria-label")
                denominator = (
                    summary["eligible"] if api["status"] == "available" else len(api["rows"])
                )
                assert f"of {denominator}" in bar, bar
                for suffix in ("top", "full"):
                    shot = output / f"{label}-{name}-entire-gallery-{suffix}.png"
                    page.screenshot(path=str(shot), full_page=suffix == "full")
                    result["screenshots"].append(shot.name)
                page.locator(".inventory-filters").scroll_into_view_if_needed()
                shot = output / f"{label}-{name}-entire-gallery-table.png"
                page.screenshot(path=str(shot), full_page=False)
                result["screenshots"].append(shot.name)
                page.goto(url + "/#gallery/changes", wait_until="networkidle")
                page.get_by_role("heading", name="Changes report", exact=True).wait_for()
                page.locator(".empty-state, .inventory-source").first.wait_for()
                assert page.locator("nav.gallery-tabs a[aria-current=page]").inner_text() == (
                    "Changes report"
                )
                assert overflow(page) <= 0, (name, "changes", overflow(page))
                shot = output / f"{label}-{name}-changes.png"
                page.screenshot(path=str(shot), full_page=False)
                result["screenshots"].append(shot.name)
            page.set_viewport_size({"width": 1366, "height": 768})
            # Filtering: in place, linked in the hash, keyboard focus kept, empty state.
            page.goto(url + "/#gallery/all", wait_until="networkidle")
            page.locator(".inventory-results .result-count").wait_for()
            page.evaluate("document.querySelector('main .panel').dataset.qa = 'kept'")
            search = page.locator("#inventory-search")
            search.fill("zz-no-such-example-zz")
            page.get_by_text("No example matches these filters.", exact=False).wait_for()
            assert page.evaluate("document.activeElement.id") == "inventory-search"
            assert page.evaluate("document.querySelector('main .panel').dataset.qa") == "kept"
            assert "q=zz-no-such-example-zz" in page.evaluate("location.hash")
            page.reload(wait_until="networkidle")
            page.get_by_text("No example matches these filters.", exact=False).wait_for()
            page.get_by_role("button", name="Clear filters").click()
            page.locator(".inventory-table").wait_for()
            page.locator("#filter-rendering").select_option("FULL")
            rows = page.locator(".inventory-table tr.inventory-row").count()
            full = sum(r["rendering"]["status"] == "FULL" for r in api["rows"])
            assert rows == min(100, full), (rows, full)
            page.locator("#filter-group").select_option("complexity")
            page.get_by_role("button", name="Clear filters").click()
            # A figure link from the table opens the existing figure page.
            chip = page.locator(".inventory-table a.chip").first
            if chip.count():
                chip.click()
                page.locator(".review-bar").wait_for()
                page.locator(".screenshot-grid").evaluate("n => n.dataset.qa = 'same'")
                if page.locator("#review-note").is_hidden():
                    page.get_by_role("button", name="Add note", exact=True).click()
                page.locator("#review-note").fill("QA note in a temporary state directory")
                key = page.evaluate("decodeURIComponent(location.hash.slice(1))")[
                    len("upstream:") :
                ]
                note = "QA note in a temporary state directory"
                for _ in range(100):
                    saved = page.request.get(url + "/api/review").json()["upstream"]["figures"]
                    if next(f for f in saved if f["key"] == key)["feedback"]["note"] == note:
                        break
                    page.wait_for_timeout(100)
                else:
                    raise AssertionError("the note was not autosaved")
                expect(page.locator("#save-status")).to_have_text("Saved assessment")
                assert page.locator(".screenshot-grid").evaluate("n => n.dataset.qa") == "same"
                assert page.evaluate("document.activeElement.id") == "review-note"
                result["autosave_in_place"] = True
            # Unknown and retired links still resolve without errors.
            page.goto(url + "/#gallery/all?rendering=NOPE", wait_until="networkidle")
            page.locator(".inventory-results .result-count").wait_for()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        workspace.close()
    assert not errors, errors
    result["errors"] = errors
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--media-dir", type=Path, required=True)
    parser.add_argument("--upstream-ready", type=Path, required=True)
    parser.add_argument("--gallery-audit", type=Path)
    parser.add_argument("--changes-report", type=Path)
    parser.add_argument("--feedback-copy", type=Path, help="upstream-feedback.json to copy")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--label", default="check")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    result = check(
        python=args.python,
        media=args.media_dir,
        ready=args.upstream_ready,
        audit=args.gallery_audit,
        report=args.changes_report,
        feedback=args.feedback_copy,
        output=args.output_dir,
        label=args.label,
        chromium=args.chromium,
    )
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
