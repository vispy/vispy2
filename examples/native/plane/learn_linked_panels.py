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
    axes.fill_between([-100, 100], -100, 100, color=[10, 14, 36, 255])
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
