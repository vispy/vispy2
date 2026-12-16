"""Per-figure rendering analysis: actual accounting, replay correspondence, source views."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from tests import test_review_upstream as fx  # noqa: E402
from tools import review_upstream as up  # noqa: E402
from tools import review_web as web  # noqa: E402
from tools.upstream_gallery import analysis as an  # noqa: E402
from tools.upstream_gallery import harness, replay  # noqa: E402


# Source views ----------------------------------------------------------------


def test_standalone_variant_inserts_backend_selection_before_pyplot():
    source = '"""Doc."""\n\nimport numpy as np\nimport matplotlib.pyplot as plt\n\nplt.plot([1])\n'
    variant, line = replay.standalone_variant(source)
    assert line == 4
    lines = variant.splitlines()
    assert lines[3:5] == [line_.rstrip("\n") for line_ in replay.STANDALONE_LINES]
    assert "\n".join(lines[:3] + lines[5:]) + "\n" == source
    assert 'matplotlib.use("module://vispy2.mpl_native")' in variant


@pytest.mark.parametrize(
    "source",
    [
        "import numpy as np\nprint(np.pi)\n",
        "def f():\n    import matplotlib.pyplot as plt\n    return plt\n",
    ],
)
def test_standalone_variant_needs_a_top_level_pyplot_import(source):
    assert replay.standalone_variant(source) is None


def test_from_import_of_pyplot_is_recognised():
    variant, line = replay.standalone_variant("from matplotlib import pyplot as plt\n")
    assert line == 1 and variant.endswith("from matplotlib import pyplot as plt\n")


def test_generated_diff_applies_exactly(tmp_path):
    corpus = tmp_path / "corpus"
    (corpus / "sources").mkdir(parents=True)
    data = b"# demo\nimport matplotlib.pyplot as plt\nplt.plot([1, 2])\nplt.show()\n"
    (corpus / "sources/demo.py").write_bytes(data)
    example = {"id": "cat/demo", "source_file": "sources/demo.py", "source_sha256": fx.sha(data)}
    record = replay.write_sources(example, corpus, tmp_path / "out")
    out = tmp_path / "out"
    assert (out / "original.py").read_bytes() == data
    assert record["original"]["sha256"] == fx.sha(data)
    # What the runner executed is the original: an empty diff, stated as such.
    assert record["executed"] == {
        "identical_to_original": True,
        "diff": "",
        "policy": replay.EXECUTION_POLICY,
    }
    diff = (out / "vispy2_native.diff").read_text()
    assert [t for t in diff.splitlines() if t.startswith("-") and not t.startswith("---")] == []
    added = [t[1:] for t in diff.splitlines() if t.startswith("+") and not t.startswith("+++")]
    assert added == [line_.rstrip("\n") for line_ in replay.STANDALONE_LINES]
    if shutil.which("patch"):
        work = tmp_path / "apply"
        work.mkdir()
        shutil.copy(out / "original.py", work / "demo.py")
        subprocess.run(
            ["patch", "-s", "demo.py", str(out / "vispy2_native.diff")], cwd=work, check=True
        )
        assert (work / "demo.py").read_bytes() == (out / "vispy2_native.py").read_bytes()


def test_source_bytes_must_match_the_manifest(tmp_path):
    (tmp_path / "s.py").write_text("import matplotlib.pyplot\n")
    with pytest.raises(ValueError, match="differ"):
        replay.write_sources(
            {"id": "x", "source_file": "s.py", "source_sha256": "0" * 64}, tmp_path, tmp_path / "o"
        )


# Replay correspondence ---------------------------------------------------------


def doc(shot, digest="d1"):
    return {
        "capture": {"screenshot_sha256": shot},
        "data_digest": digest,
        "matplotlib": {"axes": [{}], "figure_artists": []},
    }


SAVED = {
    "id": "cat/x#fig00",
    "example_id": "cat/x",
    "matplotlib": {"status": "passed", "screenshot_sha256": "ref"},
    "datoviz": {"status": "passed", "screenshot_sha256": "nat"},
}


def test_correspondence_requires_identical_screenshots_and_data():
    ok = replay.correspond(SAVED, {"analysis_doc": doc("ref")}, {"analysis_doc": doc("nat")})
    assert all(ok.values())
    fresh = replay.correspond(
        SAVED, {"analysis_doc": doc("other", "d2")}, {"analysis_doc": doc("other2", "d2")}
    )
    assert not fresh["agg_screenshot"] and not fresh["native_screenshot"]
    split = replay.correspond(
        SAVED, {"analysis_doc": doc("ref")}, {"analysis_doc": doc("nat", "d2")}
    )
    assert not split["data_digest"]
    refused = {**SAVED, "datoviz": {"status": "unsupported", "diagnostic": "E: no"}}
    same = {"status": "unsupported", "diagnostic": "E: no", "analysis_doc": doc(None)}
    assert replay.correspond(refused, {"analysis_doc": doc("ref")}, same)["native_status"]
    other = {**same, "diagnostic": "E: other"}
    assert not replay.correspond(refused, {"analysis_doc": doc("ref")}, other)["native_status"]


def test_unreproducible_capture_gets_no_analysis(tmp_path):
    analysis = {"matplotlib": {"axes": [{}], "figure_artists": []}, "data_digest": "d2"}
    replays = {
        "agg": {"figures": [{"index": 0, "analysis_doc": {**doc("fresh", "d2"), **analysis}}]},
        "native": {"figures": [{"index": 0, "analysis_doc": {**doc("fresh2", "d2"), **analysis}}]},
    }
    run = {"candidate_id": "c", "provenance": {"harness_sha256": "h"}}
    entry = replay._figure_record(
        SAVED, run, {"run_sha256": "r"}, replays, [], tmp_path, {"source_sha256": "s"}
    )
    record = json.loads((tmp_path / entry["file"]).read_text())
    assert entry["status"] == record["status"] == "unavailable"
    assert "unseeded" in record["status_reason"] and "analysis" not in record
    good = {
        "agg": {
            "figures": [
                {"index": 0, "analysis_doc": {**doc("ref"), **analysis, "data_digest": "d1"}}
            ]
        },
        "native": {
            "figures": [
                {"index": 0, "analysis_doc": {**doc("nat"), **analysis, "data_digest": "d1"}}
            ]
        },
    }
    entry = replay._figure_record(
        SAVED, run, {"run_sha256": "r"}, good, [], tmp_path, {"source_sha256": "s"}
    )
    record = json.loads((tmp_path / entry["file"]).read_text())
    assert record["status"] == "measured" and record["analysis"]["data_digest"] == "d1"
    assert record["identity"]["run_sha256"] == "r" and record["identity"]["candidate_id"] == "c"


def test_runtime_mismatch_makes_the_replay_unavailable(tmp_path):
    run = {"candidate_id": "c", "provenance": {}}
    entry = replay._figure_record(
        SAVED,
        run,
        {"run_sha256": "r"},
        {"agg": None, "native": None},
        ["numpy 2.0 != 2.1"],
        tmp_path,
        {},
    )
    assert entry["status"] == "unavailable" and "numpy" in entry["status_reason"]


def test_analysis_runs_only_the_exact_harness_bytes(tmp_path):
    spec = {"mode": "agg", "analysis_harness": harness.__file__}
    with pytest.raises(RuntimeError, match="differ"):
        an.run_with_analysis({**spec, "analysis_harness_sha256": "0" * 64})


def test_analysis_leaves_the_harness_and_its_identity_unchanged():
    # Launches and capture identities hash harness.py: analysis must not edit it.
    source = Path(harness.__file__).read_text()
    assert "analysis" not in source
    assert replay.HARNESS == Path(harness.__file__) and replay.ANALYSIS == Path(an.__file__)


def test_analysis_entry_point_observes_a_real_agg_capture(tmp_path):
    """The analysis entry runs the unchanged harness; the screenshot is unaffected."""
    import sys

    from tools.upstream_gallery.runner import run_child

    script = tmp_path / "demo.py"
    script.write_text(
        "import matplotlib.pyplot as plt\nfig, ax = plt.subplots()\n"
        "ax.stem([1, 2, 3], [3, 1, 2])\nplt.show()\n"
    )
    results = {}
    for name, entry in (("plain", replay.HARNESS), ("analysis", replay.ANALYSIS)):
        work = tmp_path / name
        for sub in ("work", "out", "mplconfig", "home"):
            (work / sub).mkdir(parents=True)
        spec = {
            "mode": "agg",
            "source": str(script),
            "expected_sha256": fx.sha(script.read_bytes()),
            "out_dir": str(work / "out"),
            "work_dir": str(work / "work"),
            "analysis_harness": str(replay.HARNESS),
            "analysis_harness_sha256": fx.sha(replay.HARNESS.read_bytes()),
        }
        outcome = run_child(Path(sys.executable), spec, work, work / "log", 120, harness=entry)
        assert outcome.result is not None, (work / "log").read_text()
        figure = outcome.result["figures"][0]
        shot = (work / "out" / figure["screenshot"]).read_bytes()
        results[name] = (fx.sha(shot), figure)
    assert results["plain"][0] == results["analysis"][0]
    assert "analysis" not in results["plain"][1]
    doc = json.loads((tmp_path / "analysis/out" / results["analysis"][1]["analysis"]).read_text())
    assert doc["capture"]["screenshot_sha256"] == results["analysis"][0]
    roles = {(a["role"] or {}).get("label") for a in doc["matplotlib"]["axes"][0]["artists"]}
    assert {"stem: markerline", "stem: stemlines", "stem: baseline"} <= roles


# Actual Matplotlib -> extraction -> GSP accounting (CPU only) ------------------


@pytest.fixture
def traced(monkeypatch):
    from matplotlib.axes import Axes

    # The tracer patches Axes class methods; monkeypatch restores the originals.
    for name in an.TRACED_METHODS:
        if hasattr(Axes, name):
            monkeypatch.setattr(Axes, name, getattr(Axes, name))
    tracer = an.RoleTracer()
    tracer.install()
    return tracer


def _bxp_figure():
    np.random.seed(19680801)
    stats = []
    for shift in (0, 1, 2):
        stats.append(
            {
                "med": shift,
                "q1": shift - 1,
                "q3": shift + 1,
                "whislo": shift - 2,
                "whishi": shift + 2,
                "fliers": [shift + 5] if shift == 1 else [],
                "label": str(shift),
            }
        )
    fig, axes = plt.subplots(1, 2)
    for ax in axes:
        ax.bxp(stats)  # line boxes: drawable on every tree that has this tool
    return fig


def test_bxp_roles_extraction_and_visual_mapping(traced):
    from vispy2.mpl_bridge.semantic import SemanticImportError, compile_figure, extract_figure

    fig = _bxp_figure()
    try:
        inventory = an.matplotlib_inventory(fig, traced)
        assert len(inventory["axes"]) == 2
        for ax in inventory["axes"]:
            roles = {}
            for artist in ax["artists"]:
                label = (artist["role"] or {}).get("label")
                roles[label] = roles.get(label, 0) + 1
            assert roles["bxp: boxes"] == 3 and roles["bxp: medians"] == 3
            assert roles["bxp: whiskers"] == 6 and roles["bxp: caps"] == 6
            assert roles["bxp: fliers"] == 3
        snapshot = extract_figure(fig)
        extraction = an.extraction_record(snapshot)
        role = {
            a["source_id"]: (a["role"] or {}).get("label")
            for ax in inventory["axes"]
            for a in ax["artists"]
        }
        vertices = {
            a["source_id"]: a["geometry"].get("vertices")
            for ax in inventory["axes"]
            for a in ax["artists"]
        }
        for ax in extraction["axes"]:
            fliers = [a for a in ax["artists"] if role[a["source_id"]] == "bxp: fliers"]
            # Two flier lines are empty and never become drawn artists; the one
            # real outlier is extracted, or refused on trees that lack the feature.
            empty = [f for f in fliers if vertices[f["source_id"]] == 0]
            assert len(fliers) == 3 and len(empty) == 2
            assert all(f["status"] != "extracted" for f in empty)
        drawn = [
            a["source_id"]
            for ax in extraction["axes"]
            for a in ax["artists"]
            if role[a["source_id"]] == "bxp: fliers" and a["status"] == "extracted"
        ]
        try:
            compiled = compile_figure(fig)
        except SemanticImportError as exc:
            pytest.skip(f"this tree refuses the figure natively, no GSP scene: {exc}")
        record = an.gsp_record(compiled, snapshot)
        markers = [v for v in record["visuals"] if v["type"] == "MarkerVisual"]
        # Only the real outliers become markers: one marker each, none for empty fliers.
        assert len(markers) == len(drawn) and all(v["items"] == 1 for v in markers)
        assert all(m.get("verified", True) for m in record["mapping"])
        mapped = {s for m in record["mapping"] for s in m["sources"]}
        assert all(
            a["source_id"] in mapped
            for ax in extraction["axes"]
            for a in ax["artists"]
            if a["status"] == "extracted"
        )
    finally:
        plt.close(fig)


def test_stem_markers_and_stemlines_are_counted_from_actual_arrays(traced):
    from vispy2.mpl_bridge.semantic import compile_figure, extract_figure

    fig, ax = plt.subplots()
    x = np.linspace(0.1, 2 * np.pi, 41)
    ax.stem(x, np.exp(np.sin(x)), markerfmt="D")
    try:
        inventory = an.matplotlib_inventory(fig, traced)
        labels = {(a["role"] or {}).get("label"): a for a in inventory["axes"][0]["artists"]}
        assert {"stem: markerline", "stem: stemlines", "stem: baseline"} <= set(labels)
        assert labels["stem: markerline"]["type"] == "Line2D"
        snapshot = extract_figure(fig)
        record = an.gsp_record(compile_figure(fig), snapshot)
        by_source = {}
        for m in record["mapping"]:
            for s in m["sources"]:
                by_source.setdefault(s, []).append(m["visual"])
        visuals = {v["id"]: v for v in record["visuals"]}
        marker_visuals = [visuals[v] for v in by_source[labels["stem: markerline"]["source_id"]]]
        assert [(v["type"], v["items"]) for v in marker_visuals] == [("MarkerVisual", 41)]
        stem_visuals = [visuals[v] for v in by_source[labels["stem: stemlines"]["source_id"]]]
        assert [(v["type"], v["items"], v["item_unit"]) for v in stem_visuals] == [
            ("PathVisual", 41, "paths")
        ]
    finally:
        plt.close(fig)


def test_batched_rectangles_are_verified_by_data_identity(traced):
    from vispy2.mpl_bridge.semantic import compile_figure, extract_figure

    fig, ax = plt.subplots()
    ax.bar([1, 2, 3], [3, 1, 2], linewidth=0)
    try:
        snapshot = extract_figure(fig)
        mapping = an.map_visuals(compile_figure(fig).scene, snapshot)
        batches = [m for m in mapping if m["visual"].startswith("mpl:bars:")]
        assert batches and all(m["verified"] for m in batches)
        assert sum(len(m["sources"]) for m in batches) == 3
    finally:
        plt.close(fig)


def test_unrecognised_artists_get_no_guessed_role(traced):
    fig, ax = plt.subplots()
    ax.add_line(matplotlib.lines.Line2D([0, 1], [0, 1], label="boxes"))
    try:
        artist = an.matplotlib_inventory(fig, traced)["axes"][0]["artists"][0]
        assert artist["role"] is None or "bxp" not in artist["role"]["label"]
    finally:
        plt.close(fig)


# Review attachment: metadata only ---------------------------------------------


@pytest.fixture
def pilot(tmp_path):
    return tmp_path, fx.write_ready(tmp_path, [fx.make_run(tmp_path)])


def attach(base: Path, ready: Path, mutate=None) -> Path:
    """Write a replay-style analysis bundle for every figure of a fixture pilot."""
    data = json.loads(ready.read_text())
    root = base / "analysis"
    figures, sources = {}, {}
    for item in data["runs"]:
        run = json.loads((Path(item["run_root"]) / "run.json").read_text())
        corpus = json.loads((Path(item["corpus_root"]) / "corpus.json").read_text())
        by_id = {e["id"]: e for e in corpus["examples"]}
        for saved in run["figures"]:
            example = by_id[saved["example_id"]]
            slug = example["id"].replace("/", "__")
            sources[example["id"]] = replay.write_sources(
                example, Path(item["corpus_root"]), root / "sources" / slug
            )
            name = saved["id"].replace("/", "__").replace("#", "--") + ".json"
            record = {
                "schema": replay.RECORD_SCHEMA,
                "figure_id": saved["id"],
                "status": "measured",
                "identity": {"run_sha256": item["run_sha256"], "candidate_id": run["candidate_id"]},
                "analysis": {"note": "<script>alert(1)</script>"},
            }
            if mutate:
                mutate(saved, record)
            (root / "figures").mkdir(parents=True, exist_ok=True)
            (root / "figures" / name).write_text(json.dumps(record))
            figures[saved["id"]] = {
                "status": record["status"],
                "status_reason": "replay reproduced the saved screenshots byte for byte",
                "file": f"figures/{name}",
                "sha256": fx.sha((root / "figures" / name).read_bytes()),
            }
    manifest = {"schema": replay.BUNDLE_SCHEMA, "figures": figures, "sources": sources}
    (root / "analysis.json").write_text(json.dumps(manifest))
    data["analysis"] = {"root": str(root), "sha256": fx.sha((root / "analysis.json").read_bytes())}
    out = base / "pilot-ready-analysis.json"
    out.write_text(json.dumps(data))
    return out


def test_missing_analysis_is_reported_as_absent(pilot):
    base, ready = pilot
    item = fx.figure(fx.review(ready, base / "state").snapshot([]), "original:cat/simple#fig00")
    assert item["analysis"]["status"] == "absent" and item["analysis"]["url"] is None
    assert item["sources"]["original_url"] == item["source"]
    assert item["sources"]["executed"]["identical_to_original"] is True


def test_analysis_is_attached_per_figure_without_changing_identities(pilot):
    base, ready = pilot
    key = "original:cat/simple#fig00"
    plain = fx.review(ready, base / "state")
    fx.save(plain, key, "approve", "screenshots match")
    before = {
        f["key"]: (f["fingerprint"], f["content_fingerprint"])
        for f in plain.snapshot([])["figures"]
    }
    feedback = (base / "state" / "upstream-feedback.json").read_bytes()
    enriched = fx.review(attach(base, ready), base / "state")
    snapshot = enriched.snapshot([])
    after = {f["key"]: (f["fingerprint"], f["content_fingerprint"]) for f in snapshot["figures"]}
    assert after == before
    approved = fx.figure(snapshot, key)
    assert approved["feedback"]["verdict"] == "approve" and not approved["feedback"]["stale"]
    assert (base / "state" / "upstream-feedback.json").read_bytes() == feedback
    # Multi-figure examples: each figure gets its own record.
    first = fx.figure(snapshot, "original:cat/multi#fig00")["analysis"]
    second = fx.figure(snapshot, "original:cat/multi#fig01")["analysis"]
    assert first["status"] == "measured" and first["url"] != second["url"]
    served = json.loads(enriched.media_file(second["url"][len("/media/") :]).read_text())
    assert served["figure_id"] == "cat/multi#fig01"
    sources = approved["sources"]
    for name in ("original_url", "standalone_url", "diff_url"):
        assert enriched.media_file(sources[name][len("/media/") :]).is_file()
    diff = enriched.media_file(sources["diff_url"][len("/media/") :]).read_text()
    assert "+import matplotlib" in diff


def test_analysis_bound_to_another_run_is_not_shown(pilot):
    base, ready = pilot

    def other(saved, record):
        record["identity"]["run_sha256"] = "elsewhere"

    item = fx.figure(
        fx.review(attach(base, ready, other), base / "state").snapshot([]),
        "original:cat/simple#fig00",
    )
    assert item["analysis"]["status"] == "absent" and item["analysis"]["url"] is None


def test_analysis_files_are_hash_checked_and_contained(pilot):
    base, ready = pilot
    enriched = attach(base, ready)
    r = fx.review(enriched, base / "state")
    url = fx.figure(r.snapshot([]), "original:cat/simple#fig00")["analysis"]["url"]
    relative = url[len("/media/") :]
    assert r.media_file(relative).is_file()
    for bad in (
        relative.replace("figures/", "figures/../../"),
        relative.rsplit("/", 2)[0] + "/analysis.json",
    ):
        with pytest.raises(up.UpstreamError):
            r.media_file(bad)
    r.media[relative][0].write_text("{}")
    with pytest.raises(up.UpstreamError):
        r.media_file(relative)
    (base / "analysis" / "analysis.json").write_text("{}")
    with pytest.raises(up.UpstreamError, match="analysis"):
        fx.review(enriched, base / "state2")


def test_freeze_copies_the_analysis_bundle(pilot):
    base, ready = pilot
    frozen = up.freeze(attach(base, ready), base / "frozen")
    data = json.loads(frozen.read_text())
    assert data["analysis"]["root"] == str(base / "frozen" / "analysis")
    r = fx.review(frozen, base / "state")
    url = fx.figure(r.snapshot([]), "original:cat/simple#fig00")["analysis"]["url"]
    assert str(r.media_file(url[len("/media/") :])).startswith(str(base / "frozen"))


def test_ui_renders_analysis_and_sources_as_text_only():
    script = (web.ASSETS / "app.js").read_text()
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script
    body = script[script.index("function renderUpstreamFigure(") :]
    order = [
        body.index("upReviewBar(main, f, next);"),
        body.index("upMedia(f,'reference'), upMedia(f,'native')"),
        body.index("upRuns(main, f);"),
        body.index("upRendering(main, f);"),
        body.index("upSources(main, f);"),
    ]
    assert order == sorted(order)
    for text in (
        "How this figure is rendered",
        "'GPU draw calls', 'not measured'",
        "Diff against the original: empty (no changes).",
        "Generated diff",
        "not a modification the runner applied",
        # A native refusal is shown as not reached, never as zero counts.
        "not reached: ${n.refusal",
        # Marker visuals carry a "shape" field: statistics need an array shape and dtype.
        "Array.isArray(value.shape) && value.dtype",
    ):
        assert text in script
    assert '".diff"' in Path(web.__file__).read_text()


def test_harness_random_state_is_shown_apart_from_the_empty_script_diff(tmp_path):
    item = fx.make_run(tmp_path)
    path = Path(item["run_root"]) / "run.json"
    run = json.loads(path.read_text())
    state = {
        "seed": 19680801,
        "stdlib_random": True,
        "numpy_legacy_global": True,
        "state_sha256": "ab",
    }
    for record in run["figures"]:
        record["matplotlib"]["random_state"] = dict(state)
        record["datoviz"]["random_state"] = (
            dict(state, state_sha256="cd") if record["figure_index"] else dict(state)
        )
    path.write_text(json.dumps(run))
    item["run_sha256"] = fx.sha(path.read_bytes())
    snapshot = fx.review(fx.write_ready(tmp_path, [item]), tmp_path / "state").snapshot([])
    same = fx.figure(snapshot, "original:cat/simple#fig00")["sources"]["executed"]
    assert same["identical_to_original"] is True
    assert (
        same["random_state"]["seed"] == 19680801 and same["random_state"]["same_for_both_backends"]
    )
    differs = fx.figure(snapshot, "original:cat/multi#fig01")["sources"]["executed"]["random_state"]
    assert differs["same_for_both_backends"] is False
    script = (web.ASSETS / "app.js").read_text()
    assert "randomStateNote(executed.random_state)" in script


def test_figure_title_guide_is_recorded_with_its_band():
    from vispy2.mpl_bridge.semantic import compile_figure, extract_figure

    fig, axes = plt.subplots(2)
    for ax in axes:
        ax.plot([0, 1], [0, 1])
    fig.suptitle("Stacked")
    try:
        record = an.gsp_record(compile_figure(fig), extract_figure(fig))
        (title,) = [g for g in record["guides"] if g["group"] == "figure_title_guides"]
        assert (title["id"], title["type"]) == ("mpl:figure-title", "FigureTitleGuide")
        assert title["params"]["text"] == "Stacked"
        assert "native-figure-title" in {d["code"] for d in record["diagnostics"]}
    finally:
        plt.close(fig)


def test_recording_api_preserves_ctypes_call_metadata_and_results():
    import ctypes

    native = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int)(lambda value: value + 1)
    observed = []
    recorder = SimpleNamespace(observe=lambda *args: observed.append(args))
    api = an._RecordingApi(SimpleNamespace(dvz_increment=native), recorder)
    call = api.dvz_increment
    assert call.argtypes is native.argtypes
    assert call.restype is native.restype
    assert call.__wrapped__ is native
    assert call(4) == 5
    assert observed == [("dvz_increment", (4,), 5)]
    call.errcheck = lambda result, function, args: result + 10
    assert native.errcheck is call.errcheck
    assert call(4) == 15


def test_recording_api_preserves_real_formula_capability_diagnostics():
    markup = pytest.importorskip("gsp_datoviz._text_markup")
    native = pytest.importorskip("datoviz")
    observed = an._RecordingApi(native, an.DatovizRecorder())
    assert markup.datoviz_text_markup_diagnostics(observed) == (
        markup.datoviz_text_markup_diagnostics(native)
    )


def test_composed_guides_are_attributed_to_their_guide_id(monkeypatch):
    session = pytest.importorskip("gsp_datoviz.session")
    import gsp_datoviz.protocol_renderer as renderer_module
    import gsp_datoviz.visual_lowering as lowering

    # Keep every hook the recorder installs restorable.
    for module in (session, renderer_module):
        monkeypatch.setattr(module, "import_datoviz_v04", module.import_datoviz_v04)
    for name in dir(lowering):
        if name.startswith("add_") and name.endswith("_visual"):
            monkeypatch.setattr(lowering, name, getattr(lowering, name))
    recorder = an.DatovizRecorder()

    def fake(native_call):
        def realize(renderer, guide):
            recorder.observe(native_call, (), None)

        return realize

    monkeypatch.setattr(session, "add_legend_guide", fake("dvz_text"))
    monkeypatch.setattr(session, "add_figure_title", fake("dvz_panel_title"))
    recorder.install()
    adapter = object()
    session.add_legend_guide(adapter, SimpleNamespace(id="mpl:legend:0"))
    session.add_figure_title(adapter, SimpleNamespace(id="mpl:figure-title"))
    visuals = {v["gsp_visual"]: v for v in recorder.record(adapter)["visuals"]}
    assert visuals["mpl:legend:0"]["adapter_method"] == "add_legend_guide"
    assert visuals["mpl:figure-title"]["adapter_method"] == "add_figure_title"
    assert visuals["mpl:figure-title"]["other_calls"] == ["dvz_panel_title"]
    assert visuals["mpl:figure-title"]["datoviz_visuals"] == []
    assert recorder.record(adapter)["unattributed_constructor_calls"] == {}


def test_legend_artist_maps_to_its_legend_guide():
    from vispy2.mpl_bridge.semantic import compile_figure, extract_figure

    fig, ax = plt.subplots()
    ax.bar([0, 1], [1, 2], color=["red", "blue"], label=["a", "b"])
    ax.legend()
    try:
        snapshot = extract_figure(fig)
        legend_id = snapshot.axes[0].legend["artist_id"]
        rows = an.extraction_record(snapshot)["axes"][0]["artists"]
        (row,) = [r for r in rows if r["source_id"] == legend_id]
        assert (row["kind"], row["status"]) == ("legend", "guide")
        record = an.gsp_record(compile_figure(fig), snapshot)
        (guide_map,) = [m for m in record["mapping"] if m["relation"] == "guide"]
        assert guide_map["sources"] == [legend_id]
        (guide,) = [g for g in record["guides"] if g["group"] == "legend_guides"]
        assert guide_map["visual"] == guide["id"]
    finally:
        plt.close(fig)


@pytest.mark.parametrize("triangular", [False, True])
def test_contour3d_digest_tracks_source_geometry_across_projection(triangular):
    fig, ax = plt.subplots(subplot_kw={"projection": "3d"})
    try:
        x, y = np.meshgrid(np.arange(4), np.arange(4))
        z = x + y
        contour = (
            ax.tricontour(x.ravel(), y.ravel(), z.ravel()) if triangular else ax.contour(x, y, z)
        )
        before = an.data_digest(fig)
        fig.canvas.draw()
        assert an.data_digest(fig) == before
        vertices, codes = next(pair for pair in contour._3dverts_codes if len(pair[0]))
        vertices[0, 2] += 1
        assert an.data_digest(fig) != before
        vertices[0, 2] -= 1
        if codes is not None:
            codes[0] += 1
            assert an.data_digest(fig) != before
    finally:
        plt.close(fig)


@pytest.mark.parametrize(
    "bad", ["zero", "omitted", "axes_mismatch", "one_role", "session", "damaged"]
)
def test_unproved_composition_cannot_downgrade_to_ordinary(bad):
    a = doc("ref")
    b = doc("nat")
    native = {"analysis_doc": b}
    if bad == "zero":
        a["matplotlib"]["axes"] = b["matplotlib"]["axes"] = []
    elif bad == "omitted":
        a.pop("matplotlib")
    elif bad == "axes_mismatch":
        b["matplotlib"]["axes"] = []
    elif bad == "one_role":
        b["composition"] = {}
    elif bad == "session":
        native["session_type"] = "unknown.FigureCompositionSession"
    else:
        b["matplotlib"]["axes"] = None
    checks = replay.correspond(SAVED, {"analysis_doc": a}, native)
    assert checks == dict(
        agg_screenshot=True, native_screenshot=True, data_digest=True, figure_composition=False
    )


def test_marker_symbol_accounting_separates_instances_from_contours():
    from gsp.protocol import CoordinateSpace, MarkerSymbol, MarkerVisual

    visual = MarkerVisual(
        "glyphs",
        np.zeros((100, 2)),
        fill_colors=np.full((100, 4), 255, np.uint8),
        coordinate_space=CoordinateSpace.DATA,
        shape=MarkerSymbol("path", ((0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.0, 0.0)), (1, 2, 2, 79)),
    )
    record = an.visual_record(visual)
    assert record["items"] == 100
    params = record["params"]
    assert "shape" not in params
    assert params["symbol"]["vertices"] == 4
    assert params["symbol"]["contours"] == 1
