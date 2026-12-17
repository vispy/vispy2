"""Two related genomes in one circle

When species diverge, their chromosomes break and join again in a new order. The left half
of this circle is one simulated genome and the right half is its relative. Every ribbon
joins a block of genes that both species kept. Its color comes from the chromosome on the
left, so a patchwork on the right reveals the rearrangements. Outer bars show gene density.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(9)
palette = np.array(
    [[104, 108, 246], [64, 156, 232], [38, 206, 176], [148, 214, 130]]
    + [[252, 206, 104], [255, 152, 88], [250, 104, 96], [206, 98, 178]]
)

# Cut the left genome into 64 blocks, shared by eight chromosomes.
blocks = 64
owner = np.arange(blocks) // 8
size = rng.gamma(5, 1, blocks) * np.linspace(1.4, 0.7, 8)[owner]

# Most blocks stay near their relatives. Sorting a noisy position shuffles the others.
moved = rng.random(blocks) < 0.3
order = np.argsort(owner + rng.normal(0, 0.25, blocks) + moved * rng.normal(0, 3, blocks))
other = np.arange(blocks) * 7 // blocks  # The relative has seven chromosomes.

# Give every block an angular interval, with gaps between chromosomes.
gap = 0.035
left_end = np.cumsum(size) / size.sum() * (np.pi - 9 * gap) + gap * (owner + 1)
left_start = left_end - size / size.sum() * (np.pi - 9 * gap)
right_end = np.cumsum(size[order]) / size.sum() * (np.pi - 8 * gap) + gap * (other + 1)
right_start = right_end - size[order] / size.sum() * (np.pi - 8 * gap)
left_start, left_end = np.pi / 2 + left_start, np.pi / 2 + left_end
right_start, right_end = np.pi / 2 - right_start, np.pi / 2 - right_end

# Each ribbon has two edges, quadratic curves that bend toward the center of the circle.
samples = 72
t = np.linspace(0, 1, samples)[:, None]
first = np.stack((left_start[order], left_end[order]), axis=-1)[:, None]
last = np.stack((right_start, right_end), axis=-1)[:, None]
leave, arrive = (1 - t) * (1 - 0.6 * t), t * (0.4 + 0.6 * t)
edge_x = 0.93 * (leave * np.cos(first) + arrive * np.cos(last))
edge_y = 0.93 * (leave * np.sin(first) + arrive * np.sin(last))
ribbons = np.stack((edge_x, edge_y), axis=-1).reshape(-1, 2)
corner = np.arange(blocks * samples).reshape(blocks, samples)[:, :-1].reshape(-1, 1) * 2
ribbon_faces = corner + [0, 1, 2, 1, 3, 2]
ribbon_color = np.column_stack((palette[owner[order]], np.full(blocks, 150)))

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -100, 100, color=[8, 11, 30, 255])
axes.primitives(
    ribbons,
    topology="triangle_list",
    indices=ribbon_faces.ravel(),
    color=np.repeat(ribbon_color, 2 * samples, axis=0).astype(np.uint8),
)
edges = np.stack((edge_x, edge_y), axis=-1).transpose(0, 2, 1, 3).reshape(-1, 2)
axes.path(
    edges,
    [samples] * (2 * blocks),
    color=np.repeat(ribbon_color + [0, 0, 0, 40], 2, axis=0).astype(np.uint8),
    width=1,
    join="bevel",
)

# Divide the blocks into narrow bins for the chromosome ring and the density bars.
bins = 16
start = np.concatenate((left_start, right_start))[:, None]
end = np.concatenate((left_end, right_end))[:, None]
near = (start + (end - start) * np.arange(bins) / bins).ravel()
far = (start + (end - start) * np.arange(1, bins + 1) / bins).ravel()
block_color = np.concatenate((palette[owner], palette[owner[order]]))
bin_color = np.repeat(block_color, bins, axis=0)
wave = np.sin(9 * near) + np.sin(23 * near + 1) + rng.normal(0, 0.7, near.size)
density = 0.03 + 0.17 * np.clip(0.45 + 0.2 * wave, 0, 1)

faces = 4 * np.arange(near.size)[:, None] + [0, 1, 2, 0, 2, 3]
for inner, outer, shade in (
    (np.full(near.size, 0.95), np.full(near.size, 1.01), 1.0),
    (np.full(near.size, 1.03), 1.03 + density, 0.78),
):
    radius = np.stack((inner, outer, outer, inner), axis=-1)
    turn = np.stack((near, near, far, far), axis=-1)
    ring = np.stack((radius * np.cos(turn), radius * np.sin(turn)), axis=-1)
    ring_color = np.column_stack((shade * bin_color, np.full(near.size, 255)))
    axes.primitives(
        ring.reshape(-1, 2),
        topology="triangle_list",
        indices=faces.ravel(),
        color=np.repeat(ring_color, 4, axis=0).astype(np.uint8),
    )

# Number each chromosome outside its arc.
left_middle = [(left_start[owner == i][0] + left_end[owner == i][-1]) / 2 for i in range(8)]
right_middle = [(right_start[other == i][0] + right_end[other == i][-1]) / 2 for i in range(7)]
middle = np.array(left_middle + right_middle)
axes.text(
    1.31 * np.cos(middle),
    1.31 * np.sin(middle),
    [f"A{i + 1}" for i in range(8)] + [f"B{i + 1}" for i in range(7)],
    color=[255, 244, 220, 255],
    anchor_x="center",
    anchor_y="center",
)
axes.text(
    [-1.82, 1.82],
    [1.22, 1.22],
    ["Species A", "Species B"],
    color=[255, 206, 112, 255],
    font_size_px=17,
    anchor_x=["left", "right"],
)

axes.set_xlim(-1.9, 1.9)
axes.set_ylim(-1.425, 1.425)
axes.set_xticks([])
axes.set_yticks([])
axes.set_title("Shared gene blocks in two genomes")

plot.show()
