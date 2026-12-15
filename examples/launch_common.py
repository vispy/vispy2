"""Shared command-line output handling for the six first-release examples."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

import vispy2 as vp


def arguments(description: str, name: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--backend", choices=("matplotlib", "datoviz"), default="matplotlib")
    parser.add_argument("--output", type=Path, default=Path(f"{name}.png"))
    args = parser.parse_args()
    allowed = {".png"} if args.backend == "datoviz" else {".png", ".svg", ".pdf"}
    if args.output.suffix.lower() not in allowed:
        parser.error(f"{args.backend} output must use one of: {', '.join(sorted(allowed))}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    return args


def run(make_figure: Callable[[], vp.Figure], description: str, name: str) -> Path:
    args = arguments(description, name)
    make_figure().savefig(args.output, backend=args.backend)
    return args.output
