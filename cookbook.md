# VisPy2 cookbook

Run each script separately in a Python environment with the coordinated VisPy2 and Datoviz wheels. The browser versions display the figure automatically.

## Lines and annotations

Use one line per signal when there are only a few. For recordings with many channels, concatenate the vertices and keep a separate count for each trace.

Each sample has a time and an amplitude. The three curves share the same time array. Changing the damping changes the envelope without changing the frequency. Text anchors use data coordinates, so a label follows its curve during a pan.

### Try a change

Double the sampling interval without changing the time span. Compare the peaks before and after. Once a period contains only a few samples, a line between samples can hide the actual amplitude.

The recording stores each channel in a contiguous block. The counts passed to path must add up to the number of vertices. If you see a diagonal line between channels, check those boundaries before changing the camera.

### learn_line_plot

```python
"""Draw and label several lines

Call plot() once per curve, and choose its color and width in pixels. Colors are RGBA
values between 0 and 255. Text uses the same data coordinates as the curves, so a label
can sit next to the line that it describes, without a separate legend.
"""

import numpy as np
import vispy2 as vp

time = np.linspace(0, 10, 800)
indigo, jade, coral = [82, 88, 214, 255], [22, 160, 120, 255], [238, 92, 72, 255]

plot, axes = vp.subplots()
axes.set_facecolor([252, 248, 238, 255])
axes.plot([0, 10], [0, 0], color=[60, 66, 96, 70], width=1)

# The same oscillation fades at three different speeds.
for damping, color in [(0.08, indigo), (0.25, jade), (0.7, coral)]:
    axes.plot(time, np.exp(-damping * time) * np.cos(3 * time), color=color, width=3)

axes.text([2.25], [0.93], "slow decay", color=indigo, font_size_px=15)
axes.text([4.65], [0.43], "medium", color=jade, font_size_px=15)
axes.text([2.08], [0.06], "fast", color=coral, font_size_px=13, anchor_x="center")

axes.set_xlim(0, 10)
axes.set_ylim(-1.15, 1.15)
axes.set_xlabel("Time (s)")
axes.set_ylabel("Displacement")
axes.set_title("Damped oscillations")

plot.show()
```

### show_neural_traces

```python
"""Sixty-four channels of neural activity

Simulated extracellular voltage on a 64-contact probe. Each neuron has its own
spike shape and rate. Nearby contacts see a weaker version of the same spike,
overlapping shared background fluctuations and independent recording noise.
One path visual draws all 64 traces. These are illustrative synthetic signals.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(42)
channels, samples = 64, 3000
time = np.arange(samples) / 30  # milliseconds at 30 kHz
depth = np.arange(channels)[:, None]

# Local background fields overlap along the probe. Filter noise at several time scales.
signal = rng.normal(0, 0.045, (channels, samples))
for width, spread, gain in [(6, 1.5, 0.065), (70, 5, 0.058), (230, 9, 0.048)]:
    centers = np.arange(-spread, channels + spread, spread)
    fields = np.exp(-0.5 * ((depth - centers) / spread) ** 2)
    kernel = np.hanning(width)
    kernel /= np.linalg.norm(kernel)
    noise = rng.normal(size=(len(centers), samples + width - 1))
    filtered = np.array([np.convolve(row, kernel, "valid") for row in noise])
    signal += gain * (fields @ filtered)

# Short negative spikes with a slower rebound. The spatial footprint and latency
# depend on distance from each simulated neuron. Leave a refractory gap between spikes.
for site in rng.uniform(1, channels - 1, 120):
    offset = depth - site
    footprint = np.exp(-0.5 * (offset / rng.uniform(0.55, 1.9)) ** 2)
    width = rng.uniform(0.075, 0.16)
    amplitude = rng.uniform(0.8, 2.8)
    interval = 1000 / rng.uniform(3, 21)
    onset = rng.exponential(interval)
    while onset < time[-1]:
        window = np.abs(time - onset) < 2
        t = (time[window] - onset - 0.022 * offset) / width
        wave = -np.exp(-0.5 * t**2) + 0.38 * np.exp(-0.16 * (t - 3.2) ** 2)
        signal[:, window] += amplitude * footprint * wave
        onset += 2 + rng.exponential(interval)

vertices = np.column_stack((np.tile(time, channels), (signal + depth).ravel()))

# Colors run along the probe: indigo, jade, gold, then coral.
stops = [0, 21, 42, 63]
color = np.full((channels, 4), 255, np.uint8)
color[:, 0] = np.interp(depth[:, 0], stops, [116, 46, 250, 255])
color[:, 1] = np.interp(depth[:, 0], stops, [122, 206, 200, 108])
color[:, 2] = np.interp(depth[:, 0], stops, [250, 164, 92, 92])

plot, axes = vp.subplots()
axes.set_facecolor([8, 12, 32, 255])
axes.path(vertices, [samples] * channels, color=color, width=1.1, join="bevel")
axes.set_xlim(0, 100)
axes.set_ylim(-3, channels + 2)
axes.set_yticks([0, 16, 32, 48, 63], ["1", "17", "33", "49", "64"])
axes.set_xlabel("Time (ms)")
axes.set_ylabel("Channel")
axes.set_title("Simulated extracellular activity · 64 contacts")

plot.show()
```

## Intervals and error bars

A band works well for a continuous model. Error bars work well for a few measurements at known positions. In both cases tell readers what the interval represents.

Compute the upper and lower bounds on the same ordered grid as the fit. Draw the translucent region first, then the line, then the observations. The diamonds mark measurements. A model value at a grid point need not coincide with a diamond.

### Try a change

Change the factor multiplying error on both boundaries from two to one. The curve should stay fixed. A narrower band alone says nothing about whether the model fits better.

Bars and error bars share numeric positions. Keep the labels attached to those positions when reordering the categories. For measured data, distinguish the spread of observations from the uncertainty in a mean.

### learn_confidence_band

```python
"""Add an uncertainty band to a fitted curve

Combine three visuals to show measurements and a model together. They appear in the order
in which you create them: the translucent band first, then the curve, then the markers.
The band covers two standard errors on each side of a quadratic fit.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(12)
dose = np.linspace(0.3, 9.7, 32)
response = 1.5 + 2.1 * dose - 0.15 * dose**2 + rng.normal(0, 0.8, dose.size)

# Fit a quadratic curve and compute its standard error everywhere.
coefficients, covariance = np.polyfit(dose, response, 2, cov=True)
x = np.linspace(0, 10, 200)
powers = np.vander(x, 3)
fit = powers @ coefficients
error = np.sqrt(np.sum((powers @ covariance) * powers, axis=1))

plot, axes = vp.subplots()
axes.set_facecolor([252, 248, 238, 255])
axes.fill_between(x, fit + 2 * error, fit - 2 * error, color=[82, 88, 214, 60])
axes.plot(x, fit, color=[82, 88, 214, 255], width=3)
axes.markers(
    dose,
    response,
    shape="diamond",
    color=[242, 102, 80, 255],
    size=12,
    stroke_color=[252, 248, 238, 255],
    stroke_width=1.5,
)
axes.set_xlim(0, 10)
axes.set_ylim(0, 11)
axes.set_xlabel("Dose (mg)")
axes.set_ylabel("Response")
axes.set_title("Quadratic fit with uncertainty")

plot.show()
```

### learn_bar_chart

```python
"""Compare categories with bars and error bars

Give each bar a position, a height and, optionally, its own color. Tick labels turn the
numeric positions into category names. Error bars are a separate visual that shows the
uncertainty of each measurement, with a cap size in pixels.
"""

import vispy2 as vp

habitats = ["Forest", "Meadow", "Wetland", "Coast", "Desert"]
species = [46, 61, 74, 38, 17]
uncertainty = [5, 4, 7, 4, 3]
colors = [
    [82, 88, 214, 255],
    [40, 138, 178, 255],
    [28, 172, 130, 255],
    [242, 182, 66, 255],
    [242, 102, 80, 255],
]

plot, axes = vp.subplots()
axes.set_facecolor([252, 248, 238, 255])
axes.bar(range(5), species, width=0.68, color=colors)
axes.errorbar(range(5), species, uncertainty, capsize=6, width=2, color=[34, 38, 66, 255])
axes.set_xlim(-0.6, 4.6)
axes.set_ylim(0, 90)
axes.set_xticks(range(5), habitats)
axes.set_ylabel("Number of species")
axes.set_title("Wetlands host the most species")

plot.show()
```

## Comparing distributions

Count observations in fixed intervals to compare populations. For two continuous variables, count them in a grid and display the result as an image.

