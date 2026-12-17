"""A spike raster with its population rate

Every short vertical segment is one spike from one of 240 simulated neurons. Three
groups respond one after the other, which appears as diagonal bands in the raster.
The filled curve above sums the spikes over time and shares the same time axis.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(5)
neurons, bins = 240, 3000
duration = 3.0
time = (np.arange(bins) + 0.5) * duration / bins
neuron = np.arange(neurons)[:, None]

# Each neuron has a low background rate and fires with its group twice.
group = neuron // 80
within = (neuron % 80) / 80
onset = 0.35 + 0.28 * group + 0.22 * within
rate = 3 + 85 * np.exp(-(((time - onset) / 0.045) ** 2))
rate += 60 * np.exp(-(((time - onset - 1.35) / 0.07) ** 2))
spikes = rng.random((neurons, bins)) < rate * duration / bins
row, column = np.nonzero(spikes)

palette = np.array([[124, 130, 255, 255], [48, 211, 163, 255], [255, 116, 92, 255]], np.uint8)
start = np.column_stack((time[column], row + 0.05))
end = np.column_stack((time[column], row + 0.95))

# Smooth the population rate, then place it above the raster.
kernel = np.exp(-(np.linspace(-3, 3, 91) ** 2) / 2)
population = np.convolve(spikes.mean(axis=0), kernel / kernel.sum(), mode="same")
curve = 254 + 50 * population / population.max()
time, curve = time[::10], curve[::10]  # The smooth curve needs fewer vertices.

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -1000, 1000, color=[8, 12, 32, 255])
axes.segments(start, end, color=palette[row // 80], width=1.4)
axes.fill_between(time, curve, 254, color=[96, 78, 54, 255])
axes.plot(time, curve, color=[250, 200, 92, 255], width=2)
axes.set_xlim(0, duration)
axes.set_ylim(-4, 312)
axes.set_yticks([40, 120, 200, 279], ["Group A", "Group B", "Group C", "Rate"])
axes.set_xlabel("Time (s)")
axes.set_title("Three neural groups fire in sequence")

plot.show()
