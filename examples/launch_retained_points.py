"""Move retained points through an explicit session and save before/after images."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import vispy2 as vp
from gsp import PointUpdateSession
from gsp.protocol import CanvasSize

from launch_common import arguments


def render(backend: str, output: Path) -> tuple[Path, Path]:
    figure, axes = vp.subplots(canvas_size=CanvasSize.pixel_exact(800, 600))
    axes.set_xlim(0, 1)
    axes.set_ylim(0, 1)
    points = axes.scatter([0.2, 0.4, 0.6], [0.3, 0.5, 0.7], size=20)
    before = output.with_name(f"{output.stem}-before{output.suffix}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with vp.open_session(backend, require={"output.file", "scene.update.points.v1"}) as session:
        if not isinstance(session, PointUpdateSession):
            raise RuntimeError("The selected session does not support retained point updates")
        result = session.render(figure.to_scene(), target=before)
        updated = replace(
            points,
            positions=np.asarray([[0.3, 0.7], [0.5, 0.5], [0.7, 0.3]], dtype=np.float32),
            colors=np.asarray([[220, 60, 60, 255]] * 3, dtype=np.uint8),
        )
        figure.update_point(session, updated)
        # Capture the existing result so this demonstrates an update, not another render.
        if backend == "matplotlib":
            result.figure.savefig(output, dpi=result.figure.dpi)
        else:
            output.write_bytes(result.capture_png_bytes())
    return before, output


if __name__ == "__main__":
    args = arguments(__doc__, "retained-points")
    for path in render(args.backend, args.output):
        print(path)
