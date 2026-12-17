"""Streamlines of a Swirling Vortex Ring

A smoke ring carries fluid around its core while swirl drives it along the ring. Combining both
motions winds every streamline around a torus. Tube color follows the angle around the core.
The gold arrows sketch the jet through the opening, which is fastest near the axis.
"""

import numpy as np
import vispy2 as vp

PALETTE = np.array([[0.30, 0.28, 0.78], [0.16, 0.66, 0.62], [0.98, 0.78, 0.45], [0.96, 0.42, 0.38]])
LIGHT = np.array([0.30, -0.52, 0.80])

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[6, 12, 30, 255], [6, 12, 30, 255], [16, 34, 62, 255], [16, 34, 62, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Each closed tube turns five times around the core during three trips along the ring.
along = np.linspace(0.0, 6 * np.pi, 901)
around = np.linspace(0.0, 2 * np.pi, 15)
index = np.arange(along.size * around.size).reshape(along.size, around.size)
a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)

radial = np.column_stack([np.cos(along), np.sin(along), np.zeros_like(along)])
vertical = np.array([0.0, 0.0, 1.0])
for start in np.arange(5) * 2 * np.pi / 15:
    # The minus sign makes the flow rise inside the ring, as the jet does.
    swirl = start - 5 * along / 3
    outward = np.cos(swirl)[:, None] * radial + np.sin(swirl)[:, None] * vertical
    center = 1.65 * radial + 0.72 * outward

    tangent = np.gradient(center, along, axis=0, edge_order=2)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    sideways = np.cross(tangent, outward)
    normal = (
        np.cos(around)[None, :, None] * outward[:, None]
        + np.sin(around)[None, :, None] * sideways[:, None]
    )
    tube = center[:, None] + 0.052 * normal

    tone = 1.5 + 1.5 * np.cos(swirl)
    rgb = np.column_stack([np.interp(tone, np.arange(4), channel) for channel in PALETTE.T])
    lit = np.clip(normal @ LIGHT, 0, 1)[..., None]
    shaded = np.clip(rgb[:, None] * (0.38 + 0.72 * lit) + 0.35 * lit**24, 0, 1)
    rgba = np.concatenate([shaded, np.ones_like(lit)], axis=-1)
    ax.mesh(tube.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")

# Concentric rings of arrows, with a parabolic speed profile.
distance = np.repeat([0.0, 0.30, 0.60], [1, 6, 12])
angle = np.concatenate([np.arange(n) * 2 * np.pi / n for n in (1, 6, 12)])
speed = 1.45 * (1.0 - 0.55 * (distance / 0.60) ** 2)
zero = np.zeros_like(speed)
ax.vectors(
    distance * np.cos(angle),
    distance * np.sin(angle),
    zero,
    zero,
    zero,
    speed,
    anchor="center",
    width=3.0,
    color=[255, 214, 130, 255],
)

ax.set_camera(eye=(4.2, -8.0, 6.6), target=(0.0, 0.0, -0.05), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=31.0, near=1.0, far=40.0)

plot.show()
