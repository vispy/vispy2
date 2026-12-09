"""Whole-gallery coverage inventory for the review dashboard.

Three inputs stay separate and are never merged into one score:

* a *static audit* of every official gallery page (eligibility, plot family,
  requirement tags, complexity, confidence, static tier). It is read through a
  versioned adapter and is a prediction, never evidence of native support;
* *actual run evidence* from the frozen review bundle: per output figure, did
  VisPy2 render it natively, and did the runner account for every figure;
* *human review*: the saved screenshot verdicts of those figures.

Evidence joins an audit row by canonical example id *and* pinned source hash;
evidence for other source bytes is reported, never carried. Unknown values
(figure counts, hashes, classifications) stay unknown rather than becoming zero.

This module only reads the two explicitly configured files (audit corpus and
changes report) and returns bounded, JSON-ready projections; it serves nothing
and executes nothing.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

INVENTORY_SCHEMA = "vispy2.gallery-inventory.v1"
REPORT_SCHEMA = "vispy2.changes-report-view.v1"
ELIGIBILITY = ("plotting", "mixed", "uncertain", "excluded")
RENDERING = ("FULL", "PARTIAL", "UNSUPPORTED", "FAILED", "NOT_RUN")
REVIEW = ("approve", "issue", "reject", "defer", "pending", "none")
MAX_FILE_BYTES = 32 << 20
MAX_REPORT_MD_BYTES = 1 << 20
MAX_ROWS = 5000
MAX_TEXT = 600
MAX_LIST = 40


class InventoryError(ValueError):
    pass


def _text(value: object, limit: int = MAX_TEXT) -> str | None:
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\0", "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out = [_text(item, 120) for item in value if item not in (None, "")]
    return list(dict.fromkeys(item for item in out if item))[:MAX_LIST]


def _https(value: object, hosts: tuple[str, ...]) -> str | None:
    """Only absolute https URLs on an allowlisted host, without credentials."""
    if not isinstance(value, str) or len(value) > 2000:
        return None
    match = re.fullmatch(r"https://([A-Za-z0-9.-]+)(/[^\s\"'<>\\]*)?", value)
    if not match or match[1].lower() not in hosts:
        return None
    return value


GALLERY_HOSTS = ("matplotlib.org",)
SOURCE_HOSTS = ("raw.githubusercontent.com", "github.com")
SHA256 = re.compile(r"[0-9a-f]{64}")


def _sha(value: object) -> str | None:
    return value if isinstance(value, str) and SHA256.fullmatch(value) else None


def _first(record: dict, *names: str):
    for name in names:
        if "." in name:
            head, tail = name.split(".", 1)
            inner = record.get(head)
            value = _first(inner, tail) if isinstance(inner, dict) else None
        else:
            value = record.get(name)
        if value not in (None, "", [], {}):
            return value
    return None


# Coarse plot families. The audit's own family wins; this table only labels rows of
# the provisional corpus, which records a gallery section but no family.
SECTION_FAMILY = {
    "lines_bars_and_markers": "2D basic",
    "statistics": "2D basic",
    "pyplots": "2D basic",
    "shapes_and_collections": "2D fills, polygons and collections",
    "images_contours_and_fields": "2D images, contours and fields",
    "subplots_axes_and_figures": "2D layout and axes",
    "axisartist": "2D layout and axes",
    "axes_grid1": "2D layout and axes",
    "scales": "2D scales and axes",
    "ticks": "2D scales and axes",
    "units": "2D scales and axes",
    "text_labels_and_annotations": "Text and annotations",
    "color": "Colour and styling",
    "style_sheets": "Colour and styling",
    "misc": "Other",
    "showcase": "Other",
    "spines": "2D scales and axes",
    "specialty_plots": "Other",
    "pie_and_polar_charts": "Polar and pie",
    "mplot3d": "3D",
    "animation": "Excluded infrastructure",
    "event_handling": "Excluded infrastructure",
    "user_interfaces": "Excluded infrastructure",
    "widgets": "Excluded infrastructure",
    "userdemo": "Other",
}


def _eligibility(value: object, eligible: object = None) -> str:
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in ("plotting", "eligible", "plotting_eligible", "yes", "true"):
        return "plotting"
    if text in ("mixed", "mixed_gui", "partly_eligible"):
        return "mixed"
    if text in ("excluded", "ineligible", "not_eligible", "out_of_scope", "no", "false"):
        return "excluded"
    if text in ("uncertain", "needs_audit", "unknown", "unclassified"):
        return "uncertain"
    if not text and isinstance(eligible, bool):
        return "plotting" if eligible else "excluded"
    return "uncertain"


def _family(value: object) -> str | None:
    """Readable family label: ``basic_lines_markers_bars`` -> ``Basic lines markers bars``."""
    text = _text(value, 80)
    if not text:
        return None
    if "_" not in text and text.lower() != "3d":
        return text
    words = [
        "3D" if w.lower() == "3d" else "2D" if w.lower() == "2d" else w for w in text.split("_")
    ]
    label = " ".join(words)
    return label[:1].upper() + label[1:]


def _observed(raw: dict) -> str | None:
    """What the audit saw in *other* runs: context only, never served evidence."""
    value = raw.get("observed")
    if isinstance(value, dict):
        if not value.get("status"):
            return None
        parts = [str(value.get("status")).replace("_", " ")]
        if value.get("candidate"):
            parts.append(f"candidate {value['candidate']}")
        if value.get("source_sha256_match") is False:
            parts.append("different source bytes")
        return _text(", ".join(parts), 200)
    return _text(_first(raw, "observed_status", "observed", "actual_status"), 200)


def _row(raw: dict, defaults: dict) -> dict:
    # The canonical id is the gallery path; versioned ids (``mpl3.11.2:...``) are aliases.
    identifier = _first(raw, "example_id", "canonical_id", "id")
    if (
        not isinstance(identifier, str)
        or len(identifier) > 200
        or not re.fullmatch(
            r"[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*", identifier
        )
        or ".." in identifier
    ):
        raise InventoryError("row without a valid canonical example id")
    section = _text(
        _first(raw, "gallery_section", "section", "category") or identifier.split("/")[0], 80
    )
    eligibility = _eligibility(
        _first(raw, "eligibility.status", "eligibility", "eligibility_status"),
        raw.get("eligible"),
    )
    reason = _text(
        _first(raw, "eligibility.reason", "eligibility_reason", "exclusion_reason", "reason")
    )
    if eligibility == "uncertain" and not reason:
        reason = "eligibility was not recorded"
    figures = _first(raw, "estimated_figures", "figure_estimate", "audit.estimated_figures")
    family = _family(_first(raw, "primary_family", "family", "plot_family", "chart_family"))
    missing = []
    for name in ("missing_features", "blockers_modest", "blockers_architecture", "blockers"):
        missing += _strings(raw.get(name))
    dependencies = _first(raw, "dependencies", "requirements.third_party")
    return {
        "id": identifier,
        "title": _text(_first(raw, "title", "page_title"), 200) or identifier.split("/")[-1],
        "section": section,
        "family": family or SECTION_FAMILY.get(section or "", "Other"),
        "family_basis": "audit" if family else "gallery section",
        "tags": _strings(_first(raw, "features", "required_features", "tags")),
        "eligibility": eligibility,
        "eligibility_reason": reason,
        "complexity": _text(_first(raw, "complexity", "complexity_tier"), 40),
        "confidence": _text(_first(raw, "confidence"), 40) or defaults.get("confidence"),
        # Only the source-derived tier: an audit tier that folds in run results is not static.
        "static_tier": _text(_first(raw, "static_tier", "tier"), 40)
        if "static_tier" in raw or "observed" not in raw
        else None,
        "static_missing": list(dict.fromkeys(missing))[:MAX_LIST],
        "estimated_figures": figures if isinstance(figures, int) and 0 <= figures < 1000 else None,
        "estimated_figures_lower_bound": bool(raw.get("estimated_figures_is_lower_bound")),
        "page_url": _https(_first(raw, "page_url", "url"), GALLERY_HOSTS),
        "source_url": _https(_first(raw, "source_url", "raw_url"), SOURCE_HOSTS),
        "source_path": _text(_first(raw, "source_path", "path", "source_file"), 300),
        "source_sha256": _sha(_first(raw, "source_sha256", "sha256", "source.sha256")),
        "source_revision": _text(_first(raw, "source_revision"), 80),
        "dependencies": _strings(dependencies),
        "audit_observed": _observed(raw),
    }


def _provisional_corpus(doc: dict) -> tuple[dict, list]:
    """``vispy2.upstream-gallery-corpus.v1``: the runner's page inventory.

    Its tags are mostly derived from the page category and name, so every row is
    marked low confidence; it is shown only until the full audit is configured.
    """
    meta = {
        "kind": "provisional runner corpus",
        "complete_audit": False,
        "basis_note": "Provisional page inventory from the corpus runner: eligibility and tags "
        "are mostly derived from the gallery section and page name, not a full source audit.",
        "source_revision": _text(doc.get("source_revision"), 80),
        "matplotlib_version": _text(doc.get("matplotlib_version"), 40),
        "index_url": _https((doc.get("inventory") or {}).get("index_url"), GALLERY_HOSTS),
        "declared_pages": (doc.get("inventory") or {}).get("pages"),
    }
    rows = []
    for raw in doc.get("examples", []):
        basis = raw.get("tags_basis")
        rows.append((raw, {"confidence": "low" if basis != "source_audit" else "medium"}))
    return meta, rows


def _full_audit(doc: dict) -> tuple[dict, list]:
    """Full-gallery source audit (``vispy2.gallery-audit-corpus.v*``)."""
    source = doc.get("source") or doc.get("provenance") or {}
    tiers = doc.get("tiers") if isinstance(doc.get("tiers"), dict) else {}
    meta = {
        "kind": "full gallery source audit",
        "complete_audit": True,
        "basis_note": "Static source audit of every official gallery page. Its tiers and "
        "feature tags are predictions, not evidence of native rendering.",
        "source_revision": _text(
            _first(doc, "source_revision", "pinned_revision")
            or _first(source, "source_revision", "revision"),
            80,
        ),
        "matplotlib_version": _text(
            _first(doc, "matplotlib_version", "version")
            or _first(source, "matplotlib_version", "version"),
            40,
        ),
        "index_url": _https(
            _first(doc, "index_url") or _first(source, "index_url", "official_index_url"),
            GALLERY_HOSTS,
        ),
        "declared_pages": _first(doc, "page_count", "pages", "total_pages"),
        "generated": _text(_first(doc, "generated_at_utc", "generated"), 40),
        "tier_definitions": {
            _text(k, 20): _text(v, 300) for k, v in list(tiers.items())[:12] if isinstance(k, str)
        },
    }
    items = _first(doc, "rows", "examples", "pages") or []
    return meta, [(raw, {}) for raw in items]


ADAPTERS = {
    "vispy2.upstream-gallery-corpus.v1": _provisional_corpus,
    # Full-gallery source audit of 2026-12-09 (classification-claude-cr producer).
    "classification-claude-cr.full-gallery-corpus.v1": _full_audit,
}
FULL_AUDIT_PREFIXES = ("vispy2.gallery-audit-corpus.v", "vispy2.full-gallery-audit")


def _adapter(schema: object):
    if schema in ADAPTERS:
        return ADAPTERS[schema]
    if isinstance(schema, str) and schema.startswith(FULL_AUDIT_PREFIXES):
        return _full_audit
    raise InventoryError(f"unsupported gallery audit schema {schema!r}; add an ingestion adapter")


def read_json(path: Path, limit: int = MAX_FILE_BYTES) -> tuple[dict, str]:
    if not path.is_file():
        raise InventoryError(f"{path.name} is not available yet")
    data = path.read_bytes()
    if len(data) > limit:
        raise InventoryError(f"{path.name} exceeds the {limit >> 20} MiB limit")
    try:
        value = json.loads(data)
    except json.JSONDecodeError as exc:
        raise InventoryError(f"{path.name} is not valid JSON: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise InventoryError(f"{path.name} is not a JSON object")
    return value, hashlib.sha256(data).hexdigest()


def normalize_audit(doc: dict, *, sha256: str | None = None, label: str = "") -> dict:
    """Normalized, deduplicated audit rows; nothing is dropped without a record."""
    meta, raw_rows = _adapter(doc.get("schema"))(doc)
    if not isinstance(raw_rows, list):
        raise InventoryError("audit rows are not a list")
    if len(raw_rows) > MAX_ROWS:
        raise InventoryError(f"audit lists {len(raw_rows)} rows; the limit is {MAX_ROWS}")
    rows: dict[str, dict] = {}
    problems = []
    for index, (raw, defaults) in enumerate(raw_rows):
        if not isinstance(raw, dict):
            problems.append(f"row {index} is not an object; skipped")
            continue
        try:
            row = _row(raw, defaults)
        except InventoryError as exc:
            problems.append(f"row {index}: {exc}; skipped")
            continue
        if row["id"] in rows:
            # Duplicate pages are one example; a conflicting duplicate is reported.
            kept = rows[row["id"]]
            same = kept["source_sha256"] == row["source_sha256"]
            problems.append(
                f"duplicate example id {row['id']} at row {index}: first row kept"
                + ("" if same else " (the duplicate names a different source hash)")
            )
            continue
        rows[row["id"]] = row
    declared = meta.get("declared_pages")
    if isinstance(declared, int) and declared != len(rows):
        problems.append(
            f"the audit declares {declared} pages but {len(rows)} unique rows were read"
        )
    return {
        "schema": INVENTORY_SCHEMA,
        "audit": {
            "schema": doc.get("schema"),
            "label": label,
            "sha256": sha256,
            **meta,
        },
        "rows": list(rows.values()),
        "problems": problems,
    }


# Evidence ------------------------------------------------------------------

_LOCATION = re.compile(r"^(?:axes|artist):[0-9:]+(?:[xy]:[a-z]+:)?\s*|^axes:\d+:\s*")
_ENTRY = re.compile(r"legend entry '[^']*'(?: does not name a plotted artist)?:?\s*")


def blockers(diagnostic: object) -> list[str]:
    """Short, deduplicated blocker labels from a native refusal diagnostic."""
    if not isinstance(diagnostic, str) or not diagnostic.strip():
        return []
    text = diagnostic.strip().splitlines()[0]
    text = re.sub(r"^[A-Za-z0-9_]+(?:Error|Unsupported|Exception):\s*", "", text)
    labels = []
    for clause in text.split("; "):
        clause = _LOCATION.sub("", clause.strip())
        if "does not name a plotted artist" in clause:
            clause = "legend: entry without a plotted artist"
        clause = _ENTRY.sub("", clause)
        clause = re.sub(r"\s*\(including invisible artists\)", "", clause).strip(" :;")
        if clause:
            labels.append(clause[:90])
    return list(dict.fromkeys(labels))


def _figure_outcome(figure: dict) -> str:
    status = (figure.get("automated") or {}).get("status", "")
    if status == "passed":
        return "native"
    if status in ("unsupported", "dependency_missing"):
        return "unsupported"
    if status == "not_run":
        return "not_run"
    return "failed"


def _accounted(record: dict | None, figure_rows: int) -> tuple[int | None, str]:
    """Total output figures, only when the runner accounted for every figure."""
    if not record:
        return None, "the runner recorded no per-example result; the figure count is unknown"
    reference = (record.get("backends") or {}).get("matplotlib") or {}
    if reference.get("status") != "completed" or reference.get("timed_out"):
        return None, "the reference run did not complete; the figure count is unknown"
    captured, registered = reference.get("figures_captured"), reference.get("figures_registered")
    if not isinstance(registered, int) or captured != registered:
        return None, "the reference run did not capture every registered figure"
    if registered != figure_rows:
        return None, f"the runner registered {registered} figures but {figure_rows} were recorded"
    return registered, "every figure the reference script created was captured"


def evidence_from_upstream(upstream) -> dict:
    """Per-example run evidence from a loaded ``UpstreamReview`` (originals only)."""
    snapshot = upstream.snapshot([])
    runs = {}
    for figure in snapshot["figures"]:
        key = (figure["run"], figure["example_id"])
        runs.setdefault(key, []).append(figure)
    evidence: dict[str, list] = {}
    for (run, example_id), figures in runs.items():
        figures.sort(key=lambda f: f["figure_index"])
        info = snapshot["runs"][run] if run < len(snapshot["runs"]) else {}
        evidence.setdefault(example_id, []).append(
            {
                "run": run,
                "candidate_id": info.get("candidate_id"),
                "source_sha256": figures[0]["example"].get("source_sha256"),
                "page_url": _https(figures[0]["example"].get("page_url"), GALLERY_HOSTS),
                "runner": upstream.example_runs.get((run, example_id)),
                "figures": [
                    {
                        "key": f["key"],
                        "index": f["figure_index"],
                        "outcome": _figure_outcome(f),
                        "approvable": bool(f.get("approvable")),
                        "verdict": f["feedback"]["verdict"],
                        "stale": bool(f["feedback"].get("stale")),
                        "diagnostic": _text(f["native"].get("diagnostic")),
                        "analysis": bool((f.get("analysis") or {}).get("url")),
                    }
                    for f in figures
                ],
            }
        )
    return evidence


def _rendering(row: dict, runs: list[dict]) -> dict:
    sha = row["source_sha256"]
    matching = [r for r in runs if sha and r["source_sha256"] == sha]
    other = [r for r in runs if r not in matching]
    note = []
    if other:
        hashes = sorted({str(r["source_sha256"])[:12] for r in other})
        note.append(
            "Run evidence for other source bytes (sha256 "
            + ", ".join(hashes)
            + ") is not carried"
            + ("" if sha else " because the audit records no source hash")
            + "."
        )
    if not matching:
        return {
            "status": "NOT_RUN",
            "native_figures": None,
            "measured_figures": 0,
            "total_figures": None,
            "count_note": "not run in the served evidence",
            "figures": [],
            "blockers": [],
            "run": None,
            "notes": note,
        }
    chosen = max(matching, key=lambda r: r["run"])
    if len(matching) > 1:
        outcomes = {tuple(f["outcome"] for f in r["figures"]) for r in matching}
        note.append(
            f"{len(matching)} served runs match this source; the latest (run {chosen['run']}) is used"
            + (" and the runs disagree." if len(outcomes) > 1 else ".")
        )
    figures = chosen["figures"]
    total, count_note = _accounted(chosen["runner"], len(figures))
    native = sum(f["outcome"] == "native" for f in figures)
    if not figures:
        status = "FAILED" if chosen["runner"] else "NOT_RUN"
    elif native == len(figures):
        status = "FULL" if total is not None else "PARTIAL"
        if total is None:
            note.append("All recorded figures render natively, but " + count_note + ".")
    elif native:
        status = "PARTIAL"
    elif any(f["outcome"] == "failed" for f in figures):
        status = "FAILED"
    elif all(f["outcome"] == "not_run" for f in figures):
        status = "NOT_RUN"
    else:
        status = "UNSUPPORTED"
    return {
        "status": status,
        "native_figures": native,
        "measured_figures": len(figures),
        "total_figures": total,
        "count_note": count_note,
        "figures": [
            {k: f[k] for k in ("key", "index", "outcome", "verdict", "approvable", "analysis")}
            for f in figures
        ],
        "blockers": list(
            dict.fromkeys(
                b for f in figures if f["outcome"] != "native" for b in blockers(f["diagnostic"])
            )
        )[:MAX_LIST],
        "run": chosen["run"],
        "candidate_id": chosen["candidate_id"],
        "notes": note,
    }


def _review(rendering: dict) -> dict:
    """Example-level verdict: worst current verdict over its natively rendered figures."""
    verdicts = [f["verdict"] for f in rendering["figures"] if f["outcome"] == "native"]
    counts = {name: verdicts.count(name) for name in REVIEW if name != "none"}
    if not verdicts:
        status = "none"
    else:
        status = next(
            name for name in ("reject", "issue", "pending", "defer", "approve") if counts[name]
        )
    return {"status": status, "counts": counts}


def project(inventory: dict | None, evidence: dict[str, list]) -> dict:
    """Join audit rows with run evidence and verdicts; compute reconciled summaries."""
    if inventory is None:
        rows = []
    else:
        rows = [dict(row) for row in inventory["rows"]]
    known = {row["id"] for row in rows}
    # Served evidence for an example the audit does not list stays visible.
    for example_id in sorted(set(evidence) - known):
        rows.append(
            {
                "id": example_id,
                "title": example_id.split("/")[-1],
                "section": example_id.split("/")[0],
                "family": SECTION_FAMILY.get(example_id.split("/")[0], "Other"),
                "family_basis": "gallery section",
                "tags": [],
                "eligibility": "uncertain",
                "eligibility_reason": "served run evidence exists, but the audit has no row for "
                "this example"
                if inventory
                else "no gallery audit is configured",
                "complexity": None,
                "confidence": None,
                "static_tier": None,
                "static_missing": [],
                "estimated_figures": None,
                "estimated_figures_lower_bound": False,
                "source_revision": None,
                "page_url": evidence[example_id][0].get("page_url"),
                "source_url": None,
                "source_path": None,
                "source_sha256": evidence[example_id][0]["source_sha256"],
                "dependencies": [],
                "audit_observed": None,
                "unlisted": True,
            }
        )
    for row in rows:
        row["rendering"] = _rendering(row, evidence.get(row["id"], []))
        row["review"] = _review(row["rendering"])
    # Planning order: eligible first, measured outcomes before unrun, then by id.
    rows.sort(
        key=lambda r: (
            ELIGIBILITY.index(r["eligibility"]),
            RENDERING.index(r["rendering"]["status"]),
            r["id"],
        )
    )
    return {"rows": rows, "summary": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    eligibility = {name: 0 for name in ELIGIBILITY}
    for row in rows:
        eligibility[row["eligibility"]] += 1
    eligible = [row for row in rows if row["eligibility"] == "plotting"]
    rendering = {name: 0 for name in RENDERING}
    review = {name: 0 for name in REVIEW}
    for row in eligible:
        rendering[row["rendering"]["status"]] += 1
        review[row["review"]["status"]] += 1
    figures = {"measured": 0, "native": 0, "approved": 0, "pending": 0}
    unknown_counts = 0
    for row in eligible:
        r = row["rendering"]
        figures["measured"] += r["measured_figures"]
        figures["native"] += r["native_figures"] or 0
        figures["approved"] += sum(
            f["verdict"] == "approve" for f in r["figures"] if f["outcome"] == "native"
        )
        figures["pending"] += sum(
            f["verdict"] == "pending" and f["approvable"] for f in r["figures"]
        )
        unknown_counts += r["measured_figures"] > 0 and r["total_figures"] is None
    families: dict[str, dict] = {}
    for row in rows:
        family = families.setdefault(
            row["family"],
            {"eligible": 0, "mixed": 0, "uncertain": 0, "excluded": 0}
            | {name: 0 for name in RENDERING},
        )
        family["eligible" if row["eligibility"] == "plotting" else row["eligibility"]] += 1
        if row["eligibility"] == "plotting":
            family[row["rendering"]["status"]] += 1
    blocked: dict[str, int] = {}
    co_blocked = 0
    for row in eligible:
        labels = row["rendering"]["blockers"]
        co_blocked += len(labels) > 1
        for label in labels:
            blocked[label] = blocked.get(label, 0) + 1
    ranked = sorted(blocked.items(), key=lambda item: (-item[1], item[0]))
    tiers: dict[str, int] = {}
    for row in eligible:
        tier = row["static_tier"] or "not assessed"
        tiers[tier] = tiers.get(tier, 0) + 1
    every = {name: 0 for name in RENDERING}
    for row in rows:
        every[row["rendering"]["status"]] += 1
    return {
        "examples": len(rows),
        "rendering_all_rows": every,
        "eligibility": eligibility,
        "eligible": len(eligible),
        "rendering": rendering,
        "assessed": len(eligible) - rendering["NOT_RUN"],
        "review": review,
        "figures": figures,
        "examples_with_unknown_figure_count": unknown_counts,
        "families": dict(sorted(families.items())),
        "blockers": [{"label": label, "examples": count} for label, count in ranked[:25]],
        "blocked_examples": sum(1 for row in eligible if row["rendering"]["blockers"]),
        "co_blocked_examples": co_blocked,
        "static_tiers": dict(sorted(tiers.items())),
    }


# Changes report ------------------------------------------------------------


def changes_report(path: Path | None) -> dict:
    """Bounded projection of the integration owner's changes report, or why it is pending."""
    if path is None:
        return {
            "schema": REPORT_SCHEMA,
            "status": "pending",
            "reason": "no changes report is configured",
        }
    try:
        doc, sha = read_json(path)
    except InventoryError as exc:
        return {"schema": REPORT_SCHEMA, "status": "pending", "reason": str(exc)}
    markdown = None
    md_path = path.with_suffix(".md")
    if md_path.is_file() and md_path.stat().st_size <= MAX_REPORT_MD_BYTES:
        markdown = md_path.read_text(errors="replace")
    changes = _first(doc, "changes", "rows", "entries") or []
    return {
        "schema": REPORT_SCHEMA,
        "status": "available",
        "source_schema": _text(doc.get("schema"), 80),
        "sha256": sha,
        "title": _text(_first(doc, "title"), 200) or "Changes report",
        "state": _text(_first(doc, "status", "state", "label"), 80),
        "updated": _text(_first(doc, "updated", "generated", "date", "timestamp"), 80),
        "overview": _text(_first(doc, "overview", "summary"), 4000),
        "changes": [
            {
                key: _text(value, 1200)
                for key, value in list(item.items())[:20]
                if isinstance(key, str) and len(key) <= 60
            }
            for item in (changes if isinstance(changes, list) else [])[:300]
            if isinstance(item, dict)
        ],
        "markdown": markdown,
        "markdown_truncated": md_path.is_file() and markdown is None,
    }


