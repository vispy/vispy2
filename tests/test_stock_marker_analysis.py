"""Call-through observation for immutable stock marker batches."""

from types import SimpleNamespace
import numpy as np
import pytest
from tools.upstream_gallery import analysis as an


@pytest.mark.parametrize("outcome", ["success", "null", "failed-attach"])
def test_stock_marker_identity_and_native_array_observation(outcome):
    rec = an.DatovizRecorder()
    rec.installed = True
    adapter = object()
    positions = np.array([[0.0, 0.0], [1.0, 1.0]])
    indices = np.array([0, 5], np.uint32)
    edges = np.array([[255, 0, 0, 128], [0, 255, 255, 127]], np.uint8)

    def emit(adapter, visual):
        def construct(*args, **kwargs):
            return object() if outcome != "null" else None

        api = an._RecordingApi(SimpleNamespace(stock_marker_v1=construct), rec)
        assert api.stock_marker_v1.__wrapped__ is construct
        handle = api.stock_marker_v1(
            object(),
            positions,
            indices,
            np.array([1.0, 2.0]),
            6,
            profile=2,
            face_rgba8=None,
            edge_rgba8=edges,
            stroke_width_px=1.5,
            quarter_turns=0,
            revision=3,
            canvas_to_logical_scale=2.0,
        )
        if outcome == "failed-attach":
            raise ValueError("failed to attach")
        return handle

    wrapped = rec._context("add_stock_marker_visual", emit)
    visual = SimpleNamespace(id="markers")
    if outcome == "failed-attach":
        with pytest.raises(ValueError, match="failed to attach"):
            wrapped(adapter, visual)
    else:
        wrapped(adapter, visual)
    sha = an.sha256(indices.tobytes())
    indices[:] = 99
    result = rec.record(adapter)
    assert result["native_visual_objects"] == int(outcome == "success")
    (row,) = result["visuals"]
    assert row["physical_frameplan_trace"] == "unavailable"
    if outcome == "success":
        assert row["native_items"] == 2
        assert row["datoviz_visuals"] == ["stock_marker_v1"]
    else:
        assert row["native_items"] is None
        assert not row["datoviz_visuals"]
    (trace,) = row["constructor_attempts"]
    assert trace["source_count"] == 6 and trace["revision"] == 3
    assert trace["arrays"]["face_rgba8"] is None
    assert trace["arrays"]["source_indices"]["sha256"] == sha


def test_semantic_marker_paint_keeps_full_precision():
    gp = pytest.importorskip("gsp.protocol")
    if not hasattr(gp, "StockMarkerBatchV1"):
        pytest.skip("stock marker profile unavailable")
    visual = gp.StockMarkerBatchV1(
        "opaque",
        np.array([[0.25, 0.875]]),
        np.array([4], np.uint32),
        np.array([3.5]),
        gp.StockMarkerStyleV1(
            gp.StockMarkerProfile.TRIANGLE_ROUND, quarter_turns=3, stroke_width_px=100 / 72
        ),
        5,
        face_rgba8=np.array([[19, 53, 124, 255]], np.uint8),
        edge_rgba8=np.array([[1, 2, 3, 200]], np.uint8),
        revision=2**53 + 1,
    )
    row = an.visual_record(visual)
    assert row["source_indices"] == [4]
    assert row["params"]["revision"] == 2**53 + 1
    assert row["params"]["style"] == {
        "profile": "triangle-round",
        "quarter_turns": 3,
        "stroke_width_px": 100 / 72,
    }
    assert row["stock_arrays"]["positions"]["sha256"] == an.sha256(visual.positions.tobytes())
