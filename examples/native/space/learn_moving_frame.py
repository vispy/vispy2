"""A Moving Frame Along a Space Curve

At each point of a curve, the tangent shows its direction, the normal shows where it bends and
the binormal completes a right-handed frame. Numerical derivatives give all three directions.
The vectors method draws them as coral, jade and gold arrows starting on the curve.
"""

import numpy as np
import vispy2 as vp

t = np.linspace(0.0, 2 * np.pi, 721)
curve = np.column_stack(
    [(2 + np.cos(3 * t)) * np.cos(2 * t), (2 + np.cos(3 * t)) * np.sin(2 * t), np.sin(3 * t)]
)

# Velocity and acceleration span the plane in which the curve bends.
velocity = np.gradient(curve, t, axis=0, edge_order=2)
acceleration = np.gradient(velocity, t, axis=0, edge_order=2)
tangent = velocity / np.linalg.norm(velocity, axis=1, keepdims=True)
binormal = np.cross(velocity, acceleration)
binormal /= np.linalg.norm(binormal, axis=1, keepdims=True)
normal = np.cross(binormal, tangent)

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[234, 227, 214, 255], [234, 227, 214, 255], [252, 249, 242, 255], [252, 249, 242, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Closely spaced spheres make the curve a solid tube.
ax.spheres(*curve[:-1].T, radius=0.075, color=[54, 56, 112, 255], shading="lambert")
ax.set_lighting(
    ambient_light_intensity=0.45,
    direction_to_light=(0.3, -0.5, 1.0),
    directional_light_intensity=0.65,
)

sample = np.arange(20, t.size, 40)
for direction, color in (
    (tangent, [226, 88, 74, 255]),
    (normal, [22, 140, 118, 255]),
    (binormal, [214, 150, 36, 255]),
):
    ax.vectors(*curve[sample].T, *direction[sample].T, scale=0.62, width=3.5, color=color)

ax.set_camera(eye=(3.4, -7.4, 8.4), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=32.0, near=1.0, far=40.0)

plot.show()
