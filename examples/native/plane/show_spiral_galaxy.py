"""A million-star spiral galaxy

Each star is one translucent screen pixel. Logarithmic arms, a warm central bulge
and a scattering of star-forming regions come from a few random distributions.
Because the pixels are blended, dense regions glow without computing a density map.
Zoom in to separate the individual stars.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(2)
n = 1_000_000
n_bulge = n // 5

# Stars follow four logarithmic arms that become fuzzier towards the center.
radius = 0.25 + rng.gamma(2.2, 1.35, n)
arm = rng.integers(0, 4, n) * np.pi / 2
spread = rng.normal(0, 0.16 + 0.35 * np.exp(-radius / 1.5), n)
angle = arm + 2.4 * np.log(radius) + spread
angle += (rng.random(n) < 0.22) * rng.uniform(0, 2 * np.pi, n)  # Stars between the arms.
radius[:n_bulge] = np.abs(rng.normal(0, 0.75, n_bulge))
angle[:n_bulge] = rng.uniform(0, 2 * np.pi, n_bulge)

# Tilt the disc, then rotate it on the sky.
u = radius * np.cos(angle) + rng.normal(0, 0.06, n)
v = 0.58 * radius * np.sin(angle) + rng.normal(0, 0.06, n)
x = 0.93 * u - 0.37 * v
y = 0.37 * u + 0.93 * v

# Blend gold, coral and indigo with the distance to the center.
stops = [0, 1.2, 3.2, 6, 11]
color = np.empty((n, 4), np.uint8)
color[:, 0] = np.interp(radius, stops, [255, 255, 226, 124, 78])
color[:, 1] = np.interp(radius, stops, [240, 203, 122, 128, 92])
color[:, 2] = np.interp(radius, stops, [205, 120, 132, 246, 214])
color[:, 3] = 76
nursery = (np.abs(spread) < 0.07) & (radius > 1.8) & (rng.random(n) < 0.3)
color[nursery] = [70, 226, 178, 110]

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -100, 100, color=[6, 9, 26, 255])
axes.pixels(x, y, color=color, size=1)

# A few larger foreground stars add depth.
sky = rng.uniform((-12, -9), (12, 9), (350, 2))
axes.scatter(sky, color=[255, 247, 226, 210], size=rng.uniform(1, 4, 350))

axes.set_xlim(-12, 12)
axes.set_ylim(-9, 9)
axes.set_xlabel("Distance (kpc)")
axes.set_ylabel("Distance (kpc)")
axes.set_title("One million stars")

plot.show()
