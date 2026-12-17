"""Shared Vertices and Indexed Edges

Geometry is compact when its points are stored once and referred to by index. This icosahedron
has twelve vertices, and an index array pairs them into thirty edges. The inner solid reuses
the same points with triples of indices. Labels show the number of each vertex.
"""

import numpy as np
import vispy2 as vp

# Cyclic permutations of (0, +-1, +-golden) are the twelve vertices.
golden = (1 + np.sqrt(5)) / 2
base = np.array([[0.0, s, g] for s in (-1.0, 1.0) for g in (-golden, golden)])
points = np.vstack([np.roll(base, shift, axis=1) for shift in range(3)])

# Two vertices share an edge at distance two. Three mutual neighbors form a face.
near = np.isclose(np.linalg.norm(points[:, None] - points[None], axis=-1), 2.0)
edges = np.argwhere(np.triu(near))
faces = np.array(
    [[i, j, k] for i, j in edges for k in range(j + 1, 12) if near[i, k] and near[j, k]]
)

# Orient every face outward so that the light reaches its visible side.
p, q, r = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
inward = np.sum(np.cross(q - p, r - p) * p, axis=1) < 0
faces[inward] = faces[inward][:, ::-1]

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[8, 12, 32, 255], [8, 12, 32, 255], [30, 30, 74, 255], [30, 30, 74, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)
ax.primitives(points, topology="line_list", indices=edges.ravel(), color=[250, 204, 120, 255])
ax.mesh(
    0.62 * points,
    faces,
    color=[44, 164, 140, 255],
    shading="flat_lambert",
    normal_mode="face",
    normal_generation="face_flat",
)
ax.spheres(*points.T, radius=0.11, color=[246, 112, 96, 255], shading="lambert")
ax.set_lighting(
    ambient_light_intensity=0.32,
    direction_to_light=(0.2, -0.7, 0.8),
    directional_light_intensity=0.75,
)
ax.text(
    *(1.17 * points).T,
    [str(number) for number in range(12)],
    color=[244, 238, 224, 255],
    font_size_px=17,
    anchor_x="center",
    anchor_y="center",
)
ax.set_camera(eye=(5.4, -6.4, 4.0), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=32.0, near=1.0, far=40.0)

plot.show()
