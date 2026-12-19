"""Check the Python snippets and internal links of the website guides."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import pytest

LESSONS = (Path(__file__).parents[1] / "website" / "lessons.js").read_text(encoding="utf-8")
SNIPPETS = re.findall(r"\$\{py\(`\n?(.*?)`(?:, \{[^}]*\})?\)\}", LESSONS, re.DOTALL)
NATIVE = ("mpl_native", "enable_matplotlib", '"datoviz"')
PORTABLE = [s for s in SNIPPETS if "import vispy2 as vp" in s and not any(n in s for n in NATIVE)]

# Matplotlib figures are compiled to scenes here; no window or GPU session is opened.
COMPILE = """
from vispy2.mpl_bridge import compile_figure
import matplotlib.pyplot as plt
for number in plt.get_fignums():
    compile_figure(plt.figure(number))
"""


def _run(source: str, cwd: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c", source], cwd=cwd, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr


def test_snippets_compile() -> None:
    assert len(SNIPPETS) == LESSONS.count("${py(")
    for source in SNIPPETS:
        assert "${" not in source and "\\" not in source
        compile(source, "lessons.js", "exec")


@pytest.mark.parametrize("source", PORTABLE)
def test_vispy2_snippets_render_without_gpu(source: str, tmp_path: Path) -> None:
    pytest.importorskip("gsp_matplotlib")
    desktop = source.replace("fig.show()", 'fig.savefig("shown.png")')
    if re.search(r"^plot,", source, re.M):
        desktop += '\nplot.savefig("shown.png")\n'
    _run(desktop, tmp_path)


@pytest.mark.parametrize("source", [s for s in SNIPPETS if "enable_matplotlib()\n" in s])
def test_matplotlib_snippets_are_supported(source: str, tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    window_calls = r"^ *(plt\.(show|pause)|vispy2\.enable_ipython|Path)\(.*\n"
    static = re.sub(window_calls, "", source, flags=re.M)
    static = static.replace("np.linspace(0, 4 * np.pi, 120)", "[0.5]")
    _run(static + COMPILE, tmp_path)


@pytest.mark.parametrize("repository", ["vispy2", "gsp"])
def test_readme_examples_and_links(repository: str, tmp_path: Path) -> None:
    pytest.importorskip("gsp_matplotlib")
    root = Path(__file__).parents[1]
    readme = (root if repository == "vispy2" else root.parent / "gsp") / "README.md"
    if not readme.exists():
        pytest.skip("sibling GSP checkout is unavailable")
    text = readme.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if "://" in target or target.startswith("mailto:"):
            continue
        target = target.split("#", 1)[0]
        if target:
            assert (readme.parent / target).exists(), target
    blocks = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    source = "".join(block for block in blocks if "enable_matplotlib" not in block)
    source = re.sub(r'^.*"datoviz".*\n', "", source, flags=re.M)
    desktop = source.replace("fig.show()", 'fig.savefig("shown.png")')
    if re.search(r"^plot,", source, re.M):
        desktop += '\nplot.savefig("shown.png")\n'
    _run(desktop, tmp_path)


def test_guide_links_resolve() -> None:
    pages = set(re.findall(r"^  (\w+): \[$", LESSONS, re.M)) | {"api", "coverage", "credits"}
    assert set(re.findall(r"#guide/(\w+)", LESSONS)) <= pages
