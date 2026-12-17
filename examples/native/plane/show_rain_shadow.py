"""Warmth and rain on an imaginary island

One color can carry two variables. Here coral means warm and dry, teal warm and wet, indigo
cold and wet, and pale gray cold and dry. Moist wind arrives from the west and drops its
rain on rising slopes, which leaves a dry rain shadow behind the mountains. The square key
places a sample of the land in this climate space.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(21)
width, height = 880, 660
x, y = np.meshgrid(np.linspace(0, 400, width), np.linspace(0, 300, height))

# Filtered noise has detail at every scale, like real relief.
frequency = np.hypot(np.fft.fftfreq(height)[:, None], np.fft.rfftfreq(width))
noise = np.fft.rfft2(rng.normal(size=(height, width))) / (frequency + 0.003) ** 2.0
relief = np.fft.irfft2(noise * np.exp(-((frequency / 0.12) ** 2)), (height, width))
relief = (relief - relief.mean()) / relief.std()

# An island outline, with a mountain range that curves from south to north.
outline = 1.25 - ((x - 232) / 138) ** 2 - ((y - 154) / 124) ** 2
ridge = np.exp(-(((x - 205 - 22 * np.sin(y / 48)) / 30) ** 2))
land_shape = np.clip(outline, 0, 1)
elevation = 0.75 * outline + 0.30 * relief + land_shape * ridge * (1.5 + 0.45 * relief) - 0.28
land = elevation > 0

# Carry moisture eastward, one column at a time. Rising air loses water as rain.
uphill = np.maximum(np.gradient(np.maximum(elevation, 0), axis=1), 0)
moisture = np.ones(height)
rain = np.zeros((height, width))
for column in range(width):
    rain[:, column] = moisture * (0.0016 + 0.55 * uphill[:, column])
    moisture = moisture - rain[:, column] + 0.012 * ~land[:, column] * (1 - moisture)
    moisture = 0.25 * np.roll(moisture, 1) + 0.5 * moisture + 0.25 * np.roll(moisture, -1)

# Wind also spreads the rain, so smooth it with a wide Gaussian filter.
spread = np.exp(-((frequency * 28) ** 2))
rain = np.fft.irfft2(np.fft.rfft2(rain) * spread, (height, width))
low, high = np.quantile(rain[land], [0.04, 0.94])
wet = np.clip((rain - low) / (high - low), 0, 1)
warm = np.clip(1.12 - 0.0021 * y - 0.42 * np.maximum(elevation, 0), 0, 1)

# Blend four corner colors, first along warmth and then along rain.
cold_dry, warm_dry = np.array([232, 226, 232]), np.array([250, 126, 84])
cold_wet, warm_wet = np.array([68, 72, 184]), np.array([14, 158, 134])
dry = cold_dry + warm[..., None] * (warm_dry - cold_dry)
soaked = cold_wet + warm[..., None] * (warm_wet - cold_wet)
rgb = dry + wet[..., None] * (soaked - dry)

# Light from the northwest reveals the relief.
slope_y, slope_x = np.gradient(elevation, 1 / 14)
light = (0.75 + 0.5 * slope_x - 0.5 * slope_y) / np.sqrt(1 + slope_x**2 + slope_y**2)
rgb *= np.clip(0.36 + 0.86 * light, 0.35, 1.18)[..., None]

# Depth bands surround the coast. A pale line marks the shore itself.
depth = np.clip(-elevation, 0, 2.4)
band = np.floor(depth * 5) / 12
sea = np.array([38, 58, 112]) + band[..., None] * (np.array([9, 13, 36]) - [38, 58, 112])
image = np.full((height, width, 4), 255, np.uint8)
image[..., :3] = np.clip(np.where(land[..., None], rgb, sea), 0, 255)
shore = land & ~(np.roll(land, 1, 0) & np.roll(land, -1, 0) & np.roll(land, 1, 1))
image[shore, :3] = [255, 240, 208]

plot, axes = vp.subplots()
axes.imshow(image, extent=(0, 400, 0, 300), origin="lower", interpolation="linear")

# The key repeats the same blend over every combination of warmth and rain.
across, up = np.meshgrid(np.linspace(0, 1, 128), np.linspace(0, 1, 128))
dry = cold_dry + up[..., None] * (warm_dry - cold_dry)
soaked = cold_wet + up[..., None] * (warm_wet - cold_wet)
key = np.full((128, 128, 4), 255, np.uint8)
key[..., :3] = dry + across[..., None] * (soaked - dry)
axes.imshow(key, extent=(22, 84, 22, 84), origin="lower", interpolation="linear")
sample = rng.choice(np.flatnonzero(land), 450, replace=False)
axes.pixels(
    22 + 62 * wet.ravel()[sample],
    22 + 62 * warm.ravel()[sample],
    color=[12, 14, 40, 190],
    size=2,
)
ivory = [255, 244, 220, 255]
axes.text([53], [11], "More rain", color=ivory, anchor_x="center")
axes.text([15], [53], "Warmer", color=ivory, anchor_x="center", rotation_rad=np.pi / 2)

# Arrows over the sea show the wind that brings the rain.
wind = np.arange(125, 226, 20)
axes.vectors(
    np.full(wind.size, 18),
    wind,
    np.full(wind.size, 34),
    np.zeros(wind.size),
    color=[255, 206, 112, 255],
    width=2,
)
axes.text([18], [238], "Moist wind", color=[255, 206, 112, 255])

axes.set_xlim(0, 400)
axes.set_ylim(0, 300)
axes.set_xlabel("East (km)")
axes.set_ylabel("North (km)")
axes.set_title("A mountain range divides the climate")

plot.show()
