"""Website poster variants must leave plot data and light accumulation alone."""

from __future__ import annotations

import runpy
from pathlib import Path


light_preview = runpy.run_path(str(Path(__file__).parents[1] / "website/examples.py"))[
    "light_preview"
]


def test_restylable_background_is_separate_from_data():
    source = """
ax.mesh(vertices, faces, coordinate_space='ndc', order=-1, color=[[1,2,3,255]] )
ax.mesh(vertices, faces, color=colors)
ax.text(xs, ys, zs, labels, color=[245,245,245,255])
"""
    light = light_preview(source)
    assert "[[255, 255, 255, 255]]" in light
    assert "color=colors" in light
    assert "[26, 34, 52, 255]" in light


def test_leave_additive_and_data_only_scenes_untouched():
    assert light_preview("ax.mesh(vertices, faces, color=colors)") is None
    assert light_preview("ax.set_facecolor(bg)\nax.scatter(x, y, blend='additive')") is None


def test_light_source_preserves_code_and_comments():
    source = "name = 'α'; ax.set_facecolor(\n    [1, 2, 3, 255]\n)  # Keep this note.\n"
    assert light_preview(source) == source.replace("1, 2, 3", "255, 255, 255")
