"""Upstream Matplotlib gallery figures in the review dashboard.

The corpus runner (``tools/upstream_gallery``) writes a frozen ``pilot-ready.json``
naming corpus and run manifests (``vispy2.upstream-gallery-*.v1``). This module
reads that interface without changing it and exposes one review item per output
figure, grouped by upstream example, coverage kind and complexity.

Coverage kinds stay distinct: unchanged original scripts, curated adaptations
and harness fixtures are separate sections, and a figure is never shown as more
original than its least original classification. Automated status (runner
outcome, media hashes) and the human verdict are separate. Verdicts are bound
to an exact figure fingerprint; a verdict for other inputs is kept as history
and shown as stale, never applied to the new identity. The one exception is a
screenshot verdict whose content identity (source bytes, per-backend status and
screenshot hashes) is byte-identical to what was reviewed under an earlier
candidate: it is carried, explicitly marked as such, and never enters the queue.

Feedback is stored in its own file next to the legacy dashboard feedback, so
the legacy file is never rewritten by upstream assessments.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import uuid

FEEDBACK_SCHEMA = "vispy2.upstream-review-feedback.v1"
READY_SCHEMA = "vispy2.upstream-gallery-pilot-ready.v1"
RUN_SCHEMA = "vispy2.upstream-gallery-run.v1"
CORPUS_SCHEMA = "vispy2.upstream-gallery-corpus.v1"
ANALYSIS_SCHEMA = "vispy2.figure-analysis-bundle.v1"
VERDICTS = ("pending", "approve", "issue", "reject", "defer")
LAUNCH_MODES = ("reference", "native", "both")
BATCH_SIZE = 5
MEDIA_PREFIX = "upstream"

# Least original first: a disagreement between the run and the figure keeps the
# least original classification.
SECTIONS = {
    "harness_fixture": ("fixture", "Harness fixtures (not upstream coverage)"),
    "edited_demonstration": ("edited", "Edited demonstrations"),
    "styled_native_adaptation": ("adaptation", "Curated native adaptations"),
    "original_unchanged": ("original", "Original unchanged scripts"),
}
ORIGINALITY = list(SECTIONS)

CRITERIA = [
    "Every plotted element of the reference is present natively (lines, markers, bars, "
    "error bars, spans, text, legend entries).",
    "Data positions, extents, orientation and stacking order match the reference.",
    "Colours, categories and series stay distinguishable and correspond to the reference.",
    "Titles, axis labels, tick labels and legend text are present, legible and unclipped.",
    "Nothing overlaps, is cut off at the figure edge, or is drawn outside its axes.",
    "Differences listed under Known differences (theme, fonts, tick placement) are acceptable; "
    "pixel identity is not required.",
]
VERDICT_HELP = {
    "approve": "The VisPy2 screenshot is functionally equivalent to the Matplotlib screenshot. "
    "This judges the screenshots only; it is not interactive acceptance.",
    "issue": "Native output works but has a defect to fix.",
    "reject": "Native output is wrong or misleading, or the classification is wrong.",
    "defer": "Postpone this figure.",
    "pending": "Clear the verdict.",
}


class UpstreamError(ValueError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def content_fingerprint(key: str, kind: str, figure: dict, example_sha: str | None) -> str:
    """What a screenshot reviewer actually saw: source bytes, statuses and image hashes."""
    return fingerprint(
        {
            "key": key,
            "kind": kind,
            "source_sha256": figure.get("source_sha256") or example_sha,
            "backends": {
                name: {
                    "status": (figure.get(name) or {}).get("status"),
                    "screenshot_sha256": (figure.get(name) or {}).get("screenshot_sha256"),
                }
                for name in ("matplotlib", "datoviz")
            },
        }
    )


def fingerprint(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def contained(root: Path, relative: object) -> Path:
    """Resolve a manifest-relative POSIX path that must stay inside ``root``."""
    if not isinstance(relative, str) or not relative or "\\" in relative or "\0" in relative:
        raise UpstreamError("artifact path must be a relative POSIX path")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or relative.startswith("~"):
        raise UpstreamError("artifact path escapes its root")
    base = root.resolve()
    target = (base / pure).resolve()
    if base not in target.parents:
        raise UpstreamError("artifact path escapes its root")
    return target


def atomic_json(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def _classify(run_kind: str | None, figure: dict) -> tuple[str, list[str]]:
    """Least original of the run and figure kinds, with any disagreement noted."""
    kinds = [k for k in (run_kind, figure.get("kind")) if k]
    notes = []
    unknown = [k for k in kinds if k not in SECTIONS]
    if unknown:
        return unknown[0], [f"Unrecognised coverage kind {unknown[0]!r}; shown separately."]
    kind = min(kinds, key=ORIGINALITY.index) if kinds else "original_unchanged"
    if len(set(kinds)) > 1:
        notes.append(
            f"Run kind {run_kind!r} and figure kind {figure.get('kind')!r} disagree; "
            f"classified as the less original {kind!r}."
        )
    if kind == "original_unchanged" and figure.get("source_changed"):
        kind = "edited_demonstration"
        notes.append("The figure records a changed source, so it is not an unchanged original.")
    return kind, notes


def _section(kind: str) -> tuple[str, str]:
    return SECTIONS.get(kind, (f"other-{kind}", f"Other coverage: {kind}"))


class LaunchUnavailable(RuntimeError):
    pass


class PeerLauncher:
    """Adapter over the runner's allowlisted registry (``upstream_gallery.launch``).

    Only manifest identifiers reach the registry, which re-verifies source bytes
    and the harness, and refuses launches whose backend status is not passed.
    """

    def __init__(self, ready_path: Path) -> None:
        try:
            from .upstream_gallery import launch as module
        except ImportError:
            try:
                from upstream_gallery import launch as module
            except ImportError as exc:
                raise LaunchUnavailable(
                    "the corpus runner's launch registry is not part of this checkout"
                ) from exc
        self.module = module
        try:
            self.registry = module.LaunchRegistry.load(ready_path)
        except Exception as exc:  # A manifest mismatch disables launches, not the page.
            raise LaunchUnavailable(f"launch registry refused the frozen manifests: {exc}") from exc

    def plan(self, example_id: str, figure_id: str, mode: str) -> list:
        try:
            return self.registry.plan(example_id, figure_id, mode)
        except self.module.LaunchRefused as exc:
            raise UpstreamError(str(exc)) from exc

    def start(self, plan):
        launched = self.module.start(plan)
        return launched.process, launched.log, launched

    def stop(self, handle, keep_log: Path | None) -> None:
        self.module.stop(handle, keep_log=keep_log)


class UpstreamReview:
    """Frozen upstream run figures, media allowlist and candidate-bound feedback."""

    def __init__(self, ready_path: Path, state_dir: Path, *, launcher_factory=PeerLauncher):
        self.ready_path = ready_path.resolve()
        self.ready_sha256 = sha256_file(self.ready_path)
        ready = json.loads(self.ready_path.read_text())
        if ready.get("schema") != READY_SCHEMA:
            raise UpstreamError("unsupported upstream pilot-ready manifest")
        if ready.get("status") != "ready":
            raise UpstreamError("the upstream pilot is not marked ready")
        self.ready = ready
        self.runs: list[dict] = []
        self.figures: dict[str, dict] = {}
        self.media: dict[str, tuple[Path, str | None]] = {}
        self.hash_cache: dict[str, tuple[tuple, str]] = {}
        # Per-example runner records (figures registered/captured), metadata only.
        self.example_runs: dict[tuple[int, str], dict] = {}
        for index, item in enumerate(ready.get("runs", [])):
            self._load_run(index, item)
        # Earlier runs are kept only to recognise byte-identical screenshot content
        # reviewed under another candidate; they are never shown, served or launched.
        self.superseded: dict[str, dict[str, str]] = {}
        for index, item in enumerate(ready.get("superseded_runs", [])):
            self._load_superseded(index, item)
        if not self.figures:
            raise UpstreamError("the upstream pilot lists no figures")
        # Rendering analysis and source views are metadata: they are attached after
        # every figure fingerprint is fixed and never change a review identity.
        self._attach_analysis(ready.get("analysis"))
        # Only unchanged originals are offered for review; fixtures and any other
        # coverage kind stay classified internally but are never shown or served.
        self.public = {key for key, f in self.figures.items() if f["section"] == "original"}
        allowed = set()
        for key in self.public:
            figure = self.figures[key]
            urls = (
                [figure["source"]]
                + [
                    figure["backends"][b][field]
                    for b in ("matplotlib", "datoviz")
                    for field in ("image_url", "log_url")
                ]
                + [figure["analysis"].get("url"), figure["backends"]["datoviz"]["analysis_url"]]
                + [
                    figure["sources"].get(name)
                    for name in ("original_url", "standalone_url", "diff_url")
                ]
            )
            allowed.update(url[len("/media/") :] for url in urls if url)
        self.media = {k: v for k, v in self.media.items() if k in allowed}
        self.feedback_path = state_dir / "upstream-feedback.json"
        if self.feedback_path.exists():
            self.feedback = json.loads(self.feedback_path.read_text())
            if self.feedback.get("schema") != FEEDBACK_SCHEMA:
                raise UpstreamError(
                    "unsupported upstream feedback file; preserve it and select another state directory"
                )
        else:
            self.feedback = {"schema": FEEDBACK_SCHEMA, "figures": {}}
        self.launcher = None
        self.launch_reason = ""
        try:
            self.launcher = launcher_factory(self.ready_path)
        except LaunchUnavailable as exc:
            self.launch_reason = str(exc)

    # Loading -----------------------------------------------------------------

    @staticmethod
    def _manifests(label: str, item: dict) -> tuple[Path, Path, dict, dict]:
        corpus_root = Path(str(item.get("corpus_root", ""))).resolve()
        run_root = Path(str(item.get("run_root", ""))).resolve()
        corpus_path, run_path = corpus_root / "corpus.json", run_root / "run.json"
        if not corpus_path.is_file() or not run_path.is_file():
            raise UpstreamError(f"{label}: corpus or run manifest is missing")
        if sha256_file(corpus_path) != item.get("corpus_sha256"):
            raise UpstreamError(f"{label}: corpus manifest differs from pilot-ready.json")
        if sha256_file(run_path) != item.get("run_sha256"):
            raise UpstreamError(f"{label}: run manifest differs from pilot-ready.json")
        corpus = json.loads(corpus_path.read_text())
        run = json.loads(run_path.read_text())
        if corpus.get("schema") != CORPUS_SCHEMA or run.get("schema") != RUN_SCHEMA:
            raise UpstreamError(f"{label}: unsupported corpus or run schema")
        if run.get("corpus_digest") != corpus.get("corpus_digest"):
            raise UpstreamError(f"{label}: run and corpus digests differ")
        return corpus_root, run_root, corpus, run

    def _load_superseded(self, index: int, item: dict) -> None:
        _, _, corpus, run = self._manifests(f"superseded run {index}", item)
        examples = {example["id"]: example for example in corpus.get("examples", [])}
        contents = {}
        for figure in run.get("figures", []):
            example = examples.get(figure.get("example_id")) or {}
            kind, _ = _classify(item.get("kind"), figure)
            key = f"{_section(kind)[0]}:{figure['id']}"
            contents[key] = content_fingerprint(key, kind, figure, example.get("source_sha256"))
        self.superseded[str(item.get("run_sha256"))] = contents

    def _load_run(self, index: int, item: dict) -> None:
        corpus_root, run_root, corpus, run = self._manifests(f"run {index}", item)
        examples = {example["id"]: example for example in corpus.get("examples", [])}
        provenance = run.get("provenance", {})
        runtime = provenance.get("runtime", {})
        run_info = {
            "index": index,
            "kind": item.get("kind"),
            "candidate_id": run.get("candidate_id"),
            "corpus_digest": run.get("corpus_digest"),
            "run_sha256": item.get("run_sha256"),
            "corpus_sha256": item.get("corpus_sha256"),
            "provenance": {
                key: provenance.get(key)
                for key in (
                    "candidate_label",
                    "candidate_source",
                    "vispy2_revision",
                    "gsp_revision",
                    "matplotlib_source_revision",
                    "harness_sha256",
                    "harness_policy",
                    "reference_backend",
                    "native_capture",
                    "fallback_policy",
                )
            }
            | {
                "native_library_sha256": runtime.get("native_library", {}).get("sha256"),
                "packages": {
                    name: info.get("version") for name, info in runtime.get("packages", {}).items()
                },
                "platform": runtime.get("platform"),
            },
        }
        self.runs.append(run_info)
        for record in run.get("examples", []):
            if isinstance(record, dict) and isinstance(record.get("example_id"), str):
                self.example_runs[(index, record["example_id"])] = record
        per_example: dict[str, int] = {}
        for figure in run.get("figures", []):
            per_example[figure["example_id"]] = per_example.get(figure["example_id"], 0) + 1
        for order, figure in enumerate(run.get("figures", [])):
            example = examples.get(figure.get("example_id"))
            if example is None:
                raise UpstreamError(f"run {index}: figure {figure.get('id')} has no corpus example")
            kind, notes = _classify(item.get("kind"), figure)
            section, section_label = _section(kind)
            key = f"{section}:{figure['id']}"
            if key in self.figures:
                raise UpstreamError(f"duplicate upstream figure identity {key}")
            backends = {}
            for name in ("matplotlib", "datoviz"):
                record = figure.get(name) or {}
                backends[name] = self._backend(index, run_root, key, name, record)
            source = None
            if example.get("source_file"):
                source_path = contained(corpus_root, example["source_file"])
                if source_path.is_file():
                    source = self._register(
                        index,
                        "corpus",
                        corpus_root,
                        example["source_file"],
                        example.get("source_sha256"),
                    )
            audit = example.get("audit") or {}
            identity = {
                "key": key,
                "candidate_id": run.get("candidate_id"),
                "corpus_digest": run.get("corpus_digest"),
                "source_sha256": figure.get("source_sha256") or example.get("source_sha256"),
                "kind": kind,
                "harness_sha256": provenance.get("harness_sha256"),
                "runtime": runtime,
                "figure": {k: v for k, v in figure.items() if k not in ("comparison",)},
            }
            self.figures[key] = {
                "key": key,
                "id": figure["id"],
                "run": index,
                "order": order,
                "kind": kind,
                "section": section,
                "section_label": section_label,
                "classification_notes": notes,
                "example_id": figure["example_id"],
                "figure_index": figure.get("figure_index", 0),
                "figure_count": per_example[figure["example_id"]],
                "example": {
                    "category": example.get("category"),
                    "complexity_tier": example.get("complexity_tier"),
                    "required_features": example.get("required_features", []),
                    "dependencies": example.get("dependencies", []),
                    "code_lines": audit.get("code_lines"),
                    "page_url": example.get("page_url"),
                    "source_url": example.get("source_url"),
                    "source_sha256": example.get("source_sha256"),
                },
                "source_changed": bool(figure.get("source_changed")),
                "expected_differences": list(dict.fromkeys(figure.get("expected_differences", []))),
                "semantic_differences": figure.get("semantic_differences", []),
                "comparison": figure.get("comparison"),
                "backends": backends,
                "source": source,
                "fingerprint": fingerprint(identity),
                "content_fingerprint": content_fingerprint(
                    key, kind, figure, example.get("source_sha256")
                ),
            }

    def _attach_analysis(self, entry: dict | None) -> None:
        """Attach replay-verified (or capture-time) analysis and source views, if any."""
        manifest: dict = {}
        root = None
        if entry:
            root = Path(str(entry.get("root", ""))).resolve()
            path = root / "analysis.json"
            if not path.is_file() or sha256_file(path) != entry.get("sha256"):
                raise UpstreamError("figure analysis manifest differs from pilot-ready.json")
            manifest = json.loads(path.read_text())
            if manifest.get("schema") != ANALYSIS_SCHEMA:
                raise UpstreamError("unsupported figure analysis manifest")
        for figure in self.figures.values():
            figure["analysis"] = self._figure_analysis(figure, manifest, root)
            figure["sources"] = self._figure_sources(figure, manifest, root)

    def _figure_analysis(self, figure: dict, manifest: dict, root: Path | None) -> dict:
        run = self.runs[figure["run"]]
        native = figure["backends"]["datoviz"]
        if native.get("analysis_url"):
            # Observed in the same child process that made the saved native capture.
            return {
                "status": "measured" if native["status"] == "passed" else "partial",
                "observation": "capture",
                "reason": "observed while the saved screenshot was captured",
                "url": native["analysis_url"],
            }
        item = (manifest.get("figures") or {}).get(figure["id"])
        if root is None or item is None:
            return {
                "status": "absent",
                "observation": None,
                "reason": "no rendering analysis was recorded for this capture",
                "url": None,
            }
        relative = contained(root, item["file"])
        record = json.loads(relative.read_text())
        identity = record.get("identity") or {}
        if sha256_file(relative) != item.get("sha256") or (
            identity.get("run_sha256") != run["run_sha256"]
            or identity.get("candidate_id") != run["candidate_id"]
            or record.get("figure_id") != figure["id"]
        ):
            return {
                "status": "absent",
                "observation": None,
                "reason": "the analysis record does not belong to this capture",
                "url": None,
            }
        url = self._register(figure["run"], "analysis", root, item["file"], item["sha256"])
        return {
            "status": item["status"],
            "observation": "replay",
            "reason": item.get("status_reason", ""),
            "url": url,
        }

    def _figure_sources(self, figure: dict, manifest: dict, root: Path | None) -> dict:
        executed = {
            "identical_to_original": figure["section"] == "original",
            "policy": "The runner executes the original script bytes unchanged; its harness "
            "selects the backend before the script runs and treats pyplot.show() as a "
            "capture boundary.",
        }
        # Harness configuration, shown apart from the (empty) script diff.
        states = {b: figure["backends"][b].get("random_state") for b in ("matplotlib", "datoviz")}
        if any(states.values()):
            executed["random_state"] = {
                **(states["matplotlib"] or states["datoviz"]),
                "same_for_both_backends": states["matplotlib"] == states["datoviz"],
            }
        sources = {
            "original_url": figure["source"],
            "standalone_url": None,
            "diff_url": None,
            "executed": executed,
            "standalone": None,
        }
        item = (manifest.get("sources") or {}).get(figure["example_id"])
        if root is None or item is None:
            return sources
        base = f"sources/{figure['example_id'].replace('/', '__')}"
        original = item["original"]
        if original.get("sha256") != figure["example"].get("source_sha256"):
            return sources
        sources["original_url"] = self._register(
            figure["run"], "analysis", root, f"{base}/{original['file']}", original["sha256"]
        )
        sources["executed"] = {**executed, **(item.get("executed") or {})}
        if "random_state" in executed:
            sources["executed"]["random_state"] = executed["random_state"]
        sources["executed"]["identical_to_original"] = executed["identical_to_original"]
        standalone = item.get("standalone")
        if standalone:
            sources["standalone_url"] = self._register(
                figure["run"],
                "analysis",
                root,
                f"{base}/{standalone['file']}",
                standalone["sha256"],
            )
            sources["diff_url"] = self._register(
                figure["run"],
                "analysis",
                root,
                f"{base}/{standalone['diff_file']}",
                standalone["diff_sha256"],
            )
            check = (standalone.get("check") or {}).get("figures", {}).get(figure["id"])
            sources["standalone"] = {
                "backend": standalone.get("backend"),
                "inserted_before_line": standalone.get("inserted_before_line"),
                "note": standalone.get("note"),
                "check": check,
            }
        else:
            sources["standalone_unavailable"] = item.get("standalone_unavailable")
        return sources

    def _register(
        self, index: int, root_name: str, root: Path, relative: str, sha: str | None
    ) -> str:
        path = contained(root, relative)
        url = f"/media/{MEDIA_PREFIX}/{index}/{root_name}/{relative}"
        self.media[url[len("/media/") :]] = (path, sha)
        return url

    def _backend(self, index: int, run_root: Path, key: str, name: str, record: dict) -> dict:
        status = record.get("status", "not_run")
        screenshot = record.get("screenshot")
        sha = record.get("screenshot_sha256")
        image = None
        problems = []
        if screenshot:
            try:
                image = self._register(index, "run", run_root, screenshot, sha)
            except UpstreamError as exc:
                problems.append(str(exc))
            if not sha:
                problems.append("screenshot has no recorded sha256")
        log = None
        if record.get("log"):
            try:
                log = self._register(index, "run", run_root, record["log"], None)
            except UpstreamError as exc:
                problems.append(str(exc))
        analysis = None
        if record.get("analysis") and record.get("analysis_sha256"):
            try:
                analysis = self._register(
                    index, "run", run_root, record["analysis"], record["analysis_sha256"]
                )
            except UpstreamError as exc:
                problems.append(str(exc))
        if name == "datoviz" and status == "passed":
            if not record.get("native_render_verified"):
                problems.append("native pass without a verified native render")
            if record.get("capture_method") in (None, "agg_savefig"):
                problems.append("native pass without an adapter-native capture")
        if name == "matplotlib" and record.get("native_render_verified"):
            problems.append("the reference claims native rendering")
        if status == "passed" and not image:
            problems.append("passed without a screenshot")
        return {
            "status": status,
            "image_url": image,
            "image_sha256": sha,
            "log_url": log,
            "analysis_url": analysis,
            "diagnostic": record.get("diagnostic"),
            "capture_method": record.get("capture_method"),
            "native_render_verified": bool(record.get("native_render_verified")),
            "size": [record.get("image", {}).get("width"), record.get("image", {}).get("height")]
            if record.get("image")
            else None,
            "native_diagnostics": list(dict.fromkeys(record.get("native_diagnostics", []))),
            "random_state": record.get("random_state"),
            "problems": problems,
        }

    # Media -------------------------------------------------------------------

    def _valid(self, relative: str) -> bool:
        path, expected = self.media[relative]
        try:
            info = path.stat()
        except OSError:
            return False
        if not stat.S_ISREG(info.st_mode):
            return False
        if expected is None:
            return True
        key = (info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        cached = self.hash_cache.get(relative)
        if cached is None or cached[0] != key:
            self.hash_cache[relative] = (key, sha256_file(path))
        return self.hash_cache[relative][1] == expected

    def media_file(self, relative: str) -> Path:
        """Serve only manifest-listed files whose recorded hash still matches."""
        if relative not in self.media or not self._valid(relative):
            raise UpstreamError("upstream artifact is not listed or no longer matches its manifest")
        return self.media[relative][0]

    # Snapshot ----------------------------------------------------------------

    def _automated(self, figure: dict, valid: dict[str, bool]) -> dict:
        reference, native = figure["backends"]["matplotlib"], figure["backends"]["datoviz"]
        problems = reference["problems"] + native["problems"]
        if problems or not all(valid.values()):
            missing = [name for name, ok in valid.items() if not ok]
            text = "; ".join(problems + [f"{name} capture missing or changed" for name in missing])
            return {"status": "invalid", "label": "Evidence invalid", "summary": text}
        if reference["status"] != "passed":
            return {
                "status": "reference_" + reference["status"],
                "label": f"Reference {reference['status'].replace('_', ' ')}",
                "summary": reference["diagnostic"] or "The Matplotlib reference did not complete.",
            }
        status = native["status"]
        if status == "passed":
            return {
                "status": "passed",
                "label": "Native render captured",
                "summary": "Both captures completed; native screenshot from the adapter-native "
                "session; artifact hashes match. This is not a human verdict.",
            }
        labels = {
            "unsupported": "Native unsupported",
            "failed": "Native failed",
            "dependency_missing": "Dependency missing",
            "not_run": "Native not run",
        }
        return {
            "status": status,
            "label": labels.get(status, status),
            "summary": native["diagnostic"] or "No native output was produced.",
        }

    def _launch_state(self, figure: dict, remote_allowed: bool = True) -> dict:
        result = {}
        for mode, backends in (
            ("reference", ("matplotlib",)),
            ("native", ("datoviz",)),
            ("both", ("matplotlib", "datoviz")),
        ):
            reason = self.launch_reason
            if not reason:
                bad = [b for b in backends if figure["backends"][b]["status"] != "passed"]
                if bad:
                    reason = "; ".join(
                        f"{'native' if b == 'datoviz' else 'reference'} status is "
                        f"{figure['backends'][b]['status'].replace('_', ' ')}"
                        for b in bad
                    )
            result[mode] = {"allowed": not reason, "reason": reason}
        return result

    def snapshot(self, processes: list[dict]) -> dict:
        figures = []
        for figure in (self.figures[key] for key in self.public):
            valid = {
                name: (
                    figure["backends"][name]["image_url"] is None
                    and figure["backends"][name]["status"] != "passed"
                )
                or (
                    figure["backends"][name]["image_url"] is not None
                    and self._valid(figure["backends"][name]["image_url"][len("/media/") :])
                )
                for name in ("matplotlib", "datoviz")
            }
            automated = self._automated(figure, valid)
            saved = self.feedback["figures"].get(figure["key"], {})
            exact = saved.get("figure_fingerprint") == figure["fingerprint"]
            reviewed = saved.get("content_fingerprint") or self.superseded.get(
                str(saved.get("run_sha256")), {}
            ).get(figure["key"])
            carried = bool(saved) and not exact and reviewed == figure["content_fingerprint"]
            stale = bool(saved) and not exact and not carried
            item = {k: v for k, v in figure.items() if k != "backends"}
            item["reference"] = {
                **figure["backends"]["matplotlib"],
                "image_url": figure["backends"]["matplotlib"]["image_url"]
                if valid["matplotlib"]
                else None,
            }
            item["native"] = {
                **figure["backends"]["datoviz"],
                "image_url": figure["backends"]["datoviz"]["image_url"]
                if valid["datoviz"]
                else None,
            }
            item["automated"] = automated
            item["approvable"] = automated["status"] == "passed"
            item["feedback"] = {
                "verdict": "pending" if stale else saved.get("verdict", "pending"),
                "note": saved.get("note", "") if not stale else "",
                "stale": stale,
                "carried": carried,
                "recorded": {
                    key: saved.get(key)
                    for key in (
                        "verdict",
                        "timestamp",
                        "figure_fingerprint",
                        "candidate_id",
                        "note",
                    )
                }
                if saved
                else None,
                "history": saved.get("history", []),
            }
            item["launch"] = self._launch_state(figure)
            figures.append(item)
        figures.sort(key=self.order_key)
        # The review queue holds natively rendered figures without a current verdict;
        # unsupported originals stay in the coverage list, not the queue.
        queue = [
            f["key"] for f in figures if f["approvable"] and f["feedback"]["verdict"] == "pending"
        ]
        verdicts = {name: 0 for name in VERDICTS}
        for item in figures:
            verdicts[item["feedback"]["verdict"]] += 1
        counts = {
            "examples": len({f["example_id"] for f in figures}),
            "figures": len(figures),
            "native": sum(f["automated"]["status"] == "passed" for f in figures),
            "not_native": sum(f["automated"]["status"] != "passed" for f in figures),
            "awaiting_verdict": len(queue),
            "verdicts": verdicts,
        }
        return {
            "schema": "vispy2.upstream-review.v1",
            "ready_sha256": self.ready_sha256,
            "runs": self.runs,
            "figures": figures,
            "queue": queue,
            "batch": queue[:BATCH_SIZE],
            "batch_size": BATCH_SIZE,
            "counts": counts,
            "criteria": CRITERIA,
            "verdict_help": VERDICT_HELP,
            "launch_available": self.launcher is not None,
            "launch_reason": self.launch_reason,
            "processes": [p for p in processes if p.get("figure_key")],
        }

    @staticmethod
    def order_key(item: dict) -> tuple:
        """Simplest first: originals, then tier, code size, example and figure order."""
        section_order = {"original": 0, "adaptation": 1, "edited": 2, "fixture": 4}
        example = item["example"]
        return (
            section_order.get(item["section"], 3),
            example.get("complexity_tier") or 99,
            example.get("code_lines") or 10**6,
            item["example_id"],
            item["figure_index"],
        )

    # Feedback ----------------------------------------------------------------

    def save_feedback(self, data: dict) -> None:
        key, verdict, note = data.get("figure_key"), data.get("verdict"), data.get("note", "")
        if not isinstance(key, str) or key not in self.public:
            raise UpstreamError("unknown upstream figure")
        if verdict not in VERDICTS or not isinstance(note, str) or len(note) > 16000:
            raise UpstreamError("invalid verdict or note")
        figure = self.figures[key]
        if data.get("observed_figure") != figure["fingerprint"]:
            raise UpstreamError(
                "figure inputs changed or were not observed; refresh before saving this assessment"
            )
        if verdict == "approve":
            current = next(f for f in self.snapshot([])["figures"] if f["key"] == key)
            if not current["approvable"]:
                raise UpstreamError(
                    "approval needs a completed native render and matching captures; "
                    "record an issue, rejection or deferral instead"
                )
        previous = self.feedback["figures"].get(key, {})
        history = previous.get("history", [])
        if previous:
            history = history + [{k: v for k, v in previous.items() if k != "history"}]
        self.feedback["figures"][key] = {
            "verdict": verdict,
            "note": note,
            "timestamp": now(),
            "figure_fingerprint": figure["fingerprint"],
            "content_fingerprint": figure["content_fingerprint"],
            "candidate_id": self.runs[figure["run"]]["candidate_id"],
            "run_sha256": self.runs[figure["run"]]["run_sha256"],
            "history": history,
        }
        atomic_json(self.feedback_path, self.feedback)

    # Launch ------------------------------------------------------------------

    def plan(self, data: dict) -> list:
        key, mode = data.get("figure_key"), data.get("mode")
        if not isinstance(key, str) or key not in self.public:
            raise UpstreamError("unknown upstream figure")
        if mode not in LAUNCH_MODES:
            raise UpstreamError("unsupported launch mode")
        figure = self.figures[key]
        state = self._launch_state(figure)[mode]
        if not state["allowed"]:
            raise UpstreamError(f"launch unavailable: {state['reason']}")
        return self.launcher.plan(figure["example_id"], figure["id"], mode)


def freeze(ready_path: Path, output: Path) -> Path:
    """Copy a ready pilot's manifests and artifacts into an immutable review bundle.

    Hashes are checked against ``pilot-ready.json`` before and after the copy;
    the copy is made read-only and gets its own ``pilot-ready.json`` whose roots
    point inside it. The runner's interpreter path is left unchanged.
    """
    ready = json.loads(ready_path.read_text())
    if ready.get("schema") != READY_SCHEMA or ready.get("status") != "ready":
        raise UpstreamError("pilot is not ready")
    if output.exists():
        raise UpstreamError("freeze output already exists")
    staging = output.with_name(output.name + ".partial-" + uuid.uuid4().hex[:8])
    staging.mkdir(parents=True)
    runs = []
    for index, item in enumerate(ready["runs"]):
        corpus_root, run_root = Path(item["corpus_root"]), Path(item["run_root"])
        for root, name, key in (
            (corpus_root, "corpus.json", "corpus_sha256"),
            (run_root, "run.json", "run_sha256"),
        ):
            if sha256_file(root / name) != item[key]:
                raise UpstreamError(f"run {index}: {name} differs from pilot-ready.json")
        target = staging / f"run-{index}"
        shutil.copytree(corpus_root, target / "corpus", symlinks=False)
        shutil.copytree(run_root, target / "run", symlinks=False)
        runs.append(
            {
                **item,
                "corpus_root": str(output / f"run-{index}/corpus"),
                "run_root": str(output / f"run-{index}/run"),
            }
        )
    # Superseded runs only identify earlier reviewed content: manifests, no media.
    superseded = []
    for index, item in enumerate(ready.get("superseded_runs", [])):
        target = staging / f"superseded-{index}"
        for root, name, key, sub in (
            (Path(item["corpus_root"]), "corpus.json", "corpus_sha256", "corpus"),
            (Path(item["run_root"]), "run.json", "run_sha256", "run"),
        ):
            if sha256_file(root / name) != item[key]:
                raise UpstreamError(f"superseded run {index}: {name} differs")
            (target / sub).mkdir(parents=True)
            shutil.copyfile(root / name, target / sub / name)
        superseded.append(
            {
                **item,
                "corpus_root": str(output / f"superseded-{index}/corpus"),
                "run_root": str(output / f"superseded-{index}/run"),
            }
        )
    # Optional rendering analysis: copied whole after its manifest hash is checked.
    analysis = None
    if ready.get("analysis"):
        root = Path(ready["analysis"]["root"])
        if sha256_file(root / "analysis.json") != ready["analysis"]["sha256"]:
            raise UpstreamError("analysis.json differs from pilot-ready.json")
        shutil.copytree(root, staging / "analysis", symlinks=False)
        analysis = {**ready["analysis"], "root": str(output / "analysis")}
    frozen = {
        **ready,
        "analysis": analysis,
        "runs": runs,
        "superseded_runs": superseded,
        "frozen_from": {"path": str(ready_path), "sha256": sha256_file(ready_path)},
    }
    (staging / "pilot-ready.json").write_text(json.dumps(frozen, indent=1, sort_keys=True) + "\n")
    staging.rename(output)
    # Validate the frozen copy completely (hashes and media) before sealing it.
    UpstreamReview(output / "pilot-ready.json", output, launcher_factory=_no_launcher)
    for index, item in enumerate(runs):
        run = json.loads((Path(item["run_root"]) / "run.json").read_text())
        for figure in run["figures"]:
            for backend in ("matplotlib", "datoviz"):
                record = figure[backend]
                if record.get("screenshot"):
                    path = contained(Path(item["run_root"]), record["screenshot"])
                    if sha256_file(path) != record.get("screenshot_sha256"):
                        raise UpstreamError(f"{figure['id']} {backend}: screenshot hash mismatch")
    for path in sorted(output.rglob("*"), reverse=True):
        path.chmod(path.stat().st_mode & ~0o222)
    output.chmod(output.stat().st_mode & ~0o222)
    return output / "pilot-ready.json"


def _no_launcher(_path: Path):
    raise LaunchUnavailable("validation only")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("freeze", help="copy a ready pilot into an immutable bundle")
    command.add_argument("--ready", type=Path, required=True)
    command.add_argument("--output", type=Path, required=True)
    command = commands.add_parser("summary", help="print the figures a ready pilot exposes")
    command.add_argument("--ready", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "freeze":
        print(freeze(args.ready.resolve(), args.output.absolute()))
    else:
        review = UpstreamReview(args.ready, Path(os.devnull).parent, launcher_factory=_no_launcher)
        snapshot = review.snapshot([])
        for item in snapshot["figures"]:
            print(item["section"], item["key"], item["automated"]["status"])


if __name__ == "__main__":
    main()