Here 61 edges divide the interval into 60 bins. The groups have different sample counts. With density enabled, the sum of height times bin width is one for each group within the selected range. A tall bar indicates concentration, even if its group is smaller.

### Try a change

Reduce the edge count from 61 to 16. Look at how the apparent separation changes. Keep the edges common to both groups and check how many observations fall outside them.

The attractor revisits some locations far more often than others. Accumulating visits before drawing makes the distribution visible. You can no longer identify an individual visit from a pixel. Keep the underlying samples if you need that operation.

### learn_histogram

```python
"""Compare two distributions with histograms

A histogram counts how many values fall in each interval, or bin. Use the same bins for
both groups to make them comparable, and density=True to ignore their different sizes.
Translucent colors keep both shapes visible where they overlap.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(6)
control = rng.normal(310, 38, 4000)
trained = rng.normal(248, 27, 2500)
bins = np.linspace(150, 450, 61)
jade, coral = [48, 211, 163, 255], [255, 116, 92, 255]

plot, axes = vp.subplots()
axes.set_facecolor([10, 14, 36, 255])
axes.hist(control, bins=bins, density=True, color=[255, 116, 92, 165])
axes.hist(trained, bins=bins, density=True, color=[48, 211, 163, 165])

# Mark the mean of each group.
means = [trained.mean(), control.mean()]
axes.segments([[m, 0] for m in means], [[m, 0.0182] for m in means], color=[jade, coral], width=2)
axes.text(means, [0.0186, 0.0186], ["trained", "control"], color=[jade, coral], anchor_x="center")

axes.set_xlim(150, 450)
axes.set_ylim(0, 0.02)
axes.set_yticks([0, 0.005, 0.01, 0.015], ["0", "0.005", "0.010", "0.015"])
axes.set_xlabel("Reaction time (ms)")
axes.set_ylabel("Density")
axes.set_title("Training shortens reaction times")

plot.show()
```

### show_clifford_attractor

```python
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
axes.set_facecolor([8, 11, 30, 255])
axes.imshow(image.reshape(height, width, 4), extent=extent, origin="lower", interpolation="linear")
axes.set_xlim(extent[0], extent[1])
axes.set_ylim(extent[2], extent[3])
axes.set_xlabel("x")
axes.set_ylabel("y")
axes.set_title("Clifford attractor")

plot.show()
```

## Size and color

Start with two coordinates. Add a scalar color scale when you want readers to compare a third variable across points.

Temperature and growth determine position. Humidity supplies one scalar per point. Passing the same scale to scatter and colorbar keeps the legend consistent. The explicit range from 0 to 100 lets a second dataset use the same colors for the same percentages.

### Try a change

Replace the age array with a constant point size. Check which clusters become easier to see. Then narrow the color range and inspect the endpoints for saturation.

The climate map combines two measurements into a single color. A one-dimensional colorbar cannot explain that mapping. Read the two-dimensional key along each axis separately before interpreting mixtures.

### learn_scatter_colors

```python
"""Show four variables in a scatter plot

A scatter plot can show more than two variables. Position gives the first two, while
size and color give two more. A color scale maps values to colors, and passing the same
scale to colorbar() guarantees that the bar matches the points.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(4)
n = 420
temperature = rng.uniform(5, 35, n)
growth = 12 * np.exp(-(((temperature - 22) / 8) ** 2)) + rng.normal(0, 0.9, n)
humidity = np.clip(6 * growth + rng.normal(12, 10, n), 0, 100)
age = rng.uniform(5, 20, n)

plot, axes = vp.subplots()
axes.set_facecolor([252, 248, 238, 255])
scale = axes.color_scale(cmap="plasma", clim=(0, 100))
axes.scatter(temperature, growth, c=humidity, color_scale=scale, size=age, alpha=0.85)
axes.colorbar(scale, label="Humidity (%)", ticks=[0, 25, 50, 75, 100])
axes.set_xlim(3, 37)
axes.set_ylim(-3, 16)
axes.set_xlabel("Temperature (°C)")
axes.set_ylabel("Growth (mm/day)")
axes.set_title("Larger points are older plants")

plot.show()
```

### show_rain_shadow

```python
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
```

## Images in physical units

When each array entry represents a sampled location, choose the physical extent and origin before adding labels or measurements.

In a two-dimensional array the first index selects a row and the second a column. This example places hours horizontally and days vertically. The extent gives the outer bounds. A pixel center lies half a pixel inside those bounds.

### Try a change

Reverse the vertical origin. Check where January appears relative to the labels. If you transpose the input, change the extent and the labels as well.

The microscopy overlay uses lines and text in the same coordinates as the image. For experimental data derive the scale bar length from the calibrated pixel spacing. Test it after zooming, especially if horizontal and vertical spacing differ.

### learn_image_colorbar

```python
"""Display a 2D array as an image

imshow() turns a 2D array of numbers into colors. The extent places the image in data
coordinates, and origin="lower" puts the first row at the bottom. Set clim to choose the
values at both ends of the colormap, then add a colorbar to make the colors readable.
"""

import numpy as np
import vispy2 as vp

hour = np.linspace(0, 24, 240)
day = np.linspace(0, 365, 180)[:, None]

# Temperature follows a yearly cycle and a daily cycle, strongest in summer.
season = -np.cos(2 * np.pi * (day - 20) / 365)
daily = -np.cos(2 * np.pi * (hour - 3) / 24)
temperature = 12 + 10 * season + (4 + 2 * season) * daily

plot, axes = vp.subplots()
scale = axes.color_scale(cmap="inferno", clim=(-5, 30))
axes.imshow(
    temperature,
    extent=(0, 24, 0, 365),
    origin="lower",
    interpolation="linear",
    color_scale=scale,
)
axes.colorbar(scale, label="Temperature (°C)", ticks=[0, 10, 20, 30])
axes.set_xlim(0, 24)
axes.set_ylim(0, 365)
axes.set_xticks([0, 6, 12, 18, 24])
axes.set_yticks([15, 105, 196, 288], ["Jan", "Apr", "Jul", "Oct"])
axes.set_xlabel("Hour of the day")
axes.set_title("A year of temperatures")

plot.show()
```

### show_cell_microscopy

```python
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
```

## Linked panels

Use shared limits to compare the same observations under different encodings. Keep independent limits when two panels measure different quantities.

Both panels receive the same point coordinates. One uses a color per group and the other a scalar for local density. Link the axes before setting the final limits. This lets one Python call establish the same region in both panels.

### Try a change

Move the left x limits inward. Find a point near the new boundary and check that it stays aligned in the right panel. Remove the link and compare again.

The dashboard derives several views from one field. A profile samples a line, a histogram discards position, and arrows encode slope. A histogram count has different units from a spatial coordinate, so sharing every axis would be misleading.

### learn_linked_panels

```python
"""Link the limits of two panels

Side-by-side panels are easier to compare when they cover the same region. After a call
to link_axes(), changing the limits of one panel in your code also changes the other. Here,
both panels show the same points: the first by group, the second by local density.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(9)
group = np.repeat([0, 1, 2], 400)
centers = np.array([[-1.5, -0.8], [1.4, -0.5], [0, 1.6]])
points = centers[group] + rng.normal(0, 0.55, (group.size, 2))
palette = np.array([[112, 118, 255, 255], [48, 211, 163, 255], [255, 116, 92, 255]], np.uint8)

# Count the neighbors of each point within a small radius.
offsets = points[:, None] - points
neighbors = np.sum(np.hypot(offsets[..., 0], offsets[..., 1]) < 0.3, axis=1)

plot = vp.Figure()
left = plot.add_axes()
right = plot.add_axes()
for axes in (left, right):
    axes.set_facecolor([10, 14, 36, 255])
    axes.set_xlabel("Feature 1")

left.scatter(points, color=palette[group], size=5)
left.set_ylabel("Feature 2")
left.set_title("Groups")
right.scatter(points, c=neighbors, cmap="viridis", clim=(0, 70), size=5)
right.set_title("Local density")

# The limits of the left panel now also apply to the right one.
plot.link_axes(left, right)
left.set_xlim(-3.5, 3.5)
left.set_ylim(-3, 3.8)

plot.show()
```

### show_wave_dashboard

```python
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
profile.set_facecolor(navy)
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
distribution.set_facecolor(navy)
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
slope.set_facecolor(navy)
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
```

## Arrows and streamlines

Arrows show a local direction at a set of positions. Streamlines show how the direction changes along a path. They answer different questions about the same field.

The arrays x and y locate each arrow. The components u and v determine its displacement. This plot computes speed before compressing the displayed lengths. The colors still represent the original speed. Centering the arrow keeps the sample location at its midpoint.

