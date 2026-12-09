"""Serve the local review dashboard and its predefined desktop examples."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import mimetypes
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit
import uuid
import webbrowser

try:
    from .review_cases import CASES, ROOT, get_case
    from .review_source import user_scripts
    from .review_syntax import script_tokens
    from .review_windows import arrange_process_windows, desktop_area
    from .review_media import clean_environment, digest, fingerprint, prepare, probe, source_inputs
    from . import review_upstream
except ImportError:
    from review_cases import CASES, ROOT, get_case
    from review_source import user_scripts
    from review_syntax import script_tokens
    from review_windows import arrange_process_windows, desktop_area
    from review_media import clean_environment, digest, fingerprint, prepare, probe, source_inputs
    import review_upstream

ASSETS = ROOT / "tools/review_web_assets"
DEFAULT_FOCUS = ROOT / "tools/review_focus.json"
VERDICTS = {"pending", "accept", "issue", "defer"}
# Installed wheel payload roots, compared with the local checkouts for provenance.
SOURCE_ROOTS = {
    "vispy2": ROOT / "src",
    "gsp-core": ROOT.parent / "gsp/packages/gsp-core/src",
    "gsp-matplotlib": ROOT.parent / "gsp/packages/gsp-matplotlib/src",
    "gsp-datoviz": ROOT.parent / "gsp/packages/gsp-datoviz/src",
}


def _focus_batch(value: dict, known: set[str]) -> dict:
    cases = value.get("cases")
    if not isinstance(cases, list) or not cases or any(c not in known for c in cases):
        raise ValueError("review focus must name catalogued cases")
    batch_id = str(value.get("id", ""))
    if not batch_id:
        raise ValueError("review focus batches need an id")
    return {
        "id": batch_id,
        "title": str(value.get("title", "Current review focus")),
        "item": str(value.get("item", "")),
        "changes": [str(x) for x in value.get("changes", [])],
        "inspect": [str(x) for x in value.get("inspect", [])],
        "cases": list(dict.fromkeys(cases)),
    }


def load_focus(path: Path | None) -> dict:
    """Read the review increments; an absent file means no focus.

    ``vispy2.review-focus.v2`` lists small increments (``batches``) in completion
    order and names the ``default`` one. Earlier increments stay listed until
    the manifest is edited, so advancing the default never hides them. The v1
    single-increment form is still accepted. The result is the default batch
    plus a ``batches`` list.
    """
    if path is None or not path.is_file():
        return {}
    value = json.loads(path.read_text())
    known = {case.id for case in CASES}
    if value.get("schema") == "vispy2.review-focus.v1":
        batches = [_focus_batch({"id": "focus", **value}, known)]
        default = batches[0]["id"]
    elif value.get("schema") == "vispy2.review-focus.v2":
        raw = value.get("batches")
        if not isinstance(raw, list) or not raw:
            raise ValueError("review focus v2 needs at least one batch")
        batches = [_focus_batch(batch, known) for batch in raw]
        default = str(value.get("default") or batches[-1]["id"])
    else:
        raise ValueError("unsupported review focus manifest")
    ids = [batch["id"] for batch in batches]
    if len(set(ids)) != len(ids) or default not in ids:
        raise ValueError("review focus batch ids must be unique and include the default")
    return {**batches[ids.index(default)], "default": default, "batches": batches}


def installed_matches_checkout(runtime: dict) -> dict:
    """Report, per project, whether installed wheel sources equal the local checkout."""
    result = {}
    for project, root in SOURCE_ROOTS.items():
        payload = runtime.get("packages", {}).get(project, {}).get("payload")
        if not payload:
            result[project] = None
            continue
        files = {
            k: v for k, v in payload.items() if ".dist-info/" not in k and not k.startswith("..")
        }
        checkout = (
            {
                str(path.relative_to(root)): digest(path)
                for path in root.rglob("*")
                if path.is_file()
                and (path.suffix == ".py" or path.name == "py.typed")
                and "__pycache__" not in path.parts
            }
            if root.is_dir()
            else {}
        )
        result[project] = bool(files) and files == checkout
    return result


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_state_dir() -> Path:
    return (
        Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state"))) / "gsp/review-web"
    )


def revision(path: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "unavailable"


def atomic_json(path: Path, value: object) -> None:
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def contained(directory: Path, relative: str) -> Path:
    path = (directory / relative).resolve()
    if not path.is_relative_to(directory.resolve()) or not path.is_file():
        raise ValueError("file is outside the review bundle or does not exist")
    return path


class Workspace:
    def __init__(
        self,
        *,
        python: Path,
        media: Path,
        state: Path,
        evidence: Path | None = None,
        launch_frames: int = 0,
        runtime_probe=probe,
        focus: Path | None = DEFAULT_FOCUS,
        upstream: Path | None = None,
        upstream_launcher=None,
    ) -> None:
        # Preserve a virtual environment's executable symlink, rather than resolving to base Python.
        self.python = python.expanduser().absolute()
        self.media = media.resolve()
        self.directory = state.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.evidence = evidence.resolve() if evidence else None
        self.launch_frames = launch_frames
        self.runtime_probe = runtime_probe
        self.focus_path = focus
        load_focus(focus)  # Fail at startup rather than on the first page load.
        self.runtime = runtime_probe(self.python)
        self.last_probe = time.monotonic()
        self.lock = threading.RLock()
        self.closed = False
        self.token = secrets.token_urlsafe(32)
        self.processes: dict[str, dict] = {}
        self.file_cache: dict[str, tuple[tuple, str]] = {}
        self.feedback_path = self.directory / "feedback.json"
        if self.feedback_path.exists():
            self.feedback = json.loads(self.feedback_path.read_text())
            if self.feedback.get("schema") != "vispy2.review-feedback.v1":
                raise ValueError(
                    "unsupported review feedback file; preserve it and select another state directory"
                )
        else:
            self.feedback = {"schema": "vispy2.review-feedback.v1", "cases": {}}
        # Upstream gallery figures: frozen at startup; restart to switch candidates.
        self.upstream = (
            review_upstream.UpstreamReview(
                upstream,
                self.directory,
                **({"launcher_factory": upstream_launcher} if upstream_launcher else {}),
            )
            if upstream
            else None
        )

    def current_runtime(self, *, force: bool = False) -> dict:
        if force or time.monotonic() - self.last_probe > 10:
            self.runtime = self.runtime_probe(self.python)
            self.last_probe = time.monotonic()
        return self.runtime

    def manifest(self) -> dict:
        path = self.media / "manifest.json"
        if not path.exists():
            return {}
        value = json.loads(path.read_text())
        if value.get("schema") != "vispy2.review-media.v1":
            raise ValueError("unsupported media manifest")
        return value

    def asset_valid(self, relative: str, expected: str) -> bool:
        try:
            path = contained(self.media, relative)
        except ValueError:
            return False
        stat = path.stat()
        key = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        cached = self.file_cache.get(relative)
        if cached is None or cached[0] != key:
            self.file_cache[relative] = (key, digest(path))
        return secrets.compare_digest(self.file_cache[relative][1], expected)

    def snapshot(self) -> dict:
        with self.lock:
            runtime = self.current_runtime()
            manifest = self.manifest()
            sources = source_inputs()
            media_current = (
                manifest.get("sources") == sources
                and manifest.get("runtime", {}).get("fingerprint") == runtime["fingerprint"]
            )
            candidate_hash = fingerprint(
                {
                    "runtime": runtime["fingerprint"],
                    "sources": sources,
                    "criteria": [case.public() for case in CASES],
                }
            )
            focus = load_focus(self.focus_path)
            cases = []
            for case in CASES:
                item = case.public()
                media = {}
                evidence = manifest.get("cases", {}).get(case.id, {})
                valid = media_current and bool(evidence)
                for backend in case.backends:
                    record = evidence.get(backend, {})
                    directory = record.get("directory", "")
                    artifacts = record.get("artifacts", {})
                    backend_valid = (
                        bool(directory)
                        and bool(artifacts)
                        and all(
                            self.asset_valid(f"{directory}/{name}", details["sha256"])
                            for name, details in artifacts.items()
                        )
                    )
                    valid &= backend_valid
                    states = {
                        state: f"/media/{directory}/{name}"
                        for state, name in record.get("states", {}).items()
                        if backend_valid and name in artifacts
                    }
                    media[backend] = {
                        "states": states,
                        "state_checks": record.get("state_checks", {}),
                        "image": f"/media/{directory}/image.png" if backend_valid else None,
                        "video": f"/media/{directory}/motion.mp4"
                        if backend_valid and "motion.mp4" in artifacts
                        else None,
                        "before": f"/media/{directory}/image-before.png"
                        if backend_valid and "image-before.png" in artifacts
                        else None,
                        "adaptations": record.get("adaptations", []),
                    }
                item["media"] = media
                item["video_label"] = (
                    "Scripted programmatic demonstration; not physical mouse interaction"
                )
                if case.kind == "reading":
                    item["automated"] = {
                        "status": "pending",
                        "summary": "Reading and release decision; no automated human verdict.",
                    }
                elif valid:
                    summary = "Captured from the current installed runtime; dimensions, content and artifact hashes checked."
                    if case.video:
                        summary += " Encoded frame count and changing frames checked."
                    adaptations = list(
                        dict.fromkeys(
                            note
                            for record in evidence.values()
                            for note in record.get("adaptations", [])
                        )
                    )
                    item["automated"] = {
                        "status": "passed",
                        "summary": summary + (" " + " ".join(adaptations) if adaptations else ""),
                    }
                else:
                    item["automated"] = {
                        "status": "pending",
                        "summary": "Media is missing, changed or from different inputs. Regenerate before accepting the visuals.",
                    }
                case_hash = fingerprint(
                    {
                        "runtime": runtime["fingerprint"],
                        "case": case.public(),
                        "media": evidence,
                        "media_current": bool(valid),
                    }
                )
                item["fingerprint"] = case_hash
                saved = self.feedback["cases"].get(case.id, {})
                stale = bool(saved) and saved.get("case_fingerprint") != case_hash
                item["feedback"] = {
                    "verdict": "pending" if stale else saved.get("verdict", "pending"),
                    "note": saved.get("note", ""),
                    "stale": stale,
                    "candidate_fingerprint": candidate_hash,
                    "history": saved.get("history", []),
                    # The latest saved judgment keeps its original identity, even when stale.
                    "recorded": {
                        key: saved.get(key)
                        for key in (
                            "verdict",
                            "timestamp",
                            "candidate_fingerprint",
                            "case_fingerprint",
                        )
                    }
                    if saved
                    else None,
                }
                item["in_focus"] = case.id in focus.get("cases", [])
                if case.kind != "reading":
                    item["user_scripts"] = user_scripts(case)
                    item["script_tokens"] = {
                        backend: script_tokens(source)
                        for backend, source in item["user_scripts"].items()
                    }
                cases.append(item)
            summaries = [
                {k: v for k, v in process.items() if not k.startswith("_")}
                for process in self.processes.values()
            ]
            for process, summary in zip(self.processes.values(), summaries, strict=True):
                code = process["_process"].poll()
                summary.update(status="running" if code is None else "exited", returncode=code)
                if code is not None and "_handle" in process:
                    self._release(process)
            evidence_items = [
                {
                    "title": "Exact RC3 wheel qualification",
                    "url": "/evidence/rc3-qualification",
                    "summary": "902 GSP / 299 VisPy2 tests and 16 gallery captures at the recorded implementation commits.",
                },
                {
                    "title": "Datoviz RC4 requests",
                    "url": "/evidence/rc4-requests",
                    "summary": "Scope and acceptance checks for the native RC4 integration work.",
                },
            ]
            if self.evidence:
                sdist_report = (
                    "sdist-check/current/results.json"
                    if (self.evidence / "sdist-check/current/results.json").is_file()
                    else "sdist-check/final/results.json"
                )
                for name, title in (
                    (sdist_report, "Source-distribution installation results"),
                    ("review-validation.json", "Dashboard and media validation"),
                ):
                    if (self.evidence / name).is_file():
                        evidence_items.append(
                            {
                                "title": title,
                                "url": "/evidence/" + name,
                                "summary": "Local automated evidence; not human acceptance.",
                            }
                        )
            result = {
                "title": "GSP + VisPy2 · first-alpha review",
                "csrf_token": self.token,
                "candidate": {
                    "fingerprint": candidate_hash,
                    "gsp_revision": revision(ROOT.parent / "gsp"),
                    "vispy2_revision": revision(ROOT),
                    "runtime_version": runtime["packages"]["datoviz"]["version"],
                    "platform": runtime["platform"],
                    "native_sha256": runtime["native_sha256"],
                    "runtime_fingerprint": runtime["fingerprint"],
                    "installed": {
                        name: info.get("version")
                        for name, info in runtime.get("packages", {}).items()
                    },
                    "checkout_matches_installed": installed_matches_checkout(runtime),
                },
                "focus": focus,
                "batches": [
                    {
                        **batch,
                        "unreviewed": sum(
                            c["feedback"]["verdict"] == "pending"
                            for c in cases
                            if c["id"] in batch["cases"]
                        ),
                    }
                    for batch in focus.get("batches", [])
                ],
                "cases": sorted(cases, key=lambda c: c["id"] not in focus.get("cases", [])),
                "processes": summaries,
                "evidence": evidence_items,
                "summary": {
                    "machine_passed": sum(c["automated"]["status"] == "passed" for c in cases),
                    "human_accepted": sum(c["feedback"]["verdict"] == "accept" for c in cases),
                },
                "limitations": [
                    "Generated videos are programmatic demonstrations, not physical mouse recordings.",
                    "Native launches run on the computer running this server. The browser does not move them to another computer.",
                    "3D mouse navigation is experimental and opted into only in review child processes.",
                    "Physical GPU, HiDPI, OS window-close and supported-platform human review remain open.",
                    "Candidate artifacts and source-distribution checks do not establish final package-index availability.",
                ],
                "requests": [
                    {
                        "title": "Panel titles",
                        "description": "RC4 adds retained titles and adapted GSP rendering; published RC3 has no title API. Review exact-wheel layout and lifetime evidence before promotion.",
                    },
                    {
                        "title": "Final scientific 3D profile",
                        "description": "The existing mandatory Datoviz profile must close before final v0.4; this dashboard does not replace that engine acceptance.",
                    },
                    {
                        "title": "Later query and event-loop work",
                        "description": "General frontmost mesh picking, exact texel identity and an efficient hosted event-loop step remain separate bounded requests.",
                    },
                ],
            }
            if self.upstream is not None:
                result["upstream"] = self.upstream.snapshot(summaries)
            return result

    def save_feedback(self, data: dict) -> None:
        if "figure_key" in data:
            if self.upstream is None:
                raise ValueError("no upstream gallery is configured")
            with self.lock:
                self.upstream.save_feedback(data)
            return
        with self.lock:
            identifier, verdict, note = (
                data.get("case_id"),
                data.get("verdict"),
                data.get("note", ""),
            )
            case = get_case(identifier)
            if verdict not in VERDICTS or not isinstance(note, str) or len(note) > 16000:
                raise ValueError("invalid verdict or note")
            self.current_runtime(force=True)
            snapshot = self.snapshot()
            current = next(item for item in snapshot["cases"] if item["id"] == case.id)
            if (
                data.get("observed_candidate") != snapshot["candidate"]["fingerprint"]
                or data.get("observed_case") != current["fingerprint"]
            ):
                raise ValueError(
                    "review inputs changed or were not observed; refresh before saving this assessment"
                )
            if (
                verdict == "accept"
                and case.kind != "reading"
                and current["automated"]["status"] != "passed"
            ):
                raise ValueError("regenerate current media before accepting this visual case")
            previous = self.feedback["cases"].get(case.id, {})
            history = previous.get("history", [])
            if previous:
                history = history + [
                    {key: value for key, value in previous.items() if key != "history"}
                ]
            self.feedback["cases"][case.id] = {
                "verdict": verdict,
                "note": note,
                "timestamp": now(),
                "candidate_fingerprint": snapshot["candidate"]["fingerprint"],
                "case_fingerprint": current["fingerprint"],
                "history": history,
            }
            atomic_json(self.feedback_path, self.feedback)

    def _check_launch_slots(self, count: int) -> None:
        active = [p for p in self.processes.values() if p["_process"].poll() is None]
        if len(active) + count > 2:
            raise ValueError("two examples are already running; stop or close them first")
        if sys.platform.startswith("linux") and not (
            os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        ):
            raise ValueError("no desktop display is available on the server computer")

    def launch_upstream(self, data: dict) -> None:
        """Start allowlisted upstream figure windows: identifiers only, no paths or commands."""
        if self.upstream is None:
            raise ValueError("no upstream gallery is configured")
        if self.upstream.launcher is None:
            raise ValueError(f"launch unavailable: {self.upstream.launch_reason}")
        plans = self.upstream.plan(data)
        key = data["figure_key"]
        names = ["reference", "native"] if data["mode"] == "both" else [data["mode"]]
        active = [p for p in self.processes.values() if p["_process"].poll() is None]
        if any(p.get("figure_key") == key and p["backend"] in names for p in active):
            raise ValueError("that figure/mode is already running")
        self._check_launch_slots(len(plans))
        launched = []
        try:
            for name, plan in zip(names, plans, strict=True):
                identifier = uuid.uuid4().hex
                process, log, handle = self.upstream.launcher.start(plan)
                self.processes[identifier] = {
                    "id": identifier,
                    "case_id": "upstream:" + key,
                    "figure_key": key,
                    "backend": name,
                    "started": now(),
                    "_process": process,
                    "_log": log,
                    "_handle": handle,
                }
                launched.append(identifier)
        except Exception:
            for identifier in launched:
                self.stop(identifier)
            raise

    def _release(self, record: dict) -> None:
        """Clean up an upstream child's temporary directory once, keeping its log."""
        handle = record.pop("_handle", None)
        if handle is None:
            return
        kept = self.directory / f"process-{record['id']}.log"
        self.upstream.launcher.stop(handle, kept)
        record["_log"] = kept

    def launch(self, data: dict) -> None:
        with self.lock:
            if self.closed:
                raise RuntimeError("review workspace is closed")
            if "figure_key" in data:
                self.launch_upstream(data)
                return
            case = get_case(data.get("case_id"))
            if case.kind == "reading":
                raise ValueError("this is a reading case")
            backend = data.get("backend")
            backends = list(case.backends) if backend == "both" else [backend]
            if not backends or any(item not in case.backends for item in backends):
                raise ValueError("unsupported backend")
            active = [p for p in self.processes.values() if p["_process"].poll() is None]
            if len(active) + len(backends) > 2:
                raise ValueError("two examples are already running; stop or close them first")
            if any(p["case_id"] == case.id and p["backend"] in backends for p in active):
                raise ValueError("that case/backend is already running")
            if sys.platform.startswith("linux") and not (
                os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
            ):
                raise ValueError("no desktop display is available on the server computer")
            area = desktop_area() if len(backends) == 2 else None
            launched = []
            try:
                for name in backends:
                    identifier = uuid.uuid4().hex
                    log = self.directory / f"process-{identifier}.log"
                    command = [
                        str(self.python),
                        str(ROOT / "tools/review_media.py"),
                        "live",
                        "--case",
                        case.id,
                        "--backend",
                        name,
                    ]
                    if self.launch_frames:
                        command.extend(["--frames", str(self.launch_frames)])
                    env = clean_environment(live=True)
                    env["GSP_DATOVIZ_ENABLE_EXPERIMENTAL_VIEW3D_NAV"] = "1"
                    with log.open("wb") as stream:
                        process = subprocess.Popen(
                            command,
                            cwd=ROOT,
                            env=env,
                            stdout=stream,
                            stderr=subprocess.STDOUT,
                            start_new_session=(os.name != "nt"),
                        )
                    self.processes[identifier] = {
                        "id": identifier,
                        "case_id": case.id,
                        "backend": name,
                        "started": now(),
                        "_process": process,
                        "_log": log,
                    }
                    launched.append(identifier)
                if len(launched) == 2:
                    threading.Thread(
                        target=arrange_process_windows,
                        args=([self.processes[key]["_process"] for key in launched], area),
                        name="review-window-placement",
                        daemon=True,
                    ).start()
            except Exception:
                for identifier in launched:
                    self.stop(identifier)
                raise

    def stop(self, identifier: str) -> None:
        with self.lock:
            if identifier not in self.processes:
                raise ValueError("unknown review process")
            record = self.processes[identifier]
            if "_handle" in record:
                self._release(record)  # Bounded group stop and temporary-directory cleanup.
                return
            process = record["_process"]
            if process.poll() is not None:
                return
            if os.name == "nt":
                process.terminate()
            else:
                os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    process.kill()
                else:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=3)

    def logs(self, identifier: str) -> str:
        if identifier not in self.processes:
            raise ValueError("unknown review process")
        path = self.processes[identifier]["_log"]
        if not path.is_file():
            return ""
        with path.open("rb") as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - 65536))
            return stream.read().decode("utf-8", errors="replace")

    def close(self) -> None:
        with self.lock:
            self.closed = True
            for identifier in list(self.processes):
                self.stop(identifier)

    def evidence_file(self, name: str) -> Path:
        known = {
            "rc3-qualification": ROOT.parent / "gsp/conformance/qualification/2026-12-04-rc3.json",
            "rc4-requests": ROOT.parent / "gsp/docs/datoviz-rc4-requests.md",
        }
        if self.evidence:
            known.update(
                {
                    name: self.evidence / name
                    for name in (
                        "sdist-check/final/results.json",
                        "sdist-check/current/results.json",
                        "review-validation.json",
                    )
                }
            )
        if name not in known or not known[name].is_file():
            raise ValueError("unknown evidence file")
        return known[name]


