"""Publish only the public fields of the audited 3.11.2 plotting corpus."""

import argparse
import ast
import hashlib
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

SOURCE_SET = "e74bb632c8486d0e2cae7cbf7404a34e1aadf1cdee362a1bcd8ecb0cbc107f1c"
BLOCKED = {
    "lines_bars_and_markers/timeline": 1,
    "text_labels_and_annotations/font_table": 1,
    "text_labels_and_annotations/mathtext_examples": 1,
    "ticks/date_formatters_locators": 2,
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(root, path, sha):
    source = (root / path).resolve()
    if not source.is_relative_to(root.resolve()) or digest(source.read_bytes()) != sha:
        raise ValueError(f"Unverified input {path}")
    return source


def metadata(code, key):
    tree = ast.parse(code)
    lines = (ast.get_docstring(tree) or "").strip().splitlines()
    title = next(
        (s for s in lines if re.search("[a-zA-Z]", s)),
        key.split("/")[-1].replace("_", " ").capitalize(),
    )
    title = re.sub(r":[a-z]+:`~?([^`]+)`", r"\1", title).replace("`", "").replace("**", "")
    calls = sorted(
        {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        }
    )
    return title, calls


def build(candidate, site):
    run = json.loads((candidate / "run.json").read_text())
    root = Path(run["provenance"]["corpus_root"])
    corpus = json.loads((root / "corpus.json").read_text())
    examples = {e["id"]: e for e in corpus["examples"]}
    rows = {r["id"]: r for r in run["figures"]}
    sources = sorted({r["example_id"] + ":" + r["source_sha256"] for r in rows.values()})
    if digest("\n".join(sources).encode()) != SOURCE_SET:
        raise ValueError("This catalog requires the audited Matplotlib 3.11.2 plotting set")
    for folder in ("plots", "thumbs", "scripts"):
        (site / folder).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "LICENSE-matplotlib.txt", site / "LICENSE-matplotlib.txt")
    plots, scripts = [], {}
    for example in run["examples"]:
        key = example["example_id"]
        e = examples[key]
        sha = rows[key + "#fig00"]["source_sha256"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", key):
            raise ValueError(key)
        src = checked(root, e["source_file"], sha)
        title, calls = metadata(src.read_text(), key)
        slug = key.replace("/", "--")
        shutil.copyfile(src, site / "scripts" / (slug + ".py"))
        count = BLOCKED.get(key, example["backends"]["matplotlib"].get("figures_registered"))
        scripts[key] = dict(
            title=title,
            source=e["source_url"],
            url=e["page_url"],
            sha=sha,
            features=e["required_features"],
            calls=calls,
            level=e["complexity_tier"],
            blocked=bool(e["audit"]["execution_blocked"]) or key in BLOCKED,
            count=count,
        )
        for i in range(count):
            uid = f"{key}#fig{i:02}"
            r = rows.get(uid)
            item = dict(id=uid, script=key, index=i)
            for backend, label in (("matplotlib", "reference"), ("datoviz", "native")):
                if not r:
                    continue
                a = r[backend]
                if a["status"] != "passed" or not a.get("screenshot_sha256"):
                    continue
                if label == "native" and not (a["native_render_verified"] and "reference" in item):
                    continue
                path = checked(candidate, a["screenshot"], a["screenshot_sha256"])
                name = f"{slug}-{i}-{label}.png"
                shutil.copyfile(path, site / "plots" / name)
                item[label] = name
            plots.append(item)
    if len(plots) != 714 or len(scripts) != 413 or len({p["id"] for p in plots}) != 714:
        raise ValueError("Incomplete figure inventory")

    def thumbnail(item):
        if name := item.get("reference"):
            with Image.open(site / "plots" / name) as im:
                im.thumbnail((620, 460), Image.Resampling.LANCZOS)
                im.save(site / "thumbs" / (name + ".webp"), quality=89, method=3)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(thumbnail, plots))
    db = dict(figures=plots, scripts=scripts, revision=corpus["source_revision"])
    (site / "catalog.json").write_text(json.dumps(db, separators=(",", ":")))
    print(
        len(plots),
        len(scripts),
        sum("native" in p for p in plots),
        sum("reference" in p for p in plots),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("site", type=Path)
    args = parser.parse_args()
    build(args.candidate, args.site)