### Try a change

Remove the length compression and inspect the slow regions. For real data mask zero speeds before dividing by the magnitude, or use a masked division with an explicit zero result.

A streamline joins successive positions along a field. Look at how the alternating vortices bend the curves. A steady flow illustration does not establish a particle trajectory through a changing field.

### learn_vector_field

```python
"""Draw a vector field with arrows

Each arrow needs a position and two components that give its direction and length. Here,
they describe the flow around two vortices that turn in opposite directions. Color shows
the speed, so the arrows can stay short enough not to overlap.
"""

import numpy as np
import vispy2 as vp

x, y = np.meshgrid(np.linspace(-3.8, 3.8, 27), np.linspace(-2.7, 2.7, 19))
x, y = x.ravel(), y.ravel()

# Add the rotating flow of each vortex.
u, v = np.zeros_like(x), np.zeros_like(y)
for center, spin in [(-1.6, 1), (1.6, -1)]:
    strength = spin / (0.5 + (x - center) ** 2 + y**2)
    u -= strength * y
    v += strength * (x - center)

# Blend from indigo to jade to gold with the speed.
speed = np.hypot(u, v)
color = np.full((x.size, 4), 255, np.uint8)
for channel, values in enumerate([[96, 48, 252], [102, 211, 204], [236, 163, 92]]):
    color[:, channel] = np.interp(speed, [0.1, 0.6, 1.1], values)

# Compress the lengths, but keep the directions.
length = 0.1 + 0.22 * speed / speed.max()
u, v = length * u / speed, length * v / speed

plot, axes = vp.subplots()
axes.set_facecolor([10, 14, 36, 255])
axes.quiver(x, y, u, v, color=color, width=2, anchor="center")
axes.scatter([-1.6, 1.6], [0, 0], color=[255, 116, 92, 255], size=12)
axes.set_xlim(-4, 4)
axes.set_ylim(-3, 3)
axes.set_xlabel("x")
axes.set_ylabel("y")
axes.set_title("Two opposite vortices")

plot.show()
```

### show_vortex_street

```python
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
axes.set_facecolor([*navy, 255])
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
```

## Event times and rates

Use a raster for discrete events and traces for a continuously sampled signal. The two examples simulate different stages of a neural recording.

Each event produces one short segment. Its horizontal position is time and its row identifies the simulated neuron. The population curve uses a smoothed count, scaled into a strip above the raster. Its vertical coordinate is for display, so do not read it as an absolute firing rate.

### Try a change

Change the smoothing width while leaving the simulated events fixed. A wider window reduces noise but makes short bursts look longer. Keep the original spikes visible to check that interpretation.

Voltage traces preserve the waveform and the differences between nearby contacts. A channel indexes a recording site. It does not necessarily correspond to one neuron.

### show_spike_raster

```python
"""A spike raster with its population rate

Each tick marks a spike from one of 240 simulated neurons. Some cells briefly
fall silent when others fire faster. The gold trace follows their mean firing
rate, smoothed over time and scaled to its peak.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(5)
neurons, bins = 240, 4500
duration = 4.5
time = (np.arange(bins) + 0.5) * duration / bins

# Cells have different baseline rates and share fluctuations with nearby units.
depth = np.linspace(0, 1, neurons)[:, None]
baseline = rng.lognormal(1.55, 0.92, (neurons, 1))
drive = np.zeros((neurons, bins))
for _ in range(32):
    center = rng.uniform(0, duration)
    width = rng.uniform(0.018, 0.22)
    local = np.exp(-0.5 * ((depth - rng.random()) / rng.uniform(0.04, 0.32)) ** 2)
    drive += rng.normal(0.3, 0.8) * local * np.exp(-0.5 * ((time - center) / width) ** 2)

# Brief shared inputs recruit a different subset of cells on each occasion.
for onset in [0.68, 1.82, 2.13, 3.54]:
    delay = rng.normal(0.035, 0.022, (neurons, 1))
    elapsed = np.maximum(0, time - onset - delay)
    response = (1 - np.exp(-elapsed / 0.013)) * np.exp(-elapsed / rng.uniform(0.05, 0.16))
    drive += rng.normal(1.1, 1.6, (neurons, 1)) * response
rate = np.minimum(baseline * np.exp(drive), 120)
spikes = rng.random(rate.shape) < rate * duration / bins
# Leave at least two milliseconds between successive spikes from one cell.
spikes[:, 1:] &= ~spikes[:, :-1]
row, column = np.nonzero(spikes)
LIGHT_THEME = False
low, high = (
    ([67, 45, 154, 255], [0, 94, 107, 255])
    if LIGHT_THEME
    else ([142, 142, 255, 255], [68, 224, 193, 255])
)
palette = np.linspace(low, high, neurons).astype(np.uint8)
start = np.column_stack((time[column], row + 0.05))
end = np.column_stack((time[column], row + 0.95))

# Smooth the population rate, then place it above the raster.
kernel = np.exp(-(np.linspace(-3, 3, 91) ** 2) / 2)
population = np.convolve(spikes.mean(axis=0), kernel / kernel.sum(), mode="same")
curve = 254 + 50 * population / population.max()
time, curve = time[::10], curve[::10]  # The smooth curve needs fewer vertices.

plot, axes = vp.subplots()
axes.set_facecolor([255, 255, 255, 255] if LIGHT_THEME else [8, 12, 32, 255])
axes.segments(start, end, color=palette[row], width=1.25)
axes.fill_between(
    time, curve, 254, color=[255, 229, 174, 255] if LIGHT_THEME else [96, 78, 54, 255]
)
axes.plot(time, curve, color=[159, 78, 0, 255] if LIGHT_THEME else [250, 200, 92, 255], width=2)
axes.set_xlim(0, duration)
axes.set_ylim(-4, 312)
axes.set_yticks([0, 80, 160, 239, 279], ["1", "81", "161", "240", "Rate"])
axes.set_xlabel("Time (s)")
axes.set_title("Population activity across 240 simulated neurons")

plot.show()
```

### show_neural_traces

```python
"""Sixty-four channels of neural activity

Simulated extracellular voltage on a 64-contact probe. Each neuron has its own
spike shape and rate. Nearby contacts see a weaker version of the same spike,
overlapping shared background fluctuations and independent recording noise.
One path visual draws all 64 traces. These are illustrative synthetic signals.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(42)
channels, samples = 64, 3000
time = np.arange(samples) / 30  # milliseconds at 30 kHz
depth = np.arange(channels)[:, None]

# Local background fields overlap along the probe. Filter noise at several time scales.
signal = rng.normal(0, 0.045, (channels, samples))
for width, spread, gain in [(6, 1.5, 0.065), (70, 5, 0.058), (230, 9, 0.048)]:
    centers = np.arange(-spread, channels + spread, spread)
    fields = np.exp(-0.5 * ((depth - centers) / spread) ** 2)
    kernel = np.hanning(width)
    kernel /= np.linalg.norm(kernel)
    noise = rng.normal(size=(len(centers), samples + width - 1))
    filtered = np.array([np.convolve(row, kernel, "valid") for row in noise])
    signal += gain * (fields @ filtered)

# Short negative spikes with a slower rebound. The spatial footprint and latency
# depend on distance from each simulated neuron. Leave a refractory gap between spikes.
for site in rng.uniform(1, channels - 1, 120):
    offset = depth - site
    footprint = np.exp(-0.5 * (offset / rng.uniform(0.55, 1.9)) ** 2)
    width = rng.uniform(0.075, 0.16)
    amplitude = rng.uniform(0.8, 2.8)
    interval = 1000 / rng.uniform(3, 21)
    onset = rng.exponential(interval)
    while onset < time[-1]:
        window = np.abs(time - onset) < 2
        t = (time[window] - onset - 0.022 * offset) / width
        wave = -np.exp(-0.5 * t**2) + 0.38 * np.exp(-0.16 * (t - 3.2) ** 2)
        signal[:, window] += amplitude * footprint * wave
        onset += 2 + rng.exponential(interval)

vertices = np.column_stack((np.tile(time, channels), (signal + depth).ravel()))

# Colors run along the probe: indigo, jade, gold, then coral.
stops = [0, 21, 42, 63]
color = np.full((channels, 4), 255, np.uint8)
color[:, 0] = np.interp(depth[:, 0], stops, [116, 46, 250, 255])
color[:, 1] = np.interp(depth[:, 0], stops, [122, 206, 200, 108])
color[:, 2] = np.interp(depth[:, 0], stops, [250, 164, 92, 92])

plot, axes = vp.subplots()
axes.set_facecolor([8, 12, 32, 255])
axes.path(vertices, [samples] * channels, color=color, width=1.1, join="bevel")
axes.set_xlim(0, 100)
axes.set_ylim(-3, channels + 2)
axes.set_yticks([0, 16, 32, 48, 63], ["1", "17", "33", "49", "64"])
axes.set_xlabel("Time (ms)")
axes.set_ylabel("Channel")
axes.set_title("Simulated extracellular activity · 64 contacts")

plot.show()
```

