"""The review page's rendering-analysis reader on the two real on-disk formats.

The fixtures are unmodified artifacts: a raw capture analysis
(``vispy2.figure-analysis.v1``, written in the process that saved the native
screenshot) and a replay record (``vispy2.figure-analysis-record.v1``, which
wraps the analysis levels) for lines_bars_and_markers/stem_plot#fig00, and a
raw capture analysis of a native refusal (statistics/errorbars_and_boxes#fig00).
The reader block of app.js is evaluated on its own in Node.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "tools/review_web_assets/app.js"
DATA = Path(__file__).parent / "data/review_analysis"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

STEM = "lines_bars_and_markers/stem_plot#fig00"
CAPTURE_INFO = {
    "status": "measured",
    "observation": "capture",
    "reason": "observed while the saved screenshot was captured",
    "url": "/media/upstream/0/run/artifacts/lines_bars_and_markers__stem_plot/datoviz/figure-00.analysis.json",
}
REPLAY_INFO = {
    "status": "measured",
    "observation": "replay",
    "reason": "replay reproduced the saved screenshots byte for byte",
    "url": "/media/upstream/0/analysis/figures/lines_bars_and_markers__stem_plot--fig00.json",
}
HARNESS = """
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
%s
process.stdout.write(JSON.stringify(cases.map(([doc, info, f]) => normalizeAnalysis(doc, info, f))));
"""


def load(name: str) -> dict:
    return json.loads((DATA / name).read_text())


def stem_figure() -> dict:
    sha = load("stem_plot-fig00.capture.json")["capture"]["screenshot_sha256"]
    return {"id": STEM, "figure_index": 0, "native": {"status": "passed", "image_sha256": sha}}


def normalize(*cases: tuple) -> list[dict]:
    source = APP.read_text()
    block = source[
        source.index("// BEGIN analysis-reader") : source.index("// END analysis-reader")
    ]
    out = subprocess.run(
        [NODE, "-e", HARNESS % block],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(out.stdout)


def test_actual_fixtures_are_the_two_schemas():
    capture = load("stem_plot-fig00.capture.json")
    replay = load("stem_plot-fig00.replay.json")
    assert capture["schema"] == "vispy2.figure-analysis.v1" and capture["analyzer_version"] == 1
    assert "analysis" not in capture and "status" not in capture
    assert replay["schema"] == "vispy2.figure-analysis-record.v1"
    assert replay["observation"] == "replay" and set(replay["analysis"]) >= {"gsp", "datoviz"}


def test_capture_and_replay_normalize_to_the_same_levels_with_distinct_observations():
    capture, replay = normalize(
        (load("stem_plot-fig00.capture.json"), CAPTURE_INFO, stem_figure()),
        (load("stem_plot-fig00.replay.json"), REPLAY_INFO, stem_figure()),
    )
    assert capture["ok"] and replay["ok"]
    assert capture["observation"] == "capture" and replay["observation"] == "replay"
    assert capture["label"] == "Measured at capture" and replay["label"] == "Measured"
    assert "not by a replay" in capture["reason"]
    assert replay["reason"] == "replay reproduced the saved screenshots byte for byte"
    assert capture["provenance"]["capture_status"] == "passed"
    assert replay["provenance"]["correspondence"]
    for result in (capture, replay):
        a = result["analysis"]
        assert sorted(v["type"] for v in a["gsp"]["visuals"]) == [
            "PathVisual",
            "PathVisual",
            "PointVisual",
        ]
        assert a["datoviz"]["observed"] and a["datoviz"]["native_visual_objects"] == 3
        assert sum(len(ax["artists"]) for ax in a["matplotlib"]["axes"]) == 3
        assert result["refusal"] is None
    assert "undefined" not in json.dumps([capture["label"], replay["label"]])


def test_capture_of_a_native_refusal_keeps_only_the_matplotlib_level():
    doc = load("errorbars_and_boxes-fig00.capture.json")
    figure = {
        "id": "statistics/errorbars_and_boxes#fig00",
        "figure_index": 0,
        "native": {"status": "unsupported", "image_sha256": None},
    }
    info = {**CAPTURE_INFO, "status": "partial"}
    (result,) = normalize((doc, info, figure))
    assert result["ok"] and result["label"] == "Partial, at capture"
    assert result["analysis"]["extraction"] is None and result["analysis"]["gsp"] is None
    assert "PatchCollection" in result["refusal"]
    # A refused capture can never be presented as measured.
    (measured,) = normalize((doc, CAPTURE_INFO, figure))
    assert not measured["ok"] and "contradicts" in measured["error"]


def mutate(doc: dict, path: str, value) -> dict:
    doc = copy.deepcopy(doc)
    *parents, last = path.split(".")
    node = doc
    for key in parents:
        node = node[key]
    if value is DELETE:
        del node[last]
    else:
        node[last] = value
    return doc


DELETE = object()


def test_malformed_or_mismatched_records_are_rejected_by_name():
    capture = load("stem_plot-fig00.capture.json")
    replay = load("stem_plot-fig00.replay.json")
    f = stem_figure()
    cases = {
        "not a JSON object": ([], CAPTURE_INFO, f),
        "not a JSON object ": (None, CAPTURE_INFO, f),
        "unsupported analysis schema (missing)": (
            mutate(capture, "schema", DELETE),
            CAPTURE_INFO,
            f,
        ),
        "unsupported analysis schema vispy2.figure-analysis.v2": (
            mutate(capture, "schema", "vispy2.figure-analysis.v2"),
            CAPTURE_INFO,
            f,
        ),
        "unsupported capture analyzer version 2": (
            mutate(capture, "analyzer_version", 2),
            CAPTURE_INFO,
            f,
        ),
        "expects replay observation": (capture, REPLAY_INFO, f),
        "expects capture observation": (replay, CAPTURE_INFO, f),
        "does not describe figure index 0": (mutate(capture, "figure_index", 1), CAPTURE_INFO, f),
        "does not describe figure index 0 ": (
            mutate(replay, "figure_index", DELETE),
            REPLAY_INFO,
            f,
        ),
        "capture outcome is missing": (mutate(capture, "capture", DELETE), CAPTURE_INFO, f),
        "contradicts the figure status partial": (
            capture,
            {**CAPTURE_INFO, "status": "partial"},
            f,
        ),
        "different native screenshot": (
            mutate(capture, "capture.screenshot_sha256", "0" * 64),
            CAPTURE_INFO,
            f,
        ),
        "Matplotlib level is missing": (mutate(capture, "matplotlib", DELETE), CAPTURE_INFO, f),
        "GSP level has no visuals": (mutate(capture, "gsp.visuals", DELETE), CAPTURE_INFO, f),
        "GSP scene without an extraction": (
            mutate(capture, "extraction", None),
            CAPTURE_INFO,
            f,
        ),
        "marked measured but has no observed": (
            mutate(capture, "datoviz", None),
            CAPTURE_INFO,
            f,
        ),
        f"describes x#fig00, not {STEM}": (mutate(replay, "figure_id", "x#fig00"), REPLAY_INFO, f),
        f"describes (missing), not {STEM}": (mutate(replay, "figure_id", DELETE), REPLAY_INFO, f),
        "unknown replay status (missing)": (mutate(replay, "status", DELETE), REPLAY_INFO, f),
        "replay status partial contradicts": (mutate(replay, "status", "partial"), REPLAY_INFO, f),
        "unknown replay status bogus": (mutate(replay, "status", "bogus"), REPLAY_INFO, f),
        "it has no analysis levels": (mutate(replay, "analysis", DELETE), REPLAY_INFO, f),
        "unavailable replay still carries": (
            mutate(replay, "status", "unavailable"),
            {**REPLAY_INFO, "status": "unavailable"},
            f,
        ),
        "replayed against a different native screenshot": (
            mutate(replay, "identity.saved_screenshots.datoviz", "0" * 64),
            REPLAY_INFO,
            f,
        ),
        "no analysis metadata": (capture, None, f),
    }
    results = normalize(*cases.values())
    for expected, result in zip(cases, results, strict=True):
        assert result["ok"] is False, expected
        assert expected.strip() in result["error"], (expected, result["error"])
        assert "undefined" not in result["error"] and "null" not in result["error"], result


def test_unavailable_replay_without_levels_is_accepted_as_unavailable():
    replay = mutate(load("stem_plot-fig00.replay.json"), "status", "unavailable")
    replay = mutate(replay, "analysis", DELETE)
    (result,) = normalize((replay, {**REPLAY_INFO, "status": "unavailable"}, stem_figure()))
    assert result["ok"] and result["analysis"] is None and result["label"] == "Unavailable"


def test_page_reads_the_analysis_through_the_reader():
    script = APP.read_text()
    body = script[script.index("function analysisBody(") :]
    body = body[: body.index("function provenanceDetails(")]
    assert "normalizeAnalysis(doc, info, f)" in body
    assert "Analysis rejected." in body
    # The page never reads wrapper-only fields from the raw document.
    for field in ("doc.status", "doc.analysis", "doc.native_capture", "doc.identity"):
        assert field not in body, field
    assert "analysisBody(doc, info, f)" in script
