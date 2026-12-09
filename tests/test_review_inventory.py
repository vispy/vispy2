"""Whole-gallery inventory: audit ingestion, evidence join and reconciled counts."""

from __future__ import annotations

import json
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer
from urllib.request import urlopen

import pytest

from tools import review_inventory as inv
from tools import review_upstream as up
from tools import review_web as web

from test_review_upstream import make_run, no_launcher, save, sha, write_ready

FIXTURES = Path(__file__).parent / "fixtures/review_inventory"


def with_runner(item: dict, records: dict[str, tuple[str, int, int]]) -> dict:
    """Add per-example runner records (reference status, registered, captured)."""
    path = Path(item["run_root"]) / "run.json"
    run = json.loads(path.read_text())
    run["examples"] = [
        {
            "example_id": example,
            "backends": {
                "matplotlib": {
                    "status": status,
                    "figures_registered": registered,
                    "figures_captured": captured,
                    "timed_out": False,
                }
            },
        }
        for example, (status, registered, captured) in records.items()
    ]
    path.write_text(json.dumps(run))
    return {**item, "run_sha256": sha(path.read_bytes())}


def source_sha(item: dict, example: str) -> str:
    corpus = json.loads((Path(item["corpus_root"]) / "corpus.json").read_text())
    return next(e["source_sha256"] for e in corpus["examples"] if e["id"] == example)


def audit(rows: list[dict], **extra) -> dict:
    return {"schema": "vispy2.gallery-audit-corpus.v1", "examples": rows, **extra}


def row(example: str, sha256: str | None, eligibility="plotting", **extra) -> dict:
    return {
        "id": example,
        "page_url": f"https://matplotlib.org/stable/gallery/{example}.html",
        "source_sha256": sha256,
        "eligibility": {"status": eligibility, "reason": extra.pop("reason", None)},
        "family": extra.pop("family", "2D basic"),
        "features": ["line"],
        **extra,
    }


@pytest.fixture
def served(tmp_path):
    """cat/simple: 1 native figure; cat/multi: 1 native + 1 unsupported; cat/harder: native."""
    item = make_run(tmp_path)
    item = with_runner(
        item,
        {"cat/simple": ("completed", 1, 1), "cat/multi": ("completed", 2, 2)},
        # cat/harder has no runner record: its figure count stays unknown.
    )
    ready = write_ready(tmp_path, [item])
    state = tmp_path / "state"
    state.mkdir()
    review = up.UpstreamReview(ready, state, launcher_factory=no_launcher)
    return review, item


def test_rendering_status_is_measured_per_figure_and_counts_reconcile(served):
    review, item = served
    rows = [
        row("cat/simple", source_sha(item, "cat/simple")),
        row("cat/multi", source_sha(item, "cat/multi")),
        row("cat/harder", source_sha(item, "cat/harder"), static_tier="B"),
        row("cat/never", "a" * 64, static_tier="B", complexity="1"),
        row("gui/widget", None, "excluded", reason="widget demonstration"),
        row("gui/mixed", None, "mixed", reason="callback plus static plot"),
        row("misc/odd", None, "needs-audit"),
    ]
    view = inv.project(inv.normalize_audit(audit(rows)), inv.evidence_from_upstream(review))
    by = {r["id"]: r for r in view["rows"]}
    assert by["cat/simple"]["rendering"]["status"] == "FULL"
    assert by["cat/multi"]["rendering"]["status"] == "PARTIAL"
    assert (
        by["cat/multi"]["rendering"]["native_figures"],
        by["cat/multi"]["rendering"]["total_figures"],
    ) == (1, 2)
    # Every recorded figure is native, but the runner did not account for the total.
    harder = by["cat/harder"]["rendering"]
    assert harder["status"] == "PARTIAL" and harder["total_figures"] is None
    assert any("figure count is unknown" in n for n in harder["notes"])
    # A static "likely straightforward" tier is never rendering evidence.
    assert by["cat/never"]["rendering"]["status"] == "NOT_RUN"
    assert by["cat/never"]["rendering"]["native_figures"] is None
    assert by["misc/odd"]["eligibility"] == "uncertain"
    s = view["summary"]
    assert s["examples"] == 7 == sum(s["eligibility"].values())
    assert s["eligibility"] == {"plotting": 4, "mixed": 1, "uncertain": 1, "excluded": 1}
    # The coverage denominator is eligible plotting examples, and segments add up to it.
    assert sum(s["rendering"].values()) == s["eligible"] == 4
    assert s["rendering"] == {"FULL": 1, "PARTIAL": 2, "UNSUPPORTED": 0, "FAILED": 0, "NOT_RUN": 1}
    assert s["assessed"] == 3
    assert s["figures"] == {"measured": 4, "native": 3, "approved": 0, "pending": 3}
    assert s["examples_with_unknown_figure_count"] == 1
    assert s["static_tiers"] == {"B": 2, "not assessed": 2}


