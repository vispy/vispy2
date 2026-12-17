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
axes.fill_between([-100, 100], -100, 100, color=[10, 14, 36, 255])
axes.quiver(x, y, u, v, color=color, width=2, anchor="center")
axes.scatter([-1.6, 1.6], [0, 0], color=[255, 116, 92, 255], size=12)
axes.set_xlim(-4, 4)
axes.set_ylim(-3, 3)
axes.set_xlabel("x")
axes.set_ylabel("y")
axes.set_title("Two opposite vortices")

plot.show()
