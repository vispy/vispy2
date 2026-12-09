"""Generate bounded review media and launch only catalogued desktop examples."""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import importlib
import importlib.metadata
import io
import json
import math
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid

try:
    from .review_cases import CASES, ROOT, Case, get_case
except ImportError:
    from review_cases import CASES, ROOT, Case, get_case


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def clean_environment(*, live: bool = False) -> dict[str, str]:
    env = dict(os.environ)
    for key in (
        "PYTHONPATH",
        "DATOVIZ_LIBRARY",
        "DVZ_WHEEL_RUNTIME_DIRS",
        "LD_LIBRARY_PATH",
        "DYLD_LIBRARY_PATH",
        "DVZ_SHADERC_RUNTIME_LIBRARY",
        "GSP_TEST",
    ):
        env.pop(key, None)
    env["GSP_DATOVIZ_SOURCE"] = "none"
    env["PYTHONNOUSERSITE"] = "1"
    if live:
        env.pop("MPLBACKEND", None)
    else:
        env["MPLBACKEND"] = "Agg"
    return env


def source_inputs() -> dict[str, str]:
    paths = [ROOT / "tools/review_cases.py", ROOT / "tools/review_media.py"]
    paths.extend(sorted((ROOT / "examples").glob("*.py")))
    return {str(path.relative_to(ROOT)): digest(path) for path in paths}


