"""CLI: ``python -m tools.upstream_gallery {corpus,fixtures,run,ready,validate,launch}``."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from . import corpus as corpus_mod
from .manifest import sha256_file, validate_corpus, validate_run
from .runner import DEFAULT_TIMEOUT_S, run_corpus

READY_SCHEMA = "vispy2.upstream-gallery-pilot-ready.v1"


def _counts(run: dict) -> dict:
    return {
        backend: dict(Counter(f[backend]["status"] for f in run["figures"]))
        for backend in ("matplotlib", "datoviz")
    }


def _entries(runs: list[tuple[str, Path, Path]]) -> list[dict]:
    entries = []
    for kind, corpus_root, run_root in runs:
        run = json.loads((run_root / "run.json").read_text())
        corpus = json.loads((corpus_root / "corpus.json").read_text())
        validate_corpus(corpus, corpus_root)
        validate_run(run, run_root)
        kinds = {f.get("kind") for f in run["figures"]}
        if kinds != {kind}:
            raise ValueError(
                f"run {run_root} declared {kind!r} but its figures are {sorted(map(str, kinds))}"
            )
        entries.append(
            {
                "kind": kind,
                "candidate_id": run["candidate_id"],
                "corpus_digest": run["corpus_digest"],
                "corpus_root": str(corpus_root.resolve()),
                "corpus_sha256": sha256_file(corpus_root / "corpus.json"),
                "run_root": str(run_root.resolve()),
                "run_sha256": sha256_file(run_root / "run.json"),
                "examples": [e["example_id"] for e in run["examples"]],
                "figure_count": len(run["figures"]),
                "status_counts": _counts(run),
            }
        )
    return entries


def write_ready(
    path: Path,
    runs: list[tuple[str, Path, Path]],
    superseded: list[tuple[str, Path, Path]] = (),
    analysis: Path | None = None,
) -> dict:
    entries = _entries(runs)
    ready = {
        "schema": READY_SCHEMA,
        "status": "ready",
        "interface": "vispy2.upstream-gallery-interface.v1 (corpus.v1 + run.v1)",
        "runs": entries,
        # Earlier runs whose byte-identical screenshot verdicts may be carried; the
        # review UI never shows, serves or launches them.
        "superseded_runs": _entries(list(superseded)),
        # Optional replay-verified rendering analysis and source views; metadata only,
        # never part of a figure's review identity.
        "analysis": (
            {"root": str(analysis.resolve().parent), "sha256": sha256_file(analysis)}
            if analysis is not None
            else None
        ),
        "path_policy": "source_file is relative to corpus_root; screenshot/log are relative "
        "to run_root; resolve with tools.upstream_gallery.manifest.contained.",
        "launch": {
            "python_api": "tools.upstream_gallery.launch.LaunchRegistry.load(<this file>)"
            ".plan(example_id, figure_id, mode) -> start(plan) / stop(launched)",
            "cli": "python -m tools.upstream_gallery launch --ready <this file> "
            "--example ID --figure FIGURE_ID --mode reference|native|both",
            "modes": ["reference", "native", "both"],
            "native_policy": "native launch is refused unless the figure's datoviz status is "
            "passed; reference launch requires matplotlib status passed",
        },
        "kinds": {
            "original_unchanged": "upstream script bytes executed unchanged; backend selection "
            "and declared capture harness only",
            "harness_fixture": "repository-authored harness fixture; not upstream coverage",
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ready, indent=1, sort_keys=True) + "\n")
    return ready


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.upstream_gallery")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("corpus", help="build the pinned inventory + screening sources")
    p.add_argument("--pages", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--offline", action="store_true")
    p = sub.add_parser("fixtures", help="build the harness-fixture corpus")
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--revision", required=True)
    p = sub.add_parser("run", help="run examples under Agg and native in bounded children")
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--run-root", type=Path, required=True)
    p.add_argument("--python", type=Path, required=True)
    p.add_argument("--examples", nargs="*", help="default: the recorded pilot selection")
    p.add_argument("--all-fixtures", action="store_true")
    p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    p.add_argument("--label", default="candidate")
    p.add_argument("--provenance", type=Path, help="extra JSON provenance to embed")
    p.add_argument(
        "--analysis",
        action="store_true",
        help="also write capture-time per-figure rendering analysis sidecars",
    )
    p = sub.add_parser("ready", help="write pilot-ready.json for the review UI")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--run", nargs=3, action="append", metavar=("KIND", "CORPUS", "RUN"), required=True
    )
    p.add_argument(
        "--superseded", nargs=3, action="append", default=[], metavar=("KIND", "CORPUS", "RUN")
    )
    p.add_argument("--analysis", type=Path, help="figure analysis bundle (analysis.json)")
    p = sub.add_parser("analyze", help="replay-verified per-figure analysis of a ready bundle")
    p.add_argument("--ready", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--python", type=Path, help="defaults to the runs' recorded interpreter")
    p.add_argument("--examples", nargs="*")
    p.add_argument("--no-standalone-check", action="store_true")
    p = sub.add_parser("validate")
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--run-root", type=Path)
    p = sub.add_parser("launch", help="user-clicked interactive launch via the allowlist")
    p.add_argument("--ready", type=Path, required=True)
    p.add_argument("--example", required=True)
    p.add_argument("--figure", required=True)
    p.add_argument("--mode", required=True, choices=("reference", "native", "both"))
    p.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "corpus":
        result = corpus_mod.build_corpus(args.pages, args.root, offline=args.offline)
        print(
            json.dumps(
                {"corpus_digest": result["corpus_digest"], "pilot": result["pilot"]["examples"]},
                indent=1,
            )
        )
    elif args.command == "fixtures":
        result = corpus_mod.build_fixture_corpus(args.root, args.revision)
        print(result["corpus_digest"])
    elif args.command == "run":
        corpus = json.loads((args.corpus / "corpus.json").read_text())
        if args.all_fixtures:
            ids = [e["id"] for e in corpus["examples"]]
        else:
            ids = args.examples or corpus["pilot"]["examples"]
        extra = json.loads(args.provenance.read_text()) if args.provenance else {}
        extra["candidate_label"] = args.label
        run = run_corpus(
            args.corpus,
            args.run_root,
            args.python,
            ids,
            timeout_s=args.timeout,
            provenance_extra=extra,
            analysis=args.analysis,
        )
        print(
            json.dumps(
                {
                    "candidate_id": run["candidate_id"],
                    "figures": len(run["figures"]),
                    "status": _counts(run),
                },
                indent=1,
            )
        )
    elif args.command == "ready":
        write_ready(
            args.output,
            [(k, Path(c), Path(r)) for k, c, r in args.run],
            [(k, Path(c), Path(r)) for k, c, r in args.superseded],
            analysis=args.analysis,
        )
        print(args.output)
    elif args.command == "analyze":
        from .replay import analyze_ready

        print(
            analyze_ready(
                args.ready.resolve(),
                args.output.absolute(),
                python=args.python,
                examples=args.examples or None,
                check_standalone=not args.no_standalone_check,
            )
        )
    elif args.command == "validate":
        validate_corpus(json.loads((args.corpus / "corpus.json").read_text()), args.corpus)
        if args.run_root:
            validate_run(json.loads((args.run_root / "run.json").read_text()), args.run_root)
        print("valid")
    elif args.command == "launch":
        from .launch import LaunchRefused, LaunchRegistry, start

        try:
            plans = LaunchRegistry.load(args.ready).plan(args.example, args.figure, args.mode)
        except LaunchRefused as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 2
        if args.dry_run:
            print(json.dumps([{"mode": p.mode, "source": str(p.source)} for p in plans]))
            return 0
        launched = [start(plan) for plan in plans]
        print(
            json.dumps(
                [
                    {"pid": item.process.pid, "mode": item.plan.mode, "work": str(item.work)}
                    for item in launched
                ]
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
