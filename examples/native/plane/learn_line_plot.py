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
axes.fill_between([-100, 100], -100, 100, color=[252, 248, 238, 255])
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
