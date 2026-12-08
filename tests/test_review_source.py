"""The displayed examples stay standalone without importing capture machinery."""

from __future__ import annotations

import ast
import builtins
import symtable

import pytest

from tools.review_cases import CASES, get_case
from tools.review_source import user_scripts


RUNNABLE = [case for case in CASES if case.kind != "reading"]


def _global_references(table):
    for name in table.get_identifiers():
        symbol = table.lookup(name)
        if symbol.is_referenced() and symbol.is_global():
            yield name
    for child in table.get_children():
        yield from _global_references(child)


@pytest.mark.parametrize("case", RUNNABLE, ids=lambda case: case.id)
def test_scripts_compile_and_resolve_global_names(case):
    scripts = user_scripts(case)
    assert tuple(scripts) == case.backends
    for backend, script in scripts.items():
        filename = f"{case.id}-{backend}.py"
        compile(script, filename, "exec")
        symbols = symtable.symtable(script, filename, "exec")
        bindings = {
            name
            for name in symbols.get_identifiers()
            if symbols.lookup(name).is_assigned() or symbols.lookup(name).is_imported()
        }
        unresolved = set(_global_references(symbols)) - bindings - set(dir(builtins))
        assert unresolved == set(), (filename, unresolved)
        tree = ast.parse(script)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith(("tools", "launch_", "gallery_"))
                assert node.module not in ("manual_live_compare", "review_live")
        assert "argparse" not in script
        assert "capture_png" not in script
        assert "__main__" not in script
        assert not any(
            isinstance(n, ast.FunctionDef) and n.name == "make_figure" for n in tree.body
        )


def test_reading_cases_have_no_plotting_script():
    for case in CASES:
        if case.kind == "reading":
            assert user_scripts(case) == {}


def test_geometry_alias_is_resolved_and_lambert_is_explicit():
    for script in user_scripts(get_case("geometry3d")).values():
        assert "axes.spheres(" in script
        assert "shading='lambert'" in script
        assert "make_gallery_figure" not in script
        assert "sphere_shading" not in script


def test_focused_script_contains_only_selected_branch():
    for script in user_scripts(get_case("points-markers")).values():
        assert "axes.markers(" in script
        assert "axes.mesh(" not in script
        assert "elif case" not in script
        assert "CASES" not in script


def test_backend_specific_reference_and_display_ownership():
    texture = user_scripts(get_case("textures"))
    assert "texture_source_reference(figure)" in texture["matplotlib"]
    assert "Mesh texture sampling is unsupported" in texture["matplotlib"]
    assert "texture_source_reference" not in texture["datoviz"]
    for backend, script in user_scripts(get_case("measurements")).items():
        assert f"with vp.open_session('{backend}') as session:" in script
        assert "figure.display(session, block=False)" in script
        assert "session.run()" in script


def test_retained_uses_real_session_apis():
    for script in user_scripts(get_case("retained-points")).values():
        assert "figure.update_point(session, updated)" in script
        assert "PointUpdateSession" in script
        assert "output" not in script


@pytest.mark.parametrize("case", RUNNABLE, ids=lambda case: case.id)
def test_authoring_prefix_constructs_real_geometry(case):
    pytest.importorskip("numpy")
    pytest.importorskip("gsp")
    pytest.importorskip("vispy2")
    # The producer code is safe without a graphics context. Drop the final
    # display/session statement; pyplot is covered by syntax/global checks as
    # selecting its Datoviz backend would create actual backend resources.
    if case.kind in ("native-pyplot", "native-lines"):
        pytest.skip("Matplotlib bridge/backend requires GUI-specific qualification")
    for backend, script in user_scripts(case).items():
        tree = ast.parse(script)
        assert isinstance(tree.body[-1], ast.With)
        tree.body.pop()
        namespace = {}
        exec(compile(tree, f"{case.id}-{backend}", "exec"), namespace)
        scene = (
            namespace["compiled"].scene
            if case.kind == "semantic"
            else namespace["figure"].to_scene()
        )
        assert scene.visuals
        assert scene.views2d or scene.views3d


def test_semantic_review_uses_detached_api_without_hybrid_machinery():
    for backend, script in user_scripts(get_case("mpl-semantic")).items():
        assert "compiled = compile_figure(figure)" in script
        assert "del figure, left, right" in script
        assert f"gsp.open_session('{backend}')" in script
        assert "session.display(compiled.scene" in script
        assert "bridge_figure" not in script
        assert "argparse" not in script


def test_native_pyplot_review_uses_real_one_line_selection_and_standard_reference():
    scripts = user_scripts(get_case("mpl-native"))
    native = scripts["datoviz"]
    assert native.index("vispy2.use_matplotlib_backend()") < native.index(
        "import matplotlib.pyplot"
    )
    assert "plt.show()" in native
    assert "compile_figure" not in native
    assert "gsp.open_session" not in native
    assert "matplotlib.use('QtAgg')" in scripts["matplotlib"]
    assert "import vispy2" not in scripts["matplotlib"]


def test_retired_hybrid_cases_are_not_catalogued_or_launchable():
    for retired in ("mpl-controller", "mpl-backend"):
        with pytest.raises(ValueError, match="unknown review case"):
            get_case(retired)


def test_dense_opt_in_script_matches_the_launched_policy():
    scripts = user_scripts(get_case("mpl-dense"))
    assert 'use_matplotlib_backend(line_rendering="envelope")' in scripts["datoviz"]
    assert "use_matplotlib_backend" not in scripts["matplotlib"]
    assert "200_000" in scripts["datoviz"] or "200000" in scripts["datoviz"]