def test_excluded_examples_are_listed_but_never_counted_as_unsupported(served):
    review, item = served
    rows = [row("cat/multi", source_sha(item, "cat/multi"), "excluded", reason="event handling")]
    view = inv.project(inv.normalize_audit(audit(rows)), inv.evidence_from_upstream(review))
    by = {r["id"]: r for r in view["rows"]}
    assert by["cat/multi"]["eligibility"] == "excluded"
    assert by["cat/multi"]["eligibility_reason"] == "event handling"
    s = view["summary"]
    assert s["rendering"]["UNSUPPORTED"] == 0 and s["blockers"] == []
    # Evidence not in the audit stays visible, as uncertain, not silently dropped.
    assert by["cat/simple"]["unlisted"] and by["cat/simple"]["eligibility"] == "uncertain"
    assert by["cat/simple"]["page_url"].startswith("https://matplotlib.org/")


def test_source_hash_mismatch_never_carries_evidence(served):
    review, item = served
    rows = [row("cat/simple", "b" * 64), row("cat/multi", None)]
    view = inv.project(inv.normalize_audit(audit(rows)), inv.evidence_from_upstream(review))
    by = {r["id"]: r for r in view["rows"]}
    for example in ("cat/simple", "cat/multi"):
        rendering = by[example]["rendering"]
        assert rendering["status"] == "NOT_RUN" and rendering["figures"] == []
        assert any("not carried" in n for n in rendering["notes"])
    assert any("records no source hash" in n for n in by["cat/multi"]["rendering"]["notes"])


def test_duplicates_are_one_example_and_conflicts_are_reported():
    rows = [row("a/x", "c" * 64), row("a/x", "d" * 64), {"id": "../bad"}, "junk"]
    normalized = inv.normalize_audit(audit(rows, page_count=3))
    assert [r["id"] for r in normalized["rows"]] == ["a/x"]
    assert normalized["rows"][0]["source_sha256"] == "c" * 64
    text = " ".join(normalized["problems"])
    assert "duplicate example id a/x" in text and "different source hash" in text
    assert "row 2" in text and "row 3" in text
    assert "declares 3 pages but 1 unique rows" in text


def test_latest_matching_run_wins_and_disagreement_is_noted(tmp_path):
    first = make_run(
        tmp_path,
        name="old",
        candidate="c1",
        figures=[("cat/simple", 1, 5, [("passed", "unsupported")])],
    )
    second = make_run(
        tmp_path, name="new", candidate="c2", figures=[("cat/simple", 1, 5, [("passed", "passed")])]
    )
    second = with_runner(second, {"cat/simple": ("completed", 1, 1)})
    # Different section keys are needed for two runs of the same original figure.
    old_run = Path(first["run_root"]) / "run.json"
    data = json.loads(old_run.read_text())
    data["figures"][0]["id"] = "cat/simple#fig00-old"
    old_run.write_text(json.dumps(data))
    first["run_sha256"] = sha(old_run.read_bytes())
    ready = write_ready(tmp_path, [first, second])
    state = tmp_path / "state"
    state.mkdir()
    review = up.UpstreamReview(ready, state, launcher_factory=no_launcher)
    rows = [row("cat/simple", source_sha(second, "cat/simple"))]
    view = inv.project(inv.normalize_audit(audit(rows)), inv.evidence_from_upstream(review))
    rendering = view["rows"][0]["rendering"]
    assert rendering["status"] == "FULL" and rendering["candidate_id"] == "c2"
    assert any("runs disagree" in n for n in rendering["notes"])
    assert len(view["rows"]) == 1