## Camera and perspective

Set the camera direction first. Then choose a field of view and fit the geometry. Two images can fill exactly the same area while giving very different impressions of depth.

The eye is the position of the observer. The target defines the viewing direction and the up vector fixes roll. A wide vertical field of view allows a closer eye. Near objects then look much larger than distant objects of the same radius.

### Try a change

Give both panels the same field of view and fit each camera again. The size gradient should become similar. If faces vanish while orbiting, check the near and far clipping distances.

In a lattice the repeated cell provides a scale reference. The cutaway reveals interior geometry without relying on semi-transparent layers. Rotate the model to distinguish an actual missing cell from an occluded one.

### learn_perspective

```python
"""Field of View and Perspective

A wide field of view with a close camera exaggerates depth. A narrow one from farther away
flattens it. The two panels show the same spiral of equal spheres, and fit_camera moves each
camera to the distance that frames the scene for its field of view.
"""

import numpy as np
import vispy2 as vp

turn = np.linspace(0.0, 5 * np.pi, 46)
x, y, z = np.cos(turn), np.linspace(-2.4, 2.4, turn.size), np.sin(turn)

# Color runs from coral near the camera to indigo far away.
palette = np.array([[248, 116, 96], [250, 196, 108], [56, 178, 150], [84, 92, 204]])
position = np.linspace(0, 3, turn.size)
rgb = np.column_stack([np.interp(position, np.arange(4), channel) for channel in palette.T])
color = np.column_stack([rgb, np.full(turn.size, 255)]).astype(np.uint8)

plot = vp.Figure()
for field_of_view in (75.0, 18.0):
    ax = plot.add_axes(projection="3d")
    ax.mesh(
        [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
        [[0, 1, 2], [0, 2, 3]],
        color=[[8, 14, 32, 255], [8, 14, 32, 255], [24, 36, 72, 255], [24, 36, 72, 255]],
        coordinate_space="ndc",
        color_mode="vertex",
        order=-1,
    )
    ax.spheres(x, y, z, radius=0.19, color=color, shading="lambert")
    ax.set_lighting(
        ambient_light_intensity=0.35,
        direction_to_light=(-0.4, -0.7, 0.8),
        directional_light_intensity=0.75,
    )
    ax.text(
        [0.0],
        [0.0],
        [-1.75],
        f"{field_of_view:.0f} degrees",
        color=[238, 232, 216, 255],
        font_size_px=16,
        anchor_x="center",
        anchor_y="top",
    )
    # The eye sets only the direction here. Fitting replaces its distance.
    ax.set_camera(eye=(1.2, -3.0, 0.8), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
    ax.set_perspective(fov_y_degrees=field_of_view)
    ax.fit_camera(margin=1.0)

plot.show()
```

### show_molecular_lattice

```python
"""Perovskite Lattice with a Cutaway Octant

A perovskite crystal repeats one cubic cell, with large cations at the corners and oxygen on
every face. The jade octahedra join the oxygen sites and each enclose a hidden metal ion. One
octant is cut away to show the interior. Sphere radii use data units, so they scale on zoom.
"""

import numpy as np
import vispy2 as vp

GOLD = [244, 190, 92, 255]
CORAL = [246, 112, 96, 255]
JADE = np.array([0.24, 0.80, 0.68])

EYE = np.array([4.6, -10.0, 4.4])
VIEW = EYE / np.linalg.norm(EYE)
LIGHT = np.array([0.35, -0.90, 0.80])
LIGHT /= np.linalg.norm(LIGHT)
HALF = LIGHT + VIEW
HALF /= np.linalg.norm(HALF)


def shade(normal: np.ndarray, color: np.ndarray) -> np.ndarray:
    """Bake a soft highlight into the color of each facet for the initial view."""
    diffuse = np.clip(normal @ LIGHT, 0, 1)[..., None]
    facing = np.clip(normal @ HALF, 0, 1)[..., None]
    rim = (1 - np.abs(normal @ VIEW))[..., None] ** 3
    rgb = color * (0.78 + 0.22 * diffuse) + 0.50 * facing**36 + 0.08 * facing**8 + 0.10 * rim
    return np.clip(rgb, 0, 1)


plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[6, 10, 26, 255], [6, 10, 26, 255], [22, 30, 66, 255], [22, 30, 66, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Corner cations on a 4 x 4 x 4 grid, cell centers on a 3 x 3 x 3 grid.
corners = np.stack(np.meshgrid(*[np.arange(4) - 1.5] * 3, indexing="ij"), -1).reshape(-1, 3)
centers = np.stack(np.meshgrid(*[np.arange(3) - 1.0] * 3, indexing="ij"), -1).reshape(-1, 3)
toward_viewer = np.array([1.0, -1.0, 1.0])
corners = corners[~np.all(corners * toward_viewer > 0, axis=1)]
centers = centers[~np.all(centers * toward_viewer > -0.5, axis=1)]

# Six oxygen sites surround each center. Neighboring cells share them.
axes = np.vstack([np.eye(3), -np.eye(3)])
oxygen = np.unique((centers[:, None] + 0.5 * axes).reshape(-1, 3), axis=0)

# An octahedron has one triangle per octant. Reversing half of them makes all face outward.
signs = np.stack(np.meshgrid(*[[-1.0, 1.0]] * 3, indexing="ij"), -1).reshape(-1, 3)
triangles = signs[:, :, None] * np.eye(3)
mirrored = signs.prod(axis=1) < 0
triangles[mirrored] = triangles[mirrored][:, ::-1]
octahedra = (centers[:, None, None] + 0.50 * triangles).reshape(-1, 3)

# Cells farther from the middle of the crystal are slightly darker.
fade = 1.0 - 0.35 * np.repeat(np.linalg.norm(centers, axis=1), 8) / np.sqrt(3)
# Each face is lit with its own outward normal, including a specular glint.
face_normal = np.tile(signs / np.sqrt(3), (len(centers), 1))
face_rgb = shade(face_normal, fade[:, None] * JADE)
ax.mesh(
    octahedra,
    np.arange(len(octahedra)).reshape(-1, 3),
    color=np.column_stack([face_rgb, np.ones_like(fade)]),
    color_mode="face",
    shading="flat_lambert",
    normal_mode="face",
    normal_generation="face_flat",
)

ax.spheres(*corners.T, radius=0.20, color=GOLD, shading="lambert")
ax.spheres(*oxygen.T, radius=0.09, color=CORAL, shading="lambert")

ax.set_lighting(
    ambient_light_intensity=0.24,
    direction_to_light=(0.35, -0.90, 0.80),
    directional_light_intensity=0.94,
)
ax.set_camera(eye=(4.6, -10.0, 4.4), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=30.0, near=1.0, far=40.0)

plot.show()
```

## Indexed geometry

Store each vertex once and describe the connections with integer indices. This is useful when several edges and faces meet at the same location.

A line list consumes pairs of indices. A triangular surface consumes triples. Both can reference the same position array. A closed icosahedron has 12 vertices, 30 edges and 20 faces. The counts satisfy the Euler relation 12 − 30 + 20 = 2.

### Try a change

Hide the spheres and look for gaps at the corners. Then draw just one edge. Check that the selected indices are zero-based and smaller than the number of positions.

The terrain combines a surface with exposed sides. Reuse the boundary positions so adjacent surfaces meet. When an edge must have a sharp lighting discontinuity, the two sides can share positions but need different normals.

### learn_indexed_edges

