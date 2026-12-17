"""Extract desktop window summaries for the website. Retain all publication caveats."""

import argparse
import json
from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path


def summarize(inputs, draft):
    result = {"cases": [], "issues": []}
    seen = set()
    for path in inputs:
        doc = json.loads(path.read_text())
        if doc["schema"] != "vispy2.desktop-benchmark.v1":
            raise ValueError("Unexpected benchmark schema")
        if not doc["publication"]["ready"]:
            if not draft or set(doc["publication"]["issues"]) != {"image pairs need visual review"}:
                raise ValueError(doc["publication"]["issues"])
            result["issues"] = doc["publication"]["issues"]
        for key in ("environment", "limitations"):
            if result.setdefault(key, doc[key]) != doc[key]:
                raise ValueError(f"Incompatible {key}")
        settings = {k: v for k, v in doc["settings"].items() if k not in ("workloads", "sizes")}
        if result.setdefault("settings", settings) != settings:
            raise ValueError("Incompatible benchmark settings")
        if any(r["status"] != "ok" for r in doc["runs"]):
            raise ValueError("Incomplete run")
        for workload in doc["settings"]["workloads"]:
            for size in doc["settings"]["sizes"]:
                if (workload, size) in seen:
                    raise ValueError("Duplicate benchmark")
                seen.add((workload, size))
                rows = {
                    r["scenario"] + "-" + r["backend"]: r
                    for r in doc["summary"]
                    if r["workload"] == workload and r["size"] == size
                }
                ordered = [
                    rows[key]
                    for key in (
                        "window-authored-qtagg",
                        "window-authored-native",
                        "window-resident-native",
                    )
                ]
                for r in ordered:
                    if (
                        r["processes"] != settings["repeats"]
                        or r["latency_ms"]["n"] != settings["frames"] * settings["repeats"]
                        or not r["completed_per_second"] > 0
                    ):
                        raise ValueError("Incomplete case")
                result["cases"].append({"workload": workload, "size": size, "rows": ordered})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fps", type=Path, help="Verified X11 data and navigation frames")
    parser.add_argument("site", type=Path)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument(
        "--draft", action="store_true", help="Allow visual-review flags for loopback only"
    )
    args = parser.parse_args()
    docs = summarize(args.inputs, args.draft)
    if args.fps:
        from benchmarks.fps import summarize as summarize_fps

        frames = json.loads(args.fps.read_text())
        if frames["environment"] != docs["environment"]:
            raise ValueError("FPS and diagnostics must come from matching builds")
        if frames["repeats"] < 5 or frames["frames"] < 48:
            raise ValueError("Need five processes and at least 48 frames")
        if summarize_fps(frames["runs"], frames["repeats"], frames["frames"]) != frames["results"]:
            raise ValueError("FPS observations and summary differ")
        docs["fps"] = {key: value for key, value in frames.items() if key != "runs"}
    source = Path(__file__).resolve().parents[1] / "benchmarks"
    with ZipFile(args.site / "benchmarks.zip", "w", compression=ZIP_DEFLATED) as z:
        for path in [
            *source.glob("*.py"),
            *source.glob("tests/*.py"),
            source / "README.md",
            source / "matplotlibrc",
        ]:
            z.write(path, path.relative_to(source.parent))
        z.write(source.parent / "LICENSE", "LICENSE")
        z.write(source.parent / "tools/check_mpl_semantic.py", "tools/check_mpl_semantic.py")
    (args.site / "performance.json").write_text(json.dumps(docs, allow_nan=False))
