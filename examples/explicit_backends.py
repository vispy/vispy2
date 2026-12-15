"""Run to open a Datoviz window. Close the window to finish."""

import vispy2 as vp


fig, ax = vp.subplots()
ax.scatter([-0.5, 0.0, 0.5], [0.0, 0.5, -0.25], size=[18, 30, 24])
ax.autoscale(margin=1.5)

if __name__ == "__main__":
    fig.show()