def handler_for(workspace: Workspace):
    class Handler(BaseHTTPRequestHandler):
        def valid_host(self) -> bool:
            expected = {
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            }
            return self.headers.get("Host") in expected

        def send_json(self, status: int, value: object) -> None:
            body = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self) -> None:
            if not self.valid_host():
                self.send_json(403, {"error": "local host required"})
                return
            route = urlsplit(self.path)
            try:
                if route.path == "/api/review":
                    self.send_json(200, workspace.snapshot())
                elif route.path == "/api/logs":
                    identifier = parse_qs(route.query).get("id", [""])[0]
                    self.send_json(200, {"text": workspace.logs(identifier)})
                elif route.path == "/api/export":
                    exported = dict(workspace.feedback)
                    if workspace.upstream is not None:
                        exported["upstream"] = workspace.upstream.feedback
                    self.send_json(200, exported)
                elif route.path.startswith(f"/media/{review_upstream.MEDIA_PREFIX}/") and (
                    workspace.upstream is not None
                ):
                    self.send_file(
                        workspace.upstream.media_file(unquote(route.path[len("/media/") :]))
                    )
                elif route.path.startswith("/media/"):
                    self.send_file(
                        contained(workspace.media, unquote(route.path[len("/media/") :]))
                    )
                elif route.path.startswith("/evidence/"):
                    self.send_file(
                        workspace.evidence_file(unquote(route.path[len("/evidence/") :]))
                    )
                elif route.path in ("/", "/index.html", "/style.css", "/app.js"):
                    self.send_file(ASSETS / ("index.html" if route.path == "/" else route.path[1:]))
                else:
                    self.send_json(404, {"error": "not found"})
            except (ValueError, KeyError) as exc:
                self.send_json(400, {"error": str(exc)})
            except (OSError, RuntimeError) as exc:
                self.send_json(503, {"error": str(exc)})

        def send_file(self, path: Path) -> None:
            size = path.stat().st_size
            start, end = 0, size - 1
            status = 200
            range_value = self.headers.get("Range")
            if range_value:
                import re

                match = re.fullmatch(r"bytes=(\d+)-(\d*)", range_value)
                if not match:
                    self.send_error(416)
                    return
                start = int(match[1])
                end = min(int(match[2]) if match[2] else end, end)
                if start > end:
                    self.send_error(416)
                    return
                status = 206
            self.send_response(status)
            content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            if path.suffix in (".log", ".py"):
                content_type = "text/plain; charset=utf-8"
            elif path.suffix == ".md":
                content_type = "text/plain; charset=utf-8"
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self'; media-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'",
            )
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as stream:
                    stream.seek(start)
                    remaining = end - start + 1
                    while remaining:
                        chunk = stream.read(min(65536, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self) -> None:
            origin = self.headers.get("Origin")
            expected_origin = f"http://{self.headers.get('Host')}"
            if (
                not self.valid_host()
                or (origin is not None and origin != expected_origin)
                or not secrets.compare_digest(
                    self.headers.get("X-Review-Token", ""), workspace.token
                )
            ):
                self.send_json(
                    403, {"error": "review session token and same local origin required"}
                )
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536 or self.headers.get_content_type() != "application/json":
                    raise ValueError("expected a bounded JSON request")
                value = json.loads(self.rfile.read(length))
                if not isinstance(value, dict):
                    raise ValueError("expected a JSON object")
                route = urlsplit(self.path).path
                if route == "/api/feedback":
                    workspace.save_feedback(value)
                elif route == "/api/launch":
                    workspace.launch(value)
                elif route == "/api/stop":
                    workspace.stop(value.get("process_id", ""))
                else:
                    self.send_json(404, {"error": "unknown action"})
                    return
                self.send_json(200, workspace.snapshot())
            except (ValueError, TypeError, KeyError) as exc:
                self.send_json(400, {"error": str(exc)})
            except (OSError, RuntimeError) as exc:
                self.send_json(503, {"error": str(exc)})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--state-dir", type=Path, default=default_state_dir())
    parser.add_argument("--media-dir", type=Path)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument(
        "--focus",
        type=Path,
        default=DEFAULT_FOCUS,
        help="review focus manifest selecting the default cases",
    )
    parser.add_argument(
        "--upstream-ready",
        type=Path,
        help="frozen upstream gallery pilot-ready.json to review per output figure",
    )
    parser.add_argument("--port", type=int, default=8297)
    parser.add_argument("--prepare", action="store_true", help="generate media before serving")
    parser.add_argument("--open", action="store_true", help="open the local page in a browser")
    parser.add_argument("--launch-frames", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535 or args.launch_frames < 0:
        parser.error("invalid port or frame count")
    media = args.media_dir or args.state_dir / "media"
    if args.prepare:
        prepare(args.python.absolute(), media.resolve(), 48, 12)
    workspace = Workspace(
        python=args.python,
        media=media,
        state=args.state_dir,
        evidence=args.evidence_dir,
        launch_frames=args.launch_frames,
        focus=args.focus,
        upstream=args.upstream_ready,
    )
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(workspace))
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Review dashboard: {url}", flush=True)
    print(
        "Desktop launches run on this computer. Ctrl-C stops the server and its examples.",
        flush=True,
    )
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        workspace.close()


if __name__ == "__main__":
    main()