def test_review_axis_uses_saved_verdicts_of_native_figures_only(served):
    review, item = served
    save(review, "original:cat/simple#fig00", "approve")
    save(review, "original:cat/multi#fig01", "reject", "nothing drawn")  # Not native.
    rows = [row(e, source_sha(item, e)) for e in ("cat/simple", "cat/multi")]
    view = inv.project(inv.normalize_audit(audit(rows)), inv.evidence_from_upstream(review))
    by = {r["id"]: r for r in view["rows"]}
    assert by["cat/simple"]["review"]["status"] == "approve"
    # The rejection of an unsupported figure is not a screenshot review of native output.
    assert by["cat/multi"]["review"]["status"] == "pending"
    assert view["summary"]["review"]["approve"] == 1
    assert view["summary"]["figures"]["approved"] == 1
    # Feedback history is untouched by projections.
    assert review.feedback["figures"]["original:cat/multi#fig01"]["note"] == "nothing drawn"


def test_blockers_are_short_deduplicated_and_overlap_is_counted():
    text = (
        "SemanticImportError: axes:0: legend: legend entry 'a b': dashed or dotted lines are "
        "unsupported natively; legend: legend entry 'c': dashed or dotted lines are unsupported natively"
    )
    assert inv.blockers(text) == ["legend: dashed or dotted lines are unsupported natively"]
    assert inv.blockers(
        "SemanticImportError: axes:0: unsupported artist type Legend (including invisible artists)"
    ) == ["unsupported artist type Legend"]
    assert inv.blockers("SemanticImportError: artist:0:1: line is not in data coordinates") == [
        "line is not in data coordinates"
    ]
    assert inv.blockers(None) == []
    rows = [
        {
            "eligibility": "plotting",
            "family": "f",
            "static_tier": None,
            "rendering": {
                "status": "UNSUPPORTED",
                "blockers": ["x", "y"],
                "measured_figures": 1,
                "native_figures": 0,
                "total_figures": 1,
                "figures": [],
            },
            "review": {"status": "none"},
        },
        {
            "eligibility": "plotting",
            "family": "f",
            "static_tier": None,
            "rendering": {
                "status": "UNSUPPORTED",
                "blockers": ["x"],
                "measured_figures": 1,
                "native_figures": 0,
                "total_figures": 1,
                "figures": [],
            },
            "review": {"status": "none"},
        },
    ]
    s = inv.summarize(rows)
    assert s["blockers"] == [{"label": "x", "examples": 2}, {"label": "y", "examples": 1}]
    assert (s["blocked_examples"], s["co_blocked_examples"]) == (2, 1)


def test_unsafe_urls_and_unknown_schemas_are_refused():
    normalized = inv.normalize_audit(
        audit(
            [
                row(
                    "a/x",
                    None,
                    page_url="javascript:alert(1)",
                    source_url="https://evil.example/x.py",
                ),
                row("a/y", None, page_url="https://matplotlib.org.evil.example/x"),
                row("a/z", None, page_url="https://user@matplotlib.org/x"),
            ]
        )
    )
    assert all(r["page_url"] is None and r["source_url"] is None for r in normalized["rows"])
    with pytest.raises(inv.InventoryError, match="unsupported gallery audit schema"):
        inv.normalize_audit({"schema": "something-else", "examples": []})
    with pytest.raises(inv.InventoryError, match="limit"):
        inv.normalize_audit(audit([row(f"a/{i}", None) for i in range(inv.MAX_ROWS + 1)]))