def fingerprint(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def runtime_info() -> dict:
    """Record actual installed product bytes, including the native library."""
    projects = ("gsp-core", "gsp-matplotlib", "gsp-datoviz", "vispy2", "datoviz")
    packages = {}
    for project in projects:
        distribution = importlib.metadata.distribution(project)
        payload = {}
        for item in distribution.files or ():
            path = Path(distribution.locate_file(item)).resolve()
            if path.is_file() and (path.suffix == ".py" or path.name == "py.typed"):
                payload[str(item)] = digest(path)
        packages[project] = {"version": distribution.version, "payload": payload}
    import datoviz._ctypes as ct

    native = Path(ct.dvz._name).resolve()
    native_hash = digest(native)
    result = {
        "packages": packages,
        "native_sha256": native_hash,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "dependencies": {
            name: importlib.metadata.version(name) for name in ("numpy", "matplotlib", "pillow")
        },
    }
    result["fingerprint"] = fingerprint(result)
    return result


def probe(python: Path) -> dict:
    process = subprocess.run(
        [str(python), str(Path(__file__).resolve()), "probe"],
        cwd=tempfile.gettempdir(),
        env=clean_environment(),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if process.returncode:
        raise RuntimeError(
            f"review interpreter cannot load the installed package set: {process.stderr[-3000:]}"
        )
    for line in reversed(process.stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "fingerprint" in value:
            return value
    raise RuntimeError("runtime probe returned no provenance record")


def example_module(name: str):
    examples = str(ROOT / "examples")
    if examples not in sys.path:
        sys.path.insert(0, examples)
    return importlib.import_module(name)


def build_figure(case: Case, backend: str):
    import vispy2 as vp
    from gsp.protocol import CanvasSize

    adaptations = []
    if case.kind == "launch":
        if case.id == "retained-points":
            figure, axes = vp.subplots()
            axes.set_xlim(0, 1)
            axes.set_ylim(0, 1)
            axes.scatter([0.2, 0.4, 0.6], [0.3, 0.5, 0.7], size=20)
        else:
            figure = example_module(f"launch_{case.scenario or case.id}").make_figure()
    elif case.kind == "focus":
        figure = example_module("review_live").make_figure(case.scenario)
        if case.id == "textures" and backend == "matplotlib":
            figure = example_module("review_live").texture_source_reference(figure)[0]
            adaptations.append(
                "Source-image reference drawn with the authored UV orientation (row 0 at top, "
                "v=0 at bottom); Matplotlib mesh texture sampling is unsupported."
            )
        elif case.id == "mesh-pick" and backend == "matplotlib":
            figure, notes = example_module("review_live").matplotlib_reference_figure(
                case.scenario, figure
            )
            adaptations.extend(notes)
    elif case.kind == "gallery":
        figure = example_module("manual_live_compare").make_figure(case.scenario)
    elif case.kind == "motion":
        figure = motion_figure(case.scenario, 0.0)
    else:
        raise ValueError("reading cases have no figure")
    figure.canvas_size = CanvasSize.pixel_exact(800, 600)
    return figure, adaptations


def motion_figure(scenario: str, phase: float):
    """The exact programmatic recipe used for recorded motion (not physical mouse input)."""
    from gsp.protocol import CanvasSize

    if scenario == "camera":
        figure, axes = example_module("gallery_04_camera_sequence").make_figure()
        axes.set_title(None)
        axes.orbit(
            yaw_radians=1.3 * math.sin(phase * math.pi),
            pitch_radians=0.25 * math.sin(2 * phase * math.pi),
        )
        axes.pan(right=0.15 * math.sin(phase * 2 * math.pi), up=0)
        axes.zoom(1 + 0.35 * math.sin(phase * math.pi))
    elif scenario == "image":
        figure = example_module("launch_scalar_image").make_figure()
        axes = figure.axes[0]
        span = 3 - 1.2 * math.sin(math.pi * phase)
        center = 0.6 * math.sin(2 * math.pi * phase)
        axes.set_xlim(center - span, center + span)
        axes.set_ylim(-span * 2 / 3, span * 2 / 3)
    elif scenario in ("mixed", "resize"):
        figure = example_module("gallery_mixed_panels").make_figure()
        for axes in figure.axes:
            axes.set_title(None)
        if scenario == "mixed":
            axes2d, axes3d = figure.axes
            shift = 0.5 * math.sin(2 * math.pi * min(phase * 2, 1))
            axes2d.set_xlim(-1 + shift, 1 + shift)
            axes3d.orbit(
                yaw_radians=0.7 * math.sin(math.pi * max(0, phase * 2 - 1)), pitch_radians=0
            )
        else:
            width = round(480 + 320 * (0.5 - 0.5 * math.cos(2 * math.pi * phase)))
            figure.canvas_size = CanvasSize.pixel_exact(width, round(width * 0.75))
    elif scenario == "points":
        figure, _ = build_figure(get_case("retained-points"), "matplotlib")
    else:
        raise ValueError(f"unknown motion scenario: {scenario}")
    return figure


def renderer_png(renderer, backend: str) -> bytes:
    if backend == "datoviz":
        return renderer.capture_png_bytes()
    stream = io.BytesIO()
    renderer.figure.savefig(stream, format="png", dpi=renderer.figure.dpi)
    return stream.getvalue()


def comparison_layout(figure):
    """Use the gallery reference viewport for supported 3D comparisons.

    Resolve after canvas sizing and camera edits, so a recording and its desktop
    launch consume the same publication layout policy. The bounded X/Y axis
    profile is supported; colorbar-bearing scenes keep their adapter layout.
    """
    scene = figure.to_scene()
    if not scene.views3d or scene.colorbar_guides:
        return None
    return example_module("gallery_shared_layout").resolve_shared_layout(figure)


def validate_png(path: Path, size: tuple[int, int] = (800, 600)) -> None:
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        if image.size != size:
            raise RuntimeError(f"unexpected capture dimensions: {image.size}")
        pixels = np.asarray(image.convert("RGB")).astype("int16")
    if int(((pixels.max(axis=2) - pixels.min(axis=2)) > 40).sum()) < 50:
        raise RuntimeError(f"capture has no substantial colored geometry: {path.name}")


def capture_motion(case: Case, backend: str, directory: Path, frames: int, fps: int) -> dict:
    import numpy as np
    import vispy2 as vp
    from PIL import Image

    frames_dir = directory / "frames"
    frames_dir.mkdir()
    identities = []
    revisions = []
    with vp.open_session(backend) as retained:
        point_figure = motion_figure("points", 0) if case.scenario == "points" else None
        point_renderer = (
            retained.render(point_figure.to_scene()) if point_figure is not None else None
        )
        for index in range(frames):
            phase = index / (frames - 1)
            if point_figure is not None:
                point = point_figure.axes[0].visuals[0]
                positions = np.array([[0.2, 0.3], [0.4, 0.5], [0.6, 0.7]], dtype=np.float32)
                positions[:, 0] += 0.1 * math.sin(2 * math.pi * phase)
                positions[:, 1] += 0.14 * np.sin(2 * math.pi * phase + np.arange(3))
                colors = np.tile(
                    [round(40 + 180 * phase), 100, round(220 - 150 * phase), 255], (3, 1)
                ).astype("uint8")
                point_figure.update_point(
                    retained, replace(point, positions=positions, colors=colors)
                )
                native = (
                    point_renderer.visuals[point.id]
                    if backend == "datoviz"
                    else point_renderer.figure.axes[0].collections[0]
                )
                identities.append(id(native))
                revisions.append(retained.scene_revision(point_figure.to_scene().id))
                data = renderer_png(point_renderer, backend)
            else:
                figure = motion_figure(case.scenario, phase)
                layout = comparison_layout(figure)
                # Each snapshot owns one session so native resources stay bounded.
                with vp.open_session(backend) as session:
                    result = session.render(
                        figure.to_scene(),
                        layout_snapshot=layout,
                        **review_render_options(case, backend),
                    )
                    data = renderer_png(result, backend)
            image = Image.open(io.BytesIO(data)).convert("RGB")
            if image.size != (800, 600):
                canvas = Image.new("RGB", (800, 600), (19, 23, 31))
                canvas.paste(image, ((800 - image.width) // 2, (600 - image.height) // 2))
                image = canvas
            image.save(frames_dir / f"{index:04d}.png")
    if identities and len(set(identities)) != 1:
        raise RuntimeError("point video replaced the native visual")
    hashes = {digest(path) for path in frames_dir.glob("*.png")}
    if len(hashes) < 3:
        raise RuntimeError("motion video has insufficient distinct frames")
    movie = directory / "motion.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-framerate",
            str(fps),
            "-i",
            str(frames_dir / "%04d.png"),
            "-c:v",
            "libx264",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(movie),
        ],
        check=True,
        timeout=60,
    )
    metadata = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,nb_frames,duration",
            "-of",
            "json",
            str(movie),
        ],
        text=True,
        timeout=15,
    )
    stream = json.loads(metadata)["streams"][0]
    if stream["width"] != 800 or stream["height"] != 600 or int(stream["nb_frames"]) != frames:
        raise RuntimeError("encoded video does not match the requested frame sequence")
    shutil.copyfile(frames_dir / "0000.png", directory / "image.png")
    shutil.rmtree(frames_dir)
    return {
        "frames": frames,
        "fps": fps,
        "distinct_frames": len(hashes),
        "video_metadata": stream,
        "method": "scripted programmatic snapshots; not physical mouse interaction",
        "retained_visual_identity_stable": bool(identities),
        "scene_revisions": revisions,
    }


def review_render_options(case: Case, backend: str) -> dict:
    """Opt the reviewed geometry into the explicit Matplotlib adaptation."""
    if backend == "matplotlib" and case.id in ("geometry3d", "camera-motion"):
        return {"depth_order": "approximate"}
    return {}


GALLERY_SCRIPT = "examples/matplotlib_gallery.py"
GALLERY_STATES = ("initial", "pan", "update")
STATE_FILES = {"initial": "image.png", "pan": "pan.png", "update": "update.png"}


def gallery_update(ax) -> None:
    """Deterministic first-panel authored value update for gallery state captures."""
    import numpy as np
    from matplotlib.collections import LineCollection

    segments = [c for c in ax.collections if isinstance(c, LineCollection)]
    meshes = [c for c in ax.collections if type(c).__name__ == "QuadMesh"]
    bands = [c for c in ax.collections if type(c).__name__ == "FillBetweenPolyCollection"]
    contours = [
        c for c in ax.collections if type(c).__name__ in ("QuadContourSet", "TriContourSet")
    ]
    triangles = [c for c in ax.collections if type(c).__name__ == "PolyCollection"]
    if contours:  # Same runs: every level recoloured with magma and widened.
        contours[0].set_cmap("magma")
        contours[0].set_linewidth(3)
    elif triangles:  # Same triangles: values scaled, norm unchanged.
        triangles[0].set_array(np.asarray(triangles[0].get_array()) * 0.7)
    elif bands:  # Same breakpoints: band vertices scaled toward y=0, first band darkened.
        for band in bands:
            band.set_verts([p.vertices[:-1] * [1, 0.7] for p in band.get_paths()])
        bands[0].set_facecolor("#202020")
        for line in ax.lines:
            line.set_ydata(np.asarray(line.get_ydata()) * 0.7)
    elif meshes:  # Same cells and mask: values scaled, norm unchanged.
        meshes[0].set_array(meshes[0].get_array() * 0.7)
    elif segments:  # Same segment count: scale Y extents, recolor and widen the first segment.
        collection = segments[0]
        count = len(collection.get_segments())
        collection.set_segments([np.asarray(s) * [1, 0.7] for s in collection.get_segments()])
        if collection.get_array() is not None:  # Colour-mapped: values reversed, same norm.
            collection.set_array(np.asarray(collection.get_array())[::-1])
            return
        colors = np.resize(np.asarray(collection.get_edgecolor()), (count, 4))
        colors[0] = (0.125, 0.125, 0.125, 1.0)
        collection.set_color(colors)
        widths = np.resize(np.asarray(collection.get_linewidths(), dtype=float), count)
        widths[0] *= 3
        collection.set_linewidths(widths)
    elif ax.patches and not all(type(p).__name__ == "Rectangle" for p in ax.patches):
        # Step outlines: same vertex count, Y scaled; the first outline turns dark and wider.
        for patch in ax.patches:
            if type(patch).__name__ == "StepPatch":
                patch.set_data(np.asarray(patch.get_data().values) * 0.7)
            else:
                patch.set_xy(np.asarray(patch.get_xy()) * [1, 0.7])
        if ax.patches[0].get_fill():  # Filled steps stay unstroked: darken the face.
            ax.patches[0].set_facecolor("#202020")
        else:
            ax.patches[0].set_edgecolor("#202020")
            ax.patches[0].set_linewidth(ax.patches[0].get_linewidth() * 2)
    elif ax.patches:
        for patch in ax.patches:
            patch.set_height(patch.get_height() * 0.7)
        ax.patches[len(ax.patches) // 2].set_facecolor("#202020")
    elif ax.lines:
        line = ax.lines[0]
        line.set_ydata(np.asarray(line.get_ydata()) * 0.7)
        if line.get_marker() not in (None, "None", "none", "", " "):
            line.set_color("#202020")  # Recolors the line and its face-coloured markers.
    elif ax.images:
        ax.images[0].set_data(np.asarray(ax.images[0].get_array()) * 0.7)
    else:
        points = ax.collections[0]
        points.set_offsets(np.asarray(points.get_offsets()) + [0, 0.15])
        if points.colorbar is not None:  # Colour-scaled: new values, same fixed limits.
            points.set_array(np.asarray(points.get_array()) * 0.7)
        if len(points.get_paths()[0].vertices) <= 5:  # Polygon markers: also grow them.
            points.set_sizes(np.asarray(points.get_sizes()) * 1.8)


def capture_gallery_states(case: Case, backend: str, directory: Path) -> dict:
    """Capture initial, first-panel pan and retained value-update states.

    The native pan is a programmatic view change through the retained GSP session,
    not physical input. Native checks prove no recompilation for the pan and
    unchanged native visual handles across the authored update.
    """
    if backend == "datoviz":
        import vispy2

        vispy2.use_matplotlib_backend()
    else:
        import matplotlib

        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure = example_module("matplotlib_gallery").make_figure(plt, case=case.scenario)
    checks: dict[str, object] = {}

    def save(state: str) -> None:
        path = directory / STATE_FILES[state]
        if backend == "datoviz":
            path.write_bytes(figure.canvas.capture_png_bytes())
        else:
            figure.savefig(path)

    try:
        if backend == "datoviz":
            canvas = figure.canvas
            canvas.draw()
            session, scene = canvas._session, canvas._compiled.scene
            renderer = session._scene_renderers[scene.id][1]
            handles = dict(renderer.visuals)
            compiles = canvas.compile_count
            others = session.view2d_snapshot(scene_id=scene.id)[1:]
        save("initial")
        left, right = figure.axes[0].get_xlim()
        shift = (right - left) * 0.13
        panned = (left + shift, right + shift)
        if backend == "datoviz":
            views = (replace(scene.views2d[0], x_range=panned), *scene.views2d[1:])
            session.update_scene_2d(
                replace(scene, views2d=views),
                expected_revision=session.scene_revision(scene.id),
                scene_id=scene.id,
            )
            if canvas.compile_count != compiles or figure.axes[0].get_xlim() != (left, right):
                raise RuntimeError("native pan recompiled or rewrote source limits")
            if session.view2d_snapshot(scene_id=scene.id)[1:] != others:
                raise RuntimeError("native pan changed another panel")
        else:
            figure.axes[0].set_xlim(panned)
        save("pan")
        gallery_update(figure.axes[0])
        if backend == "datoviz":
            revision = session.scene_revision(scene.id)
            canvas.draw()
            if session.scene_revision(scene.id) != revision + 1:
                raise RuntimeError("authored update was not one retained transaction")
            if canvas.native_views[0].x_range != panned:
                raise RuntimeError("authored update discarded the native pan")
            if set(renderer.visuals) != set(handles) or any(
                renderer.visuals[key] is not value for key, value in handles.items()
            ):
                raise RuntimeError("authored update replaced native visual handles")
            checks = {
                "pan_recompiled": False,
                "other_panels_unchanged": True,
                "update_retained_revision": True,
                "native_handles_retained": True,
                "pan_kept_after_update": True,
                "visual_kinds": sorted({type(v).__name__ for v in scene.visuals}),
            }
        save("update")
        adaptations = (
            list(canvas.diagnostics)
            if backend == "datoviz"
            else ["Ordinary Matplotlib reference; no GSP rendering."]
        )
    finally:
        plt.close(figure)
    return {"adaptations": adaptations, "states": dict(STATE_FILES), "state_checks": checks}


def capture(case: Case, backend: str, directory: Path, frames: int, fps: int) -> None:
    import vispy2 as vp

    directory.mkdir(parents=True, exist_ok=True)
    evidence = {"case_id": case.id, "backend": backend, "adaptations": []}
    size = (800, 600)
    if case.script == GALLERY_SCRIPT:
        evidence.update(capture_gallery_states(case, backend, directory))
        size = case.capture_size or (900, 450)
        for state in ("pan", "update"):
            validate_png(directory / STATE_FILES[state], size)
    elif case.kind in ("native-pyplot", "native-lines"):
        evidence["adaptations"] = list(
            example_module(Path(case.script).stem).run(
                backend,
                output=directory / "image.png",
                **({"case": case.scenario} if case.kind == "native-lines" else {}),
            )
        )
        size = case.capture_size or (900, 450)
    elif case.kind == "semantic":
        import gsp

        compiled = semantic_figure()
        with gsp.open_session(backend) as session:
            result = session.render(compiled.scene)
            if backend == "datoviz":
                (directory / "image.png").write_bytes(result.capture_png_bytes())
            else:
                result.figure.savefig(directory / "image.png")
            evidence["adaptations"] = [d.message for d in compiled.report] + list(
                session.diagnostics
            )
        size = (900, 450)
    elif case.video:
        evidence.update(capture_motion(case, backend, directory, frames, fps))
    elif case.id == "retained-points":
        example_module("launch_retained_points").render(backend, directory / "image.png")
    else:
        figure, adaptations = build_figure(case, backend)
        layout = comparison_layout(figure)
        with vp.open_session(backend, require={"output.file"}) as session:
            session.render(
                figure.to_scene(),
                layout_snapshot=layout,
                target=directory / "image.png",
                **review_render_options(case, backend),
            )
            evidence["adaptations"] = adaptations + list(session.diagnostics)
    validate_png(directory / "image.png", size)
    evidence["artifacts"] = {
        p.name: {"sha256": digest(p), "bytes": p.stat().st_size}
        for p in directory.iterdir()
        if p.suffix in (".png", ".mp4")
    }
    (directory / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")


def prepare(python: Path, output: Path, frames: int, fps: int) -> None:
    if frames < 3 or frames > 240 or fps < 1 or fps > 60:
        raise ValueError("use 3–240 frames and 1–60 fps")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("media generation requires ffmpeg and ffprobe")
    runtime = probe(python)
    sources = source_inputs()
    output.mkdir(parents=True, exist_ok=True)
    bundle_id = uuid.uuid4().hex[:12]
    directory = output / "bundles" / bundle_id
    directory.mkdir(parents=True)
    records = {}
    for case in CASES:
        if case.kind == "reading":
            continue
        records[case.id] = {}
        for backend in case.backends:
            target = directory / case.id / backend
            target.mkdir(parents=True)
            command = [
                str(python),
                str(Path(__file__).resolve()),
                "capture",
                "--case",
                case.id,
                "--backend",
                backend,
                "--output-dir",
                str(target),
                "--frames",
                str(frames),
                "--fps",
                str(fps),
            ]
            log = target / "capture.log"
            print(f"Capturing {case.id} / {backend}", flush=True)
            with log.open("w") as stream:
                process = subprocess.Popen(
                    command,
                    cwd=tempfile.gettempdir(),
                    env=clean_environment(),
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    start_new_session=(os.name != "nt"),
                )
                try:
                    code = process.wait(timeout=240)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        process.kill()
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)
                    raise RuntimeError(f"capture timed out; inspect {log}") from None
                if code:
                    raise RuntimeError(f"capture failed with exit {code}; inspect {log}")
            record = json.loads((target / "evidence.json").read_text())
            record["directory"] = str(target.relative_to(output))
            records[case.id][backend] = record
    if sources != source_inputs():
        raise RuntimeError(
            "example or media source changed during capture; regenerate before review"
        )
    manifest = {
        "schema": "vispy2.review-media.v1",
        "runtime": runtime,
        "sources": sources,
        "cases": records,
        "bundle": bundle_id,
        "fingerprint": fingerprint({"runtime": runtime["fingerprint"], "sources": sources}),
    }
    temporary = output / "manifest.tmp"
    temporary.write_text(json.dumps(manifest, indent=2) + "\n")
    temporary.replace(output / "manifest.json")
    print(f"Review media ready: {output / 'manifest.json'}", flush=True)


def semantic_figure():
    """Compile the public example, retaining neither source artists nor a producer."""
    import gc
    import weakref
    from vispy2.mpl_bridge import compile_figure

    source = example_module("matplotlib_semantic").make_source()
    reference = weakref.ref(source)
    compiled = compile_figure(source)
    del source
    gc.collect()
    if reference() is not None:
        raise RuntimeError("semantic review retained its source figure")
    return compiled


def live(case: Case, backend: str, frames: int) -> None:
    import vispy2 as vp

    if case.kind == "reading" or backend not in case.backends:
        raise ValueError("this case has no desktop example for that backend")
    if backend == "matplotlib":
        import matplotlib

        matplotlib.use("QtAgg", force=True)
    if case.kind in ("native-pyplot", "native-lines"):
        example_module(Path(case.script).stem).run(
            backend,
            frames=frames,
            **({"case": case.scenario} if case.kind == "native-lines" else {}),
        )
        return
    if case.kind == "semantic":
        import gsp

        compiled = semantic_figure()
        with gsp.open_session(backend) as session:
            renderer = session.display(compiled.scene, block=False)
            if frames:
                if backend == "datoviz":
                    renderer.show(frame_count=frames)
                else:
                    renderer.figure.canvas.draw()
                return
            session.run()
        return
    if frames == 0 and case.kind == "focus":
        example_module("review_live").run(case.scenario, backend)
        return
    if frames == 0 and case.kind == "gallery":
        example_module("manual_live_compare")._show_child(case.scenario, backend)
        return
    figure, _ = build_figure(case, backend)
    layout = comparison_layout(figure)
    with vp.open_session(backend) as session:
        renderer = figure.display(
            session,
            block=False,
            layout_snapshot=layout,
            layout_provider=(
                example_module("gallery_shared_layout").resolve_live_layout
                if layout is not None
                else None
            ),
            **review_render_options(case, backend),
        )
        print(
            f"Opened {case.title} on this computer with {backend}. Close the window or use Stop.",
            flush=True,
        )
        if frames:
            if backend == "datoviz":
                renderer.show(frame_count=frames)
            else:
                renderer.figure.canvas.draw()
                import matplotlib.pyplot as plt

                plt.pause(0.1)
            return
        if case.id == "retained-points" or (case.kind == "motion" and case.scenario == "points"):
            import numpy as np

            phase = 0.0

            def update() -> None:
                nonlocal phase
                phase += 0.12
                point = figure.axes[0].visuals[0]
                positions = np.asarray([[0.2, 0.3], [0.4, 0.5], [0.6, 0.7]], dtype=np.float32)
                positions[:, 0] += 0.1 * math.sin(phase)
                positions[:, 1] += 0.14 * np.sin(phase + np.arange(3))
                figure.update_point(session, replace(point, positions=positions))

            helper = example_module("review_live")
            if backend == "matplotlib":
                helper._animate_matplotlib(session, renderer, update)
            else:
                helper._animate_datoviz(renderer, update)
            return
        if case.kind == "motion" and case.scenario in ("camera", "mixed"):
            print(
                "Programmatic motion is recorded in the page; this window offers manual camera inspection.",
                flush=True,
            )
        session.run()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("probe", "prepare", "capture", "live"))
    parser.add_argument("--case", choices=tuple(c.id for c in CASES))
    parser.add_argument("--backend", choices=("matplotlib", "datoviz"))
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--frames", type=int)
    parser.add_argument("--fps", type=int, default=12)
    args = parser.parse_args()
    if args.mode == "probe":
        print(json.dumps(runtime_info()))
        return
    if args.mode == "prepare":
        if args.output_dir is None:
            parser.error("prepare requires --output-dir")
        prepare(args.python.absolute(), args.output_dir.resolve(), args.frames or 48, args.fps)
        return
    if not args.case or not args.backend:
        parser.error("capture/live requires --case and --backend")
    case = get_case(args.case)
    if args.backend not in case.backends:
        parser.error("unsupported case/backend combination")
    if args.mode == "live":
        if args.frames is not None and args.frames < 1:
            parser.error("--frames must be positive when supplied")
        live(case, args.backend, args.frames or 0)
    else:
        if args.output_dir is None:
            parser.error("capture requires --output-dir")
        capture(case, args.backend, args.output_dir.resolve(), args.frames or 48, args.fps)


if __name__ == "__main__":
    main()
