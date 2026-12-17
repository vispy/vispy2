"""Harmonic Sculpture from Spherical Waves

Spherical harmonics are the standing waves of a sphere. Here two of them push its radius in
and out to form a smooth sculpture. Color encodes that displacement, from indigo valleys to
golden crests, while baked diffuse and specular light reveals the curvature between them.
"""

import numpy as np
import vispy2 as vp

PALETTE = np.array(
    [
        [0.13, 0.12, 0.38],
        [0.10, 0.36, 0.52],
        [0.18, 0.64, 0.56],
        [0.97, 0.56, 0.42],
        [1.00, 0.84, 0.52],
    ]
)
LIGHT = np.array([0.10, -0.62, 0.78])
HALF = LIGHT + np.array([0.46, -0.80, 0.38])
HALF /= np.linalg.norm(HALF)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[226, 221, 216, 255], [226, 221, 216, 255], [251, 248, 242, 255], [251, 248, 242, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Stopping just short of the poles avoids collapsed triangles.
polar = np.linspace(0.004, np.pi - 0.004, 241)[:, None]
azimuth = np.linspace(0.0, 2 * np.pi, 361)[None, :]

# Unnormalized real harmonics: degree 8 with order 5, and degree 6 with order 0.
cosine = np.cos(polar)
tesseral = np.sin(polar) ** 5 * (5 * cosine**3 - cosine) * np.cos(5 * azimuth)
zonal = (231 * cosine**6 - 315 * cosine**4 + 105 * cosine**2 - 5) / 16
wave = tesseral / np.abs(tesseral).max() + 0.45 * zonal
radius = 1.25 + 0.42 * wave
surface = np.stack(
    [
        radius * np.sin(polar) * np.cos(azimuth),
        radius * np.sin(polar) * np.sin(azimuth),
        radius * cosine,
    ],
    axis=-1,
)

# Averaging the first and last normals hides the seam where the azimuth wraps around.
normal = np.cross(np.gradient(surface, axis=0), np.gradient(surface, axis=1))
normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
seam = normal[:, 0] + normal[:, -1]
seam /= np.linalg.norm(seam, axis=-1, keepdims=True)
normal[:, 0] = normal[:, -1] = seam

diffuse = np.clip(normal @ LIGHT, 0, 1)[..., None]
shine = np.clip(normal @ HALF, 0, 1)[..., None] ** 48
tone = (wave - wave.min()) / np.ptp(wave)
stops = np.linspace(0, 1, len(PALETTE))
base = np.stack([np.interp(tone, stops, channel) for channel in PALETTE.T], axis=-1)
rgb = np.clip(base * (0.42 + 0.70 * diffuse) + 0.40 * shine, 0, 1)
rgba = np.concatenate([rgb, np.ones_like(diffuse)], axis=-1)

index = np.arange(wave.size).reshape(wave.shape)
a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
faces = np.stack([a, d, c, a, c, b], axis=-1).reshape(-1, 3)
ax.mesh(surface.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")

ax.set_camera(eye=(4.1, -7.1, 3.4), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=24.0, near=1.0, far=40.0)

plot.show()
