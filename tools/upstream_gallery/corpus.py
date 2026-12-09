"""Pinned Matplotlib gallery inventory, eligibility audit and pilot selection.

The inventory covers every official gallery page. Source bytes are fetched only
for a declared, bounded screening pool; other pages keep provisional
category/name tags until a later phase audits their source.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

from .manifest import CORPUS_SCHEMA, canonical_digest, contained, sha256_bytes

MATPLOTLIB_VERSION = "3.11.2"
MATPLOTLIB_TAG = "v3.11.2"
# `git ls-remote https://github.com/matplotlib/matplotlib refs/tags/v3.11.2^{}`
SOURCE_REVISION = "d3ca9172e392048ec242b90e8423e88d1a3000b2"
RAW_ROOT = f"https://raw.githubusercontent.com/matplotlib/matplotlib/{SOURCE_REVISION}"
LICENSE_PATH = "LICENSE/LICENSE"
LICENSE_NOTE = (
    "Matplotlib gallery examples are distributed under the Matplotlib License "
    "(PSF-based, BSD-compatible); source bytes are retained unmodified with the "
    "license text from the pinned revision."
)

OUT_OF_SCOPE_CATEGORIES = {
    "animation": "animation-framework plumbing",
    "event_handling": "event-handler/callback demonstration",
    "user_interfaces": "GUI embedding / toolkit integration",
    "widgets": "widget API demonstration",
}
# Per-page audit of pages outside those categories that produce no plotting output
# or demonstrate a specific non-native backend. Difficult plotting pages stay eligible.
NOT_PLOTTING_PAGES = {
    "misc/coords_report": "interactive cursor-coordinate formatter demonstration",
    "misc/font_indexing": "prints font tables; no figure output",
    "misc/ftface_props": "prints font properties; no figure output",
    "misc/hyperlinks_sgskip": "SVG-backend hyperlink feature; not executed upstream",
    "misc/multipage_pdf": "PDF-backend multipage writer",
    "misc/multiprocess_sgskip": "multiprocessing GUI demonstration; not executed upstream",
    "misc/print_stdout_sgskip": "stdout backend writer; not executed upstream",
    "misc/svg_filter_line": "SVG-backend filter post-processing",
    "misc/svg_filter_pie": "SVG-backend filter post-processing",
    "mplot3d/rotate_axes3d_sgskip": "animation loop; not executed upstream",
    "mplot3d/wire3d_animation": "animation loop",
    "units/basic_units": "support module imported by other unit examples; no figure",
}
TIER3_CATEGORIES = {"axes_grid1", "axisartist", "mplot3d", "units"}
TIER1_CATEGORIES = {"lines_bars_and_markers", "statistics", "pie_and_polar_charts", "pyplots"}
CATEGORY_TAGS = {
    "axes_grid1": ["axes_grid1_toolkit"],
    "axisartist": ["axisartist_toolkit"],
    "mplot3d": ["3d"],
    "units": ["units"],
    "pie_and_polar_charts": ["pie_or_polar"],
    "scales": ["nonlinear_scale"],
    "images_contours_and_fields": ["image_or_field"],
    "text_labels_and_annotations": ["text_annotation"],
    "ticks": ["custom_ticks"],
    "spines": ["spines"],
    "style_sheets": ["style_sheet"],
    "color": ["color"],
    "shapes_and_collections": ["patches_or_collections"],
    "subplots_axes_and_figures": ["layout"],
    "specialty_plots": ["specialty"],
    "statistics": ["statistics"],
    "lines_bars_and_markers": ["lines_bars_markers"],
    "showcase": ["showcase"],
    "misc": ["misc"],
    "pyplots": ["pyplot_basics"],
}
NAME_TAGS = {
    "polar": "polar",
    "3d": "3d",
    "log": "nonlinear_scale",
    "hist": "histogram",
    "bar": "bar",
    "contour": "contour",
    "image": "image",
    "pcolor": "mesh",
    "legend": "legend",
    "date": "dates",
    "colorbar": "colorbar",
    "text": "text_annotation",
    "annot": "text_annotation",
    "tri": "triangulation",
    "quiver": "quiver",
    "stream": "streamplot",
    "errorbar": "errorbar",
    "box": "boxplot",
    "violin": "violin",
    "pie": "pie",
    "scatter": "scatter",
    "mathtext": "mathtext",
    "tex": "tex",
}

# Screening pool: the only categories whose source bytes are fetched in the pilot phase.
SCREENING_CATEGORIES = ("lines_bars_and_markers", "statistics", "pie_and_polar_charts", "pyplots")

CALL_TAGS = {
    "plot": "line",
    "scatter": "scatter",
    "bar": "bar",
    "barh": "bar",
    "hist": "histogram",
    "fill": "fill",
    "fill_between": "fill",
    "fill_betweenx": "fill",
    "stairs": "stairs",
    "step": "step",
    "stem": "stem",
    "errorbar": "errorbar",
    "boxplot": "boxplot",
    "bxp": "boxplot",
    "violinplot": "violin",
    "pie": "pie",
    "imshow": "image",
    "matshow": "image",
    "pcolormesh": "mesh",
    "pcolor": "mesh",
    "contour": "contour",
    "contourf": "contour",
    "legend": "legend",
    "colorbar": "colorbar",
    "text": "text_annotation",
    "annotate": "text_annotation",
    "set_xscale": "nonlinear_scale",
    "set_yscale": "nonlinear_scale",
    "loglog": "nonlinear_scale",
    "semilogx": "nonlinear_scale",
    "semilogy": "nonlinear_scale",
    "axhline": "reference_lines",
    "axvline": "reference_lines",
    "axline": "reference_lines",
    "hlines": "reference_lines",
    "vlines": "reference_lines",
    "axhspan": "span",
    "axvspan": "span",
    "bar_label": "bar_label",
    "eventplot": "eventplot",
    "stackplot": "stackplot",
    "broken_barh": "broken_barh",
    "psd": "spectral",
    "csd": "spectral",
    "cohere": "spectral",
    "specgram": "spectral",
    "magnitude_spectrum": "spectral",
    "angle_spectrum": "spectral",
    "phase_spectrum": "spectral",
    "xcorr": "spectral",
    "acorr": "spectral",
    "hexbin": "hexbin",
    "quiver": "quiver",
    "table": "table",
    "twinx": "twin_axes",
    "twiny": "twin_axes",
    "secondary_xaxis": "secondary_axis",
    "secondary_yaxis": "secondary_axis",
    "set_xticks": "custom_ticks",
    "set_yticks": "custom_ticks",
    "xticks": "custom_ticks",
    "yticks": "custom_ticks",
    "set_xticklabels": "custom_ticks",
    "set_yticklabels": "custom_ticks",
    "grid": "grid",
    "add_patch": "patches",
    "add_collection": "collections",
    "subplot_mosaic": "layout_spans",
    "GridSpec": "layout_spans",
    "add_gridspec": "layout_spans",
    "tight_layout": "layout_engine",
    "set_title": "titles",
    "suptitle": "titles",
    "title": "titles",
    "xlabel": "axis_labels",
    "ylabel": "axis_labels",
    "set_xlabel": "axis_labels",
    "set_ylabel": "axis_labels",
    "mpl_connect": "interaction",
    "FuncAnimation": "animation",
    "get_sample_data": "sample_data",
    "inset_axes": "inset_axes",
    "set_xlim": "limits",
    "set_ylim": "limits",
    "xlim": "limits",
    "ylim": "limits",
    "margins": "limits",
    "set_aspect": "aspect",
    "invert_xaxis": "inverted_axis",
    "invert_yaxis": "inverted_axis",
    "tricontour": "triangulation",
    "triplot": "triangulation",
    "tripcolor": "triangulation",
    "streamplot": "streamplot",
    "barbs": "quiver",
    "use": "style_or_backend_selection",
    "switch_backend": "backend_selection",
    "savefig": "savefig",
}
IMPORT_TAGS = {
    "matplotlib.dates": "dates",
    "datetime": "dates",
    "mpl_toolkits.mplot3d": "3d",
    "matplotlib.ticker": "tickers",
    "matplotlib.transforms": "transforms",
    "matplotlib.patches": "patches",
    "matplotlib.collections": "collections",
    "matplotlib.colors": "color_norms",
    "matplotlib.cbook": "sample_data",
    "matplotlib.path": "paths",
    "matplotlib.patheffects": "path_effects",
    "matplotlib.units": "units",
    "mpl_toolkits.axes_grid1": "axes_grid1_toolkit",
    "mpl_toolkits.axisartist": "axisartist_toolkit",
    "matplotlib.animation": "animation",
    "matplotlib.widgets": "interaction",
    "matplotlib.gridspec": "layout_spans",
    "matplotlib.lines": "lines_api",
    "matplotlib.text": "text_annotation",
    "matplotlib.cm": "colormaps",
}
BASIC_TAGS = {
    "line",
    "scatter",
    "bar",
    "histogram",
    "fill",
    "stairs",
    "step",
    "stem",
    "errorbar",
    "legend",
    "titles",
    "axis_labels",
    "grid",
    "reference_lines",
    "text_annotation",
    "custom_ticks",
    "span",
    "bar_label",
    "layout_engine",
    "boxplot",
    "violin",
    "pie",
    "eventplot",
    "stackplot",
    "broken_barh",
    "limits",
    "savefig",
}
TIER3_TAGS = {
    "3d",
    "polar",
    "transforms",
    "units",
    "axes_grid1_toolkit",
    "axisartist_toolkit",
    "custom_class",
    "custom_projection",
}
SAFE_MODULES = {"numpy", "matplotlib", "mpl_toolkits"}
BLOCKED_MODULES = {
    "subprocess": "process spawning",
    "socket": "network",
    "urllib": "network",
    "requests": "network",
    "http": "network",
    "ftplib": "network",
    "smtplib": "network",
    "shutil": "filesystem manipulation",
    "ctypes": "foreign code",
    "multiprocessing": "process spawning",
    "threading": "threads",
    "asyncio": "event loop",
    "tkinter": "GUI toolkit",
    "wx": "GUI toolkit",
    "gi": "GUI toolkit",
    "PyQt5": "GUI toolkit",
    "PyQt6": "GUI toolkit",
    "PySide2": "GUI toolkit",
    "PySide6": "GUI toolkit",
    "IPython": "interactive shell",
    "os": "operating-system access",
    "matplotlib.backends": "backend-specific API",
    "matplotlib.backend_bases": "backend-specific API",
    "matplotlib.backend_tools": "backend-specific API",
}
BLOCKED_CALLS = {
    "exec": "dynamic code execution",
    "eval": "dynamic code execution",
    "__import__": "dynamic import",
    "switch_backend": "backend switching",
    "system": "shell access",
    "popen": "shell access",
    "open": "direct file access",
    "urlopen": "network",
}


def page_key(page_id: str) -> str:
    """'lines_bars_and_markers/simple_plot.html' -> 'lines_bars_and_markers/simple_plot'."""
    if not page_id.endswith(".html") or page_id.count("/") != 1:
        raise ValueError(f"unexpected gallery page id: {page_id!r}")
    return page_id[: -len(".html")]


def source_path(key: str) -> str:
    return f"galleries/examples/{key}.py"


def source_url(key: str) -> str:
    return f"{RAW_ROOT}/{source_path(key)}"


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ""


class _StripStrings(ast.NodeTransformer):
    """Drop bare string statements (docstrings); comments vanish in unparse."""

    def visit_Expr(self, node: ast.Expr) -> ast.AST | None:
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return None
        return node


def audit_source(source: bytes) -> dict[str, Any]:
    """Static, non-executing audit of one example's source bytes."""
    tree = ast.parse(source)
    imports: set[str] = set()
    calls: set[str] = set()
    tags: set[str] = set()
    blocked: set[str] = set()
    figure_calls = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
            imports.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            attr = name.rsplit(".", 1)[-1] if name else ""
            if attr:
                calls.add(attr)
            if name in {"plt.figure", "plt.subplots", "plt.subplot_mosaic"}:
                figure_calls += 1
            if attr in {"use", "switch_backend"} and name.startswith(("matplotlib", "mpl", "plt")):
                if name.endswith("style.use"):
                    tags.add("style_sheet")
                else:
                    blocked.add(f"{name}: backend selection")
            if name in BLOCKED_CALLS or (attr in {"system", "popen", "urlopen"}):
                blocked.add(f"{name}: {BLOCKED_CALLS.get(attr, BLOCKED_CALLS.get(name))}")
            for kw in node.keywords:
                if kw.arg == "projection" and isinstance(kw.value, ast.Constant):
                    tags.add(
                        "3d"
                        if kw.value.value == "3d"
                        else "polar"
                        if kw.value.value == "polar"
                        else "custom_projection"
                    )
                if kw.arg == "polar" and isinstance(kw.value, ast.Constant) and kw.value.value:
                    tags.add("polar")
                if kw.arg == "layout":
                    tags.add("layout_engine")
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "projection":
                    value = v.value if isinstance(v, ast.Constant) else None
                    tags.add({"3d": "3d", "polar": "polar"}.get(value, "custom_projection"))
        elif isinstance(node, ast.ClassDef):
            tags.add("custom_class")
        elif isinstance(node, ast.Subscript) and _dotted(node.value).endswith("rcParams"):
            tags.add("rc_params")
    for call in calls:
        if call in CALL_TAGS:
            tags.add(CALL_TAGS[call])
    for module in imports:
        for prefix, tag in IMPORT_TAGS.items():
            if module == prefix or module.startswith(prefix + "."):
                tags.add(tag)
        for prefix, reason in BLOCKED_MODULES.items():
            if module == prefix or module.startswith(prefix + "."):
                blocked.add(f"import {module}: {reason}")
    roots = {m.split(".")[0] for m in imports}
    third_party = sorted(
        r for r in roots if r not in SAFE_MODULES and r not in sys.stdlib_module_names
    )
    code = ast.unparse(_StripStrings().visit(ast.parse(source)))
    code_lines = sum(1 for line in code.splitlines() if line.strip())
    return {
        "imports": sorted(imports),
        "dependencies": third_party,
        "required_features": sorted(tags),
        "estimated_figures": max(figure_calls, 1),
        "code_lines": code_lines,
        "execution_blocked": sorted(blocked),
    }