def test_provisional_runner_corpus_is_labelled_low_confidence():
    doc = json.loads((FIXTURES / "provisional-corpus.fixture.json").read_text())
    normalized = inv.normalize_audit(doc)
    assert normalized["audit"]["complete_audit"] is False
    by = {r["id"]: r for r in normalized["rows"]}
    assert by["animation/animate_decay"]["eligibility"] == "excluded"
    assert by["statistics/bxp"]["confidence"] == "medium"
    assert by["animation/animate_decay"]["confidence"] == "low"
    assert by["statistics/bxp"]["estimated_figures"] == 2
    assert "declares 507 pages" in " ".join(normalized["problems"])


def test_full_audit_fixture_reconciles(served):
    review, _ = served
    doc = json.loads((FIXTURES / "full-audit.fixture.json").read_text())
    normalized = inv.normalize_audit(doc)
    assert normalized["audit"]["complete_audit"] is True
    view = inv.project(normalized, inv.evidence_from_upstream(review))
    s = view["summary"]
    assert sum(s["eligibility"].values()) == s["examples"]
    assert sum(s["rendering"].values()) == s["eligible"]


def test_missing_audit_and_report_are_pending_not_zero(served, tmp_path):
    review, _ = served
    missing = inv.GalleryInventory(tmp_path / "absent.json", tmp_path / "absent-report.json")
    view = missing.view(review)
    assert view["status"] == "pending" and "not available yet" in view["reason"]
    # Served evidence is still listed, but nothing is claimed as eligible.
    assert view["summary"]["eligible"] == 0 and view["summary"]["eligibility"]["uncertain"] == 3
    report = missing.report()
    assert report["status"] == "pending" and "not available yet" in report["reason"]
    assert inv.GalleryInventory(None, None).report()["reason"] == "no changes report is configured"
    bad = tmp_path / "bad.json"
    bad.write_text("[1, 2]")
    assert "not a JSON object" in inv.GalleryInventory(bad, None).view(review)["reason"]


def test_changes_report_projection_is_bounded(tmp_path):
    path = tmp_path / "changes-report.json"
    path.write_text(
        json.dumps(
            {
                "schema": "x.changes.v1",
                "status": "incomplete",
                "overview": "o" * 10000,
                "changes": [{"repository": "GSP", "change": "c", "nested": {"a": 1}}] * 500,
            }
        )
    )
    (tmp_path / "changes-report.md").write_text("# Report\n\n- item statistics/bxp#fig00\n")
    report = inv.changes_report(path)
    assert report["status"] == "available" and report["state"] == "incomplete"
    assert len(report["overview"]) <= 4000 and len(report["changes"]) == 300
    assert report["changes"][0]["nested"] == '{"a": 1}'
    assert report["markdown"].startswith("# Report")


