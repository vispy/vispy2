"""Field of View and Perspective

A wide field of view with a close camera exaggerates depth. A narrow one from farther away
flattens it. The two panels show the same spiral of equal spheres, and fit_camera moves each
camera to the distance that frames the scene for its field of view.
"""

import numpy as np
import vispy2 as vp

turn = np.linspace(0.0, 5 * np.pi, 46)
x, y, z = np.cos(turn), np.linspace(-2.4, 2.4, turn.size), np.sin(turn)

# Color runs from coral near the camera to indigo far away.
palette = np.array([[248, 116, 96], [250, 196, 108], [56, 178, 150], [84, 92, 204]])
position = np.linspace(0, 3, turn.size)
rgb = np.column_stack([np.interp(position, np.arange(4), channel) for channel in palette.T])
color = np.column_stack([rgb, np.full(turn.size, 255)]).astype(np.uint8)

plot = vp.Figure()
for field_of_view in (75.0, 18.0):
    ax = plot.add_axes(projection="3d")
    ax.mesh(
        [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
        [[0, 1, 2], [0, 2, 3]],
        color=[[8, 14, 32, 255], [8, 14, 32, 255], [24, 36, 72, 255], [24, 36, 72, 255]],
        coordinate_space="ndc",
        color_mode="vertex",
        order=-1,
    )
    ax.spheres(x, y, z, radius=0.19, color=color, shading="lambert")
    ax.set_lighting(
        ambient_light_intensity=0.35,
        direction_to_light=(-0.4, -0.7, 0.8),
        directional_light_intensity=0.75,
    )
    ax.text(
        [0.0],
        [0.0],
        [-1.75],
        f"{field_of_view:.0f} degrees",
        color=[238, 232, 216, 255],
        font_size_px=16,
        anchor_x="center",
        anchor_y="top",
    )
    # The eye sets only the direction here. Fitting replaces its distance.
    ax.set_camera(eye=(1.2, -3.0, 0.8), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))
    ax.set_perspective(fov_y_degrees=field_of_view)
    ax.fit_camera(margin=1.0)

plot.show()