def tier_from_audit(category: str, audit: dict[str, Any]) -> int:
    tags = set(audit["required_features"])
    if category in TIER3_CATEGORIES or tags & TIER3_TAGS:
        return 3
    if tags <= BASIC_TAGS and audit["estimated_figures"] == 1 and audit["code_lines"] <= 40:
        return 1
    return 2


def provisional_tags(key: str) -> list[str]:
    category, name = key.split("/")
    tags = set(CATEGORY_TAGS.get(category, []))
    for needle, tag in NAME_TAGS.items():
        if needle in name.lower():
            tags.add(tag)
    return sorted(tags)


def eligibility(key: str) -> tuple[bool, str | None]:
    category = key.split("/")[0]
    if category in OUT_OF_SCOPE_CATEGORIES:
        return False, f"out of scope: {OUT_OF_SCOPE_CATEGORIES[category]}"
    if key in NOT_PLOTTING_PAGES:
        return False, f"not plotting: {NOT_PLOTTING_PAGES[key]}"
    return True, None


def fetch(url: str, timeout: float = 30.0) -> bytes:
    if not url.startswith(RAW_ROOT + "/"):
        raise ValueError(f"refusing to fetch outside the pinned revision: {url}")
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
        return bytes(response.read())


# Recorded pilot selection rules, applied mechanically to audited sources.
PILOT_CRITERIA = [
    "page category is in the declared screening pool",
    "page is plotting-eligible and static 2D (complexity tier 1: only basic 2D tags, "
    "one estimated figure, <= 40 code lines excluding docstrings/text blocks)",
    "source imports only numpy and matplotlib/matplotlib.pyplot (no other matplotlib "
    "submodules, stdlib or third-party modules)",
    "no execution-blocked construct (backend selection, network/process/file access)",
    "ranked by ascending code_lines, ties broken by page id; first 10 selected",
    "native support/pass status is NOT a criterion",
]
PILOT_SIZE = 10
PILOT_IMPORTS = {"numpy", "matplotlib", "matplotlib.pyplot"}


