"""A vortex street drawn with flowing lines

A cylinder in a steady stream sheds eddies that turn in alternating directions. This model
places them in two staggered rows, then follows the flow from thousands of starting points.
Each line brightens along its path. Coral eddies turn clockwise and teal ones turn the
other way, while indigo marks the calm stream and gold its fastest parts.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(4)
spacing = 0.02
x = np.arange(-7, 18, spacing)
y = np.arange(-8, 8, spacing)[:, None]

# The velocity derives from a stream function, here the flow around a unit cylinder.
squared = np.maximum(x**2 + y**2, 1)
stream = y * (1 - 1 / squared)
spin = np.zeros_like(stream)
wall = 1 - np.exp(-(squared - 1) / 2)  # Eddies do not push fluid through the cylinder.
for number in range(9):
    side = 1 if number % 2 == 0 else -1
    core = 0.32 + 0.05 * number  # Viscosity widens the older eddies.
    distance = (x - 2.4 - 2.05 * number) ** 2 + (y - 0.62 * side) ** 2 + core
    stream += side * 0.44 * wall * np.log(distance / 40)
    spin -= side * (core / distance) ** 2
speed_y, speed_x = np.gradient(stream, spacing)
speed_x, speed_y = speed_y, -speed_x

# Start from a jittered grid, outside the cylinder, and take small midpoint steps.
grid = np.stack(np.meshgrid(np.arange(-6, 14, 0.24), np.arange(-6.6, 6.7, 0.24)), axis=-1)
point = grid.reshape(-1, 2) + rng.uniform(-0.12, 0.12, (grid.size // 2, 2))
point = point[np.hypot(point[:, 0], point[:, 1]) > 1.03]
steps, pieces = 50, 5
trail = np.empty((steps + 1, len(point), 2))
trail[0] = point
for step in range(steps):
    middle = trail[step]
    for fraction in (0.5, 1.0):
        column = np.clip(np.rint((middle[:, 0] + 7) / spacing).astype(int), 0, x.size - 1)
        row = np.clip(np.rint((middle[:, 1] + 8) / spacing).astype(int), 0, y.size - 1)
        velocity = np.column_stack((speed_x[row, column], speed_y[row, column]))
        middle = trail[step] + 0.06 * fraction * velocity
    trail[step + 1] = middle

# Cut every line into pieces that share their end points, dim tails first.
length = steps // pieces
vertices = np.concatenate(
    [
        trail[length * piece : length * (piece + 1) + 1].transpose(1, 0, 2).reshape(-1, 2)
        for piece in range(pieces)
    ]
)
middle = trail[length // 2 :: length].reshape(-1, 2)
column = np.clip(np.rint((middle[:, 0] + 7) / spacing).astype(int), 0, x.size - 1)
row = np.clip(np.rint((middle[:, 1] + 8) / spacing).astype(int), 0, y.size - 1)

# Mix the colors from the local speed and rotation, then fade them into the background.
navy = np.array([7, 10, 28])
fast = np.clip((np.hypot(speed_x, speed_y)[row, column] - 1.2) / 0.6, 0, 1)[:, None]
turning = np.clip(2.2 * np.abs(spin[row, column]), 0, 1)[:, None]
eddy = np.where(spin[row, column, None] < 0, [255, 108, 88], [42, 216, 176])
rgb = (1 - fast) * [50, 58, 156] + fast * [255, 206, 104]
rgb = (1 - turning) * rgb + turning * eddy
bright = np.repeat(np.linspace(0.16, 1, pieces), len(point))[:, None]
rgb = (1 - bright) * navy + bright * rgb
color = np.column_stack((rgb, np.full(len(rgb), 255))).astype(np.uint8)
width = np.repeat(np.linspace(0.6, 1.5, pieces), len(point))

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -100, 100, color=[*navy, 255])
axes.path(vertices, [length + 1] * len(color), color=color, width=width, join="bevel")

# Draw the cylinder as a fan of triangles with a bright rim.
angle = np.linspace(0, 2 * np.pi, 121)
rim = np.column_stack((np.cos(angle), np.sin(angle)))
fan = np.column_stack((np.zeros(120, int), np.arange(1, 121), np.arange(2, 122)))
axes.primitives(
    np.vstack(([[0, 0]], rim)),
    topology="triangle_list",
    indices=fan.ravel(),
    color=[24, 28, 66, 255],
)
axes.path(rim, color=[255, 236, 196, 255], width=2, join="bevel")

axes.set_xlim(-3, 13.4)
axes.set_ylim(-6, 6)
axes.set_xlabel("Distance downstream (cylinder radii)")
axes.set_ylabel("Distance across")
axes.set_title("Eddies in the wake of a cylinder")

plot.show()
