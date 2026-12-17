"""Orbits Through a Globular Star Cluster

Stars in a Plummer model crowd toward a dense core, with radii drawn by inverting the enclosed
mass. Color suggests temperature, from coral giants to blue-white stars. The stylized rosettes
show how orbits in an extended cluster precess instead of closing like planetary ellipses.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(12)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[4, 6, 18, 255], [10, 10, 32, 255], [22, 20, 54, 255], [8, 14, 36, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Plummer radii, truncated so that a few distant stars do not dictate the framing.
count = 14000
mass = rng.uniform(0.001, 0.93, count)
radius = 0.62 / np.sqrt(mass ** (-2 / 3) - 1)
direction = rng.normal(size=(count, 3))
direction /= np.linalg.norm(direction, axis=1, keepdims=True)
stars = radius[:, None] * direction

temperature = np.clip(rng.beta(2.0, 2.2, count) + 0.12 * (1 - radius), 0, 1)
palette = np.array([[240, 104, 88], [250, 184, 104], [255, 240, 208], [150, 184, 255]])
stops = np.linspace(0, 1, len(palette))
rgb = np.column_stack([np.interp(temperature, stops, channel) for channel in palette.T])
brightness = np.clip(rng.pareto(2.6, count), 0.0, 3.0) / 3.0
rgb *= (0.42 + 0.58 * np.sqrt(brightness))[:, None]
ax.pixels(
    stars,
    color=np.column_stack([rgb, np.full(count, 255)]).astype(np.uint8),
    size=1.0 + 2.2 * brightness,
)

# Precessing orbits in differently tilted planes, each with its star at the end of the path.
phase = np.linspace(0.0, 18 * np.pi, 2400)
for size, tilt, node, color in (
    (1.95, 1.15, 0.3, (72, 202, 168)),
    (1.50, 0.55, 2.2, (250, 190, 92)),
    (1.10, 1.75, 4.0, (246, 112, 104)),
):
    distance = size * (0.68 + 0.32 * np.cos(1.444 * phase))
    u, v = distance * np.cos(phase), distance * np.sin(phase)
    path = np.column_stack(
        [
            u * np.cos(node) - v * np.cos(tilt) * np.sin(node),
            u * np.sin(node) + v * np.cos(tilt) * np.cos(node),
            v * np.sin(tilt),
        ]
    )
    fade = np.linspace(0.30, 0.95, len(path))[:, None]
    trail = np.column_stack([fade * np.array(color), np.full(len(path), 255)]).astype(np.uint8)
    ax.primitives(path, topology="line_strip", color=trail)
    ax.spheres(*path[-1:].T, radius=0.06, color=[*color, 255], shading="unlit_rgba")

ax.set_camera(eye=(5.0, -7.5, 3.6), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=36.0, near=1.0, far=40.0)

plot.show()
