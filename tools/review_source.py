"""Standalone authoring scripts derived from the examples without importing them.

This is presentation code, not a second rendering recipe. Extraction reads Python
syntax only; importing an example here could create backend or GUI resources.
"""

from __future__ import annotations

import ast
import copy
from functools import lru_cache
from pathlib import Path

try:
    from .review_cases import Case, ROOT
except ImportError:  # Direct invocation of tools/review_web.py.
    from review_cases import Case, ROOT


@lru_cache(maxsize=64)
def _source_tree(path: Path, modified_ns: int, size: int) -> ast.Module:
    """Cache parsing while source changes still invalidate the displayed code."""
    return ast.parse(path.read_text())


class _Specialize(ast.NodeTransformer):
    """Substitute a builder's fixed arguments and prune its scenario branches."""

    def __init__(self, values: dict[str, object]):
        self.values = values

    def visit_Name(self, node: ast.Name):
        if isinstance(node.ctx, ast.Load) and node.id in self.values:
            return ast.copy_location(ast.Constant(self.values[node.id]), node)
        return node

    def visit_If(self, node: ast.If):
        node = self.generic_visit(node)
        try:
            test = node.test
            if isinstance(test, ast.Compare) and len(test.ops) == 1:
                left = ast.literal_eval(test.left)
                right = ast.literal_eval(test.comparators[0])
                operator = test.ops[0]
                if isinstance(operator, ast.Eq):
                    value = left == right
                elif isinstance(operator, ast.NotEq):
                    value = left != right
                elif isinstance(operator, ast.In):
                    value = left in right
                elif isinstance(operator, ast.NotIn):
                    value = left not in right
                else:
                    return node
                return node.body if value else node.orelse
        except (ValueError, TypeError):
            pass
        return node


def _names(nodes: list[ast.stmt]) -> set[str]:
    return {
        node.id
        for statement in nodes
        for node in ast.walk(statement)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }


class _Source:
    def __init__(self, path: str):
        self.path = ROOT / path
        stat = self.path.stat()
        self.tree = _source_tree(self.path, stat.st_mtime_ns, stat.st_size)

    def function(self, name: str) -> ast.FunctionDef:
        return copy.deepcopy(
            next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
        )

    def body(self, name: str = "make_figure", **values: object) -> list[ast.stmt]:
        function = self.function(name)
        # Defaults are part of the authored API, and become literals after inlining.
        for argument, default in zip(function.args.kwonlyargs, function.args.kw_defaults):
            if argument.arg not in values and default is not None:
                values[argument.arg] = ast.literal_eval(default)
        function = _Specialize(values).visit(function)
        body = function.body
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        return [node for node in body if not isinstance(node, ast.Return)]

    def dependencies(self, body: list[ast.stmt]) -> list[ast.stmt]:
        """Keep only imports/constants/helpers actually referenced by the script."""
        definitions: dict[str, ast.stmt] = {}
        for node in self.tree.body:
            if isinstance(node, ast.FunctionDef):
                helper = copy.deepcopy(node)
                helper.returns = None
                for argument in ast.walk(helper.args):
                    if isinstance(argument, ast.arg):
                        argument.annotation = None
                definitions[node.name] = helper
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for name in ast.walk(node):
                    if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                        definitions[name.id] = node
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    # No example/review/launcher imports escape into displayed scripts.
                    if isinstance(node, ast.ImportFrom) and (
                        node.module == "__future__"
                        or (ROOT / "examples" / f"{node.module}.py").exists()
                    ):
                        continue
                    binding = alias.asname or alias.name.split(".")[0]
                    imported = copy.deepcopy(node)
                    imported.names = [copy.deepcopy(alias)]
                    definitions[binding] = imported
        selected: dict[str, ast.stmt] = {}
        pending = list(_names(body))
        while pending:
            name = pending.pop()
            if name in selected or name not in definitions:
                continue
            selected[name] = definitions[name]
            pending.extend(_names([definitions[name]]))
        # Imports and constants precede helpers; preserve their original source order.
        nodes = list({ast.dump(node): node for node in selected.values()}.values())
        return sorted(
            nodes, key=lambda node: (isinstance(node, ast.FunctionDef), node.lineno, ast.dump(node))
        )


def _text(nodes: list[ast.stmt]) -> str:
    return ast.unparse(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])))


