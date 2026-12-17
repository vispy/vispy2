"""Generate web documents from public Python sources without executing gallery scripts."""

import argparse
import ast
import inspect
import json
from pathlib import Path

import vispy2 as vp

NATIVE = Path(__file__).resolve().parents[1] / "examples/native"


def api():
    groups = {"vispy2": vp, "Figure": vp.Figure, "Axes": vp.Axes, "Axes3D": vp.Axes3D}
    for group, owner in groups.items():
        keys = vp.__all__ if owner is vp else sorted(dir(owner))
        for key in keys:
            f = getattr(owner, key)
            if key.startswith("_") or not inspect.isfunction(f):
                continue
            signature = inspect.signature(f)
            params = [p for p in signature.parameters.values() if p.name != "self"]
            sig = str(signature.replace(parameters=params)).replace("'", "")
            yield dict(group=group, name=key, signature=sig, doc=inspect.getdoc(f) or "")


def example(path):
    code = path.read_text()
    tree = ast.parse(code)
    title, _, note = (ast.get_docstring(tree) or "").partition("\n")
    if not title or not note or not code.rstrip().endswith("plot.show()"):
        raise ValueError(f"{path} requires a title, description and final plot.show()")
    methods = sorted(
        {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in dir(vp.Axes) + dir(vp.Axes3D)
        }
    )
    return dict(
        id=path.stem,
        dimension="3D" if path.parent.name == "space" else "2D",
        showcase=path.stem.startswith("show_"),
        title=title,
        description=note.strip(),
        code=code.rstrip().removesuffix("plot.show()").rstrip() + "\n",
        calls=methods,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    args = parser.parse_args()
    args.site.mkdir(parents=True, exist_ok=True)
    examples = [example(p) for p in sorted(NATIVE.glob("*/*.py"))]
    if len(set(r["id"] for r in examples)) != len(examples):
        raise ValueError("Duplicate native example name")
    (args.site / "native.json").write_text(json.dumps(examples))
    (args.site / "api.json").write_text(json.dumps(list(api())))


if __name__ == "__main__":
    main()
