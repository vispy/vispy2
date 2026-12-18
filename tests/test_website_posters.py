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


def test_thumbnail_sizes_and_themes(tmp_path):
    import json

    from PIL import Image

    generate = runpy.run_path(str(Path(__file__).parents[1] / "website/native_thumbnails.py"))[
        "generate"
    ]
    manifest = tmp_path / "native.json"
    manifest.write_text(json.dumps([{"id": "test", "live": True, "lightPoster": True}]))
    samples = tmp_path / "samples"
    samples.mkdir()
    for name, color in [("test.webp", "black"), ("test-light.webp", "white")]:
        Image.new("RGB", (1600, 1200), color).save(samples / name)
    originals = {path: path.read_bytes() for path in samples.iterdir()}
    generate(tmp_path)
    assert json.loads(manifest.read_text())[0]["thumbnails"]
    for path, data in originals.items():
        assert path.read_bytes() == data
        for width in (480, 960):
            with Image.open(tmp_path / "native-thumbs" / str(width) / path.name) as image:
                assert image.size == (width, width * 3 // 4)
                assert (image.getpixel((0, 0))[0] > 128) == ("light" in path.name)


def test_explicit_palette_takes_precedence():
    source = "LIGHT_THEME = False\nax.set_facecolor(paper if LIGHT_THEME else ink)\n"
    assert light_preview(source) == source.replace("False", "True")
    assert light_preview(source + "ax.scatter(x, y, blend='additive')") is None
