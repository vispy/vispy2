"""Synthetic fluorescence microscopy of a cell layer

Microscopes often record one grayscale image per fluorescent marker. This example
simulates three of them: nuclei, cell membranes and small organelles. Each channel is
multiplied by its own color, and their sum forms one RGBA image. The scale bar and its
label are ordinary visuals in data coordinates, so they follow the image when you zoom.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(8)
width, height = 720, 540  # Four pixels per micrometer.
x, y = np.meshgrid(np.arange(width) / 4, np.arange(height) / 4)

# Place cells on a jittered grid that extends beyond the image.
grid = np.stack(np.meshgrid(np.arange(-10, 200, 24), np.arange(-10, 160, 24)), axis=-1)
cells = grid.reshape(-1, 2) + rng.uniform(-8, 8, (grid.size // 2, 2))

# Track the two nearest cells, and draw an elliptical nucleus in each one.
nearest = np.full((height, width), np.inf)
second = np.full((height, width), np.inf)
nuclei = np.zeros((height, width))
for cx, cy in cells:
    dx, dy = x - cx, y - cy
    distance = np.hypot(dx, dy)
    second = np.minimum(second, np.maximum(nearest, distance))
    nearest = np.minimum(nearest, distance)
    turn = rng.uniform(0, np.pi)
    along = (dx * np.cos(turn) + dy * np.sin(turn)) / rng.uniform(5.5, 7)
    across = (dy * np.cos(turn) - dx * np.sin(turn)) / rng.uniform(4, 5.2)
    nuclei += rng.uniform(0.65, 1) * np.exp(-((along**2 + across**2) ** 2))

# Filter noise in Fourier space to obtain a fine, organic texture.
frequency = np.hypot(np.fft.fftfreq(height)[:, None], np.fft.rfftfreq(width))
band = np.exp(-(((frequency - 0.06) / 0.025) ** 2))
texture = np.fft.irfft2(np.fft.rfft2(rng.normal(size=(height, width))) * band, (height, width))
texture /= texture.std()

membrane = np.exp(-(((second - nearest) / 1.5) ** 2)) * (0.85 + 0.15 * texture)
membrane += 0.12 * np.exp(-(second - nearest) / 7)
organelles = np.clip(texture - 0.9, 0, 2) * np.exp(-(((nearest - 8.5) / 3) ** 2))
nuclei *= 0.85 + 0.12 * texture

# Add the colored light of each channel to a navy background.
light = np.array([8, 11, 30]) + nuclei[..., None] * [92, 98, 255]
light += membrane[..., None] * [30, 205, 150] + organelles[..., None] * [255, 120, 72]
image = np.full((height, width, 4), 255, np.uint8)
image[..., :3] = np.clip(light + rng.normal(0, 3, light.shape), 0, 255)

plot, axes = vp.subplots()
axes.imshow(image, extent=(0, 180, 0, 135), origin="lower", interpolation="linear")
axes.fill_between([143, 177], 17, 4, color=[8, 11, 30, 205])
axes.segments([[150, 8]], [[170, 8]], color=[250, 204, 98, 255], width=4)
axes.text([160], [11], "20 µm", color=[255, 247, 226, 255], anchor_x="center")
axes.set_xlim(0, 180)
axes.set_ylim(0, 135)
axes.set_xlabel("x (µm)")
axes.set_ylabel("y (µm)")
axes.set_title("Nuclei, membranes and organelles")

plot.show()
