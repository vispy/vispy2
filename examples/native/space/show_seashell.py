"""Seashell from a Logarithmic Spiral

Many shells grow by adding a scaled copy of their own opening. Sweeping an ellipse along a
logarithmic spiral, while its size grows at the same rate, reproduces that self-similarity.
Fine ribs modulate the radius, and wavy pigment bands follow the direction of growth.
"""

import numpy as np
import vispy2 as vp

IVORY = np.array([0.99, 0.91, 0.78])
CORAL = np.array([0.93, 0.43, 0.34])
INDIGO = np.array([0.22, 0.18, 0.45])
PEARL = np.array([1.00, 0.72, 0.60])
LIGHT = np.array([0.25, -0.70, 0.67])
HALF = LIGHT + np.array([0.14, -0.93, 0.34])
HALF /= np.linalg.norm(HALF)

# The ring angle starts on the inner side, which hides the seam of the swept surface.
turn = np.linspace(0.0, 12 * np.pi, 1681)[:, None]
ring = np.linspace(np.pi, 3 * np.pi, 193)[None, :]
growth = np.exp(0.115 * (turn - turn[-1]))

plot, ax = vp.subplots(projection="3d", canvas_size=vp.protocol.CanvasSize.pixel_exact(1600, 1200))
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[232, 221, 204, 255], [232, 221, 204, 255], [252, 248, 240, 255], [252, 248, 240, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

index = np.arange(turn.size * ring.size).reshape(turn.size, ring.size)
a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)

# A pearly lining, then the slightly larger outer wall.
for scale, facing in ((0.955, -1.0), (1.0, 1.0)):
    size = scale * (1.0 + 0.025 * np.cos(22 * turn))
    radius = growth * (1.05 + 0.78 * size * np.cos(ring))
    height = growth * (-2.55 + 0.98 * size * np.sin(ring))
    # The last turn ends with the opening toward the viewer.
    angle = turn + 0.9 * np.pi
    shell = np.stack([radius * np.cos(angle), radius * np.sin(angle), height], axis=-1)

    normal = np.cross(np.gradient(shell, axis=0), np.gradient(shell, axis=1))
    normal *= facing / np.linalg.norm(normal, axis=-1, keepdims=True)
    diffuse = np.clip(normal @ LIGHT, 0, 1)[..., None]
    shine = np.clip(normal @ HALF, 0, 1)[..., None] ** 36

    base = np.broadcast_to(PEARL, shell.shape)
    if facing > 0:
        wave = np.sin(5 * ring + 0.9 * np.sin(4 * turn))[..., None]
        band = np.clip(2.5 * wave - 0.6, 0, 1)
        spot = np.clip(3.0 * wave * np.sin(11 * turn)[..., None] - 1.7, 0, 1)
        base = IVORY * (1 - band) + CORAL * band
        base = base * (1 - spot) + INDIGO * spot
    rgb = np.clip(base * (0.46 + 0.62 * diffuse) + 0.28 * shine, 0, 1)
    rgba = np.concatenate([rgb, np.ones_like(diffuse)], axis=-1)
    ax.mesh(shell.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")

ax.set_camera(eye=(1.6, -11.0, 2.0), target=(0.0, 0.0, -1.75), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=21.5, near=1.0, far=40.0)

plot.show()
