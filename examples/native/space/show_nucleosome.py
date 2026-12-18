"""DNA Wound Around a Nucleosome

Two meters of DNA fit in a cell nucleus because the molecule coils around protein spools. This
model wraps 147 base pairs in 1.65 left-handed turns around eight histones, with a straight
linker at each end. The dimensions are realistic, while the bases and protein beads are invented.
"""

import numpy as np
import numpy.typing as npt
import vispy2 as vp

Array = npt.NDArray[np.float64]

EYE = np.array([7.0, -21.0, 17.0])
LIGHT = np.array([0.10, -0.50, 0.86])
HALF = LIGHT + EYE / np.linalg.norm(EYE)
HALF /= np.linalg.norm(HALF)
VIEW = EYE / np.linalg.norm(EYE)
INDIGO, TEAL = [0.42, 0.43, 0.98], [0.14, 0.80, 0.68]
GOLD, CORAL = [1.00, 0.79, 0.38], [1.00, 0.44, 0.36]


def fade(points: Array) -> Array:
    """Darken distant parts so that the near side stands out."""
    depth = points @ EYE / np.linalg.norm(EYE)
    return np.asarray(np.clip(0.80 + 0.055 * depth, 0.38, 1.0)[..., None])


def shade(normal: Array, color: Array) -> Array:
    """Bake the glint and rim light into the tube colors for the initial view."""
    diffuse = np.clip(normal @ LIGHT, 0, 1)[..., None]
    facing = np.clip(normal @ HALF, 0, 1)[..., None]
    rim = (1 - np.abs(normal @ VIEW))[..., None] ** 3
    rgb = color * (0.30 + 0.76 * diffuse) + 0.50 * facing**40 + 0.08 * facing**8 + 0.10 * rim
    return np.asarray(rgb)


def tubes(ax: vp.Axes3D, centers: Array, radius: float, color: Array, sides: int) -> None:
    """Draw tubes from centers (tube, sample, 3), with one color per sample."""
    tangent = np.gradient(centers, axis=1)
    tangent /= np.linalg.norm(tangent, axis=-1, keepdims=True)
    # Carry one perpendicular vector along each curve, so that the tube never twists sharply.
    normal = np.empty_like(tangent)
    side = np.cross(tangent[:, 0], np.eye(3)[np.argmin(np.abs(tangent[:, 0]), axis=1)])
    for sample in range(tangent.shape[1]):
        along = tangent[:, sample]
        side = side - np.sum(side * along, axis=1, keepdims=True) * along
        side /= np.linalg.norm(side, axis=1, keepdims=True)
        normal[:, sample] = side
    angle = np.linspace(0, 2 * np.pi, sides + 1)[:, None]
    around = np.cos(angle) * normal[:, :, None]
    around = around + np.sin(angle) * np.cross(tangent, normal)[:, :, None]
    surface = centers[:, :, None] + radius * around

    rgb = np.clip(shade(around, color[:, :, None]) * fade(surface), 0, 1)
    rgba = np.concatenate([rgb, np.ones_like(rgb[..., :1])], axis=-1)

    index = np.arange(surface[..., 0].size).reshape(surface.shape[:3])
    a, b = index[:, :-1, :-1], index[:, :-1, 1:]
    c, d = index[:, 1:, 1:], index[:, 1:, :-1]
    faces = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1, 3)
    ax.mesh(surface.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode="vertex")


def helix(base: Array) -> tuple[Array, Array]:
    """Return both backbones, in nanometers, at fractional base-pair positions."""
    wrapped = np.clip(base, -73.5, 73.5)
    turn = 2 * np.pi * 1.65 * wrapped / 147 + 0.5 * np.pi
    outward = np.stack([np.cos(turn), np.sin(turn), np.zeros_like(turn)], axis=-1)
    along = np.stack([-4.18 * np.sin(turn), 4.18 * np.cos(turn), 0 * turn - 0.412], axis=-1)
    along /= np.linalg.norm(along, axis=-1, keepdims=True)
    axis = 4.18 * outward
    axis[..., 2] = -2.59 * 1.65 * wrapped / 147
    axis += 0.34 * (base - wrapped)[..., None] * along  # Straight linkers continue the coil.
    upward = np.cross(along, outward)
    twist = 2 * np.pi * base / 10.3
    strands = [
        axis + 0.95 * (np.cos(phase)[..., None] * outward + np.sin(phase)[..., None] * upward)
        for phase in (twist, twist + 2.5)  # Unequal angles form the two grooves.
    ]
    return strands[0], strands[1]


rng = np.random.default_rng(7)
plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[[6, 8, 24, 255], [6, 8, 24, 255], [30, 28, 74, 255], [18, 34, 66, 255]],
    coordinate_space="ndc",
    color_mode="vertex",
    order=-1,
)

# Two continuous backbones run in pearl and gold.
backbones = np.stack(helix(np.linspace(-90, 90, 1801)))
pearl = np.broadcast_to([0.86, 0.86, 1.00], backbones[0].shape)
gold = np.broadcast_to(GOLD, backbones[1].shape)
tubes(ax, backbones, 0.20, np.stack([pearl, gold]), 14)

# Each rung is a pair of bases, A with T or G with C, that meet in the middle.
start, end = helix(np.arange(-89.5, 90))
position = np.array([0, 0.25, 0.499, 0.501, 0.75, 1])[:, None]
rungs = start[:, None] * (1 - position) + end[:, None] * position
partner = np.array([[INDIGO, TEAL], [TEAL, INDIGO], [CORAL, GOLD], [GOLD, CORAL]])
bases = partner[rng.integers(0, 4, len(rungs))]
tubes(ax, rungs, 0.11, np.repeat(bases, 3, axis=1), 8)

# Pack beads in a cylinder and give each one to the nearest of the eight histones.
lattice = np.stack(np.meshgrid(*[np.arange(-9, 10)] * 3, indexing="ij"), axis=-1).reshape(-1, 3)
beads = 0.41 * lattice[lattice.sum(axis=1) % 2 == 0]
beads += rng.normal(0, 0.06, beads.shape)
beads = beads[(np.hypot(beads[:, 0], beads[:, 1]) < 2.75) & (np.abs(beads[:, 2]) < 2.55)]
place = np.linspace(-63, 63, 8)
turn = 2 * np.pi * 1.65 * place / 147 + 0.5 * np.pi
histones = np.column_stack([1.8 * np.cos(turn), 1.8 * np.sin(turn), -0.029 * place])
nearest = np.argmin(np.linalg.norm(beads[:, None] - histones, axis=-1), axis=1)
family = np.array([CORAL, GOLD, TEAL, INDIGO, INDIGO, TEAL, GOLD, CORAL])
rgb = 0.92 * family[nearest] * fade(beads)
ax.spheres(
    *beads.T,
    radius=0.36,
    color=np.column_stack([rgb, np.ones(len(rgb))]),
    shading="lambert",
)

ax.set_lighting(
    ambient_light_intensity=0.24,
    direction_to_light=(0.10, -0.50, 0.86),
    directional_light_intensity=0.92,
)
ax.set_camera(eye=(7.0, -21.0, 17.0), target=(0.0, 0.9, 0.0), up=(0.0, 0.0, 1.0))
ax.set_perspective(fov_y_degrees=27.5, near=5.0, far=60.0)

plot.show()
