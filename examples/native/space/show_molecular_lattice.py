"""Perovskite Lattice with a Cutaway Octant

A perovskite crystal repeats one cubic cell, with large cations at the corners and oxygen on
every face. The jade octahedra join the oxygen sites and each enclose a hidden metal ion. One
octant is cut away to show the interior. Sphere radii use data units, so they scale on zoom.
"""

import numpy as np
import vispy2 as vp

GOLD = [244, 190, 92, 255]
CORAL = [246, 112, 96, 255]
JADE = np.array([0.24, 0.80, 0.68])

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[6, 10, 26, 255], [6, 10, 26, 255], [22, 30, 66, 255], [22, 30, 66, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Corner cations on a 4 x 4 x 4 grid, cell centers on a 3 x 3 x 3 grid.
corners = np.stack(np.meshgrid(*[np.arange(4) - 1.5] * 3, indexing="ij"), -1).reshape(-1, 3)
centers = np.stack(np.meshgrid(*[np.arange(3) - 1.0] * 3, indexing="ij"), -1).reshape(-1, 3)
toward_viewer = np.array([1.0, -1.0, 1.0])
corners = corners[~np.all(corners * toward_viewer > 0, axis=1)]
centers = centers[~np.all(centers * toward_viewer > -0.5, axis=1)]

# Six oxygen sites surround each center. Neighboring cells share them.
axes = np.vstack([np.eye(3), -np.eye(3)])
oxygen = np.unique((centers[:, None] + 0.5 * axes).reshape(-1, 3), axis=0)

# An octahedron has one triangle per octant. Reversing half of them makes all face outward.
signs = np.stack(np.meshgrid(*[[-1.0, 1.0]] * 3, indexing="ij"), -1).reshape(-1, 3)
triangles = signs[:, :, None] * np.eye(3)
mirrored = signs.prod(axis=1) < 0
triangles[mirrored] = triangles[mirrored][:, ::-1]
octahedra = (centers[:, None, None] + 0.50 * triangles).reshape(-1, 3)

# Cells farther from the middle of the crystal are slightly darker.
fade = 1.0 - 0.35 * np.repeat(np.linalg.norm(centers, axis=1), 8) / np.sqrt(3)
ax.mesh(
    octahedra,
    np.arange(len(octahedra)).reshape(-1, 3),
    color=np.column_stack([fade[:, None] * JADE, np.ones_like(fade)]),
    color_mode="face",
    shading="flat_lambert",
    normal_mode="face",
    normal_generation="face_flat",
)

ax.spheres(*corners.T, radius=0.20, color=GOLD, shading="lambert")
ax.spheres(*oxygen.T, radius=0.09, color=CORAL, shading="lambert")

ax.set_lighting(
    ambient_light_intensity=0.34,
    direction_to_light=(0.35, -0.90, 0.80),
    directional_light_intensity=0.75,
)
ax.set_camera(eye=(4.6, -10.0, 4.4), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=30.0, near=1.0, far=40.0)

plot.show()
