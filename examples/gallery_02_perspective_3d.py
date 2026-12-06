"""Gallery 2: perspective mesh, spheres, vectors, and billboard labels.

Matplotlib adapts 3D spheres/vectors/text to deterministic projected artists.
Datoviz is strict only for capabilities advertised by its probed v0.4 binding.
The default legacy sphere profile supports published RC3. Explicit lambert
requests the separately qualified RC4 material used by the live review.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import vispy2 as vp
from gsp.protocol import CanvasSize


LIGHT_TO_VIEWER = (0.35, -0.8, 0.45)


def make_figure(*, sphere_shading: str = "legacy") -> vp.Figure:
    figure, axes = vp.subplots(projection="3d", canvas_size=CanvasSize.pixel_exact(800, 600))
    axes.mesh(
        [[-1.4, 0.0, -0.5], [-0.2, 0.0, -0.5], [-0.8, 0.0, 0.7]],
        [[0, 1, 2]],
        color=[65, 105, 225, 255],
        # CCW winding seen from -y gives a -y face normal: the side the camera (y < 0) sees.
        shading="flat_lambert",
        normal_mode="face",
        normal_generation="face_flat",
        id="visual:mesh",
    )
    # World-fixed light on the camera side of the mesh (direction_to_light has +x, -y, +z
    # components like the eye offset), so the visible face is lit rather than ambient-only.
    axes.set_lighting(
        ambient_light_intensity=0.35,
        direction_to_light=LIGHT_TO_VIEWER,
        directional_light_intensity=0.7,
    )
    axes.spheres(
        [0.25, 1.1],
        [0.0, 0.15],
        [0.0, 0.25],
        radius=[0.42, 0.28],
        color=[[230, 57, 70, 255], [42, 157, 143, 255]],
        id="visual:spheres",
        shading=sphere_shading,
    )
    axes.vectors(
        [-1.2, 0.25, 1.1],
        [0.0, 0.0, 0.15],
        [0.0, 0.0, 0.25],
        [0.0, 0.0, 0.0],
        [0.35, 0.45, 0.35],
        [0.55, 0.7, 0.5],
        width=3.0,
        color=[244, 162, 97, 255],
        id="visual:vectors",
    )
    axes.text(
        [-1.15, 0.0, 1.45],
        [-0.15, -0.35, 0.45],
        [1.05, 1.0, 1.15],
        ["mesh", "sphere A", "sphere B"],
        font_size_px=16.0,
        color=[25, 25, 25, 255],
        anchor_x="center",
        anchor_y="bottom",
        id="visual:billboards",
    )
    axes.set_camera(eye=(3.5, -7.0, 3.2), target=(0.0, 0.0, 0.2), up=(0.0, 0.0, 1.0))
    axes.set_perspective(fov_y_degrees=42.0, near=0.1, far=100.0)
    axes.fit_camera(margin=1.25)
    axes.set_title("Perspective semantic 3D scene")
    return figure


def render(
    backend: str,
    output_dir: str | Path,
    *,
    evidence_dir: str | Path | None = None,
) -> Path:
    from gallery_shared_layout import render_with_shared_layout

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"{backend}-gallery-02-perspective-3d.png"
    evidence_path = Path(evidence_dir) / f"{path.stem}.json" if evidence_dir is not None else None
    render_with_shared_layout(
        make_figure(),
        backend,
        path,
        anchor_points=((-1.4, 0.0, -0.5), (1.1, 0.15, 0.25)),
        evidence_path=evidence_path,
    )
    return path


def main() -> Path:
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=("matplotlib", "datoviz"))
    parser.add_argument("--output-dir", type=Path, default=Path.cwd())
    parser.add_argument("--evidence-dir", type=Path)
    args = parser.parse_args()
    return render(args.backend, args.output_dir, evidence_dir=args.evidence_dir)


if __name__ == "__main__":
    print(main())
