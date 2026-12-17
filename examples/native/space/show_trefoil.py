"""Trefoil in 100,000 points

Wind eighty strands around a knotted curve. A tangent and two perpendicular
vectors orient each ring of samples. Rotate the scene to see the crossing order.
This is a fixed instant of the moving WebGL illustration on the homepage.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp


def curve(t: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    return np.column_stack(
        [np.sin(t) + 2 * np.sin(2 * t), np.cos(t) - 2 * np.cos(2 * t), -np.sin(3 * t)]
    )


rng = np.random.default_rng(16)
strands, samples = 80, 1250
i = np.repeat(np.arange(strands), samples)
phase = rng.uniform(size=strands)[i]
t = 2 * np.pi * (np.tile(np.arange(samples), strands) + phase) / samples
u = 2 * np.pi * i / strands + 3 * t
tangent = curve(t + 0.001) - curve(t - 0.001)
tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
normal = np.cross(tangent, [0.0, 0.0, 1.0])
normal /= np.linalg.norm(normal, axis=1, keepdims=True)
binormal = np.cross(tangent, normal)
radius = 0.47 + 0.12 * np.cos(5 * t) + 0.065 * np.sin(9 * t + 4 * u)
radius += (i > 72) * rng.uniform(0, 0.6, len(i)) ** 2
xyz = curve(t) + radius[:, None] * (np.cos(u)[:, None] * normal + np.sin(u)[:, None] * binormal)

# Sweep from violet to mint, with three warm bands and glints along the fibers.
blend = np.clip(0.5 + xyz[:, 0] / 5 + xyz[:, 1] / 10, 0, 1)[:, None]
rgb = (1 - blend) * [189, 113, 255] + blend * [39, 255, 202]
gold = np.maximum(0, np.cos(t * 3 - 0.7))[:, None] ** 10
rgb = rgb * (1 - gold) + gold * [255, 144, 82]
glint = (0.5 + 0.5 * np.cos(4 * t + phase)) ** 6
rgb = (rgb + glint[:, None] * 100) * (0.4 + 0.6 * phase[:, None])
color = np.column_stack([np.minimum(rgb, 255), np.full(len(i), 255)]).astype(np.uint8)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    coordinate_space="ndc",
    color=[9, 12, 18, 255],
    order=-1,
)
ax.pixels(xyz, color=color, size=1 + glint)
ax.set_camera(eye=(2.0, 2.0, 14.0), target=(0.0, -0.2, 0.0), up=(-0.28, 1.0, 0.0))
ax.set_perspective(fov_y_degrees=33.0, near=1.0, far=36.0)

plot.show()
