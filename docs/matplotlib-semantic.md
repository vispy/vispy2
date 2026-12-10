# Detached semantic Matplotlib import

`compile_figure` is an experimental one-shot importer. It interprets a bounded Matplotlib figure and returns an ordinary detached GSP scene. After import, GSP owns views, guides, rendering and interaction. On the native Datoviz path, navigation and resize do not call Matplotlib, and the
source figure can be closed and collected.

```python
import gsp
from matplotlib.figure import Figure
from vispy2.mpl_bridge import compile_figure

source = Figure(figsize=(6, 4), dpi=100)
axes = source.subplots()
axes.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
axes.set(xlim=(-1, 3), ylim=(-1, 2), title="Measurements", xlabel="Time", ylabel="Signal")
compiled = compile_figure(source)
del axes, source

with gsp.open_session("datoviz") as session:
    session.display(compiled.scene)
    session.run()
```

Inspect `compiled.report` before interpreting the result as a faithful visual conversion. Its immutable `SemanticDiagnostic` records describe native theme, layout and automatic-tick adaptations. `compiled.scene` contains owned immutable data arrays and semantic views, axes and panel titles. It contains no Matplotlib artist references, source callbacks, figure raster layers or producer frame-preparation subscription. The importer may use Matplotlib while compiling; independence begins after successful compilation.

## Bounded contract

The bounded slice supports one to nine independent, nonoverlapping axes on a common grid: complete regular grids, GridSpec slices and `subplot_mosaic` spans (each panel is a union of whole cells; empty cells stay blank), with multiple opaque solid/step lines (optionally with markers), disc/square/diamond/triangle scatters and opaque rectangles (bars and bar-type histograms as DATA triangle lists, with optional opaque mitred edges painted after each fill), unfilled step outlines (`hist(histtype="step")`, `stairs`), opaque filled stairs and `stepfilled` histograms as exact bin rectangles, flat rectilinear `pcolormesh` cells with resolved colours, opaque monotone `fill_between`/`stackplot` bands, unlabelled solid line contours (`contour` and `tricontour`), flat `tripcolor` triangles with resolved colours, vertical colorbars bound to GSP colour scales for disc scatters and scalar images, solid opaque line collections (one path subpath per segment), and one nearest/none-sampled image per axis (the default `interpolation="auto"` is accepted only where Matplotlib itself resolves it to nearest, i.e. both sides upsampled by more than 3x or exactly 1x/2x on the drawn figure; Hanning-resolved images are refused) (alone, or fully opaque together with other opaque artists in painter order). It supports linear and inverted limits, native automatic linear ticks or supported explicit ticks/labels, per-axis grid visibility, axis and spine visibility, axis labels and panel titles. Data coordinates, marker diameters, image extent and origin are retained. Scalar images are imported as resolved RGBA pixels unless a supported colorbar links them to a GSP colour scale; later color-limit changes require an explicit new import.

Axis guides support:
- `axis("off")`, which hides both axes with their spines, ticks, labels and grid; the panel title stays;
- hidden bottom/left spines;
- an X-only or Y-only grid;
- an axis without major ticks (`set_xticks([])` or `NullLocator`), as long as it has no axis label. It keeps its spine and draws no ticks, tick labels or grid lines.

Two cases stay refused until the native engine requests in GSP's `docs/datoviz-rc4-requests.md` are resolved:
- a labelled axis without ticks, because the native axis would drop the label (R3);
- an independently hidden X or Y axis, because the remaining axis's end tick label would be clipped (R4).

Hidden or partially hidden tick labels/marks and top/right ticks are rejected as well.

The source axes bounds describe inner plots, while GSP placements allocate outer panels including guides. This slice deliberately uses deterministic native panel allocation and guide reserves. Native fonts, colors, spines, tick placement, formatting and layout are adaptations, rather than a promise of Matplotlib pixel parity. The existing native translucent-grid composition issue remains an engine review item; the importer does not conceal it by changing grid opacity.

Unsupported semantics raise `SemanticImportError`. There is no implicit raster or hybrid fallback. Marked lines, transparent lines, translucent or masked images mixed with other artists, 3D, unsupported transforms/scales, custom drawing/formatting, unsupported artist composition, overlaps and linked-axis groups are outside this first slice. The hybrid bridge and pyplot backend have been removed; use the [native backend](matplotlib-native.md) for ordinary pyplot scripts.

Native title rendering follows the selected backend's capabilities. The native acceptance
uses an exact RC4 development runtime; published Datoviz RC3 has no retained title API.
Backend capability diagnostics still apply to the emitted scene.

After import, source mutations have no effect on the detached scene. This first milestone exposes no live source-update controller. Compile a new scene explicitly for changed authored content. Ordinary GSP update
APIs may also update the emitted visuals where the selected session advertises
that capability; they do not reconnect the source artists. Use a separate session for each compiled figure in this slice. The caller owns the
session and its lifetime.

## Example and acceptance