class GalleryInventory:
    """The configured audit, re-read when its file changes (bounded, validated)."""

    def __init__(self, audit_path: Path | None, report_path: Path | None) -> None:
        self.audit_path = audit_path.resolve() if audit_path else None
        self.report_path = report_path.resolve() if report_path else None
        self._cache: tuple[tuple, dict] | None = None

    def audit(self) -> tuple[dict | None, str | None]:
        if self.audit_path is None:
            return None, "no gallery audit is configured on this server"
        try:
            info = self.audit_path.stat()
        except OSError:
            return None, f"{self.audit_path.name} is not available yet"
        key = (info.st_size, info.st_mtime_ns)
        if self._cache is None or self._cache[0] != key:
            try:
                doc, sha = read_json(self.audit_path)
                self._cache = (key, normalize_audit(doc, sha256=sha, label=self.audit_path.name))
            except InventoryError as exc:
                return None, str(exc)
        return self._cache[1], None

    def report(self) -> dict:
        return changes_report(self.report_path)

    def view(self, upstream) -> dict:
        inventory, reason = self.audit()
        evidence = evidence_from_upstream(upstream) if upstream is not None else {}
        projected = project(inventory, evidence)
        return {
            "schema": INVENTORY_SCHEMA,
            "status": "available" if inventory else "pending",
            "reason": reason,
            "audit": inventory["audit"] if inventory else None,
            "problems": inventory["problems"] if inventory else [],
            "evidence": {
                "ready_sha256": getattr(upstream, "ready_sha256", None),
                "runs": [
                    {k: run.get(k) for k in ("index", "candidate_id", "run_sha256")}
                    | {
                        "matplotlib_source_revision": (run.get("provenance") or {}).get(
                            "matplotlib_source_revision"
                        )
                    }
                    for run in (upstream.runs if upstream is not None else [])
                ],
            },
            **projected,
        }
