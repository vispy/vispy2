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
axes.fill_between([-1000, 1000], -1, 1, color=[10, 14, 36, 255])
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
