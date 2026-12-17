"""Statistics, cross-backend validation and the website JSON document."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from io import BytesIO
from statistics import median
from typing import Any

import numpy as np

SCHEMA = "vispy2.desktop-benchmark.v1"
REVIEW_CORRELATION = 0.8
MIN_PUBLICATION_REPEATS = 5
MIN_PUBLICATION_FRAMES = 60
LIMITATIONS = (
    "Single host; results do not generalize to other GPUs, drivers, sizes or figures.",
    "Values are per-frame completion latencies of a closed loop with one frame in flight. "
    "They are not display frame rates and must not be inverted into FPS claims.",
    "Window completion is not photon time: compositor and scan-out delays are not observed.",
    "Window latencies may include swapchain or compositor pacing; offscreen ones do not.",
    "resident scenarios bypass the pyplot limit API, which QtAgg cannot do; their reference "
    "is the same view change on QtAgg through set_xlim/set_ylim.",
    "Native styling, layout and antialiasing are adapted, not pixel-identical to Agg.",
    "The wheel scenario has native-controller views, so it is never compared with QtAgg.",
    "Peak RSS covers the whole process, including validation, and excludes GPU memory.",
)


def summarize(samples: Sequence[float]) -> dict[str, float | int | None]:
    values = np.asarray(samples, dtype=float)
    if values.size == 0 or not np.all(np.isfinite(values)) or np.any(values <= 0):
        raise ValueError("samples must be positive, finite and non-empty")
    p50, p90, p95, p99 = np.percentile(values, (50, 90, 95, 99))
    return {
        "n": int(values.size),
        "min": float(values.min()),
        "p50": float(p50),
        "p90": float(p90),
        "p95": float(p95),
        # A tail percentile needs enough samples to be more than the maximum.
        "p99": float(p99) if values.size >= 100 else None,
        "max": float(values.max()),
    }


def _ink(png: bytes) -> np.ndarray[Any, Any]:
    from PIL import Image

    rgb = np.asarray(Image.open(BytesIO(png)).convert("RGB"), dtype=float)
    return 1 - rgb.min(axis=2) / 255


def compare_pixels(reference: bytes, candidate: bytes, block: int = 20) -> dict[str, Any]:
    """Shape and ink checks; block correlation only flags pairs for human review."""
    a, b = _ink(reference), _ink(candidate)
    result: dict[str, Any] = {
        "shape_equal": a.shape == b.shape,
        "ink_reference": float((a > 0.1).mean()),
        "ink_candidate": float((b > 0.1).mean()),
        "block_correlation": None,
    }
    if a.shape == b.shape:
        h, w = (n // block * block for n in a.shape)
        blocks = [
            i[:h, :w].reshape(h // block, block, w // block, block).mean(axis=(1, 3)).ravel()
            for i in (a, b)
        ]
        if all(v.std() > 0 for v in blocks):
            result["block_correlation"] = float(np.corrcoef(blocks[0], blocks[1])[0, 1])
    correlation = result["block_correlation"]
    result["valid"] = bool(
        result["shape_equal"] and min(result["ink_reference"], result["ink_candidate"]) > 0.001
    )
    result["needs_review"] = correlation is None or correlation < REVIEW_CORRELATION
    return result


def aggregate(runs: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group successful runs; spread is across process medians, not pooled frames."""
    groups: dict[tuple[str, int, str, str], list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        if run["status"] == "ok":
            groups[run["workload"], run["size"], run["scenario"], run["backend"]].append(run)
    rows = []
    for (workload, size, scenario, backend), members in sorted(groups.items()):
        medians = [summarize(m["samples_ms"])["p50"] for m in members]
        centre = [m for m in medians if isinstance(m, float)]
        rows.append(
            {
                "workload": workload,
                "size": size,
                "scenario": scenario,
                "backend": backend,
                "processes": len(members),
                "completed_per_second": median(m["completed_per_second"] for m in members),
                "latency_ms": summarize([s for m in members for s in m["samples_ms"]]),
                "process_median_ms": {
                    "median": median(centre),
                    "min": min(centre),
                    "max": max(centre),
                },
                "first_frame_ms": median(m["first_frame_ms"] for m in members),
                "peak_rss_mib": median(m["peak_rss_mib"] for m in members),
            }
        )
    return rows


def ratios(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """QtAgg/native latency ratios within one completion boundary only."""
    index = {(r["workload"], r["size"], r["scenario"], r["backend"]): r for r in rows}
    result = []
    for row in rows:
        surface, _, path = row["scenario"].partition("-")
        if row["backend"] != "native" or path == "wheel":
            continue
        base = index.get((row["workload"], row["size"], f"{surface}-authored", "qtagg"))
        if base is None:
            continue
        ours, theirs = row["process_median_ms"], base["process_median_ms"]
        result.append(
            {
                "workload": row["workload"],
                "size": row["size"],
                "scenario": row["scenario"],
                "reference": f"qtagg {surface}-authored",
                "same_script": path == "authored",
                "latency_ratio": theirs["median"] / ours["median"],
                "range": [theirs["min"] / ours["max"], theirs["max"] / ours["min"]],
            }
        )
    return result


def publication_issues(
    runs: Sequence[dict[str, Any]],
    pixels: Sequence[dict[str, Any]],
    compared: Sequence[dict[str, Any]],
    settings: dict[str, Any],
) -> list[str]:
    """Reasons this document must not be used as a published result."""
    issues = []
    if settings["repeats"] < MIN_PUBLICATION_REPEATS:
        issues.append(f"fewer than {MIN_PUBLICATION_REPEATS} processes per case")
    if settings["frames"] < MIN_PUBLICATION_FRAMES:
        issues.append(f"fewer than {MIN_PUBLICATION_FRAMES} measured frames per process")
    if not settings["host_label"]:
        issues.append("no --host-label describing CPU, GPU, driver and display")
    if not compared:
        issues.append("no native/QtAgg comparison was measured")
    failed = sum(r["status"] != "ok" for r in runs)
    if failed:
        issues.append(f"{failed} run(s) failed")
    if any(
        r["scenario"].startswith("window") and r["qt_platform"] == "offscreen"
        for r in runs
        if r["status"] == "ok"
    ):
        issues.append("window scenarios used the Qt offscreen platform")
    hashes: dict[tuple[str, int], set[str]] = defaultdict(set)
    for r in runs:
        if r["status"] == "ok":
            hashes[r["workload"], r["size"]].add(r["data_sha256"])
    if any(len(v) > 1 for v in hashes.values()):
        issues.append("source data differ between runs")
    if compared and not pixels:
        issues.append("no cross-backend image validation")
    if any(not p["valid"] for p in pixels):
        issues.append("image validation failed")
    if any(p["needs_review"] for p in pixels):
        issues.append("image pairs need visual review")
    return issues
