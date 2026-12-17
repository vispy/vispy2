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
axes.fill_between([-1000, 1000], -1000, 1000, color=[252, 248, 238, 255])
scale = axes.color_scale(cmap="plasma", clim=(0, 100))
axes.scatter(temperature, growth, c=humidity, color_scale=scale, size=age, alpha=0.85)
axes.colorbar(scale, label="Humidity (%)", ticks=[0, 25, 50, 75, 100])
axes.set_xlim(3, 37)
axes.set_ylim(-3, 16)
axes.set_xlabel("Temperature (°C)")
axes.set_ylabel("Growth (mm/day)")
axes.set_title("Larger points are older plants")

plot.show()
