"""Flat and Smooth Lighting on the Same Mesh

VisPy2 can light a mesh with one normal per face, which makes every triangle visible. For a
smooth look, compute light at each vertex and store it as color. Both tori share their shape,
faces and light direction, so only the shading differs.
"""

import numpy as np
import vispy2 as vp

light = np.array([0.0, -0.6, 0.8])
coral = np.array([0.96, 0.46, 0.38])
jade = np.array([0.16, 0.66, 0.56])

# A coarse torus. Outward normals come directly from its equation.
u, v = np.meshgrid(np.linspace(0, 2 * np.pi, 33), np.linspace(0, 2 * np.pi, 17), indexing="ij")
normal = np.stack([np.cos(u) * np.cos(v), np.sin(u) * np.cos(v), np.sin(v)], axis=-1)
center = np.stack([np.cos(u), np.sin(u), np.zeros_like(u)], axis=-1)
torus = (center + 0.42 * normal).reshape(-1, 3)

# This winding order makes the generated face normals point outward too.
index = np.arange(u.size).reshape(u.shape)
a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[10, 14, 34, 255], [10, 14, 34, 255], [30, 38, 78, 255], [30, 38, 78, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Left: the light of the view and one generated normal per triangle.
ax.mesh(
    torus - [1.6, 0, 0],
    faces,
    color=[*coral, 1.0],
    shading="flat_lambert",
    normal_mode="face",
    normal_generation="face_flat",
)
ax.set_lighting(
    ambient_light_intensity=0.35, direction_to_light=light, directional_light_intensity=0.65
)

# Right: the same formula evaluated at vertices, then interpolated across each triangle.
brightness = 0.35 + 0.65 * np.clip(normal.reshape(-1, 3) @ light, 0, 1)
smooth = np.column_stack([brightness[:, None] * jade, np.ones(len(torus))])
ax.mesh(torus + [1.6, 0, 0], faces, color=smooth, color_mode="vertex")

ax.text(
    [-1.6, 1.6],
    [-1.5, -1.5],
    [-0.75, -0.75],
    ["one normal per face", "light at each vertex"],
    color=[236, 232, 220, 255],
    font_size_px=16,
    anchor_x="center",
    anchor_y="top",
)
ax.set_camera(eye=(0.0, -8.6, 7.2), target=(0.0, 0.0, -0.1), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=32.5, near=1.0, far=40.0)

plot.show()
