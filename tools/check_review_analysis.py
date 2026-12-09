"""Browser check of the "How this figure is rendered" section on real analysis records.

Expands the rendering analysis of statistics/bxp and lines_bars_and_markers/stem_plot
figures and asserts their Totals tables against counts known from the saved
captures. Malformed, unavailable and absent records are injected client-side
(Playwright request routing) and must be reported by name, never as
``undefined`` or as tables.

Without ``--url`` each frozen pilot-ready.json is served in-process on an
isolated temporary state directory (removed afterwards) with an inert launcher:
no windows open and no maintainer feedback is read or written. With ``--url``
an already running review is checked read-only.
"""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from urllib.parse import quote

try:
    from .check_review_dashboard import InertLauncher
    from .review_web import Workspace, handler_for
except ImportError:
    from check_review_dashboard import InertLauncher
    from review_web import Workspace, handler_for

# Level -> (count cell, parts the detail cell must list). Known from the saved captures.
EXPECTED = {
    "statistics/bxp#fig00": {
        "Matplotlib axes artists": ("42", ["36 Line2D", "6 PathPatch"]),
        "Extraction": ("42", ["38 extracted", "4 omitted"]),
        "GSP visuals": ("44", ["6 PrimitiveVisual", "36 PathVisual", "2 MarkerVisual"]),
        "GSP items": ("50", ["12 triangles", "36 paths", "2 markers"]),
        "GSP vertices": ("128", []),
        "Datoviz visual objects": ("44", ["6 dvz_primitive", "36 dvz_path", "2 dvz_marker"]),
        "GPU draw calls": ("not measured", []),
    },
    "statistics/bxp#fig01": {
        "Matplotlib axes artists": ("21", ["18 Line2D", "3 PathPatch"]),
        "GSP visuals": ("22", ["3 PrimitiveVisual", "18 PathVisual", "1 MarkerVisual"]),
        "GSP items": ("28", ["6 triangles", "18 paths", "4 markers"]),
        "Datoviz visual objects": ("22", ["3 dvz_primitive", "18 dvz_path", "1 dvz_marker"]),
    },
    "lines_bars_and_markers/stem_plot#fig00": {
        "Matplotlib axes artists": ("3", ["2 Line2D", "1 LineCollection"]),
        "Extraction": ("3", ["3 extracted"]),
        "GSP visuals": ("3", ["2 PathVisual", "1 PointVisual"]),
        "GSP items": ("83", ["42 paths", "41 points"]),
        "GSP vertices": ("125", []),
        "Datoviz visual objects": ("3", ["2 dvz_path", "1 dvz_point"]),
    },
    "lines_bars_and_markers/stem_plot#fig01": {
        "GSP visuals": ("3", ["2 PathVisual", "1 MarkerVisual"]),
        "GSP items": ("83", ["42 paths", "41 markers"]),
        "Datoviz visual objects": ("3", ["2 dvz_path", "1 dvz_marker"]),
    },
}
REFUSED = "statistics/errorbars_and_boxes#fig00"
LABEL = {"capture": "Measured at capture", "replay": "Measured"}
BAD_TEXT = ("undefined", "NaN", "[object Object]")


def open_analysis(page, url: str, key: str) -> dict:
    page.goto(url + "/#" + quote("upstream:" + key, safe=""), wait_until="networkidle")
    # A hash-only change does not reload; reload so every view starts closed and unloaded.
    page.reload(wait_until="networkidle")
    section = page.locator("details.rendering-analysis")
    section.wait_for()
    summary = section.locator("summary").first.inner_text()
    section.locator("summary").first.click()
    page.wait_for_function(
        "() => { const b = document.querySelector('details.rendering-analysis .analysis-body');"
        " return b && !b.innerText.includes('Loading'); }"
    )
    body = section.locator(".analysis-body")
    totals = body.locator("table.totals tr").evaluate_all(
        "rows => rows.slice(1).map(r => [...r.cells].map(c => c.innerText))"
    )
    return {
        "summary": summary,
        "status": body.locator(".analysis-status").evaluate_all(
            "xs => xs.length ? xs[0].innerText : ''"
        ),
        "text": body.inner_text(),
        "totals": totals,
        "roles": body.locator("table.roles tbody tr").count(),
        "provenance": body.locator("details.technical summary", has_text="Provenance").count(),
    }