def select_pilot(examples: list[dict[str, Any]]) -> list[str]:
    pool = [
        e
        for e in examples
        if e["category"] in SCREENING_CATEGORIES
        and e["eligible"]
        and e.get("audit") is not None
        and e["complexity_tier"] == 1
        and set(e["audit"]["imports"]) <= PILOT_IMPORTS
        and not e["audit"]["execution_blocked"]
        and not e["dependencies"]
    ]
    pool.sort(key=lambda e: (e["audit"]["code_lines"], e["id"]))
    return [e["id"] for e in pool[:PILOT_SIZE]]


def build_corpus(pages_path: Path, corpus_root: Path, *, offline: bool = False) -> dict[str, Any]:
    """Write corpus.json plus retained screening source bytes under ``corpus_root``."""
    pages_bytes = pages_path.read_bytes()
    inventory = json.loads(pages_bytes)
    if inventory["count"] != len(inventory["pages"]):
        raise ValueError("upstream inventory count mismatch")
    corpus_root.mkdir(parents=True, exist_ok=True)
    license_file = corpus_root / "LICENSE-matplotlib.txt"
    if not license_file.exists():
        if offline:
            raise FileNotFoundError(license_file)
        license_file.write_bytes(fetch(f"{RAW_ROOT}/{LICENSE_PATH}"))
    examples = []
    for page in sorted(inventory["pages"], key=lambda p: p["id"]):
        key = page_key(page["id"])
        category = key.split("/")[0]
        if category != page["category"]:
            raise ValueError(f"category mismatch for {page['id']}")
        eligible, reason = eligibility(key)
        entry: dict[str, Any] = {
            "id": key,
            "category": category,
            "page_url": page["url"],
            "source_url": source_url(key),
            "source_sha256": None,
            "source_file": None,
            "eligible": eligible,
            "exclusion_reason": reason,
            "complexity_tier": 3
            if category in TIER3_CATEGORIES
            else (1 if category in TIER1_CATEGORIES else 2),
            "required_features": provisional_tags(key),
            "dependencies": [],
            "tags_basis": "provisional_category_and_name",
            "audit": None,
        }
        if category in SCREENING_CATEGORIES:
            relative = f"sources/{key}.py"
            target = contained(corpus_root, relative)
            if target.exists():
                data = target.read_bytes()
            elif offline:
                raise FileNotFoundError(target)
            else:
                data = fetch(entry["source_url"])
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            audit = audit_source(data)
            entry.update(
                source_sha256=sha256_bytes(data),
                source_file=relative,
                complexity_tier=tier_from_audit(category, audit),
                required_features=audit["required_features"],
                dependencies=audit["dependencies"],
                tags_basis="source_audit",
                audit=audit,
            )
        examples.append(entry)
    pilot = select_pilot(examples)
    corpus = {
        "schema": CORPUS_SCHEMA,
        "matplotlib_version": MATPLOTLIB_VERSION,
        "source_revision": SOURCE_REVISION,
        "source_tag": MATPLOTLIB_TAG,
        "source_repository": "https://github.com/matplotlib/matplotlib",
        "license": {
            "file": license_file.name,
            "sha256": sha256_bytes(license_file.read_bytes()),
            "note": LICENSE_NOTE,
        },
        "inventory": {
            "index_url": inventory["index"],
            "pages": len(examples),
            "sha256": hashlib.sha256(pages_bytes).hexdigest(),
        },
        "screening_categories": list(SCREENING_CATEGORIES),
        "pilot": {"criteria": PILOT_CRITERIA, "examples": pilot},
        "examples": examples,
    }
    corpus["corpus_digest"] = canonical_digest(
        {k: corpus[k] for k in ("matplotlib_version", "source_revision", "examples", "pilot")}
    )
    (corpus_root / "corpus.json").write_text(json.dumps(corpus, indent=1, sort_keys=True) + "\n")
    return corpus


FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"
FIXTURES = {
    "harness_fixtures/multi_figure": {
        "file": "multi_figure.py",
        "expected_figures": 4,
        "expected_boundaries": ["show", "show", "closed_by_script", "end"],
    },
}


def build_fixture_corpus(root: Path, revision: str) -> dict[str, Any]:
    """A separate corpus of harness fixtures; never mixed into upstream coverage."""
    root.mkdir(parents=True, exist_ok=True)
    examples = []
    for key, info in sorted(FIXTURES.items()):
        data = (FIXTURE_DIR / info["file"]).read_bytes()
        relative = f"sources/{key}.py"
        target = contained(root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        examples.append(
            {
                "id": key,
                "category": key.split("/")[0],
                "kind": "harness_fixture",
                "source_url": f"vispy2:tools/upstream_gallery/fixtures/{info['file']}",
                "source_sha256": sha256_bytes(data),
                "source_file": relative,
                "eligible": True,
                "exclusion_reason": None,
                "complexity_tier": 1,
                "required_features": ["multi_figure", "show_boundaries"],
                "dependencies": [],
                "expected_figures": info["expected_figures"],
                "expected_boundaries": info["expected_boundaries"],
                "audit": audit_source(data),
            }
        )
    corpus = {
        "schema": CORPUS_SCHEMA,
        "kind": "harness_fixtures",
        "matplotlib_version": MATPLOTLIB_VERSION,
        "source_revision": revision,
        "examples": examples,
    }
    corpus["corpus_digest"] = canonical_digest(
        {k: corpus[k] for k in ("matplotlib_version", "source_revision", "examples")}
    )
    (root / "corpus.json").write_text(json.dumps(corpus, indent=1, sort_keys=True) + "\n")
    return corpus
