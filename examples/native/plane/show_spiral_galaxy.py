"""A million-star spiral galaxy

Zoom into the blue knots along the arms. Each contains a cluster of young stars.
The older stars form a diffuse disk around a warm central bulge. This synthetic
galaxy uses a million translucent pixels and a few brighter foreground stars.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(42)
n = 1_000_000

# Draw a diffuse exponential disk, then collect some stars along two uneven arms.
radius = rng.gamma(2, 1.85, n)
angle = rng.uniform(-np.pi, np.pi, n)
bulge = slice(0, 170_000)
radius[bulge] = np.abs(rng.normal(0, 0.94, bulge.stop))
arm = slice(760_000, n)
radius[arm] = 0.9 + rng.gamma(2.7, 1.28, n - arm.start)


def ridge(r):
    return 4.2 * np.log1p(r) + 0.07 * np.sin(1.3 * r)


side = rng.choice([0, np.pi], n - arm.start, p=[0.56, 0.44])
r = radius[arm]
angle[arm] = ridge(r) + side + 0.17 * np.sin(0.8 * r + side) + rng.normal(0, 0.19 + 0.34 / r)

# Small associations of young stars break up the smooth spiral.
knots = rng.choice(rng.integers(arm.start, 960_000, 420), 40_000)
radius[960_000:] = radius[knots] + rng.normal(0, 0.16, len(knots))
angle[960_000:] = angle[knots] + rng.normal(0, 0.033, len(knots))
u = radius * np.cos(angle)
v = 0.62 * radius * np.sin(angle) + rng.normal(0, 0.08, n)
v[bulge] *= 1.35
x, y = 0.88 * u - 0.47 * v, 0.47 * u + 0.88 * v

# Vary stellar color within each population. Dust obscures the inner edge of each arm.
color = np.empty((n, 4), np.uint8)
color[:] = [187, 157, 139, 22]
color[bulge] = [254, 211, 142, 65]
color[arm] = [126, 151, 208, 33]
color[960_000:] = [155, 186, 239, 54]
color[960_000:][knots % 7 == 0] = [252, 144, 164, 64]
phase = angle - ridge(radius)
phase -= 0.17 * np.sin(0.8 * radius) * np.sign(np.cos(phase))
dust = (radius > 1.1) & (np.abs(np.sin(phase - 0.21)) < rng.uniform(0, 0.11, n))
color[dust] = [68, 51, 42, 37]
color[rng.random(n) < np.exp(-((radius / 0.62) ** 2))] = [255, 239, 202, 90]
color[:, 3] = np.clip(color[:, 3] * rng.lognormal(-0.2, 0.75, n), 4, 220)

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -100, 100, color=[6, 9, 26, 255])
axes.pixels(x, y, color=color, size=1)

# A few larger foreground stars add depth.
sky = rng.uniform((-12, -9), (12, 9), (105, 2))
axes.scatter(sky, color=[225, 232, 255, 145], size=rng.uniform(1, 3, 105))

axes.set_xlim(-12, 12)
axes.set_ylim(-9, 9)
axes.set_xlabel("Distance (kpc)")
axes.set_ylabel("Distance (kpc)")
axes.set_title("One million stars")

plot.show()