def assert_clean(view: dict, where: str) -> None:
    for bad in BAD_TEXT:
        assert bad not in view["text"] and bad not in view["summary"], (where, bad)


def check_figures(page, url: str, figures: dict, observation: str) -> dict:
    out = {}
    for figure_id, expected in EXPECTED.items():
        figure = figures[figure_id]
        assert figure["analysis"]["observation"] == observation, figure["analysis"]
        view = open_analysis(page, url, figure["key"])
        assert_clean(view, figure_id)
        label = LABEL[observation]
        assert view["summary"].endswith("· " + label), view["summary"]
        assert view["status"].startswith(label + "."), view["status"]
        rows = {r[0]: r for r in view["totals"]}
        for level, (count, parts) in expected.items():
            assert rows[level][1] == count, (figure_id, level, rows[level])
            for part in parts:
                assert part in rows[level][2], (figure_id, level, part, rows[level])
        assert view["roles"] > 0 and view["provenance"] == 1, (figure_id, view)
        out[figure_id] = {"summary": view["summary"], "totals": view["totals"]}
    view = open_analysis(page, url, figures[REFUSED]["key"])
    assert_clean(view, REFUSED)
    assert view["status"].startswith("Partial"), view["status"]
    refusal = [r for r in view["totals"] if r[1] == "—"]
    assert refusal and refusal[0][2].startswith("not reached: SemanticImportError"), view["totals"]
    out[REFUSED] = {"summary": view["summary"], "totals": view["totals"]}
    return out


def fulfill_with(payload: str):
    def handler(route) -> None:
        route.fulfill(status=200, body=payload, content_type="application/json")

    return handler


def check_degraded(page, url: str, figures: dict) -> dict:
    """Malformed, unreadable, missing and absent records, injected in this browser only."""
    stem = figures["lines_bars_and_markers/stem_plot#fig00"]
    target = stem["analysis"]["url"]
    out = {}
    bodies = {
        "wrong-schema": (
            '{"schema": "bogus", "figure_index": 0}',
            "unsupported analysis schema bogus",
        ),
        "not-json": ("{not json", "Analysis unavailable:"),
        "empty-object": ("{}", "unsupported analysis schema (missing)"),
        # A well-formed envelope of the served format that lacks the analysis levels.
        "envelope-without-levels": (
            json.dumps(
                {
                    "schema": "vispy2.figure-analysis.v1",
                    "analyzer_version": 1,
                    "figure_index": 0,
                    "capture": {
                        "status": "passed",
                        "screenshot_sha256": stem["native"]["image_sha256"],
                    },
                }
                if stem["analysis"]["observation"] == "capture"
                else {
                    "schema": "vispy2.figure-analysis-record.v1",
                    "observation": "replay",
                    "figure_id": stem["id"],
                    "figure_index": 0,
                    "status": stem["analysis"]["status"],
                    "identity": {"saved_screenshots": {"datoviz": stem["native"]["image_sha256"]}},
                }
            ),
            "Matplotlib level is missing"
            if stem["analysis"]["observation"] == "capture"
            else "has no analysis levels",
        ),
        # The other format than the metadata announces.
        "format-mismatch": (
            json.dumps(
                {
                    "schema": "vispy2.figure-analysis-record.v1",
                    "observation": "replay",
                    "figure_index": 0,
                }
            )
            if stem["analysis"]["observation"] == "capture"
            else json.dumps(
                {"schema": "vispy2.figure-analysis.v1", "analyzer_version": 1, "figure_index": 0}
            ),
            "figure metadata expects",
        ),
    }
    for name, (payload, expected) in bodies.items():
        page.route("**" + target, fulfill_with(payload))
        view = open_analysis(page, url, stem["key"])
        page.unroute("**" + target)
        assert expected in view["text"], (name, view["text"])
        assert not view["totals"], (name, view["totals"])
        assert_clean(view, name)
        out[name] = view["text"].splitlines()[0]
    page.route("**" + target, lambda route: route.fulfill(status=404, body="missing"))
    view = open_analysis(page, url, stem["key"])
    page.unroute("**" + target)
    assert "Analysis unavailable: HTTP 404" in view["text"] and not view["totals"]
    out["http-404"] = view["text"]

    def absent(route):
        data = route.fetch().json()
        for figure in data["upstream"]["figures"]:
            if figure["id"] == stem["id"]:
                figure["analysis"] = None
        route.fulfill(status=200, body=json.dumps(data), content_type="application/json")

    page.route("**/api/review", absent)
    view = open_analysis(page, url, stem["key"])
    page.unroute("**/api/review")
    assert view["summary"].endswith("· Not recorded") and not view["totals"], view
    assert_clean(view, "absent")
    out["absent-metadata"] = view["text"]
    return out


