"""A wave interference dashboard

Three sources create ripples that reinforce or cancel each other. Four panels study
the same field: its height, two profiles, the distribution of its values and its slope.
The colored lines in the first panel mark the positions of the two profiles.
"""

import numpy as np
import vispy2 as vp

x = np.linspace(-6, 6, 360)
y = np.linspace(-4, 4, 240)
xx, yy = np.meshgrid(x, y)
field = np.zeros_like(xx)
for cx, cy in [(-3, -1.5), (3, -1.5), (0, 2.2)]:
    distance = np.hypot(xx - cx, yy - cy)
    field += np.cos(5 * distance) / np.sqrt(1 + distance)

indigo, jade = [94, 100, 235, 255], [40, 200, 152, 255]
coral, gold = [255, 112, 90, 255], [250, 200, 92, 255]
navy = [10, 14, 36, 255]

plot, grid = vp.subplots(2, 2)
assert isinstance(grid, np.ndarray)
height, profile, distribution, slope = grid.flat

# The scalar image uses a perceptually ordered colormap.
height.imshow(field, extent=(-6, 6, -4, 4), origin="lower", cmap="magma", clim=(-1.6, 1.6))
height.segments([[-6, 0], [-6, 2]], [[6, 0], [6, 2]], color=[jade, gold], width=2)
height.set_xlim(-6, 6)
height.set_ylim(-4, 4)
height.set_title("Wave height")

# Rows 120 and 180 lie close to y = 0 and y = 2.
profile.fill_between([-100, 100], -100, 100, color=navy)
profile.plot(x, field[120] + 1.6, color=jade, width=1.8)
profile.plot(x, field[180] - 1.6, color=gold, width=1.8)
profile.set_xlim(-6, 6)
profile.set_ylim(-3.6, 3.6)
profile.set_yticks([-1.6, 1.6], ["y = 2", "y = 0"])
profile.set_title("Profiles")

# One color per bin separates troughs from crests.
edges = np.linspace(-2, 2, 41)
mix = np.linspace(0, 1, 40)[:, None]
colors = np.rint((1 - mix) * indigo + mix * coral).astype(np.uint8)
distribution.fill_between([-100, 100], -100, 100, color=navy)
values, _, _ = distribution.hist(field.ravel(), bins=edges, density=True, color=colors)
distribution.set_xlim(-2, 2)
distribution.set_ylim(0, 1.1 * values.max())
distribution.set_xlabel("Height")
distribution.set_title("Distribution")

# Arrows point uphill. Sampling every 15th value keeps them readable.
dy, dx = np.gradient(field, y, x)
pick = (slice(7, None, 15), slice(7, None, 15))
steepness = np.hypot(dx[pick], dy[pick]).ravel()
blend = np.clip(steepness / 4, 0, 1)[:, None]
arrows = np.rint((1 - blend) * indigo + blend * gold).astype(np.uint8)
slope.fill_between([-100, 100], -100, 100, color=navy)
slope.quiver(
    xx[pick].ravel(),
    yy[pick].ravel(),
    dx[pick].ravel(),
    dy[pick].ravel(),
    color=arrows,
    scale=0.11,
    width=1.5,
    anchor="center",
)
slope.set_xlim(-6, 6)
slope.set_ylim(-4, 4)
slope.set_xlabel("x")
slope.set_title("Slope")

plot.show()
