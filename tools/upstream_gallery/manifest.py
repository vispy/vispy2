"""Shared manifest schema (interface.json v1), digests and containment checks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

CORPUS_SCHEMA = "vispy2.upstream-gallery-corpus.v1"
RUN_SCHEMA = "vispy2.upstream-gallery-run.v1"
CORPUS_FIELDS = ("matplotlib_version", "source_revision", "corpus_digest", "examples")
EXAMPLE_FIELDS = (
    "id",
    "category",
    "source_url",
    "source_sha256",
    "source_file",
    "eligible",
    "exclusion_reason",
    "complexity_tier",
    "required_features",
    "dependencies",
)
RUN_FIELDS = ("candidate_id", "corpus_digest", "provenance", "figures")
FIGURE_FIELDS = (
    "id",
    "example_id",
    "figure_index",
    "source_changed",
    "expected_differences",
    "matplotlib",
    "datoviz",
)
BACKEND_FIELDS = ("status", "native_render_verified", "screenshot", "diagnostic", "log")
STATUS_VALUES = ("passed", "unsupported", "failed", "dependency_missing", "not_run")
KIND_VALUES = ("original_unchanged", "harness_fixture")
# Optional, additive fields (documented in docs/upstream-gallery.md).
NATIVE_CAPTURE_METHOD = "gsp_session_capture"
CPU_CAPTURE_METHODS = ("agg_savefig", "print_figure", "agg_buffer")


class ManifestError(ValueError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical_digest(value: object) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def contained(root: Path, relative: str) -> Path:
    """Resolve a manifest-relative POSIX path, refusing anything outside ``root``."""
    if not isinstance(relative, str) or not relative:
        raise ManifestError(f"artifact path must be a non-empty string: {relative!r}")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or "\\" in relative or relative.startswith("~"):
        raise ManifestError(f"artifact path escapes its root: {relative!r}")
    base = root.resolve()
    target = (base / pure).resolve()
    if target != base and base not in target.parents:
        raise ManifestError(f"artifact path escapes its root: {relative!r}")
    return target


def _require(record: dict[str, Any], fields: tuple[str, ...], where: str) -> None:
    missing = [f for f in fields if f not in record]
    if missing:
        raise ManifestError(f"{where}: missing required fields {missing}")


def validate_corpus(corpus: dict[str, Any], root: Path, *, check_sources: bool = True) -> None:
    if corpus.get("schema") != CORPUS_SCHEMA:
        raise ManifestError("corpus schema mismatch")
    _require(corpus, CORPUS_FIELDS, "corpus")
    seen = set()
    for example in corpus["examples"]:
        _require(example, EXAMPLE_FIELDS, f"example {example.get('id')}")
        if example["id"] in seen:
            raise ManifestError(f"duplicate example id {example['id']}")
        seen.add(example["id"])
        if example["eligible"] == (example["exclusion_reason"] is not None):
            raise ManifestError(f"{example['id']}: eligibility/exclusion_reason disagree")
        if check_sources and example["source_file"] is not None:
            path = contained(root, example["source_file"])
            if sha256_file(path) != example["source_sha256"]:
                raise ManifestError(f"{example['id']}: retained source bytes drifted")


def validate_run(run: dict[str, Any], root: Path, *, check_files: bool = True) -> None:
    """Validate a run manifest, its artifact containment and native-evidence rules."""
    if run.get("schema") != RUN_SCHEMA:
        raise ManifestError("run schema mismatch")
    _require(run, RUN_FIELDS, "run")
    ids = set()
    for figure in run["figures"]:
        where = f"figure {figure.get('id')}"
        _require(figure, FIGURE_FIELDS, where)
        if figure["id"] in ids:
            raise ManifestError(f"duplicate figure id {figure['id']}")
        ids.add(figure["id"])
        if figure.get("kind", "original_unchanged") not in KIND_VALUES:
            raise ManifestError(f"{where}: unknown kind {figure.get('kind')!r}")
        for backend in ("matplotlib", "datoviz"):
            record = figure[backend]
            _require(record, BACKEND_FIELDS, f"{where}.{backend}")
            if record["status"] not in STATUS_VALUES:
                raise ManifestError(f"{where}.{backend}: bad status {record['status']!r}")
            if record["status"] == "passed" and record["screenshot"] is None:
                raise ManifestError(f"{where}.{backend}: passed without a screenshot")
            for key in ("screenshot", "log", "analysis"):
                if record.get(key) is not None:
                    path = contained(root, record[key])
                    if check_files and not path.is_file():
                        raise ManifestError(f"{where}.{backend}: missing {key} {record[key]}")
        native = figure["datoviz"]
        if native["native_render_verified"] or native["status"] == "passed":
            method = native.get("capture_method")
            if method != NATIVE_CAPTURE_METHOD:
                raise ManifestError(
                    f"{where}: native pass/verification requires {NATIVE_CAPTURE_METHOD}, "
                    f"got {method!r} (CPU/savefig output is never native evidence)"
                )
            if native["status"] == "passed" and not native["native_render_verified"]:
                raise ManifestError(f"{where}: native pass without verified native render")
            if native["screenshot"] is None:
                raise ManifestError(f"{where}: native pass without a native screenshot")
        if figure["matplotlib"]["native_render_verified"]:
            raise ManifestError(f"{where}: the Agg reference cannot claim native rendering")
