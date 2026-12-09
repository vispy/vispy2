"""Allowlisted, user-clicked interactive launches of frozen pilot examples.

IDs resolve only through the frozen run/corpus manifests named by
``pilot-ready.json``. Clients never supply commands, interpreters or paths.
Every launch re-verifies the source bytes and harness hash before spawning.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .manifest import ManifestError, contained, sha256_file, validate_corpus, validate_run
from .runner import HARNESS, child_environment, kill_group

MODES = {"reference": "interactive-reference", "native": "interactive-native"}
LAUNCH_MODES = ("reference", "native", "both")


class LaunchRefused(RuntimeError):
    pass


@dataclass(frozen=True)
class LaunchPlan:
    example_id: str
    figure_id: str
    mode: str
    argv: tuple[str, ...]
    source: Path
    expected_sha256: str
    note: str = "the unchanged script runs completely and shows all of its figures"


@dataclass
class Launched:
    plan: LaunchPlan
    process: subprocess.Popen[Any]
    work: Path
    log: Path = field(init=False)

    def __post_init__(self) -> None:
        self.log = self.work / "child.log"


class LaunchRegistry:
    def __init__(self, ready: dict[str, Any], ready_path: Path) -> None:
        self.ready_path = ready_path
        self.entries: dict[str, tuple[Path, dict[str, Any], dict[str, Any]]] = {}
        self.figures: dict[str, tuple[str, dict[str, Any]]] = {}
        for item in ready["runs"]:
            corpus_root, run_root = Path(item["corpus_root"]), Path(item["run_root"])
            corpus = json.loads((corpus_root / "corpus.json").read_text())
            run = json.loads((run_root / "run.json").read_text())
            if sha256_file(run_root / "run.json") != item["run_sha256"]:
                raise ManifestError("run manifest differs from pilot-ready.json")
            if sha256_file(corpus_root / "corpus.json") != item["corpus_sha256"]:
                raise ManifestError("corpus manifest differs from pilot-ready.json")
            validate_corpus(corpus, corpus_root)
            validate_run(run, run_root)
            examples = {e["id"]: e for e in corpus["examples"]}
            for figure in run["figures"]:
                example = examples[figure["example_id"]]
                if figure["id"] in self.figures:
                    raise ManifestError(f"figure id {figure['id']} appears in more than one run")
                self.entries[figure["example_id"]] = (corpus_root, example, run["provenance"])
                self.figures[figure["id"]] = (figure["example_id"], figure)

    @classmethod
    def load(cls, ready_path: Path) -> LaunchRegistry:
        return cls(json.loads(ready_path.read_text()), ready_path)

    def plan(self, example_id: str, figure_id: str, mode: str) -> list[LaunchPlan]:
        if mode not in LAUNCH_MODES:
            raise LaunchRefused(f"unknown launch mode {mode!r}")
        if not isinstance(figure_id, str) or figure_id not in self.figures:
            raise LaunchRefused("figure is not in the frozen manifest")
        owner, figure = self.figures[figure_id]
        if owner != example_id:
            raise LaunchRefused("figure does not belong to the requested example")
        corpus_root, example, provenance = self.entries[example_id]
        source = contained(corpus_root, example["source_file"])
        if sha256_file(source) != example["source_sha256"]:
            raise LaunchRefused("source bytes drifted from the frozen manifest")
        if sha256_file(HARNESS) != provenance["harness_sha256"]:
            raise LaunchRefused("harness differs from the frozen run; refresh the run first")
        python = Path(provenance["python"])
        if not python.is_file():
            raise LaunchRefused("frozen candidate interpreter is unavailable")
        plans = []
        for name in ("reference", "native") if mode == "both" else (mode,):
            backend = "matplotlib" if name == "reference" else "datoviz"
            record = figure[backend]
            if record["status"] != "passed":
                raise LaunchRefused(
                    f"{name} launch unavailable: {backend} status is {record['status']}"
                    + (f" ({record['diagnostic']})" if record.get("diagnostic") else "")
                )
            plans.append(
                LaunchPlan(
                    example_id,
                    figure_id,
                    MODES[name],
                    (str(python), "-I", str(HARNESS)),
                    source,
                    example["source_sha256"],
                )
            )
        return plans


def start(plan: LaunchPlan) -> Launched:
    """Spawn one interactive child on the desktop session; caller owns Stop."""
    work = Path(tempfile.mkdtemp(prefix="upstream-gallery-launch-"))
    for name in ("work", "out", "mplconfig", "home"):
        (work / name).mkdir()
    spec = {
        "mode": plan.mode,
        "source": str(plan.source),
        # The frozen manifest hash, not a fresh hash: drift after planning is refused.
        "expected_sha256": plan.expected_sha256,
        "out_dir": str(work / "out"),
        "work_dir": str(work / "work"),
    }
    (work / "spec.json").write_text(json.dumps(spec, sort_keys=True))
    with (work / "child.log").open("wb") as log:
        process = subprocess.Popen(
            [*plan.argv, str(work / "spec.json")],
            cwd=work,
            env=child_environment(work, headless=False),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return Launched(plan, process, work)


def stop(launched: Launched, *, keep_log: Path | None = None) -> int | None:
    """Bounded stop: SIGTERM then SIGKILL the process group; remove the temp dir."""
    kill_group(launched.process)
    if keep_log is not None and launched.log.is_file():
        shutil.copy2(launched.log, keep_log)
    shutil.rmtree(launched.work, ignore_errors=True)
    return launched.process.returncode