```python
"""Shared Vertices and Indexed Edges

Geometry is compact when its points are stored once and referred to by index. This icosahedron
has twelve vertices, and an index array pairs them into thirty edges. The inner solid reuses
the same points with triples of indices. Labels show the number of each vertex.
"""

import numpy as np
import vispy2 as vp

# Cyclic permutations of (0, +-1, +-golden) are the twelve vertices.
golden = (1 + np.sqrt(5)) / 2
base = np.array([[0.0, s, g] for s in (-1.0, 1.0) for g in (-golden, golden)])
points = np.vstack([np.roll(base, shift, axis=1) for shift in range(3)])

# Two vertices share an edge at distance two. Three mutual neighbors form a face.
near = np.isclose(np.linalg.norm(points[:, None] - points[None], axis=-1), 2.0)
edges = np.argwhere(np.triu(near))
faces = np.array(
    [[i, j, k] for i, j in edges for k in range(j + 1, 12) if near[i, k] and near[j, k]]
)

# Orient every face outward so that the light reaches its visible side.
p, q, r = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
inward = np.sum(np.cross(q - p, r - p) * p, axis=1) < 0
faces[inward] = faces[inward][:, ::-1]

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[8, 12, 32, 255], [8, 12, 32, 255], [30, 30, 74, 255], [30, 30, 74, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)
ax.primitives(points, topology="line_list", indices=edges.ravel(), color=[250, 204, 120, 255])
ax.mesh(
    0.62 * points,
    faces,
    color=[44, 164, 140, 255],
    shading="flat_lambert",
    normal_mode="face",
    normal_generation="face_flat",
)
ax.spheres(*points.T, radius=0.11, color=[246, 112, 96, 255], shading="lambert")
ax.set_lighting(
    ambient_light_intensity=0.32,
    direction_to_light=(0.2, -0.7, 0.8),
    directional_light_intensity=0.75,
)
ax.text(
    *(1.17 * points).T,
    [str(number) for number in range(12)],
    color=[244, 238, 224, 255],
    font_size_px=17,
    anchor_x="center",
    anchor_y="center",
)
ax.set_camera(eye=(5.4, -6.4, 4.0), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=32.0, near=1.0, far=40.0)

plot.show()
```

### show_folded_terrain

```python
"""Folded strata beneath a synthetic landscape

Cut through the hills to see how the rock layers line up. The same formula
colors the surface and the exposed walls, so every layer meets at the edge.
Vertex colors also carry the shading.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp

Array = npt.NDArray[np.float64]

# Shale, oxidized sandstone and limestone in stratigraphic order.
LAYERS = np.array(
    [
        [0.14, 0.26, 0.32],
        [0.23, 0.43, 0.45],
        [0.65, 0.75, 0.68],
        [0.97, 0.86, 0.64],
        [0.95, 0.60, 0.34],
        [0.73, 0.32, 0.21],
        [0.50, 0.22, 0.20],
        [0.82, 0.47, 0.31],
        [0.98, 0.78, 0.52],
        [0.99, 0.91, 0.73],
        [0.46, 0.63, 0.60],
        [0.24, 0.38, 0.42],
    ]
)
LIGHT = np.array([-0.35, -0.55, 0.76])


def fold(x: Array, y: Array) -> Array:
    bend = 0.36 * np.sin(1.9 * x + 0.7 * y + 0.6 * np.sin(1.3 * y))
    return np.asarray(bend + 0.13 * np.sin(3.6 * x - 1.2 * y + 0.5))


def terrain(x: Array, y: Array) -> Array:
    # A sinuous incision cuts across progressively finer ridges.
    channel = y - 0.39 * np.sin(2.5 * x) - 0.13 * np.cos(5 * x + y)
    height = 0.25 + 0.4 * fold(x, y) - 0.77 * np.exp(-((channel / 0.32) ** 2))
    for i in range(6):
        angle = i * 2.4
        frequency = 1.8 * 2**i
        u = frequency * (x * np.cos(angle) + y * np.sin(angle))
        v = frequency * (y * np.cos(angle) - x * np.sin(angle))
        ridge = np.abs(np.sin(u + 0.8 * np.sin(v + 0.4 * np.sin(u))))
        height = height + 0.43 * 0.52**i * (0.65 - ridge)
    return np.asarray(height)


def strata(points: Array, light: Array) -> Array:
    depth = (points[..., 2] - fold(points[..., 0], points[..., 1])) / 0.12
    layer = np.floor(depth).astype(int)
    fraction = depth - layer
    blend = np.clip((fraction - 0.78) / 0.22, 0, 1)[..., None]
    rgb = LAYERS[layer % len(LAYERS)] * (1 - blend) + LAYERS[(layer + 1) % len(LAYERS)] * blend
    contact = 1 - 0.18 * np.exp(-(((fraction - 0.8) / 0.11) ** 2))
    rgb = np.clip(rgb * (light * contact)[..., None], 0, 1)
    return np.concatenate([rgb, np.ones_like(light)[..., None]], axis=-1)


def grid_faces(rows: int, columns: int) -> npt.NDArray[np.int64]:
    index = np.arange(rows * columns).reshape(rows, columns)
    a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
    return np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)


plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[8, 12, 30, 255], [8, 12, 30, 255], [28, 34, 72, 255], [28, 34, 72, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# The eroded top, with normals from the height gradient.
side = np.linspace(-2.0, 2.0, 301)
x, y = np.meshgrid(side, side)
z = terrain(x, y)
slope_y, slope_x = np.gradient(z, side, side)
normal = np.stack([-slope_x, -slope_y, np.ones_like(z)], axis=-1)
normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
light = 0.37 + 0.86 * np.clip(normal @ LIGHT, 0, 1)
top = np.stack([x, y, z], axis=-1)
ax.mesh(
    top.reshape(-1, 3),
    grid_faces(301, 301),
    color=strata(top, light).reshape(-1, 4),
    color_mode="vertex",
)

# Four vertical cuts through the same field.
level = np.linspace(0.0, 1.0, 81)[:, None]
edge = np.full_like(side, 2.0)
for wall_x, wall_y, brightness in (
    (side, -edge, 0.94),
    (edge, side, 0.72),
    (side, edge, 0.60),
    (-edge, side, 0.80),
):
    wall_z = -1.08 + level * (terrain(wall_x, wall_y) + 1.08)
    wall = np.stack(
        [np.broadcast_to(wall_x, wall_z.shape), np.broadcast_to(wall_y, wall_z.shape), wall_z],
        axis=-1,
    )
    shade = brightness * (0.48 + 0.52 * np.broadcast_to(level, wall_z.shape))
    ax.mesh(
        wall.reshape(-1, 3),
        grid_faces(81, 301),
        color=strata(wall, shade).reshape(-1, 4),
        color_mode="vertex",
    )

ax.set_camera(eye=(5.2, -7.6, 5.0), target=(0.0, 0.0, -0.42), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=34.0, near=1.0, far=40.0)

plot.show()
```

## Light and normals

A triangle mesh defines shape. Normals and illumination determine how easily the eye can read that shape.

The two tori share geometry. One uses a normal per triangle. The other computes a smooth lighting value at each vertex and stores it in the color. Interpolation smooths the interior of a triangle but cannot change its silhouette.

### Try a change

Reduce the number of samples around the tube. Look at the outline and then the highlights. A smooth highlight on a polygonal edge is a useful clue that geometry needs more samples.

The sculpture uses color for radial displacement and bakes the lighting into vertex colors. Changing a scene light alone will not recompute those colors. Keep the unshaded scalar values if you need quantitative readout.

### learn_smooth_lighting

```python
"""Flat and Smooth Lighting on the Same Mesh

VisPy2 can light a mesh with one normal per face, which makes every triangle visible. For a
smooth look, compute light at each vertex and store it as color. Both tori share their shape,
faces and light direction, so only the shading differs.
"""

import numpy as np
import vispy2 as vp

light = np.array([0.0, -0.6, 0.8])
coral = np.array([0.96, 0.46, 0.38])
jade = np.array([0.16, 0.66, 0.56])

# A coarse torus. Outward normals come directly from its equation.
u, v = np.meshgrid(np.linspace(0, 2 * np.pi, 33), np.linspace(0, 2 * np.pi, 17), indexing="ij")
normal = np.stack([np.cos(u) * np.cos(v), np.sin(u) * np.cos(v), np.sin(v)], axis=-1)
center = np.stack([np.cos(u), np.sin(u), np.zeros_like(u)], axis=-1)
torus = (center + 0.42 * normal).reshape(-1, 3)

# This winding order makes the generated face normals point outward too.
index = np.arange(u.size).reshape(u.shape)
a, b, c, d = index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]
faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[10, 14, 34, 255], [10, 14, 34, 255], [30, 38, 78, 255], [30, 38, 78, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Left: the light of the view and one generated normal per triangle.
ax.mesh(
    torus - [1.6, 0, 0],
    faces,
    color=[*coral, 1.0],
    shading="flat_lambert",
    normal_mode="face",
    normal_generation="face_flat",
)
ax.set_lighting(
    ambient_light_intensity=0.35, direction_to_light=light, directional_light_intensity=0.65
)

# Right: the same formula evaluated at vertices, then interpolated across each triangle.
brightness = 0.35 + 0.65 * np.clip(normal.reshape(-1, 3) @ light, 0, 1)
smooth = np.column_stack([brightness[:, None] * jade, np.ones(len(torus))])
ax.mesh(torus + [1.6, 0, 0], faces, color=smooth, color_mode="vertex")

ax.text(
    [-1.6, 1.6],
    [-1.5, -1.5],
    [-0.75, -0.75],
    ["one normal per face", "light at each vertex"],
    color=[236, 232, 220, 255],
    font_size_px=16,
    anchor_x="center",
    anchor_y="top",
)
ax.set_camera(eye=(0.0, -8.6, 7.2), target=(0.0, 0.0, -0.1), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=32.5, near=1.0, far=40.0)

plot.show()
```

