"""Saved-artifact verification for zero-axes captures and their fresh replays."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .manifest import contained, sha256_file

SESSION = "gsp_datoviz.figure_composition.DatovizFigureCompositionSession"
CHECK = "figure_composition"
ROLES = ("agg", "native")
_UNOBSERVED = object()


def _expect(ok):
    if not ok:
        raise ValueError("unverified figure composition correspondence")


def _hash(value):
    _expect(type(value) is str and re.fullmatch("[0-9a-f]{64}", value))


def _digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


def _unique(items):
    result = {}
    for k, v in items:
        _expect(k not in result)
        result[k] = v
    return result


def read_document(path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def _zero(doc):
    inv = doc["matplotlib"]
    _expect(type(inv["axes"]) is list and type(inv["figure_artists"]) is list)
    return not inv["axes"]


def applies(saved, docs, actual_session=_UNOBSERVED):
    """Determine applicability independently of any derived pass flags."""
    if saved["datoviz"]["status"] != "passed":
        return False
    zero = [_zero(d) for d in docs]
    signals = [
        *zero,
        any("composition" in d or "composition_error" in d for d in docs),
        "composition_verified" in saved,
        "composition_session" in saved["datoviz"],
        "composition_count" in saved["datoviz"],
        bool(type(actual_session) is str and actual_session.endswith("FigureCompositionSession")),
    ]
    if not any(signals):
        return False
    _expect(all(zero) and all(type(d.get("composition")) is dict for d in docs))
    _expect(
        saved["datoviz"]["composition_session"] == SESSION
        and (actual_session is _UNOBSERVED or actual_session == SESSION)
    )
    return True


def _installed_proof(native, branch):
    """Match the actual loaded dependency receipt to this installed run."""
    from importlib import metadata

    proof = native["installed_dependency_proof"]
    abi = proof["native_abi"]
    records = proof["installed_records"]
    required = {
        "gsp-core": {"gsp/protocol/figure_composition.py", "gsp/protocol/canvas_size.py"},
        "datoviz": {"datoviz/_ctypes.py", "datoviz/raw.py", "datoviz/libdatoviz.so"},
        "matplotlib": {"matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf"},
        "Pillow": {"PIL/__init__.py", "PIL/Image.py", "PIL/ImageFile.py", "PIL/PngImagePlugin.py"},
    }
    _expect(set(records) == set(required))
    for name, members in required.items():
        dist = metadata.distribution(name)
        entry = records[name]
        root = Path(dist.locate_file("")).resolve()
        _expect(
            entry["distribution"] == dist.name
            and entry["version"] == dist.version
            and entry["root"] == str(root)
            and set(entry["members"]) == members
        )
        metadata_keys = {
            f.as_posix()
            for f in dist.files or ()
            if f.parent.name.endswith(".dist-info") and f.name in ("METADATA", "RECORD")
        }
        _expect(len(metadata_keys) == 2 and set(entry["metadata_sha256"]) == metadata_keys)
        for key in members | metadata_keys:
            file = contained(root, key)
            _expect(
                sha256_file(file) == entry["members" if key in members else "metadata_sha256"][key]
            )
            if key.endswith(".dist-info/RECORD"):
                _expect(entry["metadata_sha256"][key] == branch["installed"][name][1])
    _expect(
        proof["font_sha256"]
        == native["font_sha256"]
        == records["matplotlib"]["members"]["matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf"]
    )
    _expect(
        proof["native_library_sha256"]
        == native["library_sha256"]
        == records["datoviz"]["members"]["datoviz/libdatoviz.so"]
    )
    _hash(abi["contract_sha256"])
    _expect(
        abi["mapped_executable_inode_checked"] is True
        and abi["library_path"] == str(Path(records["datoviz"]["root"]) / "datoviz/libdatoviz.so")
        and type(abi["layout_count"]) is int
        and abi["layout_count"] > 0
        and {
            "dvz_scene",
            "dvz_app",
            "dvz_view_render_once",
            "dvz_view_capture_png",
            "dvz_app_destroy",
            "dvz_scene_destroy",
        }
        <= set(abi["symbols"])
        and all(type(value) is int and value > 0 for value in abi["symbols"].values())
    )


def _validate_doc(doc, saved, role):
    key = "matplotlib" if role == "agg" else "datoviz"
    request = saved[key]
    branch = doc["composition"]
    index = saved["figure_index"]
    _expect(branch["seal"] == _digest({k: v for k, v in branch.items() if k != "seal"}))
    _expect(
        branch["schema"] == "vispy2.figure-composition-observation.v1"
        and branch["role"] == doc["mode"] == role
        and branch["script"] == saved["source_sha256"]
        and type(branch["index"]) is int
        and branch["index"] == doc["figure_index"] == index
    )
    _hash(branch["script"])
    _hash(branch["source_key"])
    _hash(branch["png"])
    _expect(
        doc["capture"]["status"] == request["status"] == "passed"
        and request["native_render_verified"] is (role == "native")
        and request["capture_method"] == ("agg_savefig" if role == "agg" else "gsp_session_capture")
        and type(index) is int
        and type(doc["figure_index"]) is int
        and doc["capture"]["screenshot"] == f"figure-{index:02d}.png"
        and doc["capture"]["screenshot_sha256"] == request["screenshot_sha256"] == branch["png"]
    )
    from gsp._composition.evidence import digest

    from vispy2.mpl_bridge._figure_observation import _identity

    _expect(branch["installed"] == _identity())
    src = branch["source"]
    _expect(digest(src) == branch["source_key"])
    _expect(
        src["schema"] == "figure-private-source-1"
        and src["program_id"] == branch["owner"]
        and src["dpi"] == doc["matplotlib"]["dpi"]
        and branch["rgba"]["shape"] == [src["height"], src["width"], 4]
    )
    _hash(branch["rgba"]["sha256"])
    for package in (
        "python",
        "vispy2",
        "gsp-core",
        "gsp-datoviz",
        "datoviz",
        "matplotlib",
        "numpy",
        "Pillow",
    ):
        version, stamp = branch["installed"][package]
        _expect(type(version) is str and version)
        _hash(stamp)
    rows = src["items"]
    _expect(1 <= len(rows) <= 16 and len({r["source"] for r in rows}) == 1)
    _expect(len(src["order"]) == len(set(src["order"])) == len(rows))
    _expect(src["order"] == [r["id"] for r in sorted(rows, key=lambda r: (r["z"], r["ordinal"]))])
    kinds = {"Text", "FigureImage"}
    for ix, (row, artist) in enumerate(zip(rows, doc["matplotlib"]["figure_artists"], strict=True)):
        _expect(
            row["source"] == artist["type"]
            and row["source"] in kinds
            and row["ordinal"] == ix
            and row["owner"] == src["program_id"]
            and type(row["visible"]) is bool
            and row["id"] == src["order"][row["sorted_index"]]
        )
        _hash(row["normalized"])
        proof = row["proof"]
        if row["source"] == "Text":
            text = "".join(map(chr, proof["codepoints"]))
            _expect(
                text.startswith(artist["text"])
                and proof["font"] == src["font"]
                and proof["utf8"] == hashlib.sha256(text.encode()).hexdigest()
            )
        else:
            _expect(
                "mask" in proof
                and "alpha" in proof
                and "limits" in proof
                and proof["origin"] in ("lower", "upper")
                and proof["norm"] in ("linear", "bypass")
                and (proof["lut"] is not None) == (proof["norm"] == "linear")
            )
            _hash(proof["source"]["sha256"])
            _hash(proof["material"]["sha256"])
    if rows[0]["source"] == "FigureImage":
        for row, oracle in zip(rows, branch["oracle"], strict=True):
            proof = row["proof"]
            _expect(
                row["id"] == oracle["id"]
                and oracle["raw"] == proof["source"]
                and oracle["full"] == proof["material"]
            )
            if row["visible"]:
                _expect(
                    oracle["edges"] == proof["visible_edges"]
                    and (oracle["crop"] or {}).get("sha256") == proof["visible_sha256"]
                )
    elif role == "agg":
        for row, measure in zip(rows, branch["oracle"], strict=True):
            _expect(measure["id"] == row["id"])
            if row["visible"]:
                _expect(
                    measure["advance"] > 0
                    and measure["utf8"] == row["proof"]["utf8"]
                    and len(measure["ink"]) == 4
                    and len(measure["baseline"]) == 2
                )
                _hash(measure["rgba"])
            else:
                _expect(measure == {"id": row["id"], "hidden": True} and measure["hidden"] is True)
    else:
        _expect(branch["oracle"] == [])
    if role == "agg":
        _expect(branch["publication"] is None and branch["session_type"] is None)
        return
    pub = branch["publication"]
    _expect(
        branch["session_type"] == SESSION
        and doc["gsp"] is None
        and doc["extraction"] is None
        and doc["datoviz"] is None
        and pub["stage"] == "native"
        and pub["semantic"] == src["semantic"]
        and pub["revision"] == src["revision"] == pub["generation"]
        and pub["generation"] + 1 == request["composition_count"]
        and pub["font"] == src["font"]
        and pub["program_id"] == src["program_id"]
        and pub["output_dpi"] == src["dpi"]
        and pub["device_scale"] == 1
        and pub["actual_size"] == [src["width"], src["height"]]
    )
    _expect(
        pub["schema"] == "figure-private-observation-1"
        and pub["witness"] == _digest({k: v for k, v in pub.items() if k != "witness"})
        and pub["reference_size"] == pub["actual_size"]
        and pub["background"] == src["background"]
        and pub["capabilities"] == src["required"]
        and type(request["composition_count"]) is int
        and type(pub["generation"]) is int
        and type(src["revision"]) is int
        and src["revision"] >= 0
    )
    native = pub["observed"]
    _expect(
        pub["png"] == native["png_sha256"] == branch["png"]
        and native["teardown"]
        and native["scratch_removed"] is True
        and 2 <= len(native["submissions"]) <= 4
    )
    _hash(native["library_sha256"])
    _installed_proof(native, branch)
    from gsp._composition.observations import verify_resources

    verify_resources(native)
    _expect(
        native["provider"] == "datoviz.native.private.figure_composition.v1"
        and native["font_sha256"] == src["font"]
        and native["target"]
        == dict(width=src["width"], height=src["height"], output_dpi=src["dpi"], device_scale=1)
        and native["submissions"][-2]["resources"] == native["submissions"][-1]["resources"]
        and native["submissions"][-2]["serial_after"] == native["submissions"][-1]["serial_before"]
    )
    if rows[0]["source"] == "FigureImage":
        frame = native["resolved_image_frame_check"]
        _expect(
            frame["tolerance"] == frame["max_byte_error"] == 0
            and frame["expected_rgba_sha256"]
            == frame["observed_rgba_sha256"]
            == branch["rgba"]["sha256"]
            == pub["pixel_composition"]["rgba"]
        )
        _expect(pub["pixel_composition"]["rule"] == "native-u8-rounded")
    for d in native["submissions"][-2:]:
        _expect(
            d["serial_after"] == d["serial_before"] + 1
            and d["png_sha256"] == branch["png"]
            and d["status"] == 0
            and d["capture_status"] == 0
        )
    by_id = {r["id"]: r for r in rows}
    oracle_by_id = {r["id"]: r for r in branch["oracle"]}
    for ident, row, paint in zip(src["order"], native["items"], pub["paint"], strict=True):
        source = by_id[ident]
        proof = source["proof"]
        _expect(
            ident == row["id"] == paint["id"]
            and row["outcome"] == source["outcome"] == paint["outcome"]
            and row["ordinal"] == source["ordinal"] == paint["ordinal"]
            and row["visible"] is source["visible"]
            and row["z"] == source["z"]
            and paint["index"] == source["sorted_index"]
        )
        _expect(row["kind"] == ("image" if source["source"] == "FigureImage" else "text"))
        image = row["kind"] == "image"
        if image:
            _expect(
                row["full_shape"] == proof["material"]["shape"]
                and row["full_rgba8_sha256"] == proof["material"]["sha256"]
                and row["origin"] == proof["origin"]
                and row["offsets"] == proof["offset"]
            )
        else:
            _expect(
                row["code_points"] == proof["codepoints"]
                and row["font_sha256"] == proof["font"]
                and row["utf8_sha256"] == proof["utf8"]
            )
        outcome = (
            "hidden"
            if not source["visible"]
            else "empty-clip"
            if image and proof["visible_edges"] is None
            else "painted"
        )
        _expect(row["outcome"] == paint["outcome"] == outcome)
        if outcome != "painted":
            _expect(
                not {
                    "visual_id",
                    "panel_id",
                    "attachment_accepted",
                    "observed_frame_sha256",
                    "upload_sha256",
                    "item_ink_pixels",
                }.intersection(row)
            )
            continue
        _expect(row["observed_frame_sha256"] == branch["png"])
        if source["source"] == "FigureImage":
            _expect(
                row["attachment_accepted"] is True
                and row["upload_shape"] == row["full_shape"]
                and row["visible_sha256"] == proof["visible_sha256"]
                and row["visible_edges"] == proof["visible_edges"]
                and row["upload_sha256"]
                == row["submitted_pointer_sha256"]
                == row["expected_upload_sha256"]
                == oracle_by_id[ident]["submitted"]["sha256"]
                and row["full_shape"] == oracle_by_id[ident]["submitted"]["shape"]
                and row["bytes_per_row"] == proof["material"]["shape"][1] * 4
                and row["rows_per_image"] == proof["material"]["shape"][0]
                and row["field_format"] == "RGBA8_UNORM"
                and row["sampling"] == "nearest"
                and row["color_role"] == "sRGB"
                and row["clip"] == "panel"
                and row["alpha"] == "straight; no second opacity"
                and paint["visible_edges"] == proof["visible_edges"]
                and paint["visible_sha256"] == proof["visible_sha256"]
                and pub["pixel_composition"]["rgba"] == branch["rgba"]["sha256"]
            )
            _hash(row["upload_sha256"])
        else:
            _expect(
                row["measurement"]["width_px"] > 0
                and row["atlas"]["missing_glyph_count"] == 0
                and row["item_ink_pixels"] > 0
                and len(row["physical_anchor"]) == 2
                and len(row["item_ink_bbox"]) == 4
            )
            _hash(row["item_ink_sha256"])
            _hash(row["item_ink_mask_sha256"])


def validate(saved, docs):
    _expect(len(docs) == 2 and applies(saved, docs))
    for role, doc in zip(ROLES, docs, strict=True):
        _validate_doc(doc, saved, role)
    a, n = (d["composition"] for d in docs)
    _expect(
        all(a[k] == n[k] for k in ("script", "installed", "source", "source_key", "owner", "index"))
    )
    _expect(docs[0]["data_digest"] == docs[1]["data_digest"] and docs[0]["data_digest"])
    if a["source"]["items"][0]["source"] == "FigureImage":
        _expect(a["oracle"] == n["oracle"])


def _verify_pixels(path, branch):
    """Tie supplied metadata to the saved screenshot, including each text mask."""
    import numpy as np
    from PIL import Image
    from gsp._composition.evidence import array_record, digest
    from gsp._composition.observations import verify
    from gsp._composition.session import _plan, _profile
    from gsp.protocol import figure_composition as fc

    source = branch["source"]
    width, height = source["width"], source["height"]
    canvas = fc.FigureCanvasV1(width, height, source["dpi"])
    target = fc._resolve_target(canvas, source["dpi"], 1.0)
    _expect((target.framebuffer_width, target.framebuffer_height) == (width, height))
    png = path.read_bytes()
    _expect(hashlib.sha256(png).hexdigest() == branch["png"])
    with Image.open(path, formats=["PNG"]) as image:
        _expect(image.mode in ("RGB", "RGBA") and image.size == (width, height))
        pixels = np.asarray(image.convert("RGBA"))
        _expect(array_record(pixels) == branch["rgba"])
    if source["items"][0]["source"] != "Text":
        return
    items = []
    for row in source["items"]:
        proof = row["proof"]
        item = fc.FigureTextV1(
            row["id"],
            row["z"],
            row["ordinal"],
            row["visible"],
            tuple(proof["anchor"]),
            "".join(map(chr, proof["codepoints"])),
            fc.Markup.PLAIN,
            fc.Font.DEJAVU_SANS_REGULAR,
            proof["size"],
            fc.Horizontal(proof["ha"]),
            fc.Vertical(proof["va"]),
            tuple(proof["rgba"]),
        )
        _expect(digest(item) == row["normalized"])
        items.append(item)
    program = fc.FigureProgramV1(
        source["program_id"], source["revision"], canvas, tuple(source["background"]), tuple(items)
    )
    comp = fc.FigureCompositionV1(program, None)
    _expect(digest(comp) == source["semantic"] and list(_profile(comp)) == source["required"])
    if branch["role"] == "native":
        pub = branch["publication"]
        _expect(pub["paint"] == _plan(comp, target))
        verify(comp, target, "native", png, pub["observed"], pixels)
    else:
        for item, reading in zip(items, branch["oracle"], strict=True):
            if item.visible:
                expected = (item.anchor[0] * width, (1 - item.anchor[1]) * height)
                _expect(
                    all(
                        abs(x - y) <= 1 / 64
                        for x, y in zip(expected, reading["anchor"], strict=True)
                    )
                )
                left, top, right, bottom = reading["ink"]
                _expect(2 <= left < right <= width - 2 and 2 <= top < bottom <= height - 2)


def saved_documents(root: Path, saved):
    docs = []
    for key in ("matplotlib", "datoviz"):
        request = saved[key]
        path = contained(root, request["analysis"])
        _expect(
            path.name == f"figure-{saved['figure_index']:02d}.analysis.json"
            and request["analysis_sha256"] == sha256_file(path)
        )
        doc = read_document(path)
        _expect(doc["capture"]["screenshot_sha256"] == request["screenshot_sha256"])
        docs.append(doc)
    if applies(saved, docs):
        for doc, key in zip(docs, ("matplotlib", "datoviz"), strict=True):
            _verify_pixels(contained(root, saved[key]["screenshot"]), doc["composition"])
    return docs


def verify_replay(root, saved, docs):
    """Re-read capture-time inputs, then verify both independent pairs."""
    captured = saved_documents(root, saved)
    if not applies(saved, [*captured, *docs]):
        return False
    validate(saved, captured)
    validate(saved, docs)
    for before, now, key in zip(captured, docs, ("matplotlib", "datoviz"), strict=True):
        _verify_pixels(contained(root, saved[key]["screenshot"]), now["composition"])
        _expect(before["data_digest"] == now["data_digest"])
        record = before["composition"]
        _expect(
            before["analyzer_sha256"]
            == now["analyzer_sha256"]
            == sha256_file(Path(__file__).with_name("analysis.py"))
        )
        if key == "datoviz":
            _expect(
                record["publication"]["observed"]["library_sha256"]
                == now["composition"]["publication"]["observed"]["library_sha256"]
            )
        _expect(
            all(
                record[k] == now["composition"][k]
                for k in (
                    "installed",
                    "source",
                    "source_key",
                    "png",
                    "rgba",
                    "oracle",
                    "schema",
                    "session_type",
                    "index",
                    "script",
                )
            )
        )
    return True


def verify_record(root, saved, record):
    """Independent finalization. Never infer the branch solely from replay flags."""
    required = {"agg_screenshot", "native_screenshot", "data_digest"}
    _expect(saved["datoviz"]["status"] == "passed" and record["status"] == "measured")
    _expect(
        record["identity"]["source_sha256"] == saved["source_sha256"]
        and record["figure_id"] == saved["id"]
        and record["example_id"] == saved["example_id"]
        and record["native_capture"]["status"] == "passed"
        and record["figure_index"] == saved["figure_index"]
    )
    docs = saved_documents(root, saved)
    for doc, key in zip(docs, ("matplotlib", "datoviz"), strict=True):
        image = contained(root, saved[key]["screenshot"])
        _expect(
            image.name == doc["capture"]["screenshot"]
            and sha256_file(image)
            == saved[key]["screenshot_sha256"]
            == record["identity"]["saved_screenshots"][key]
        )
    _expect(docs[0]["data_digest"] == docs[1]["data_digest"] == record["analysis"]["data_digest"])
    if applies(saved, docs):
        replayed = record["composition_inputs"]
        _expect(
            type(replayed) is list
            and len(replayed) == 2
            and saved.get("composition_verified") is True
        )
        _expect(verify_replay(root, saved, replayed))
        _expect(record["analysis"]["matplotlib"] == replayed[1]["matplotlib"])
        _expect(
            record["analysis"]["analyzer_sha256"] == replayed[1]["analyzer_sha256"]
            and record["analysis"]["datoviz"] is None
        )
        _expect(record["analysis"]["gsp"] is None and record["analysis"]["extraction"] is None)
        required.add(CHECK)
    else:
        _expect("composition_inputs" not in record and "composition_verified" not in saved)
        _expect(not _zero(record["analysis"]))
    checks = record["correspondence"]
    _expect(set(checks) == required and all(v is True for v in checks.values()))
