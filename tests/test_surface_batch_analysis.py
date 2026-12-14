"""CPU witnesses for surface batches; no native contexts or inferred draw counts."""

from dataclasses import make_dataclass
from types import ModuleType, SimpleNamespace
import sys

import numpy as np
import pytest

from tools.upstream_gallery import analysis as an


def draw(counts, *, generation=3, batch=0):
    first = 0
    members = []
    for rank, count in enumerate(counts):
        members.append(
            SimpleNamespace(
                generation=generation,
                panel_id="panel",
                view_id="view",
                visual_id=f"v{batch}:{rank}",
                revision=7,
                attachment_index=rank + 5,
                rank=rank,
                batch=batch,
                first=first,
                polygon_ids=tuple(range(count)),
                count=count,
            )
        )
        first += count
    return SimpleNamespace(
        members=tuple(members),
        positions=np.zeros((first, 4, 3), np.float32),
        fills=np.zeros((first, 4), np.uint8),
        edges=np.ones((first, 4), np.uint8),
        widths=np.ones(first, np.float32),
        style=SimpleNamespace(join="round", miter_limit=4.0, order=0.0),
    )


def recorder():
    result = an.DatovizRecorder()
    result.installed = True
    return result


def emitter(rec, *, failure=None, native=True):
    def emit(adapter, prepared):
        if failure == "before":
            raise ValueError("late invalid member")
        handle = None if failure == "null_constructor" else object()
        if native:
            api = an._RecordingApi(SimpleNamespace(dvz_surface_quads=lambda *a, **k: handle), rec)
            result = api.dvz_surface_quads(
                object(),
                prepared.positions,
                prepared.fills,
                prepared.edges,
                prepared.widths,
                prepared.style.join,
                prepared.style.miter_limit,
                count=len(prepared.positions),
            )
            assert result is handle
        if failure == "attach":
            raise RuntimeError("attachment failed")
        return None if failure == "null_return" else handle

    return rec._surface_context(emit)


def test_632_logical_sources_one_constructor_and_exact_slices():
    rec, adapter = recorder(), object()
    prepared = draw([1] * 264 + [2] * 120 + [3] * 248)
    handle = emitter(rec)(adapter, prepared)
    result = rec.record(adapter)
    assert result["native_visual_objects"] == 1
    assert len(result["visuals"]) == 632
    (batch,) = result["surface_batches"]
    assert (batch["quads"], batch["source_corners"], batch["expanded_rows"]) == (1248, 4992, 7488)
    assert batch["constructor_attempts"][0]["count"] == 1248
    assert batch["datoviz_visuals"] == ["dvz_surface_quads"]
    assert all(not row["datoviz_visuals"] and not row["uploads"] for row in result["visuals"])
    assert {row["surface_batch_ref"] for row in result["visuals"]} == {batch["batch_ref"]}
    assert rec.handles[id(handle)][0] == id(adapter)
    assert sum(m["count"] for m in batch["members"]) == 1248
    assert batch["members"][-1]["first"] + batch["members"][-1]["count"] == 1248
    assert batch["logical_emitter_witness"] and batch["native_constructor_trace"]
    assert batch["c_constructor_trace"] == batch["physical_frameplan_trace"] == "unavailable"
    assert result["draw_calls"] == "not measured"
    assert result["physical_frameplan_trace"]["available"] is False


@pytest.mark.parametrize("counts", [[1], [65536], [65536, 1]])
def test_singletons_maximum_and_multiple_batches(counts):
    rec, adapter = recorder(), object()
    for index, count in enumerate(counts):
        emitter(rec)(adapter, draw([count], batch=index))
    result = rec.record(adapter)
    assert result["native_visual_objects"] == len(counts)
    assert [b["quads"] for b in result["surface_batches"]] == counts
    assert len({v["surface_batch_ref"] for v in result["visuals"]}) == len(counts)
    # Full local polygon identities survive the compact legacy serializer's 8-item cutoff.
    assert len(result["visuals"][0]["surface_slice"]["polygon_ids"]) == counts[0]


def test_source_identity_and_metadata_are_owned_snapshots():
    rec, adapter = recorder(), object()
    prepared = draw([2, 2])
    prepared.members[0].visual_id = "long:" + "x" * 140
    emitter(rec)(adapter, prepared)
    expected = an.sha256(prepared.positions.tobytes())
    prepared.positions[:] = 99
    prepared.members[0].polygon_ids = (99, 99)
    prepared.members[0].revision = 100
    result = rec.record(adapter)
    a, b = result["visuals"]
    assert a["surface_slice"]["polygon_ids"] == b["surface_slice"]["polygon_ids"] == [0, 1]
    assert a["gsp_visual"] != b["gsp_visual"] and len(a["gsp_visual"]) > 120
    assert a["surface_slice"]["revision"] == 7
    assert a["surface_slice"]["generation"] == 3
    assert a["surface_slice"]["attachment_index"] == 5
    assert result["surface_batches"][0]["prepared_arrays"]["positions"]["sha256"] == expected


