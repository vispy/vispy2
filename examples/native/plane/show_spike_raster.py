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
