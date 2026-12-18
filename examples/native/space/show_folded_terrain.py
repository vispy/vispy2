"""Folded Strata Beneath an Eroded Terrain

A geological block model is one scalar field seen twice. Each rock layer is a level set of
height minus fold, so the same coloring function paints the eroded surface and the cut walls.
Layers therefore meet exactly at the edges. Light is baked into smooth vertex colors.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp

Array = npt.NDArray[np.float64]

# Shale, oxidized sandstone and limestone in stratigraphic order.
LAYERS = np.array(
    [
        [0.14, 0.26, 0.32],
        [0.23, 0.43, 0.45],
        [0.65, 0.75, 0.68],
        [0.97, 0.86, 0.64],
        [0.95, 0.60, 0.34],
        [0.73, 0.32, 0.21],
        [0.50, 0.22, 0.20],
        [0.82, 0.47, 0.31],
        [0.98, 0.78, 0.52],
        [0.99, 0.91, 0.73],
        [0.46, 0.63, 0.60],
        [0.24, 0.38, 0.42],
    ]
)
LIGHT = np.array([-0.35, -0.55, 0.76])


def fold(x: Array, y: Array) -> Array:
    bend = 0.36 * np.sin(1.9 * x + 0.7 * y + 0.6 * np.sin(1.3 * y))
    return np.asarray(bend + 0.13 * np.sin(3.6 * x - 1.2 * y + 0.5))


def terrain(x: Array, y: Array) -> Array:
    # A sinuous incision cuts across progressively finer ridges.
    channel = y - 0.39 * np.sin(2.5 * x) - 0.13 * np.cos(5 * x + y)
    height = 0.25 + 0.4 * fold(x, y) - 0.77 * np.exp(-((channel / 0.32) ** 2))
    for i in range(6):
        angle = i * 2.4
        frequency = 1.8 * 2**i
        u = frequency * (x * np.cos(angle) + y * np.sin(angle))
        v = frequency * (y * np.cos(angle) - x * np.sin(angle))
        ridge = np.abs(np.sin(u + 0.8 * np.sin(v + 0.4 * np.sin(u))))
        height = height + 0.43 * 0.52**i * (0.65 - ridge)
    return np.asarray(height)


def strata(points: Array, light: Array) -> Array:
    depth = (points[..., 2] - fold(points[..., 0], points[..., 1])) / 0.12
    layer = np.floor(depth).astype(int)
    fraction = depth - layer
    blend = np.clip((fraction - 0.78) / 0.22, 0, 1)[..., None]
    rgb = LAYERS[layer % len(LAYERS)] * (1 - blend) + LAYERS[(layer + 1) % len(LAYERS)] * blend
    contact = 1 - 0.18 * np.exp(-(((fraction - 0.8) / 0.11) ** 2))
    rgb = np.clip(rgb * (light * contact)[..., None], 0, 1)
    return np.concatenate([rgb, np.ones_like(light)[..., None]], axis=-1)


def grid_faces(rows: int, columns: int) -> npt.NDArray[np.int64]:
    index = np.arange(rows * columns).reshape(rows, columns)
    a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
    return np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)


plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[8, 12, 30, 255], [8, 12, 30, 255], [28, 34, 72, 255], [28, 34, 72, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# The eroded top, with normals from the height gradient.
side = np.linspace(-2.0, 2.0, 301)
x, y = np.meshgrid(side, side)
z = terrain(x, y)
slope_y, slope_x = np.gradient(z, side, side)
normal = np.stack([-slope_x, -slope_y, np.ones_like(z)], axis=-1)
normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
light = 0.37 + 0.86 * np.clip(normal @ LIGHT, 0, 1)
top = np.stack([x, y, z], axis=-1)
ax.mesh(
    top.reshape(-1, 3),
    grid_faces(301, 301),
    color=strata(top, light).reshape(-1, 4),
    color_mode="vertex",
)

# Four vertical cuts through the same field.
level = np.linspace(0.0, 1.0, 81)[:, None]
edge = np.full_like(side, 2.0)
for wall_x, wall_y, brightness in (
    (side, -edge, 0.94),
    (edge, side, 0.72),
    (side, edge, 0.60),
    (-edge, side, 0.80),
):
    wall_z = -1.08 + level * (terrain(wall_x, wall_y) + 1.08)
    wall = np.stack(
        [np.broadcast_to(wall_x, wall_z.shape), np.broadcast_to(wall_y, wall_z.shape), wall_z],
        axis=-1,
    )
    shade = brightness * (0.48 + 0.52 * np.broadcast_to(level, wall_z.shape))
    ax.mesh(
        wall.reshape(-1, 3),
        grid_faces(81, 301),
        color=strata(wall, shade).reshape(-1, 4),
        color_mode="vertex",
    )

ax.set_camera(eye=(5.2, -7.6, 5.0), target=(0.0, 0.0, -0.42), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=34.0, near=1.0, far=40.0)

plot.show()