### show_harmonic_sculpture

```python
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
    color=[[8, 12, 22, 255], [8, 12, 22, 255], [28, 39, 66, 255], [28, 39, 66, 255]],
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
```

## Orienting a space curve

A direction tells you where a curve is heading. To place objects around it you also need two directions perpendicular to that tangent.

Differentiate position with respect to the curve parameter and normalize the result. The cross product of velocity and acceleration gives a binormal. Crossing that with the tangent gives the normal. All three are local to the sample.

### Try a change

Increase the spacing between samples and inspect how the arrows turn. At a straight section the cross product can approach zero. Check its norm before dividing and carry a previous orientation across a degenerate section.

The knot distributes strands around the centerline. Watch for sudden twists or a seam where a closed curve returns to its starting point. The gallery knot and the million-point film study use different sample counts.

### learn_moving_frame

```python
"""A Moving Frame Along a Space Curve

At each point of a curve, the tangent shows its direction, the normal shows where it bends and
the binormal completes a right-handed frame. Numerical derivatives give all three directions.
The vectors method draws them as coral, jade and gold arrows starting on the curve.
"""

import numpy as np
import vispy2 as vp

t = np.linspace(0.0, 2 * np.pi, 721)
curve = np.column_stack(
    [(2 + np.cos(3 * t)) * np.cos(2 * t), (2 + np.cos(3 * t)) * np.sin(2 * t), np.sin(3 * t)]
)

# Velocity and acceleration span the plane in which the curve bends.
velocity = np.gradient(curve, t, axis=0, edge_order=2)
acceleration = np.gradient(velocity, t, axis=0, edge_order=2)
tangent = velocity / np.linalg.norm(velocity, axis=1, keepdims=True)
binormal = np.cross(velocity, acceleration)
binormal /= np.linalg.norm(binormal, axis=1, keepdims=True)
normal = np.cross(binormal, tangent)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[234, 227, 214, 255], [234, 227, 214, 255], [252, 249, 242, 255], [252, 249, 242, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Closely spaced spheres make the curve a solid tube.
ax.spheres(*curve[:-1].T, radius=0.075, color=[54, 56, 112, 255], shading="lambert")
ax.set_lighting(
    ambient_light_intensity=0.45,
    direction_to_light=(0.3, -0.5, 1.0),
    directional_light_intensity=0.65,
)

sample = np.arange(20, t.size, 40)
for direction, color in (
    (tangent, [226, 88, 74, 255]),
    (normal, [22, 140, 118, 255]),
    (binormal, [214, 150, 36, 255]),
):
    ax.vectors(*curve[sample].T, *direction[sample].T, scale=0.62, width=3.5, color=color)

ax.set_camera(eye=(3.4, -7.4, 8.4), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=32.0, near=1.0, far=40.0)

plot.show()
```

### show_trefoil

```python
"""Trefoil in 100,000 points

Wind eighty strands around a knotted curve. A tangent and two perpendicular
vectors orient each ring of samples. Rotate the scene to see the crossing order.
This is a fixed instant of the moving WebGL illustration on the homepage.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp


def curve(t: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    return np.column_stack(
        [np.sin(t) + 2 * np.sin(2 * t), np.cos(t) - 2 * np.cos(2 * t), -np.sin(3 * t)]
    )


rng = np.random.default_rng(16)
strands, samples = 80, 1250
i = np.repeat(np.arange(strands), samples)
phase = rng.uniform(size=strands)[i]
t = 2 * np.pi * (np.tile(np.arange(samples), strands) + phase) / samples
u = 2 * np.pi * i / strands + 3 * t
tangent = curve(t + 0.001) - curve(t - 0.001)
tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
normal = np.cross(tangent, [0.0, 0.0, 1.0])
normal /= np.linalg.norm(normal, axis=1, keepdims=True)
binormal = np.cross(tangent, normal)
radius = 0.47 + 0.12 * np.cos(5 * t) + 0.065 * np.sin(9 * t + 4 * u)
radius += (i > 72) * rng.uniform(0, 0.6, len(i)) ** 2
xyz = curve(t) + radius[:, None] * (np.cos(u)[:, None] * normal + np.sin(u)[:, None] * binormal)

# Sweep from violet to mint, with three warm bands and glints along the fibers.
blend = np.clip(0.5 + xyz[:, 0] / 5 + xyz[:, 1] / 10, 0, 1)[:, None]
rgb = (1 - blend) * [189, 113, 255] + blend * [39, 255, 202]
gold = np.maximum(0, np.cos(t * 3 - 0.7))[:, None] ** 10
rgb = rgb * (1 - gold) + gold * [255, 144, 82]
glint = (0.5 + 0.5 * np.cos(4 * t + phase)) ** 6
rgb = (rgb + glint[:, None] * 100) * (0.4 + 0.6 * phase[:, None])
color = np.column_stack([np.minimum(rgb, 255), np.full(len(i), 255)]).astype(np.uint8)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    coordinate_space="ndc",
    color=[9, 12, 18, 255],
    order=-1,
)
ax.pixels(xyz, color=color, size=1 + glint)
ax.set_camera(eye=(2.0, 2.0, 14.0), target=(0.0, -0.2, 0.0), up=(-0.28, 1.0, 0.0))
ax.set_perspective(fov_y_degrees=33.0, near=1.0, far=36.0)

plot.show()
```

## Parametric surfaces

A surface can begin as a rectangular grid of parameters. Each pair of parameter values maps to one position in space.

The shell sweeps a changing cross-section along a spiral. There are two independent resolutions, along the spiral and around the opening. Adjacent grid samples form quads that split into triangles. The opening must join smoothly around its perimeter.

### Try a change

Reduce sampling along just one parameter. Look for an angular opening or visible steps along the spiral. Enlarging a screenshot cannot recover geometric detail missing from the mesh.

For a height field, two coordinates come directly from the grid and the third is measured height. Check winding when moving between grid conventions. A reversed row order can reverse the orientation of every face.

### show_seashell

```python
"""Seashell from a Logarithmic Spiral

Many shells grow by adding a scaled copy of their own opening. Sweeping an ellipse along a
logarithmic spiral, while its size grows at the same rate, reproduces that self-similarity.
Fine ribs modulate the radius, and wavy pigment bands follow the direction of growth.
"""

import numpy as np
import vispy2 as vp

IVORY = np.array([0.99, 0.91, 0.78])
CORAL = np.array([0.93, 0.43, 0.34])
INDIGO = np.array([0.22, 0.18, 0.45])
PEARL = np.array([1.00, 0.72, 0.60])
LIGHT = np.array([0.25, -0.70, 0.67])
HALF = LIGHT + np.array([0.14, -0.93, 0.34])
HALF /= np.linalg.norm(HALF)

# The ring angle starts on the inner side, which hides the seam of the swept surface.
turn = np.linspace(0.0, 12 * np.pi, 1681)[:, None]
ring = np.linspace(np.pi, 3 * np.pi, 193)[None, :]
growth = np.exp(0.115 * (turn - turn[-1]))

plot, ax = vp.subplots(projection="3d", canvas_size=vp.protocol.CanvasSize.pixel_exact(1600, 1200))
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[8, 12, 22, 255], [8, 12, 22, 255], [28, 39, 66, 255], [28, 39, 66, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

index = np.arange(turn.size * ring.size).reshape(turn.size, ring.size)
a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)

# A pearly lining, then the slightly larger outer wall.
for scale, facing in ((0.955, -1.0), (1.0, 1.0)):
    size = scale * (1.0 + 0.025 * np.cos(22 * turn))
    radius = growth * (1.05 + 0.78 * size * np.cos(ring))
    height = growth * (-2.55 + 0.98 * size * np.sin(ring))
    # The last turn ends with the opening toward the viewer.
    angle = turn + 0.9 * np.pi
    shell = np.stack([radius * np.cos(angle), radius * np.sin(angle), height], axis=-1)

    normal = np.cross(np.gradient(shell, axis=0), np.gradient(shell, axis=1))
    normal *= facing / np.linalg.norm(normal, axis=-1, keepdims=True)
    diffuse = np.clip(normal @ LIGHT, 0, 1)[..., None]
    shine = np.clip(normal @ HALF, 0, 1)[..., None] ** 36

    base = np.broadcast_to(PEARL, shell.shape)
    if facing > 0:
        wave = np.sin(5 * ring + 0.9 * np.sin(4 * turn))[..., None]
        band = np.clip(2.5 * wave - 0.6, 0, 1)
        spot = np.clip(3.0 * wave * np.sin(11 * turn)[..., None] - 1.7, 0, 1)
        base = IVORY * (1 - band) + CORAL * band
        base = base * (1 - spot) + INDIGO * spot
    rgb = np.clip(base * (0.46 + 0.62 * diffuse) + 0.28 * shine, 0, 1)
    rgba = np.concatenate([rgb, np.ones_like(diffuse)], axis=-1)
    ax.mesh(shell.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")

ax.set_camera(eye=(1.6, -11.0, 2.0), target=(0.0, 0.0, -1.75), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=21.5, near=1.0, far=40.0)

plot.show()
```