@pytest.mark.parametrize("failure", ["before", "attach", "null_constructor", "null_return"])
def test_failed_attempts_do_not_publish_binding_or_native_objects(failure):
    rec, adapter = recorder(), object()
    call = emitter(rec, failure=failure)
    if failure in {"before", "attach"}:
        with pytest.raises((ValueError, RuntimeError)):
            call(adapter, draw([2]))
    else:
        assert call(adapter, draw([2])) is None
    result = rec.record(adapter)
    assert result["visuals"] == [] and result["native_visual_objects"] == 0
    (batch,) = result["surface_batches"]
    assert not batch["logical_emitter_witness"] and not batch["datoviz_visuals"]
    assert batch["status"] in {"failed", "null_return"}
    if failure == "attach":
        assert batch["constructor_attempts"][0]["success"]
    assert not rec.context


def test_logical_emitter_without_constructor_is_not_native_or_physical_trace():
    rec, adapter = recorder(), object()
    emitter(rec, native=False)(adapter, draw([2]))
    result = rec.record(adapter)
    (batch,) = result["surface_batches"]
    assert batch["logical_emitter_witness"]
    assert not batch["native_constructor_trace"]
    assert result["native_visual_objects"] == 0
    assert not result["physical_frameplan_trace"]["available"]
    assert result["draw_calls"] == "not measured"


def test_partial_emission_retains_success_only_and_adapter_scope():
    rec, adapter, other = recorder(), object(), object()
    emitter(rec)(adapter, draw([1]))
    with pytest.raises(RuntimeError):
        emitter(rec, failure="attach")(adapter, draw([2], batch=1))
    emitter(rec)(other, draw([4]))
    result = rec.record(adapter)
    assert result["native_visual_objects"] == 1
    assert len(result["visuals"]) == 1 and len(result["surface_batches"]) == 2
    assert rec.record(other)["surface_batches"][0]["quads"] == 4


def test_install_wraps_named_dynamic_helpers_and_preserves_return(monkeypatch):
    package = ModuleType("gsp_datoviz")
    package.__path__ = []
    monkeypatch.setitem(sys.modules, "gsp_datoviz", package)
    modules = {}
    for name in ("session", "protocol_renderer", "visual_lowering", "_surface_quads"):
        module = ModuleType(f"gsp_datoviz.{name}")
        monkeypatch.setitem(sys.modules, module.__name__, module)
        setattr(package, name, module)
        modules[name] = module
    for name in ("session", "protocol_renderer"):
        modules[name].import_datoviz_v04 = lambda: SimpleNamespace()
    handle = object()
    modules["_surface_quads"].emit_surface_draw = lambda renderer, draw: handle
    rec = an.DatovizRecorder()
    rec.install()
    adapter = object()
    assert modules["_surface_quads"].emit_surface_draw(adapter, draw([1])) is handle
    assert rec.record(adapter)["visuals"][0]["gsp_visual"] == "v0:0"


def test_legacy_record_and_non_surface_visual_schema_unchanged():
    rec, adapter = recorder(), object()
    visual = SimpleNamespace(id="v")

    def lower(adapter, visual):
        rec.observe("dvz_mesh", (), object())
        rec.observe("dvz_visual_set_data", (object(), "position", np.zeros((3, 3))), None)

    rec._context("add_mesh_visual", lower)(adapter, visual)
    assert rec.record(adapter) == {
        "observed": True,
        "error": None,
        "visuals": [
            {
                "gsp_visual": "v",
                "gsp_type": "SimpleNamespace",
                "adapter_method": "add_mesh_visual",
                "datoviz_visuals": ["dvz_mesh"],
                "native_items": 3,
                "native_item_unit": "uploaded position rows",
                "uploads": {"position": {"shape": [3, 3], "dtype": "float64"}},
                "other_calls": [],
            }
        ],
        "native_visual_objects": 1,
        "unattributed_constructor_calls": {},
        "draw_calls": "not measured",
    }
    cls = make_dataclass("PointVisual", [("id", str), ("positions", object)])
    row = an.visual_record(cls("v", np.zeros((3, 3))))
    assert row["vertices"] == row["items"] == 3
    assert "quads" not in row
    surface = make_dataclass("SurfaceQuadVisual", [("id", str), ("positions", object)])
    row = an.visual_record(surface("s", np.zeros((2, 4, 3))))
    assert (row["items"], row["vertices"], row["expanded_rows"]) == (2, 8, 12)


@pytest.mark.parametrize("failure", [False, True])
def test_legacy_singleton_helper_counts_only_successfully_attached_objects(failure):
    rec, adapter = recorder(), object()
    prepared = draw([3])
    handle = object()
    api = an._RecordingApi(SimpleNamespace(dvz_surface_quads=lambda *a, **k: handle), rec)

    def legacy(adapter, visual):
        api.dvz_surface_quads(
            object(),
            prepared.positions,
            prepared.fills,
            prepared.edges,
            prepared.widths,
            2,
            4.0,
            count=3,
        )
        if failure:
            raise RuntimeError("failed attachment")
        return handle

    lowered = rec._context("add_surface_quad_visual", legacy)
    if failure:
        with pytest.raises(RuntimeError):
            lowered(adapter, SimpleNamespace(id="legacy"))
    else:
        assert lowered(adapter, SimpleNamespace(id="legacy")) is handle
    result = rec.record(adapter)
    assert result["native_visual_objects"] == (0 if failure else 1)
    (visual,) = result["visuals"]
    assert visual["surface_status"] == ("failed" if failure else "attached")
    assert visual["constructor_attempts"][0]["count"] == 3
    assert visual["constructor_attempts"][0]["join"] == 2
    assert visual["physical_frameplan_trace"] == "unavailable"
    assert result["draw_calls"] == "not measured"