Run `python examples/matplotlib_semantic.py` to compile the scatter/image example, release the source, and open the ordinary Datoviz session. The example prints all adaptations. `--output figure.png` renders a static artifact; it does not measure live presentation. `--backend matplotlib` selects GSP's Matplotlib renderer for comparison and therefore intentionally uses Matplotlib during rendering.

The acceptance tool `tools/check_mpl_semantic.py` checks the native path after source collection, with Matplotlib operations poisoned. Continuous input, actual window-content progress, final release, zoom, resize, close and unchanged data-upload counters are separate from static capture checks. Performance qualification must separate import, startup, resident-data navigation and actual data replacement. Passing the small slice does not establish a universal 100× or 1000× speedup.

## Initial performance qualification

On one Linux/NVIDIA host on 2026-12-08, a 1.2-second, 120 Hz XTest drag through
the two existing scatter/image examples produced these results:

| Measurement | Hybrid controller | Detached native scene |
| --- | --- | --- |
| Matplotlib draws during interaction | 270 | 0 |
| Producer frame preparations | 135 | 0 |
| Maximum matched motion-delivery age | 7.28–7.34 s | 18–34 ms |
| Window-content changes during motion, sampled at 30 Hz | 2 | 32–34 |

Delivery age measures injected motion reaching the Python navigation callback,
not input-to-photon latency. Window sampling measures observed progress, not
swapchain FPS. Source compilation took about 52–54 ms for these small figures.
The earlier QtAgg control also avoided the hybrid backlog; native performance
should be judged against that baseline as well as against the slow hybrid.

A separate one-million-point, 1024²-image workload measured median completed
navigation snapshots of 16.6 ms native versus 3.46 s Agg, and full point-data
replacement plus snapshot of 35.4 ms versus 3.48 s. These three-sample timings
include readback and PNG encoding, use retained native view updates, and compare
adapted native styling/layout with Agg rather than pixel-identical output.
They are approximately 208× and 98× results for this workload, not general
compatibility promises. Native import took 201 ms, and the first completed
native snapshot took 376 ms after import. A separate live 120 Hz drag with the
same data had a maximum matched delivery age of 25 ms and 33 sampled content
changes during motion.

Camera motion made no Python-facing visual/image data-upload calls. Full point
replacement deliberately uploaded the changed attributes; this is owned-copy
rendering, not a zero-copy transfer claim. Peak process RSS was approximately
514 MiB native versus 312 MiB Agg. Driver allocations and native copies remain
part of the memory cost. Qualification used the exact RC4 development native
library SHA256 `4a1b52445dc1680e479205cbe97b12034c1e0618bf12a35373f33c8b38691abc`.
The CI gate separately exercises the published RC3 runtime and records its
native hash in each trace; it asserts correctness and independence, not these
host-specific timing ratios.

## Next implementation

The [one-line native backend plan](matplotlib-native-plan.md) records the intended
pyplot facade, runtime contract, implementation commits and hybrid retirement path.
The semantic review case was accepted by the maintainer on 2026-12-08. The
[one-line native facade](matplotlib-native.md) is now implemented for the same
bounded profile; review its pyplot entry point separately.

## Solid line extension

Stock `Line2D` artists with solid strokes compile into ordinary `PathVisual`
values. Finite runs separated by NaN, infinity or masks become explicit subpaths;
widths convert from source points to reference pixels, and solid caps/joins are
preserved. Multiple lines, their markers and scatters use stable painter order; a line's
markers are drawn immediately after its stroke.
There is no raster fallback. Native styling remains an explicit adaptation.
See the [native backend contract](matplotlib-native.md#solid-lines-and-mixed-samples)
for authored updates and unsupported style/topology changes.

## Dashes

Dashed lines, segment collections, contours, patch and bar edges, step outlines, grid lines, spines and legend line handles import as GPU dashes: `PathVisual.dash` (`GSP-VIS-022`), `AxisGuideStyle.grid_dash`/`spine_dash` (`GSP-SCENE-028`) and `LegendHandle.dash`. The importer reads Matplotlib's resolved pattern and offset (already scaled by the line width when `lines.scale_dashes` is set, as Matplotlib draws it) and converts points to logical pixels with `dpi / 72`, like widths. Odd patterns repeat once, the pattern restarts at every subpath (NaN gaps included), dashed strokes use `dash_capstyle`/`dash_joinstyle`, closed rings start at their first vertex, a `gapcolor` becomes an inverse-pattern stroke painted first, and zero-length dashes are dropped because antialiased Agg paints nothing for them. Projecting grid and spine dash ends (the spine default) fold exactly into butt guide dashes. Patterns longer than 16 entries, transparent gap colours, gap-coloured legend handles, round guide dash ends, collections mixing visible and invisible dashes and dashed edges of unsupported artists are refused; no dash is ever drawn solid or split into segments on the CPU. The native backend needs a Datoviz with `dvz_path_set_dash`; older engines refuse dashed figures.
