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


def light_preview(source: str) -> str | None:
    """Restyle only the screen-space backdrop and its labels for previews and live examples."""
    tree = ast.parse(source)
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    if any(
        key.arg == "blend" and isinstance(key.value, ast.Constant) and key.value.value == "additive"
        for call in calls
        for key in call.keywords
    ):
        return None
    # AST offsets count UTF-8 bytes. Patch literals in place to keep the author's
    # comments, line breaks and names intact in the browser editor.
    lines = source.encode().splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    edits = []

    def replace(node, value):
        start = offsets[node.lineno - 1] + node.col_offset
        stop = offsets[node.end_lineno - 1] + node.end_col_offset
        edits.append((start, stop, repr(value).encode()))

    # An explicit palette switch lets the example own all foreground colors.
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "LIGHT_THEME"
            and isinstance(node.value, ast.Constant)
            and node.value.value is False
        ):
            replace(node.value, True)
            break
    changed = bool(edits)
    for call in () if changed else calls:
        if not isinstance(call.func, ast.Attribute):
            continue
        if call.func.attr == "set_facecolor" and call.args:
            replace(call.args[0], [255, 255, 255, 255])
            changed = True
            continue
        args = {kw.arg: kw for kw in call.keywords}
        color = args.get("color")
        space = args.get("coordinate_space")
        if color is None or not isinstance(color.value, ast.List):
            continue
        if (
            call.func.attr == "mesh"
            and space
            and isinstance(space.value, ast.Constant)
            and space.value.value == "ndc"
            and "order" in args
            and ast.literal_eval(args["order"].value) == -1
        ):
            values = color.value.elts
            white = [255, 255, 255, 255]
            rgba = [white] * len(values) if values and isinstance(values[0], ast.List) else white
            replace(color.value, rgba)
            changed = True
        elif call.func.attr == "text":
            replace(color.value, [26, 34, 52, 255])
    if not changed:
        return None
    data = source.encode()
    for start, stop, value in sorted(edits, reverse=True):
        data = data[:start] + value + data[stop:]
    return data.decode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    args = parser.parse_args()
    args.site.mkdir(parents=True, exist_ok=True)
    examples = [example(p) for p in sorted(NATIVE.glob("*/*.py"))]
    if len(set(r["id"] for r in examples)) != len(examples):
        raise ValueError("Duplicate native example name")
    (args.site / "native.json").write_text(json.dumps(examples))
    light = {r["id"]: light_preview(r["code"]) for r in examples}
    (args.site / "light-sources.json").write_text(json.dumps(light))
    (args.site / "api.json").write_text(json.dumps(list(api())))


if __name__ == "__main__":
    main()