### show_folded_terrain

```python
"""Folded strata beneath a synthetic landscape

Cut through the hills to see how the rock layers line up. The same formula
colors the surface and the exposed walls, so every layer meets at the edge.
Vertex colors also carry the shading.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp

Array = npt.NDArray[np.float64]

# Shale, oxidized sandstone and limestone in stratigraphic order.
LAYERS = np.array(
    [
        [0.14, 0.26, 0.32],
        [0.23, 0.43, 0.45],
        [0.65, 0.75, 0.68],
        [0.97, 0.86, 0.64],
        [0.95, 0.60, 0.34],
        [0.73, 0.32, 0.21],
        [0.50, 0.22, 0.20],
        [0.82, 0.47, 0.31],
        [0.98, 0.78, 0.52],
        [0.99, 0.91, 0.73],
        [0.46, 0.63, 0.60],
        [0.24, 0.38, 0.42],
    ]
)
LIGHT = np.array([-0.35, -0.55, 0.76])


def fold(x: Array, y: Array) -> Array:
    bend = 0.36 * np.sin(1.9 * x + 0.7 * y + 0.6 * np.sin(1.3 * y))
    return np.asarray(bend + 0.13 * np.sin(3.6 * x - 1.2 * y + 0.5))


def terrain(x: Array, y: Array) -> Array:
    # A sinuous incision cuts across progressively finer ridges.
    channel = y - 0.39 * np.sin(2.5 * x) - 0.13 * np.cos(5 * x + y)
    height = 0.25 + 0.4 * fold(x, y) - 0.77 * np.exp(-((channel / 0.32) ** 2))
    for i in range(6):
        angle = i * 2.4
        frequency = 1.8 * 2**i
        u = frequency * (x * np.cos(angle) + y * np.sin(angle))
        v = frequency * (y * np.cos(angle) - x * np.sin(angle))
        ridge = np.abs(np.sin(u + 0.8 * np.sin(v + 0.4 * np.sin(u))))
        height = height + 0.43 * 0.52**i * (0.65 - ridge)
    return np.asarray(height)


def strata(points: Array, light: Array) -> Array:
    depth = (points[..., 2] - fold(points[..., 0], points[..., 1])) / 0.12
    layer = np.floor(depth).astype(int)
    fraction = depth - layer
    blend = np.clip((fraction - 0.78) / 0.22, 0, 1)[..., None]
    rgb = LAYERS[layer % len(LAYERS)] * (1 - blend) + LAYERS[(layer + 1) % len(LAYERS)] * blend
    contact = 1 - 0.18 * np.exp(-(((fraction - 0.8) / 0.11) ** 2))
    rgb = np.clip(rgb * (light * contact)[..., None], 0, 1)
    return np.concatenate([rgb, np.ones_like(light)[..., None]], axis=-1)


def grid_faces(rows: int, columns: int) -> npt.NDArray[np.int64]:
    index = np.arange(rows * columns).reshape(rows, columns)
    a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
    return np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)


plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[8, 12, 30, 255], [8, 12, 30, 255], [28, 34, 72, 255], [28, 34, 72, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# The eroded top, with normals from the height gradient.
side = np.linspace(-2.0, 2.0, 301)
x, y = np.meshgrid(side, side)
z = terrain(x, y)
slope_y, slope_x = np.gradient(z, side, side)
normal = np.stack([-slope_x, -slope_y, np.ones_like(z)], axis=-1)
normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
light = 0.37 + 0.86 * np.clip(normal @ LIGHT, 0, 1)
top = np.stack([x, y, z], axis=-1)
ax.mesh(
    top.reshape(-1, 3),
    grid_faces(301, 301),
    color=strata(top, light).reshape(-1, 4),
    color_mode="vertex",
)

# Four vertical cuts through the same field.
level = np.linspace(0.0, 1.0, 81)[:, None]
edge = np.full_like(side, 2.0)
for wall_x, wall_y, brightness in (
    (side, -edge, 0.94),
    (edge, side, 0.72),
    (side, edge, 0.60),
    (-edge, side, 0.80),
):
    wall_z = -1.08 + level * (terrain(wall_x, wall_y) + 1.08)
    wall = np.stack(
        [np.broadcast_to(wall_x, wall_z.shape), np.broadcast_to(wall_y, wall_z.shape), wall_z],
        axis=-1,
    )
    shade = brightness * (0.48 + 0.52 * np.broadcast_to(level, wall_z.shape))
    ax.mesh(
        wall.reshape(-1, 3),
        grid_faces(81, 301),
        color=strata(wall, shade).reshape(-1, 4),
        color_mode="vertex",
    )

ax.set_camera(eye=(5.2, -7.6, 5.0), target=(0.0, 0.0, -0.42), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=34.0, near=1.0, far=40.0)

plot.show()
```

## Dense point clouds

Choose a representation by asking what matters at the current scale. A few nearby objects can justify shaded spheres. A distant population may need only a pixel per sample.

The star cluster combines several kinds of geometry. Compare a dense central region with the outskirts. Projected density rises when you zoom out, although the number of simulated stars stays constant.

### Try a change

Temporarily hide the rosettes. Check whether the point cloud still conveys the structure. When you need counts rather than brightness, bin the samples in a grid and display a calibrated density scale.

Small bright groups in spiral arms show a different distribution from the diffuse disk. This is a synthetic illustration. Its colors and intensities should not be read as calibrated astronomical measurements.

### show_star_cluster

```python
"""Inside a globular star cluster

Sample a Plummer density profile to see how stars crowd toward the center.
The colors suggest stellar temperatures. The rosettes illustrate orbital
precession without computing individual trajectories.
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
```

### show_spiral_galaxy

```python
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
```

## 3D flow and ribbons

Curves can represent a sampled field or a physical structure. Decide which properties of the line have a scientific meaning before choosing the thickness and color.

The curves wrap around a torus at different angles. Projecting the result onto a plane can make distinct paths appear to intersect. Orbit the scene and compare two viewpoints before interpreting a crossing.

### Try a change

Inspect how the mesh follows the curves. Reduce the number of paths while keeping the samples per path fixed. This changes visual density without changing how accurately each curve is traced.

The DNA illustration follows a different constraint. The two strands must stay in register around the spool. Use a frame attached to the curve to place paired features consistently along it.

### show_vortex_ring

