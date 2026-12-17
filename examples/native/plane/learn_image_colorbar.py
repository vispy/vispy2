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
