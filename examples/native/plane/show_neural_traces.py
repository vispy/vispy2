"""Sixty-four channels of neural activity

A slow wave travels along a simulated probe, with brief spikes on top of it.
All channels belong to one path visual: path_lengths splits the vertex array into
separate traces, and each trace has its own color. This is much more efficient than
creating one visual per channel.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(11)
channels, samples = 64, 2000
time = np.linspace(0, 2, samples)
depth = np.arange(channels)[:, None]

# A traveling rhythm, modulated in time, plus recording noise.
phase = 2 * np.pi * 6 * time - depth / 7
envelope = 0.35 + 0.65 * np.exp(-(((time - 1.05 - depth / 260) / 0.35) ** 2))
signal = 0.95 * envelope * np.sin(phase) + rng.normal(0, 0.1, (channels, samples))

# Every spike is visible on a few neighboring channels.
for center, when in zip(rng.uniform(0, channels, 90), rng.uniform(0.02, 1.98, 90)):
    footprint = np.exp(-(((depth - center) / 1.5) ** 2))
    delay = (time - when) / 0.004
    signal -= 3.2 * footprint * (1 - delay**2) * np.exp(-(delay**2) / 2)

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
axes.set_xlim(0, 2)
axes.set_ylim(-3, channels + 2)
axes.set_yticks([0, 16, 32, 48, 63], ["1", "17", "33", "49", "64"])
axes.set_xlabel("Time (s)")
axes.set_ylabel("Channel")
axes.set_title("A wave travels along the probe")

plot.show()
