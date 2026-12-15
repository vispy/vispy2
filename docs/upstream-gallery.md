# Upstream Matplotlib gallery: original-script corpus and pilot

This page covers running the **unchanged** official Matplotlib gallery scripts
against the native candidate. It is separate from the
[curated gallery adaptations](matplotlib-gallery.md). Keep these four things apart:

| Kind | What it is |
| --- | --- |
| `original_unchanged` | The upstream script, run byte for byte. Only the backend selection and the declared capture harness differ. |
| styled native adaptation | Independently authored source in `examples/` (see the curated gallery). |
| edited demonstration | A modified upstream script. Not produced by this runner. |
| human verdict | Recorded only by the review UI, tied to an exact candidate and figure. |

`harness_fixture` runs (for example the multi-figure fixture) are authored in this
repository to test the harness. They do not count as upstream coverage. Their
figure rows carry `kind: harness_fixture`. `ready` refuses a run whose figure kinds
differ from the declared run kind.

## Pinned identity

- Matplotlib 3.11.2, tag `v3.11.2` at commit `d3ca9172e392048ec242b90e8423e88d1a3000b2`.
- Sources come from `raw.githubusercontent.com/matplotlib/matplotlib/<commit>/galleries/examples/<category>/<name>.py`.
  The fetcher refuses any URL outside that commit.
- Retained source bytes are stored with their SHA-256. The license text
  (`LICENSE/LICENSE` at the same commit) is retained beside them, with its hash.
- The inventory comes from all 507 pages of the official gallery index, recorded
  with the SHA-256 of the input page list.

## Eligibility and tags

Every page has an entry in `corpus.json`, following the
`vispy2.upstream-gallery-corpus.v1` schema.

- **Out of scope.** These are excluded with a recorded reason: the categories
  `animation`, `event_handling`, `user_interfaces` and `widgets`, plus 12 audited
  pages that produce no plotting output or only exercise a non-native writer
  backend. Examples: PDF/SVG writers, font printers, `units/basic_units` (a
  support module) and two animation loops in `mplot3d`.
- **Hard plotting pages stay eligible.** This includes 3D, axisartist,
  axes_grid1, units, TeX and xkcd. That leaves 416 eligible pages, before any
  execution.
- **`tags_basis`.**
  - `source_audit`: a static, non-executing AST audit of the source. It records
    imports, third-party dependencies, feature tags, the estimated figure count,
    code lines (without docstrings or comments) and execution-blocking constructs.
  - `provisional_category_and_name`: pages whose source has not been fetched yet.
- **Complexity tiers.**
  - 1: basic static 2D with one estimated figure and at most 40 code lines.
  - 2: other 2D.
  - 3: 3D, polar or custom projections, transforms, units, toolkits or custom classes.

This phase fetches sources only for the screening pool: `lines_bars_and_markers`,
`statistics`, `pie_and_polar_charts` and `pyplots`, 81 pages in all.

## Pilot selection (recorded in `corpus.json` under `pilot`)

The rules are applied mechanically. Native pass status is not a criterion.

1. The category is in the screening pool.
2. The page is eligible, static 2D and in tier 1.
3. The script imports only `numpy` and `matplotlib`/`matplotlib.pyplot`.
4. The script contains no construct that blocks execution.
5. Pages are ranked by code lines ascending, ties broken by page id, and the
   first 10 are selected.

## Execution harness

`python -m tools.upstream_gallery run` runs each example twice, each time in a new
child process under its own temporary directory:

- **Agg reference.** Each captured figure is saved with `savefig`.
- **Native candidate.** The backend is set with `vispy2.use_matplotlib_backend()`.
  Each figure is read back with `FigureCanvasNative.capture_png_bytes()`, which
  returns a completed offscreen frame from the `gsp_datoviz` session. This is
  recorded as `capture_method: gsp_session_capture` together with the session type.
  A CPU `savefig`/`print_figure` result is never recorded as native.
  `validate_run` rejects any native pass or verification that lacks this method.

The harness differs from `python example.py` in the following ways only:

- **Backend.** It is selected before the script runs.
- **`pyplot.show()` boundary.** This emulates a blocking show: every open figure is
  captured, then closed as if its window had been dismissed.
- **End and close boundaries.** Figures still open at the end are captured at
  `end`. A figure the script closes itself is captured just before destruction
  (`closed_by_script`).