def _script(case: Case, backend: str) -> str:
    notes: list[str] = []
    values: dict[str, object] = {}
    path = case.script
    retained = case.id in ("retained-points", "point-motion")
    if retained:
        path = "examples/launch_retained_points.py"
    elif case.id == "geometry3d":
        path = "examples/gallery_02_perspective_3d.py"
        values["sphere_shading"] = "lambert"
    elif case.kind == "gallery":
        path = {
            "flat-lambert": "examples/gallery_05_datoviz_navigation.py",
            "orthographic-3d": "examples/gallery_03_orthographic_3d.py",
        }[case.scenario]
    elif case.kind == "focus":
        values["case"] = case.scenario
    elif case.kind == "motion":
        path = {
            "camera": "examples/gallery_04_camera_sequence.py",
            "image": "examples/launch_scalar_image.py",
            "mixed": "examples/gallery_mixed_panels.py",
            "resize": "examples/gallery_mixed_panels.py",
        }[case.scenario]
        notes.append(
            "Initial authored figure. The recorded motion uses programmatic snapshots; "
            "this script opens the initial view."
        )
    source = _Source(path)
    if retained:
        render = source.function("render")
        # Initial semantic authoring ends immediately before output-path handling.
        boundary = next(
            i
            for i, node in enumerate(render.body)
            if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "before" for t in node.targets)
        )
        body = render.body[:boundary]
        session_block = next(n for n in render.body if isinstance(n, ast.With))
        update = [
            node
            for node in session_block.body
            if (
                isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "updated" for t in node.targets)
            )
            or (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "update_point"
            )
        ]
        notes.append("Update the existing point visual once, then keep the window open.")
    elif case.kind == "semantic":
        body = source.body("make_source", points=200, image_side=128)
        update = []
    else:
        body = source.body(**values)
        update = []
    # The focus builder rejects unknown cases via its catalog: specialization has
    # already fixed the case, so that validation belongs to the generator only.
    if case.kind == "focus":
        body = [
            node
            for node in body
            if not (
                isinstance(node, ast.If)
                and isinstance(node.test, ast.Compare)
                and any(isinstance(n, ast.Name) and n.id == "CASES" for n in ast.walk(node.test))
            )
        ]
    if case.kind == "focus" and case.scenario in ("scientific-grid", "mesh-pick"):
        body = [
            node
            for node in body
            if not (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "_axes"
            )
        ]
    extras: list[ast.stmt] = []
    native_pick: list[ast.stmt] = []
    if case.id == "geometry3d":
        extras += ast.parse("for axes in figure.axes:\n    axes.set_title(None)").body
    if case.id == "textures" and backend == "matplotlib":
        extras += ast.parse("figure, axes = texture_source_reference(figure)").body
        notes.append(
            "Mesh texture sampling is unsupported; this displays the source image reference."
        )
    if case.id == "mesh-pick":
        if backend == "matplotlib":
            extras += ast.parse(
                "figure.axes[0].set_title('Matplotlib geometry reference (no native FACE query)')"
            ).body
            notes.append("Geometry reference only: Matplotlib has no native mesh-face picking.")
        else:
            pick = source.function("_pick_evidence")
            end = next(
                i
                for i, node in enumerate(pick.body)
                if isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "print"
            )
            # Keep the actual coordinate/layout/query recipe, without its
            # qualification assertions or evidence-reporting machinery.
            native_pick = pick.body[1:end]
            native_pick += ast.parse("print(result.status.value, result.extension_payload)").body
    if case.kind == "native-pyplot":
        dependencies = source.dependencies(body)
        selection = (
            "import vispy2\nvispy2.use_matplotlib_backend()\n"
            if backend == "datoviz"
            else "import matplotlib\nmatplotlib.use('QtAgg')\n"
        )
        header = selection + "import matplotlib.pyplot as plt\n"
        ending = "plt.show()"
    elif case.kind == "pyplot":
        dependencies = [
            node
            for node in source.dependencies(body)
            if not (
                isinstance(node, ast.Import)
                and any(alias.name == "matplotlib" for alias in node.names)
            )
        ]
        selection = (
            "matplotlib.use('module://vispy2.mpl_backend')"
            if backend == "datoviz"
            else "matplotlib.use('QtAgg')"
        )
        # pyplot backend selection must precede importing pyplot or making figures.
        header = "import matplotlib\n" + selection + "\nimport matplotlib.pyplot as plt\n"
        ending = "plt.show()"
    elif case.kind == "semantic":
        dependencies = source.dependencies(body)
        header = "import gsp\nfrom vispy2.mpl_bridge import compile_figure\n"
        ending = (
            "compiled = compile_figure(figure)\n"
            "del figure, left, right\n"
            f"with gsp.open_session({backend!r}) as session:\n"
            "    session.display(compiled.scene, block=False)\n"
            "    session.run()"
        )
    elif case.kind == "controller":
        dependencies = source.dependencies(body)
        header = "import gsp\nfrom vispy2.mpl_bridge import bridge_figure\n"
        ending = (
            f"with gsp.open_session(backend={backend!r}) as session:\n"
            "    with bridge_figure(figure, ownership='live') as bridge:\n"
            "        bridge.display(session, block=False)\n"
            "        session.run()"
        )
    else:
        dependencies = source.dependencies(body + extras + update + native_pick)
        header = ""
        options = (
            ", depth_order='approximate'"
            if (backend == "matplotlib" and case.id in ("geometry3d", "camera-motion"))
            else ""
        )
        ending = (
            f"with vp.open_session({backend!r}) as session:\n"
            f"    figure.display(session, block=False{options})\n"
        )
        if retained:
            ending += (
                "    if not isinstance(session, PointUpdateSession):\n"
                "        raise RuntimeError('The selected session cannot update retained points')\n"
            )
            # This protocol import originally occurred only in the retained render guard.
            header = "from gsp import PointUpdateSession\n"
            ending += "\n".join("    " + line for line in _text(update).splitlines()) + "\n"
        if native_pick:
            header += "from gsp import MeshPickSession\n"
            ending = ending.replace("    figure.display(", "    renderer = figure.display(")
            ending += (
                "    if isinstance(session, MeshPickSession) and "
                "session.capabilities.supports_extension('query.mesh.single.v1'):\n"
            )
            ending += (
                "\n".join("        " + line for line in _text(native_pick).splitlines()) + "\n"
            )
            ending += (
                "    else:\n"
                "        print('UNSUPPORTED: native single-mesh picking is unavailable')\n"
            )
        ending += "    session.run()"
    prefix = "".join(f"# {note}\n" for note in notes)
    return (
        prefix
        + header
        + _text(dependencies)
        + "\n\n"
        + _text(body + extras)
        + "\n\n"
        + ending
        + "\n"
    )


def user_scripts(case: Case) -> dict[str, str]:
    """Return one self-contained, directly runnable script per supported backend.

    Reading-only cards have no scripts. Scripts reproduce the authored initial
    figure, not capture machinery, qualification assertions, or video encoding.
    """
    if case.kind == "reading":
        return {}
    return {backend: _script(case, backend) for backend in case.backends}