def test_http_routes_serve_only_configured_inventory_and_report(served, tmp_path):
    _, item = served
    ready = Path(item["run_root"]).parent / "pilot-ready.json"
    audit_path = tmp_path / "corpus.json"
    audit_path.write_text(json.dumps(audit([row("cat/simple", source_sha(item, "cat/simple"))])))
    workspace = web.Workspace(
        python=Path("python"),
        media=tmp_path / "media",
        state=tmp_path / "web-state",
        runtime_probe=lambda _p: {
            "fingerprint": "f",
            "packages": {"datoviz": {"version": "x"}},
            "platform": "p",
            "native_sha256": "n",
        },
        upstream=ready,
        upstream_launcher=no_launcher,
        gallery_audit=audit_path,
        changes_report=tmp_path / "missing-report.json",
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.handler_for(workspace))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    try:
        view = json.load(urlopen(origin + "/api/gallery-inventory"))
        assert view["status"] == "available"
        assert {r["id"] for r in view["rows"]} == {"cat/simple", "cat/multi", "cat/harder"}
        assert json.load(urlopen(origin + "/api/changes-report"))["status"] == "pending"
        for asset in ("/inventory.js", "/inventory.css"):
            assert urlopen(origin + asset).status == 200
        # No route reaches the configured files or anything else on disk directly.
        for bad in ("/corpus.json", "/api/gallery-inventory/../corpus.json", "/inventory.py"):
            with pytest.raises(Exception):
                urlopen(origin + bad)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_dashboard_keeps_two_categories_and_three_gallery_views():
    app = (web.ASSETS / "app.js").read_text()
    views = (web.ASSETS / "inventory.js").read_text()
    html = (web.ASSETS / "index.html").read_text()
    assert (
        "[[GALLERY, 'Review next'], [GALLERY_ALL, 'Entire gallery'], [GALLERY_CHANGES, 'Changes report']]"
        in app
    )
    assert html.index("inventory.js") < html.index("app.js")
    # The views only read; they never post feedback or launch.
    assert "/api/feedback" not in views and "/api/launch" not in views
    assert "innerHTML" not in views and "innerHTML" not in app
    # Filtering replaces the hash in place instead of re-rendering the whole page.
    assert "history.replaceState" in views


def test_full_audit_rows_keep_static_tier_apart_from_observed_tier():
    doc = json.loads((FIXTURES / "full-audit.fixture.json").read_text())
    rows = {r["id"]: r for r in inv.normalize_audit(doc)["rows"]}
    simple = rows["cat/simple"]
    # "tier" A folds in another run's results; only static_tier is a static estimate.
    assert simple["static_tier"] == "B"
    assert simple["audit_observed"] == "all passed, candidate fixture-other-run"
    assert simple["family"] == "Basic lines markers bars"
    assert simple["source_url"].startswith("https://github.com/matplotlib/matplotlib/blob/")
    assert rows["mplot3d/surface"]["static_missing"] == ["3D projection import"]
    assert rows["misc/dynamic"]["eligibility"] == "uncertain"
    assert rows["misc/dynamic"]["estimated_figures_lower_bound"] is True
    # The audit's observation elsewhere is never rendering evidence here.
    view = inv.project(inv.normalize_audit(doc), {})
    assert {r["id"]: r for r in view["rows"]}["cat/simple"]["rendering"]["status"] == "NOT_RUN"


def test_full_audit_producer_schema_has_an_explicit_adapter():
    doc = json.loads((FIXTURES / "full-audit.fixture.json").read_text())
    doc["schema"] = "classification-claude-cr.full-gallery-corpus.v1"
    doc["provenance"] = {
        "matplotlib_version": "3.11.2",
        "official_index_url": "https://matplotlib.org/stable/gallery/index.html",
        "source_revision": "d3ca9172e392048ec242b90e8423e88d1a3000b2",
    }
    doc["tiers"] = {"B": "likely straightforward; NOT native-qualified"}
    doc["rows"][0]["eligibility"] = "ineligible"
    normalized = inv.normalize_audit(doc)
    meta = normalized["audit"]
    assert meta["complete_audit"] and meta["matplotlib_version"] == "3.11.2"
    assert meta["source_revision"] == "d3ca9172e392048ec242b90e8423e88d1a3000b2"
    assert inv._family("3d") == "3D" and inv._family("polar_geographic") == "Polar geographic"
    assert meta["index_url"] == "https://matplotlib.org/stable/gallery/index.html"
    assert meta["tier_definitions"]["B"].endswith("NOT native-qualified")
    assert normalized["rows"][0]["eligibility"] == "excluded"


def test_changes_report_fixture_is_projected_with_markdown_text():
    report = inv.changes_report(FIXTURES / "changes-report.fixture.json")
    assert report["status"] == "available" and len(report["changes"]) == 3
    assert {c["repository"] for c in report["changes"]} == {"GSP", "VisPy2", "Datoviz"}
    # Markdown is passed as text; the page renders it with textContent only.
    assert "<script>" in report["markdown"]
