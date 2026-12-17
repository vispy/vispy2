"""The silky folds of a Clifford attractor

Two short equations move each point to its next position. Repeating them reveals a
shape that never quite repeats itself. Here, 10,000 points take 200 steps, and NumPy
counts the two million visits in a fine grid. The logarithm of each count selects an
RGBA color, so both faint veils and bright folds remain visible.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(3)
a, b, c, d = -1.4, 1.6, 1.0, 0.7
width, height = 800, 600
extent = (-2.15, 2.15, -2.0, 2.0)

x, y = rng.uniform(-1, 1, (2, 10_000))
counts = np.zeros(width * height)
for step in range(220):
    x, y = np.sin(a * y) + c * np.cos(a * x), np.sin(b * x) + d * np.cos(b * y)
    if step >= 20:  # Let the points reach the attractor first.
        column = ((x - extent[0]) / (extent[1] - extent[0]) * width).astype(int)
        row = ((y - extent[2]) / (extent[3] - extent[2]) * height).astype(int)
        counts += np.bincount(row * width + column, minlength=width * height)

# Map the density from navy to indigo, coral, gold and ivory.
density = np.log1p(counts)
density /= np.quantile(density, 0.999)
stops = [0, 0.25, 0.55, 0.8, 1]
image = np.full((height * width, 4), 255, np.uint8)
image[:, 0] = np.interp(density, stops, [8, 68, 240, 252, 255])
image[:, 1] = np.interp(density, stops, [11, 62, 98, 198, 250])
image[:, 2] = np.interp(density, stops, [30, 168, 104, 98, 232])

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -100, 100, color=[8, 11, 30, 255])
axes.imshow(image.reshape(height, width, 4), extent=extent, origin="lower", interpolation="linear")
axes.set_xlim(extent[0], extent[1])
axes.set_ylim(extent[2], extent[3])
axes.set_xlabel("x")
axes.set_ylabel("y")
axes.set_title("Clifford attractor")

plot.show()
