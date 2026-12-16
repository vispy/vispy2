"""Publish only the checked IDs, public explanations and native previews to a local build."""

import argparse
import json
import shutil
from pathlib import Path

REASONS = {
    "stock_marker_unsupported": "This marker style still needs desktop rendering.",
    "distance field": "This custom marker requires distance fields unavailable in the browser build.",
    "legends in aligned grids": "The legend needs desktop layout measurements for this grid.",
    "surface_quad_unsupported": "This surface needs quadrilateral rendering unavailable in the browser build.",
    "_NonalternatingBoundaries": "These axes do not share a grid the browser can reproduce.",
    "at least one data panel": "The browser could not identify a data panel in this figure.",
}


def publish(results: Path, site: Path) -> None:
    db = json.loads((site / "catalog.json").read_text())
    modes = ["vispy2", "gsp", "datoviz"]
    expected = [
        r["id"]
        for r in db["figures"]
        if r.get("native") and not db["scripts"][r["script"]]["blocked"]
    ] + modes
    records = [json.loads(line) for line in (results / "scan.jsonl").read_text().splitlines()]
    if [r["id"] for r in records] != expected:
        raise ValueError("Incomplete or mismatched scan")
    live = [r["id"] for r in records if r.get("frame") and r.get("visible")]
    if live != json.loads((results / "live.json").read_text()) or not set(modes) <= set(live):
        raise ValueError("Unverified scan")
    reasons = {}
    for r in records:
        if r["id"] in live:
            continue
        reasons[r["id"]] = next(
            (message for key, message in REASONS.items() if key in r.get("output", "")),
            "The browser check did not confirm a visible plot.",
        )
    (site / "samples").mkdir(exist_ok=True)
    for mode in modes:
        name = f"{mode}.webp"
        shutil.copyfile(results / "samples" / name, site / "samples" / name)
    (site / "live.json").write_text(json.dumps({"live": live, "reasons": reasons}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("site", type=Path)
    args = parser.parse_args()
    publish(args.results, args.site)
