"""Optional private build input; never copies source atlas into the repository.
Usage: python first-atlas.py --atlas FILE.npz --classes joined.npz --palette palette.json --out PRIVATE_DIR
"""

import argparse
import hashlib
import json
from pathlib import Path
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
for name in ("atlas", "classes", "palette", "out"):
    p.add_argument("--" + name, required=True, type=Path)
a = p.parse_args()
a.out.mkdir(parents=True, exist_ok=True)
xy = np.load(a.atlas)
cls = np.load(a.classes)["cls"]
assert len(cls) == len(xy["x"]) == 4042976
ix = np.random.default_rng(42).choice(len(cls), 24000, replace=False)
# Preserve very rare classes absent from the random draw without inflating the payload.
missing = sorted(set(range(1, 35)) - set(cls[ix]))
for j, label in enumerate(missing):
    ix[-1 - j] = np.flatnonzero(cls == label)[0]
palette = json.loads(a.palette.read_text())
assert len(palette) == 34
rgb = np.array([list(bytes.fromhex(c.removeprefix("#"))) for c in palette])
data = np.column_stack((xy["x"][ix], xy["y"][ix], rgb[cls[ix] - 1]))
out = a.out / "first-atlas.csv"
np.savetxt(out, data, delimiter=",", fmt=["%.5f", "%.5f", "%d", "%d", "%d"])
metadata = dict(
    title="Allen Brain Cell Atlas: published whole mouse brain UMAP",
    attribution="Allen Institute; Yao et al. (2023), doi:10.1038/s41586-023-06812-z",
    license="CC BY-NC 4.0",
    license_url="https://creativecommons.org/licenses/by-nc/4.0/",
    source="https://alleninstitute.github.io/abc_atlas_access/descriptions/WMB-neighborhoods.html",
    taxonomy="https://alleninstitute.github.io/abc_atlas_access/descriptions/WMB-taxonomy.html",
    selection="NumPy default_rng(42).choice(4042976, 24000, replace=False); replace final rows with first source row of any missing class",
    rows=24000,
    original_rows=len(cls),
    classes=int(len(np.unique(cls[ix]))),
    columns=["published UMAP x", "published UMAP y", "red", "green", "blue"],
    changes="Seeded subset; coordinates rounded to five decimals; adapted class colors; no refitted embedding.",
    palette=palette,
    bytes=out.stat().st_size,
    sha256=hashlib.sha256(out.read_bytes()).hexdigest(),
    inputs={
        k: hashlib.sha256(getattr(a, k).read_bytes()).hexdigest()
        for k in ("atlas", "classes", "palette")
    },
)
(a.out / "first-atlas-provenance.json").write_text(json.dumps(metadata, indent=2) + "\n")
print(out, metadata["bytes"], metadata["sha256"])