```python
"""Curves around a vortex ring

Trace a family of curves that wind around a torus. Color tracks the angle around
the core. The gold arrows illustrate a jet through the center. The curves and
arrows are drawn independently from simple formulas.
"""

import numpy as np
import vispy2 as vp

PALETTE = np.array([[0.30, 0.28, 0.78], [0.16, 0.66, 0.62], [0.98, 0.78, 0.45], [0.96, 0.42, 0.38]])
LIGHT = np.array([0.30, -0.52, 0.80])

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[6, 12, 30, 255], [6, 12, 30, 255], [16, 34, 62, 255], [16, 34, 62, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Each closed tube turns five times around the core during three trips along the ring.
along = np.linspace(0.0, 6 * np.pi, 901)
around = np.linspace(0.0, 2 * np.pi, 15)
index = np.arange(along.size * around.size).reshape(along.size, around.size)
a, b, c, d = index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]
faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)

radial = np.column_stack([np.cos(along), np.sin(along), np.zeros_like(along)])
vertical = np.array([0.0, 0.0, 1.0])
for start in np.arange(5) * 2 * np.pi / 15:
    # The minus sign makes the flow rise inside the ring, as the jet does.
    swirl = start - 5 * along / 3
    outward = np.cos(swirl)[:, None] * radial + np.sin(swirl)[:, None] * vertical
    center = 1.65 * radial + 0.72 * outward

    tangent = np.gradient(center, along, axis=0, edge_order=2)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    sideways = np.cross(tangent, outward)
    normal = (
        np.cos(around)[None, :, None] * outward[:, None]
        + np.sin(around)[None, :, None] * sideways[:, None]
    )
    tube = center[:, None] + 0.052 * normal

    tone = 1.5 + 1.5 * np.cos(swirl)
    rgb = np.column_stack([np.interp(tone, np.arange(4), channel) for channel in PALETTE.T])
    lit = np.clip(normal @ LIGHT, 0, 1)[..., None]
    shaded = np.clip(rgb[:, None] * (0.38 + 0.72 * lit) + 0.35 * lit**24, 0, 1)
    rgba = np.concatenate([shaded, np.ones_like(lit)], axis=-1)
    ax.mesh(tube.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")

# Concentric rings of arrows, with a parabolic speed profile.
distance = np.repeat([0.0, 0.30, 0.60], [1, 6, 12])
angle = np.concatenate([np.arange(n) * 2 * np.pi / n for n in (1, 6, 12)])
speed = 1.45 * (1.0 - 0.55 * (distance / 0.60) ** 2)
zero = np.zeros_like(speed)
ax.vectors(
    distance * np.cos(angle),
    distance * np.sin(angle),
    zero,
    zero,
    zero,
    speed,
    anchor="center",
    width=3.0,
    color=[255, 214, 130, 255],
)

ax.set_camera(eye=(4.2, -8.0, 6.6), target=(0.0, 0.0, -0.05), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=31.0, near=1.0, far=40.0)

plot.show()
```

### show_nucleosome

```python
"""DNA Wound Around a Nucleosome

Two meters of DNA fit in a cell nucleus because the molecule coils around protein spools. This
model wraps 147 base pairs in 1.65 left-handed turns around eight histones, with a straight
linker at each end. The dimensions are realistic, while the bases and protein beads are invented.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp

Array = npt.NDArray[np.float64]

EYE = np.array([7.0, -21.0, 17.0])
LIGHT = np.array([0.10, -0.50, 0.86])
HALF = LIGHT + EYE / np.linalg.norm(EYE)
HALF /= np.linalg.norm(HALF)
VIEW = EYE / np.linalg.norm(EYE)
INDIGO, TEAL = [0.42, 0.43, 0.98], [0.14, 0.80, 0.68]
GOLD, CORAL = [1.00, 0.79, 0.38], [1.00, 0.44, 0.36]


def fade(points: Array) -> Array:
    """Darken distant parts so that the near side stands out."""
    depth = points @ EYE / np.linalg.norm(EYE)
    return np.asarray(np.clip(0.80 + 0.055 * depth, 0.38, 1.0)[..., None])


def shade(normal: Array, color: Array) -> Array:
    """Bake the glint and rim light into the tube colors for the initial view."""
    diffuse = np.clip(normal @ LIGHT, 0, 1)[..., None]
    facing = np.clip(normal @ HALF, 0, 1)[..., None]
    rim = (1 - np.abs(normal @ VIEW))[..., None] ** 3
    rgb = color * (0.30 + 0.76 * diffuse) + 0.50 * facing**40 + 0.08 * facing**8 + 0.10 * rim
    return np.asarray(rgb)


def tubes(ax: vp.Axes3D, centers: Array, radius: float, color: Array, sides: int) -> None:
    """Draw tubes from centers (tube, sample, 3), with one color per sample."""
    tangent = np.gradient(centers, axis=1)
    tangent /= np.linalg.norm(tangent, axis=-1, keepdims=True)
    # Carry one perpendicular vector along each curve, so that the tube never twists sharply.
    normal = np.empty_like(tangent)
    side = np.cross(tangent[:, 0], np.eye(3)[np.argmin(np.abs(tangent[:, 0]), axis=1)])
    for sample in range(tangent.shape[1]):
        along = tangent[:, sample]
        side = side - np.sum(side * along, axis=1, keepdims=True) * along
        side /= np.linalg.norm(side, axis=1, keepdims=True)
        normal[:, sample] = side
    angle = np.linspace(0, 2 * np.pi, sides + 1)[:, None]
    around = np.cos(angle) * normal[:, :, None]
    around = around + np.sin(angle) * np.cross(tangent, normal)[:, :, None]
    surface = centers[:, :, None] + radius * around

    rgb = np.clip(shade(around, color[:, :, None]) * fade(surface), 0, 1)
    rgba = np.concatenate([rgb, np.ones_like(rgb[..., :1])], axis=-1)

    index = np.arange(surface[..., 0].size).reshape(surface.shape[:3])
    a, b = index[:, :-1, :-1], index[:, :-1, 1:]
    c, d = index[:, 1:, 1:], index[:, 1:, :-1]
    faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)
    ax.mesh(surface.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")


def helix(base: Array) -> tuple[Array, Array]:
    """Return both backbones, in nanometers, at fractional base-pair positions."""
    wrapped = np.clip(base, -73.5, 73.5)
    turn = 2 * np.pi * 1.65 * wrapped / 147 + 0.5 * np.pi
    outward = np.stack([np.cos(turn), np.sin(turn), np.zeros_like(turn)], axis=-1)
    along = np.stack([-4.18 * np.sin(turn), 4.18 * np.cos(turn), 0 * turn - 0.412], axis=-1)
    along /= np.linalg.norm(along, axis=-1, keepdims=True)
    axis = 4.18 * outward
    axis[..., 2] = -2.59 * 1.65 * wrapped / 147
    axis += 0.34 * (base - wrapped)[..., None] * along  # Straight linkers continue the coil.
    upward = np.cross(along, outward)
    twist = 2 * np.pi * base / 10.3
    strands = [
        axis + 0.95 * (np.cos(phase)[..., None] * outward + np.sin(phase)[..., None] * upward)
        for phase in (twist, twist + 2.5)  # Unequal angles form the two grooves.
    ]
    return strands[0], strands[1]


rng = np.random.default_rng(7)
plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[6, 8, 24, 255], [6, 8, 24, 255], [30, 28, 74, 255], [18, 34, 66, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Two continuous backbones run in pearl and gold.
backbones = np.stack(helix(np.linspace(-90, 90, 1801)))
pearl = np.broadcast_to([0.86, 0.86, 1.00], backbones[0].shape)
gold = np.broadcast_to(GOLD, backbones[1].shape)
tubes(ax, backbones, 0.20, np.stack([pearl, gold]), 14)

# Each rung is a pair of bases, A with T or G with C, that meet in the middle.
start, end = helix(np.arange(-89.5, 90))
position = np.array([0, 0.25, 0.499, 0.501, 0.75, 1])[:, None]
rungs = start[:, None] * (1 - position) + end[:, None] * position
partner = np.array([[INDIGO, TEAL], [TEAL, INDIGO], [CORAL, GOLD], [GOLD, CORAL]])
bases = partner[rng.integers(0, 4, len(rungs))]
tubes(ax, rungs, 0.11, np.repeat(bases, 3, axis=1), 8)

# Pack beads in a cylinder and give each one to the nearest of the eight histones.
lattice = np.stack(np.meshgrid(*[np.arange(-9, 10)] * 3, indexing="ij"), axis=-1).reshape(-1, 3)
beads = 0.41 * lattice[lattice.sum(axis=1) % 2 == 0]
beads += rng.normal(0, 0.06, beads.shape)
beads = beads[(np.hypot(beads[:, 0], beads[:, 1]) < 2.75) & (np.abs(beads[:, 2]) < 2.55)]
place = np.linspace(-63, 63, 8)
turn = 2 * np.pi * 1.65 * place / 147 + 0.5 * np.pi
histones = np.column_stack([1.8 * np.cos(turn), 1.8 * np.sin(turn), -0.029 * place])
nearest = np.argmin(np.linalg.norm(beads[:, None] - histones, axis=-1), axis=1)
family = np.array([CORAL, GOLD, TEAL, INDIGO, INDIGO, TEAL, GOLD, CORAL])
rgb = 0.92 * family[nearest] * fade(beads)
ax.spheres(
    *beads.T,
    radius=0.36,
    color=np.column_stack([rgb, np.ones(len(rgb))]),
    shading="lambert",
)

ax.set_lighting(
    ambient_light_intensity=0.24,
    direction_to_light=(0.10, -0.50, 0.86),
    directional_light_intensity=0.92,
)
ax.set_camera(eye=(7.0, -21.0, 17.0), target=(0.0, 0.9, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=27.5, near=5.0, far=60.0)

plot.show()
```