- **Execution context.** The script runs in a fresh `__main__` namespace with
  `PYTHONHASHSEED=0`. An audit hook refuses process spawning, sockets, URL
  requests, and writes or removals outside the temporary directories.
- **Interpreter isolation.** The child runs `python -I`. The environment is
  scrubbed: no `PYTHONPATH`, preload or library overrides, no proxies. `DISPLAY` is
  removed, so batch runs cannot open windows.
- **Bounded run time.** A timeout kills the child's whole process group, and the
  temporary directory is always removed.

Figures are identified by creation order (`<example>#figNN`). The harness keeps a
reference to every figure, so a freed figure's `id()` cannot be reused for a later
one. The child counts registered figure managers. If that count differs from the
number of captures, the run records an `accounting_error`. Every registered figure
still gets a row, with status `failed` and a "not produced" diagnostic.

### Status classification (per backend, per figure)

| Status | Meaning |
| --- | --- |
| `passed` | The script completed, the figure was captured, and the PNG is valid and not blank. For native, this also means verified session readback. |
| `unsupported` | The native importer refused the figure (`SemanticImportError`, `NotImplementedError` or another VisPy2 error). The reference screenshot and the diagnostic are kept. |
| `dependency_missing` | A third-party module could not be imported. This is never a pass. |
| `failed` | Any other error: a timeout, a sandbox refusal, a blank frame, or a figure missing on one backend. If the script stopped early, captured figures remain only as partial evidence. |
| `not_run` | Source drift (`source_changed: true`), a static block, or a backend that was not selected. |

Each row also includes the following fields. They are informative, not gates:

- `expected_differences`: the native compile report, including the startup layout
  strategy and theme/tick adaptations.
- `semantic_differences`: axes, labels, limits, artist counts and legend entries,
  compared across the two backends.
- `comparison`: a coarse ink-map correlation.

Pixel-identical output is not required.

## Manifests and UI handoff

- `corpus.json` and `run.json` follow `interface.json` v1. They add optional
  fields: `kind`, `capture_method`, `boundary`, `image`, `screenshot_sha256`,
  `native_diagnostics`, `semantic_differences`, `comparison`, `examples`
  (per-backend summary), `tags_basis` and `audit`.
- `pilot-ready.json` lists every run with these fields:
  - its absolute `corpus_root` and `run_root`;
  - the manifest SHA-256 values;
  - the `candidate_id`;
  - status counts.
- A backend status of `passed` requires a screenshot.
- An interactive launch passes the frozen manifest's source hash to the child, so
  bytes that change after planning are refused. A figure id that appears in more
  than one run is refused.
- The candidate identity covers the installed package and native-library bytes
  plus the harness hash. The corpus identity is kept separately as `corpus_digest`.

## Interactive launches

`tools.upstream_gallery.launch.LaunchRegistry.load(pilot-ready.json)` resolves
`(example_id, figure_id, mode)` only through the frozen manifests:

- **Modes.** `reference` runs QtAgg, `native` runs the native backend, and `both`
  runs the two.
- **Checks before spawning.** The source bytes and the harness hash are verified
  again.
- **Native refusal.** A native launch is refused unless the figure's native status
  is `passed`.
- **Process control.** `start()` spawns a new session group, and `stop()` sends
  SIGTERM and then SIGKILL within a bounded time, then removes the temporary
  directory.
- **No client paths.** Commands, interpreters and paths never come from the client.
- **Whole script.** The unchanged script runs completely and shows all of its
  figures.

## Commands

```console
PY=<candidate venv>/bin/python
$PY -m tools.upstream_gallery corpus --pages upstream-pages.json --root OUT/corpus
$PY -m tools.upstream_gallery fixtures --root OUT/fixtures-corpus --revision REV
$PY -m tools.upstream_gallery run --corpus OUT/corpus --run-root OUT/runs/pilot \
    --python $PY --label LABEL --provenance env-provenance.json
$PY -m tools.upstream_gallery ready --output OUT/pilot-ready.json \
    --run original_unchanged OUT/corpus OUT/runs/pilot \
    --run harness_fixture OUT/fixtures-corpus OUT/runs/fixtures
$PY -m tools.upstream_gallery launch --ready OUT/pilot-ready.json \
    --example ID --figure 'ID#fig00' --mode reference --dry-run
```

Native runs take `/tmp/datoviz-rc4-gpu.lock` for each child process.
