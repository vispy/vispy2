"""Private outreach storyboard review: an optional plan file plus its own feedback store.

The plan (``vispy2.outreach-plan.v1``) is campaign content supplied at server start
with ``--outreach-plan``; nothing campaign-specific lives in this module. The plan is
read once, validated and hash-bound. Its optional documents are served only by id,
contained in the plan's directory and hash-checked on every read.

Feedback is written to ``outreach-feedback.json`` in the review state directory. It
never touches gallery or design feedback. Every save names the revision it was edited
from; a save based on an older revision is refused (no silent overwrite). Writes are
atomic and leave memory unchanged when the disk write fails.

A vote here is a planning signal only: it never starts production, generates or buys
audio, or publishes anything.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading
from urllib.parse import urlsplit
import uuid

PLAN_SCHEMA = "vispy2.outreach-plan.v1"
FEEDBACK_SCHEMA = "vispy2.outreach-feedback.v1"
FEEDBACK_FILE = "outreach-feedback.json"
PLAN_LIMIT = 512 * 1024
DOCUMENT_LIMIT = 512 * 1024
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
SHOT_DECISIONS = ("keep", "change", "cut")
# Fixed meaning, not campaign content: the decision never authorizes anything.
DECISIONS = {
    "revise": "Revise",
    "ready_for_production_planning": "Ready for production planning",
    "hold": "Hold",
}
COMBINE = "combine"
TEXT_LIMITS = {"shot_comment": 1000, "combine": 2000, "change_one": 4000}
UNCONFIGURED = "no outreach plan is configured on this review server"


class OutreachError(ValueError):
    """Invalid plan or feedback; ``code`` lets the page tell the refusals apart."""

    def __init__(self, message: str, code: str = "invalid") -> None:
        super().__init__(message)
        self.code = code


class OutreachConflict(OutreachError):
    def __init__(self, message: str) -> None:
        super().__init__(message, "revision_conflict")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_json(path: Path, value: object) -> None:
    """Write, flush and fsync a sibling temporary file, then rename it into place."""
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


# --- plan validation -------------------------------------------------------------


def _fail(where: str, message: str) -> OutreachError:
    return OutreachError(f"outreach plan {where}: {message}", "invalid_plan")


def _text(value: object, where: str, limit: int = 2000, *, optional: bool = False) -> str:
    if value is None and optional:
        return ""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise _fail(where, f"expected non-empty text of at most {limit} characters")
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
        raise _fail(where, "control characters are not allowed")
    return value


def _ident(value: object, where: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise _fail(where, "expected a lowercase identifier (a-z, 0-9, _ or -)")
    return value


def safe_url(value: object, where: str) -> str:
    """Absolute https links only: no credentials, whitespace or other schemes."""
    if not isinstance(value, str) or len(value) > 500 or re.search(r"[\s<>\"'\\]", value):
        raise _fail(where, "expected an https URL")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc:
        raise _fail(where, "expected an https URL without credentials")
    return value


def _mapping(value: object, where: str, keys: dict[str, bool]) -> dict:
    """Require a JSON object with known keys (``True`` = required)."""
    if not isinstance(value, dict):
        raise _fail(where, "expected an object")
    unknown = set(value) - set(keys)
    if unknown:
        raise _fail(where, f"unknown fields {sorted(unknown)}")
    missing = [key for key, required in keys.items() if required and key not in value]
    if missing:
        raise _fail(where, f"missing fields {missing}")
    return value


def _list(value: object, where: str, low: int, high: int) -> list:
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise _fail(where, f"expected a list of {low} to {high} items")
    return value


def _unique(items: list[dict], where: str) -> None:
    seen = [item["id"] for item in items]
    if len(seen) != len(set(seen)):
        raise _fail(where, "identifiers must be unique")


def _texts(value: object, where: str, high: int = 20, limit: int = 600) -> list[str]:
    return [
        _text(item, f"{where}[{i}]", limit) for i, item in enumerate(_list(value, where, 1, high))
    ]


def _links(value: object, where: str) -> list[dict]:
    links = []
    for i, item in enumerate(_list(value, where, 0, 20)):
        here = f"{where}[{i}]"
        _mapping(item, here, {"label": True, "url": True})
        links.append(
            {
                "label": _text(item["label"], here + ".label", 200),
                "url": safe_url(item["url"], here),
            }
        )
    return links


def _options(value: object, where: str) -> list[dict]:
    options = []
    for i, item in enumerate(_list(value, where, 2, 6)):
        here = f"{where}[{i}]"
        _mapping(item, here, {"id": True, "label": True, "detail": False})
        options.append(
            {
                "id": _ident(item["id"], here + ".id"),
                "label": _text(item["label"], here + ".label", 160),
                "detail": _text(item.get("detail"), here + ".detail", 400, optional=True),
            }
        )
    _unique(options, where)
    return options


def validate_plan(raw: object, directory: Path) -> dict:
    """Return a normalized plan; raise ``OutreachError`` on any defect."""
    plan = _mapping(
        raw,
        "",
        {
            "schema": True,
            "campaign": True,
            "status": True,
            "stories": True,
            "shared_cut": True,
            "proof": True,
            "choices": True,
            "voice": True,
            "music": True,
            "sources": True,
            "release_facts": True,
            "steps": True,
            "documents": False,
        },
    )
    if plan["schema"] != PLAN_SCHEMA:
        raise _fail("schema", f"expected {PLAN_SCHEMA}")
    campaign = _mapping(
        plan["campaign"],
        "campaign",
        {
            "id": True,
            "title": True,
            "question": True,
            "label": True,
            "revision": True,
            "date": True,
        },
    )
    if not isinstance(campaign["revision"], int) or campaign["revision"] < 0:
        raise _fail("campaign.revision", "expected a non-negative integer")
    status = _mapping(
        plan["status"],
        "status",
        {
            "production_authorized": True,
            "publication_authorized": True,
            "verified_plot_fps": True,
            "verified_ratio": True,
            "public_install_verified": True,
            "voice_auditioned": True,
            "audio_generated": True,
            "footage_recorded": True,
        },
    )
    # The page is a storyboard review: a plan claiming measurements or authorizations
    # does not belong in this section and is refused rather than displayed.
    for key, value in status.items():
        if value not in (False, None):
            raise _fail(f"status.{key}", "must be false or null for a storyboard review")

    stories = []
    for i, item in enumerate(_list(plan["stories"], "stories", 1, 6)):
        here = f"stories[{i}]"
        _mapping(
            item,
            here,
            {
                "id": True,
                "letter": True,
                "title": True,
                "hook": True,
                "tradeoff": True,
                "sketch": True,
                "suggested_first_view": False,
                "dataset": True,
                "summary": True,
                "shots": True,
            },
        )
        if item["sketch"] not in ("rim", "section", "chirp"):
            raise _fail(here + ".sketch", "expected rim, section or chirp")
        shots = []
        for j, shot in enumerate(_list(item["shots"], here + ".shots", 1, 16)):
            where = f"{here}.shots[{j}]"
            _mapping(
                shot,
                where,
                {"id": True, "start": True, "end": True, "title": True, "shot": True,
                 "sound": False, "narration": True},
            )  # fmt: skip
            start, end = shot["start"], shot["end"]
            if not all(isinstance(t, (int, float)) and 0 <= t <= 600 for t in (start, end)) or (
                end <= start
            ):
                raise _fail(where, "expected 0 <= start < end <= 600 seconds")
            shots.append(
                {
                    "id": _ident(shot["id"], where + ".id"),
                    "start": start,
                    "end": end,
                    "title": _text(shot["title"], where + ".title", 80),
                    "shot": _text(shot["shot"], where + ".shot", 600),
                    "sound": _text(shot.get("sound"), where + ".sound", 300, optional=True),
                    "narration": _text(shot["narration"], where + ".narration", 300),
                }
            )
        _unique(shots, here + ".shots")
        if item.get("suggested_first_view", False) not in (True, False):
            raise _fail(here + ".suggested_first_view", "expected a boolean")
        stories.append(
            {
                "id": _ident(item["id"], here + ".id"),
                "letter": _text(item["letter"], here + ".letter", 2),
                "title": _text(item["title"], here + ".title", 80),
                "hook": _text(item["hook"], here + ".hook", 200),
                "tradeoff": _text(item["tradeoff"], here + ".tradeoff", 300),
                "summary": _text(item["summary"], here + ".summary", 600),
                "dataset": _text(item["dataset"], here + ".dataset", 200),
                "sketch": item["sketch"],
                "suggested_first_view": bool(item.get("suggested_first_view", False)),
                "shots": shots,
            }
        )
    _unique(stories, "stories")
    if COMBINE in {s["id"] for s in stories}:
        raise _fail("stories", f"'{COMBINE}' is reserved")
    if sum(s["suggested_first_view"] for s in stories) > 1:
        raise _fail("stories", "at most one suggested first view")

    cut = _mapping(
        plan["shared_cut"],
        "shared_cut",
        {"context": True, "added": True, "command": True, "rerun_label": True, "note": True},
    )
    shared_cut = {
        "context": _texts(cut["context"], "shared_cut.context", 6, 120),
        "added": _texts(cut["added"], "shared_cut.added", 2, 120),
        "command": _text(cut["command"], "shared_cut.command", 120),
        "rerun_label": _text(cut["rerun_label"], "shared_cut.rerun_label", 80),
        "note": _text(cut["note"], "shared_cut.note", 600),
    }
    if len(shared_cut["added"]) != 2:
        raise _fail("shared_cut.added", "the reveal adds exactly two lines")

    proof = _mapping(
        plan["proof"],
        "proof",
        {"dial_label": True, "dial_status": True, "dial_definition": True, "ratio_card": True,
         "rules": True, "fixed_rules": True},
    )  # fmt: skip
    ratio = _mapping(proof["ratio_card"], "proof.ratio_card", {"title": True, "rows": True})
    rows = []
    for i, row in enumerate(_list(ratio["rows"], "proof.ratio_card.rows", 1, 4)):
        where = f"proof.ratio_card.rows[{i}]"
        _mapping(row, where, {"label": True, "value": True})
        value = _text(row["value"], where + ".value", 40)
        # Pending cards carry no numbers: a measured value comes with a later plan.
        if re.search(r"\d", value):
            raise _fail(where + ".value", "a storyboard card shows no measured numbers")
        rows.append({"label": _text(row["label"], where + ".label", 80), "value": value})
    for key in ("dial_label", "dial_status"):
        if re.search(r"\d", proof[key]):
            raise _fail(f"proof.{key}", "a storyboard dial shows no measured numbers")
    rules = []
    for i, rule in enumerate(_list(proof["rules"], "proof.rules", 1, 12)):
        where = f"proof.rules[{i}]"
        _mapping(rule, where, {"title": True, "text": True})
        rules.append(
            {
                "title": _text(rule["title"], where + ".title", 80),
                "text": _text(rule["text"], where + ".text", 1200),
            }
        )
    proof_view = {
        "dial_label": _text(proof["dial_label"], "proof.dial_label", 40),
        "dial_status": _text(proof["dial_status"], "proof.dial_status", 60),
        "dial_definition": _text(proof["dial_definition"], "proof.dial_definition", 300),
        "ratio_card": {"title": _text(ratio["title"], "proof.ratio_card.title", 120), "rows": rows},
        "rules": rules,
        "fixed_rules": _texts(proof["fixed_rules"], "proof.fixed_rules", 8, 300),
    }

    choices = []
    for i, item in enumerate(_list(plan["choices"], "choices", 1, 10)):
        here = f"choices[{i}]"
        _mapping(item, here, {"id": True, "label": True, "options": True, "note": False})
        choices.append(
            {
                "id": _ident(item["id"], here + ".id"),
                "label": _text(item["label"], here + ".label", 80),
                "note": _text(item.get("note"), here + ".note", 300, optional=True),
                "options": _options(item["options"], here + ".options"),
            }
        )
    _unique(choices, "choices")
    if {c["id"] for c in choices} & {"story", "decision"}:
        raise _fail("choices", "'story' and 'decision' are fixed fields")

    voice = _mapping(
        plan["voice"],
        "voice",
        {"sample": True, "status": True, "candidates": True, "process": True, "disclosure": True},
    )
    candidates = []
    for i, item in enumerate(_list(voice["candidates"], "voice.candidates", 1, 6)):
        here = f"voice.candidates[{i}]"
        _mapping(item, here, {"name": True, "direction": True, "caveat": True, "links": True})
        candidates.append(
            {
                "name": _text(item["name"], here + ".name", 120),
                "direction": _text(item["direction"], here + ".direction", 300),
                "caveat": _text(item["caveat"], here + ".caveat", 400),
                "links": _links(item["links"], here + ".links"),
            }
        )
    music = _mapping(plan["music"], "music", {"summary": True, "notes": True, "links": True})
    sources = []
    for i, item in enumerate(_list(plan["sources"], "sources", 1, 10)):
        here = f"sources[{i}]"
        _mapping(item, here, {"name": True, "used_for": True, "credit": True, "links": True})
        sources.append(
            {
                "name": _text(item["name"], here + ".name", 160),
                "used_for": _text(item["used_for"], here + ".used_for", 200),
                "credit": _text(item["credit"], here + ".credit", 800),
                "links": _links(item["links"], here + ".links"),
            }
        )
    steps = []
    for i, item in enumerate(_list(plan["steps"], "steps", 1, 12)):
        here = f"steps[{i}]"
        _mapping(item, here, {"title": True, "text": True, "pass_when": True})
        steps.append(
            {
                "title": _text(item["title"], here + ".title", 120),
                "text": _text(item["text"], here + ".text", 1200),
                "pass_when": _text(item["pass_when"], here + ".pass_when", 400),
            }
        )
    documents = []
    for i, item in enumerate(_list(plan.get("documents", []), "documents", 0, 8)):
        here = f"documents[{i}]"
        _mapping(item, here, {"id": True, "label": True, "file": True, "sha256": True})
        name = _text(item["file"], here + ".file", 200)
        path = (directory / name).resolve()
        if not path.is_relative_to(directory.resolve()) or path.suffix not in (
            ".md",
            ".txt",
            ".json",
        ):
            raise _fail(here + ".file", "expected a .md, .txt or .json file beside the plan")
        if not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            raise _fail(here + ".sha256", "expected a sha256 hex digest")
        documents.append(
            {
                "id": _ident(item["id"], here + ".id"),
                "label": _text(item["label"], here + ".label", 120),
                "_path": path,
                "sha256": item["sha256"],
            }
        )
    _unique(documents, "documents")
    return {
        "campaign": {
            "id": _ident(campaign["id"], "campaign.id"),
            "title": _text(campaign["title"], "campaign.title", 120),
            "question": _text(campaign["question"], "campaign.question", 300),
            "label": _text(campaign["label"], "campaign.label", 120),
            "revision": campaign["revision"],
            "date": _text(campaign["date"], "campaign.date", 40),
        },
        "status": dict(status),
        "stories": stories,
        "shared_cut": shared_cut,
        "proof": proof_view,
        "choices": choices,
        "decisions": [{"id": key, "label": label} for key, label in DECISIONS.items()],
        "voice": {
            "sample": _text(voice["sample"], "voice.sample", 600),
            "status": _text(voice["status"], "voice.status", 120),
            "process": _text(voice["process"], "voice.process", 800),
            "disclosure": _text(voice["disclosure"], "voice.disclosure", 400),
            "candidates": candidates,
        },
        "music": {
            "summary": _text(music["summary"], "music.summary", 600),
            "notes": _texts(music["notes"], "music.notes", 8, 600),
            "links": _links(music["links"], "music.links"),
        },
        "sources": sources,
        "release_facts": _texts(plan["release_facts"], "release_facts", 12, 400),
        "steps": steps,
        "documents": documents,
    }


# --- feedback --------------------------------------------------------------------


def _free_text(value: object, field: str) -> str:
    if value is None:
        return ""
    limit = TEXT_LIMITS[field]
    if not isinstance(value, str) or len(value) > limit:
        raise OutreachError(f"{field.replace('_', ' ')} must be text of at most {limit} characters")
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
        raise OutreachError(f"{field.replace('_', ' ')} contains control characters")
    return value.strip()


def validate_feedback(plan: dict, raw: object) -> dict:
    """Normalize one complete feedback form; every choice may still be unset (null)."""
    if not isinstance(raw, dict):
        raise OutreachError("feedback must be an object")
    allowed = {"story", "combine", "shots", "choices", "change_one", "decision"}
    unknown = set(raw) - allowed
    if unknown:
        raise OutreachError(f"unknown feedback fields {sorted(unknown)}")
    stories = {story["id"]: story for story in plan["stories"]}
    story = raw.get("story")
    if story is not None and story not in stories and story != COMBINE:
        raise OutreachError("unknown story")
    decision = raw.get("decision")
    if decision is not None and decision not in DECISIONS:
        raise OutreachError("unknown decision")
    choices_in = raw.get("choices") or {}
    if not isinstance(choices_in, dict):
        raise OutreachError("choices must be an object")
    known = {choice["id"]: choice for choice in plan["choices"]}
    if set(choices_in) - set(known):
        raise OutreachError(f"unknown choices {sorted(set(choices_in) - set(known))}")
    choices = {}
    for key, choice in known.items():
        value = choices_in.get(key)
        if value is not None and value not in {o["id"] for o in choice["options"]}:
            raise OutreachError(f"unknown option for {choice['label']}")
        choices[key] = value
    shots_in = raw.get("shots") or {}
    if not isinstance(shots_in, dict) or set(shots_in) - set(stories):
        raise OutreachError("shot notes must be keyed by known stories")
    shots: dict[str, dict] = {}
    for story_id, entries in shots_in.items():
        ids = {shot["id"] for shot in stories[story_id]["shots"]}
        if not isinstance(entries, dict) or set(entries) - ids:
            raise OutreachError(f"unknown shot in story {stories[story_id]['letter']}")
        for shot_id, entry in entries.items():
            if not isinstance(entry, dict) or set(entry) - {"decision", "comment"}:
                raise OutreachError("each shot note has a decision and a comment")
            verdict = entry.get("decision")
            if verdict is not None and verdict not in SHOT_DECISIONS:
                raise OutreachError("shot decision must be keep, change or cut")
            comment = _free_text(entry.get("comment"), "shot_comment")
            if verdict is not None or comment:
                shots.setdefault(story_id, {})[shot_id] = {"decision": verdict, "comment": comment}
    return {
        "story": story,
        "combine": _free_text(raw.get("combine"), "combine"),
        "shots": shots,
        "choices": choices,
        "change_one": _free_text(raw.get("change_one"), "change_one"),
        "decision": decision,
    }


def summarize(plan: dict, feedback: dict) -> list[str]:
    """Readable lines built from the plan's own labels (rendered as plain text)."""
    stories = {story["id"]: story for story in plan["stories"]}
    lines = []
    story = feedback.get("story")
    if story == COMBINE:
        lines.append(
            "Story: Combine" + (f" — {feedback['combine']}" if feedback["combine"] else "")
        )
    elif story in stories:
        lines.append(f"Story: {stories[story]['letter']} · {stories[story]['title']}")
    else:
        lines.append("Story: not chosen")
    for choice in plan["choices"]:
        value = feedback.get("choices", {}).get(choice["id"])
        label = next((o["label"] for o in choice["options"] if o["id"] == value), "not chosen")
        lines.append(f"{choice['label']}: {label}")
    for story_id, entries in feedback.get("shots", {}).items():
        story_plan = stories.get(story_id)
        if story_plan is None:
            continue
        titles = {shot["id"]: shot for shot in story_plan["shots"]}
        for shot_id, entry in entries.items():
            shot = titles.get(shot_id)
            if shot is None:
                continue
            verdict = (entry.get("decision") or "no decision").capitalize()
            text = f"Shot {story_plan['letter']} {shot['start']:g}–{shot['end']:g} s ({shot['title']}): {verdict}"
            lines.append(text + (f" — {entry['comment']}" if entry.get("comment") else ""))
    if feedback.get("change_one"):
        lines.append(f"One thing to change: {feedback['change_one']}")
    lines.append(f"Decision: {DECISIONS.get(feedback.get('decision'), 'not chosen')}")
    return lines


