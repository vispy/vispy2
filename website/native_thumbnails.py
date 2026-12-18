"""Generate responsive previews from qualified native WebGPU posters."""

import argparse
import json
import re
from pathlib import Path

from PIL import Image


def generate(site: Path) -> None:
    manifest = site / "native.json"
    examples = json.loads(manifest.read_text())
    for example in examples:
        name = example["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError(f"Invalid native scene ID {name}")
        example.pop("thumbnails", None)
        if not example["live"]:
            continue
        for suffix in ("", "-light") if example.get("lightPoster") else ("",):
            filename = name + suffix + ".webp"
            with Image.open(site / "samples" / filename) as image:
                if image.width < 960:
                    raise ValueError(f"Low resolution poster {filename}")
                for width in (480, 960):
                    target = site / "native-thumbs" / str(width) / filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    size = (width, round(image.height * width / image.width))
                    image.resize(size, Image.Resampling.LANCZOS).save(target, quality=87, method=5)
        example["thumbnails"] = True
    manifest.write_text(json.dumps(examples))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    generate(parser.parse_args().site)
