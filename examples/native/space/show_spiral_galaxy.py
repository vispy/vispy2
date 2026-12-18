"""A spiral galaxy in a million points

Explore a synthetic galaxy with 400,000 stars, 80,000 dust particles and 520,000 points
in bright clusters. Additive blending makes dense regions glow. The density-wave model
is adapted from Nicolas P. Rougier’s Glumpy example.
"""

# Copyright (c) 2014 Nicolas P. Rougier.
#
# Redistribution and use in source and binary forms, with or without modification, are permitted
# provided that the following conditions are met:
#
# * Redistributions of source code must retain the above copyright notice, this list of conditions
#   and the following disclaimer.
# * Redistributions in binary form must reproduce the above copyright notice, this list of
#   conditions and the following disclaimer in the documentation and/or other materials provided
#   with the distribution.
# * Neither Nicolas P. Rougier's name nor the names of contributors may be used to endorse or promote
#   products derived from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR
# IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND
# FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
# CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER
# IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT
# OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(42)
n = 1_000_000
stars = 400_000
r = np.r_[np.abs(rng.normal(0, 0.48, stars)), np.sqrt(rng.uniform(0.002, 1, n - stars))]
# Elliptical orbits rotate with radius. Their overlaps form the spiral arms.
theta = rng.uniform(0, 2 * np.pi, n)
ratio = 1 - 0.16 * np.minimum(1, r / 0.32)
phi = -6.7 * r + 0.9 + 0.045 * np.sin(21 * r)
x, y = r * np.cos(theta), r * ratio * np.sin(theta)
u = x * np.cos(phi) - y * np.sin(phi)
v = x * np.sin(phi) + y * np.cos(phi)
h = rng.normal(size=n) * (0.018 + 0.095 * np.exp(-r / 0.2))
xyz = np.column_stack((u, v, h))
# Draw complexes at several scales, using the orbit distribution for their centers.
seeds = rng.integers(stars, stars + 80000, 5400)
count = n - stars - 80000
scale = rng.lognormal(-3.96, 0.68, len(seeds))
pick = rng.integers(0, len(seeds), count)
xyz[stars + 80000 :] = xyz[seeds[pick]] + scale[pick, None] * rng.normal(size=(len(pick), 3))
r[stars + 80000 :] = r[seeds[pick]]
# Taper the outer halo into the field of view, including the faintest outliers.
distance = np.linalg.norm(xyz, axis=1)
outer = distance > 0.88
edge = 0.88 + 0.06 * np.tanh((distance[outer] - 0.88) / 0.06)
xyz[outer] *= (edge / distance[outer])[:, None]

color = np.zeros((n, 4), np.uint8)
color[:, 0] = np.interp(r, [0, 0.15, 0.6, 1], [255, 201, 138, 84])
color[:, 1] = np.interp(r, [0, 0.15, 0.6, 1], [208, 182, 155, 97])
color[:, 2] = np.interp(r, [0, 0.15, 0.6, 1], [170, 240, 255, 172])
color[:, 3] = rng.integers(4, 14, n)
color[:stars, 3] = np.clip(rng.lognormal(2.1, 1.08, stars), 4, 255)
color[:, 3] = np.maximum(1, color[:, 3] * np.clip((1.12 - r) * 2.65, 0, 1))
color[::41, :3] = [255, 173, 104]
size = rng.uniform(1, 3, n)
size[:stars] = rng.uniform(0.8, 1.8, stars)
plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    coordinate_space="ndc",
    color=[9, 12, 18, 255],
    order=-1,
)

color[:, 3] = np.rint(color[:, 3] * 0.45)
points = ax.scatter(xyz, blend="additive", color=color, size=size * 1.1)
# The browser rotates points around these centers, in radians per second.
particle_orbits = points, [0.0, 0.0, 0.0], [0.0, 0.0, 0.13]
ax.set_camera(eye=(0.7, -2.1, 2.55), target=(0, 0, 0), up=(0, 1, 0))
ax.set_perspective(fov_y_degrees=34.0, near=0.1, far=12.0)
# Compress bright regions in the floating-point browser preview.
soft_highlights = True
plot.show()