class OutreachReview:
    """The configured plan (or the reason it is unavailable) and its feedback file."""

    def __init__(self, state: Path, plan_path: Path | None) -> None:
        self.lock = threading.Lock()
        self.path = state / FEEDBACK_FILE
        self.plan: dict | None = None
        self.plan_sha256: str | None = None
        self.reason: str | None = UNCONFIGURED
        if plan_path is not None:
            try:
                path = plan_path.expanduser().resolve()
                data = path.read_bytes()
                if len(data) > PLAN_LIMIT:
                    raise OutreachError("outreach plan is too large", "invalid_plan")
                self.plan = validate_plan(json.loads(data), path.parent)
                self.plan_sha256 = sha256_bytes(data)
                self.reason = None
            except (OSError, ValueError) as exc:  # JSONDecodeError is a ValueError
                self.plan = None
                self.reason = f"the outreach plan is unavailable: {exc}"
        self.store: dict | None = None
        self.store_reason: str | None = None
        if self.plan is not None:
            self._load()

    def _load(self) -> None:
        try:
            if not self.path.exists():
                self.store = {
                    "schema": FEEDBACK_SCHEMA,
                    "revision": 0,
                    "current": None,
                    "history": [],
                }
                return
            value = json.loads(self.path.read_text(encoding="utf-8"))
            if (
                not isinstance(value, dict)
                or value.get("schema") != FEEDBACK_SCHEMA
                or not isinstance(value.get("revision"), int)
                or not isinstance(value.get("history"), list)
            ):
                raise ValueError("unsupported outreach feedback file")
            self.store = value
        except (OSError, ValueError) as exc:
            # Never overwrite a file we cannot read: saving stays off until it is fixed.
            self.store = None
            self.store_reason = (
                f"saved outreach feedback cannot be read ({exc}); it was left untouched"
            )

    def view(self) -> dict:
        if self.plan is None:
            return {"status": "unavailable", "reason": self.reason}
        plan = dict(self.plan)
        plan["documents"] = [
            {"id": d["id"], "label": d["label"], "sha256": d["sha256"]}
            for d in self.plan["documents"]
        ]
        with self.lock:
            saved = None
            if self.store is not None:
                current = self.store.get("current")
                saved = {
                    "revision": self.store["revision"],
                    "current": current,
                    "summary": summarize(self.plan, current["feedback"]) if current else [],
                    "earlier_plan": bool(current)
                    and current.get("plan_sha256") != self.plan_sha256,
                    "history": [
                        {
                            "revision": item.get("revision"),
                            "saved_at": item.get("saved_at"),
                            "decision": item.get("feedback", {}).get("decision"),
                            "story": item.get("feedback", {}).get("story"),
                        }
                        for item in reversed(self.store["history"])
                    ],
                }
        return {
            "status": "available",
            "plan_sha256": self.plan_sha256,
            "plan": plan,
            "persistence": {
                "available": self.store is not None,
                "reason": self.store_reason,
                "file": FEEDBACK_FILE,
            },
            "saved": saved,
            # Planning signal only; see the module docstring.
            "authorizes_production": False,
        }

    def save(self, data: dict) -> dict:
        if self.plan is None:
            raise OutreachError(self.reason or UNCONFIGURED, "unavailable")
        if set(data) - {"base_revision", "feedback"}:
            raise OutreachError("unknown request fields")
        base = data.get("base_revision")
        if not isinstance(base, int) or isinstance(base, bool) or base < 0:
            raise OutreachError(
                "base_revision must be the saved revision this form was edited from"
            )
        feedback = validate_feedback(self.plan, data.get("feedback"))
        with self.lock:
            if self.store is None:
                raise OutreachError(
                    self.store_reason or "outreach feedback is unavailable", "unavailable"
                )
            if base != self.store["revision"]:
                raise OutreachConflict(
                    f"revision {self.store['revision']} was saved after this page loaded "
                    f"revision {base}; nothing was saved"
                )
            record = {
                "revision": base + 1,
                "saved_at": now(),
                "plan_sha256": self.plan_sha256,
                "campaign": self.plan["campaign"]["id"],
                "feedback": feedback,
            }
            previous = self.store.get("current")
            history = list(self.store["history"]) + ([previous] if previous else [])
            updated = {
                "schema": FEEDBACK_SCHEMA,
                "revision": base + 1,
                "current": record,
                "history": history,
            }
            atomic_json(self.path, updated)  # OSError leaves self.store unchanged.
            self.store = updated
        return self.view()

    def document(self, identifier: str) -> bytes:
        """The hash-checked bytes of one listed document (read once, then served)."""
        if self.plan is None:
            raise OutreachError(self.reason or UNCONFIGURED, "unavailable")
        found = next((d for d in self.plan["documents"] if d["id"] == identifier), None)
        if found is None:
            raise OutreachError("unknown outreach document")
        path = found["_path"]
        if not path.is_file() or path.stat().st_size > DOCUMENT_LIMIT:
            raise OutreachError("outreach document is missing or too large")
        data = path.read_bytes()
        if sha256_bytes(data) != found["sha256"]:
            raise OutreachError("outreach document changed since the plan was written")
        return data
