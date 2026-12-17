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
axes.fill_between([-100, 100], -1000, 1000, color=[8, 12, 32, 255])
axes.path(vertices, [samples] * channels, color=color, width=1.1, join="bevel")
axes.set_xlim(0, 100)
axes.set_ylim(-3, channels + 2)
axes.set_yticks([0, 16, 32, 48, 63], ["1", "17", "33", "49", "64"])
axes.set_xlabel("Time (ms)")
axes.set_ylabel("Channel")
axes.set_title("Simulated extracellular activity · 64 contacts")

plot.show()