def check_layout(page, url: str, figures: dict, output: Path, tag: str) -> dict:
    out = {}
    key = figures["statistics/bxp#fig00"]["key"]
    for name, size in (("laptop", (1366, 768)), ("narrow", (390, 844))):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        open_analysis(page, url, key)
        overflow = page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        images = page.locator(".media-grid img").evaluate_all(
            "xs => xs.map(x => [x.naturalWidth, Math.round(x.getBoundingClientRect().width)])"
        )
        assert overflow <= 0, (name, overflow)
        assert len(images) == 2 and all(w > 0 for w, _ in images), images
        page.locator("details.rendering-analysis").scroll_into_view_if_needed()
        shot = output / f"{tag}-{name}-bxp-analysis.png"
        page.screenshot(path=str(shot), full_page=True)
        out[name] = {"overflow_px": overflow, "images": images, "screenshot": str(shot)}
    page.set_viewport_size({"width": 1500, "height": 1000})
    return out


def run(url: str, output: Path, chromium: str | None, tag: str, degraded: bool) -> dict:
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as playwright:
        options = {"executable_path": chromium} if chromium else {}
        browser = playwright.chromium.launch(headless=True, **options)
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
        figures = {
            f["id"]: f for f in page.request.get(url + "/api/review").json()["upstream"]["figures"]
        }
        observation = figures["statistics/bxp#fig00"]["analysis"]["observation"]
        result = {
            "observation": observation,
            "figures": check_figures(page, url, figures, observation),
        }
        if degraded:
            result["degraded"] = check_degraded(page, url, figures)
        result["layout"] = check_layout(page, url, figures, output, tag)
        browser.close()
    assert not errors, errors
    result["page_errors"] = errors
    return result


def serve(
    ready: Path, media: Path, python: Path, output: Path, chromium: str | None, tag: str
) -> dict:
    state = Path(tempfile.mkdtemp(prefix="analysis-qa-", dir=output))
    workspace = Workspace(
        python=python, media=media, state=state, upstream=ready, upstream_launcher=InertLauncher
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(workspace))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        return run(f"http://127.0.0.1:{server.server_port}", output, chromium, tag, degraded=True)
    finally:
        server.shutdown()
        server.server_close()
        workspace.close()
        shutil.rmtree(state, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--media-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--ready", type=Path, action="append", default=[], help="frozen pilot-ready.json"
    )
    parser.add_argument("--url", help="check a running review read-only instead")
    parser.add_argument(
        "--chromium", default=shutil.which("google-chrome") or shutil.which("chromium")
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    if args.url:
        results["live"] = run(
            args.url.rstrip("/"), args.output_dir, args.chromium, "live", degraded=True
        )
    for index, ready in enumerate(args.ready):
        results[str(ready)] = serve(
            ready,
            args.media_dir,
            args.python.absolute(),
            args.output_dir,
            args.chromium,
            f"ready{index}",
        )
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
