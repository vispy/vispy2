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

The bridge accepts up to 31 nonoverlapping data panels on a common grid, subject to resource limits. Supported layouts include complete regular grids, GridSpec slices and `subplot_mosaic` spans (each panel is a union of whole cells; empty cells stay blank), with multiple opaque solid/step lines (optionally with markers), disc/square/diamond/thin diamond/triangle scatters and opaque rectangles (bars and bar-type histograms as DATA triangle lists, with optional opaque mitred edges painted after each fill), unfilled step outlines (`hist(histtype="step")`, `stairs`), opaque filled stairs and `stepfilled` histograms as exact bin rectangles, flat rectilinear `pcolormesh` cells with resolved colours, [solid area fills](matplotlib-gallery.md#bands-and-stacked-areas) including translucent `fill_between`, `fill_betweenx` and `stackplot` bands, unlabelled solid line contours (`contour` and `tricontour`), flat and Gouraud `tripcolor` triangles, [colorbars bound to GSP colour scales](matplotlib-gallery.md#colorbars-and-colour-scales) for opaque triangle and flat quad meshes, disc scatters, segments and scalar images, solid opaque line collections (one path subpath per segment), and nearest/none-sampled images (the default `interpolation="auto"` is accepted only where Matplotlib itself resolves it to nearest, i.e. both sides upsampled by more than 3x or exactly 1x/2x on the drawn figure; Hanning-resolved images are refused) (alone, or fully opaque together with other opaque artists in painter order). It supports linear and inverted limits, native automatic linear ticks or supported explicit ticks/labels, per-axis grid visibility, axis and spine visibility, axis labels and panel titles. Data coordinates, marker diameters, image extent and origin are retained. Scalar images are imported as resolved RGBA pixels unless a supported colorbar links them to a GSP colour scale; later color-limit changes require an explicit new import.

Filled `contourf` and `tricontourf` without colorbars support opaque, non-antialiased interval fills. The bridge tessellates Matplotlib's resolved compound paths with the nonzero winding rule, preserving disconnected regions, holes, masks, reversed origin and extension colors. Interval boundaries, representative values and empty levels stay in the detached snapshot. Native visuals carry resolved interval RGBA with no live color scale. Each interval supports up to 2,048 ring vertices. Antialiased fills, hatching, visible edges, transparency and topology that cannot be verified after float32 allocation remain explicit refusals. Discrete contour colorbars still require explicit boundary/value and spacing semantics.

Nearest and `none` images accept a finite two-dimensional `alpha` array matching the image rows and columns. Use float32 or float64 values in [0, 1]. Each image retains its own source grid, extent, origin and painter order. The bridge folds opacity into straight RGBA texels at import. It preserves scalar masks through the colormap's bad colour. Masked RGB(A), colorbar-linked array alpha and translucent bilinear or Hanning sampling remain unsupported.

For scalar images at the data stage, Matplotlib applies opacity to the colormap's byte alpha. At the RGBA stage, including RGB(A) input, Matplotlib 3.11 multiplies any existing alpha before byte conversion. Matplotlib 3.10 replaces the channel in the source RGB dtype, so uint8 RGB(A) receives alpha bytes of only 0 or 1. The bridge follows the installed version, including this difference.

Layouts may use up to 32 tracks in either dimension and 16 aligned grids. For more than nine panels the compiler also estimates the number of visuals required for data and decorations. A layout exceeding 256 estimated visuals is refused. Passing this check does not guarantee that the backend can allocate every artist.

A complete rectangular GridSpec of centered plots with identical `set_box_aspect` values and automatic data aspect can share X down columns, Y across rows, or both. Each dimension can link all panels or use complete column groups for X and row groups for Y. For example, a 2×3 grid supports both `sharex=True, sharey=True` and `sharex="col", sharey="row"`. Sharing X requires at least two rows and sharing Y requires at least two columns. All rows must have equal weights and all columns must have equal weights. The host must advertise `layout.aligned_reserves.v1`.

The grid pools guide bands before distributing the remaining space. Each plot then fits the same centered box, so X edges align within columns and Y edges align within rows even with asymmetric labels or after resizing. Very small windows can compress guide bands and clip labels. Fixed data aspects, mixed box ratios, unequal tracks, spans, missing cells and partial link groups remain unsupported for shared boxes.

Nested GridSpecs (`GridSpecFromSubplotSpec` or `SubplotSpec.subgridspec`) keep their structure instead of being merged into one grid. Each GridSpec that holds axes of its own becomes a separate aligned grid, and a nested group is laid out inside its parent cell, with the cells split halfway across the source gaps. Inside a group, plots in one row share their top and bottom edges, plots in one column share their left and right edges, and tracks keep the GridSpec's width and height ratios. Each group sizes its own guide bands, so plot edges in sibling groups may not line up exactly.

For 2D axes and colorbars, stock `loc` values set the physical label position. For example, `ax.set_ylabel("Height", loc="top")` puts the label at the top even if the Y scale is inverted. Horizontal labels accept `left`, `center` and `right`. Vertical labels accept `bottom`, `center` and `top`. The chosen side is independent of this position. Custom label coordinates and mismatched alignments are unsupported.

Fixed numeric ticks can use stock percent and engineering formatters when the labels need no separate offset. For fixed calendar ticks the bridge preserves Matplotlib epoch days and the formatter's strings. The `native-fixed-date-ticks` diagnostic identifies this adaptation. Panning keeps the original fixed positions. Automatic calendar locators, date offsets and custom conversion callbacks remain unsupported.

Axis guides support:
- `axis("off")`, which hides both axes with their spines, ticks, labels and grid; the panel title stays;
- `ax.xaxis.set_visible(False)` and `ax.yaxis.set_visible(False)` on ordinary Cartesian plots, separately or together. Each hidden axis loses its ticks, labels and grid. Its spine remains visible if the frame and that spine are visible. The title and view ranges stay unchanged.
- hidden bottom/left spines;
- an X-only or Y-only grid;
- an axis without major ticks (`set_xticks([])` or `NullLocator`). It keeps its spine and axis label and draws no ticks, tick labels or grid lines.

Independently hiding an axis on a static function scale remains unsupported.

Hidden or partially hidden tick labels/marks are rejected as well. Ticks on the top or right side are covered in [twin and secondary axes](#twin-and-secondary-axes).

The source axes bounds describe inner plots, while GSP placements allocate outer panels including guides. This slice deliberately uses deterministic native panel allocation and guide reserves. Native fonts, colors, spines, tick placement, formatting and layout are adaptations, rather than a promise of Matplotlib pixel parity. The existing native translucent-grid composition issue remains an engine review item; the importer does not conceal it by changing grid opacity.

Unsupported semantics raise `SemanticImportError`. There is no implicit raster or hybrid fallback. Marked lines, transparent lines, 3D, unsupported transforms/scales, custom drawing/formatting, unsupported artist composition, overlaps and linked-axis groups are outside this first slice. The hybrid bridge and pyplot backend have been removed; use the [native backend](matplotlib-native.md) for ordinary pyplot scripts.

Native title rendering follows the selected backend's capabilities. The native acceptance
uses an exact RC4 development runtime; published Datoviz RC3 has no retained title API.
Backend capability diagnostics still apply to the emitted scene.

After import, source mutations have no effect on the detached scene. This first milestone exposes no live source-update controller. Compile a new scene explicitly for changed authored content. Ordinary GSP update
APIs may also update the emitted visuals where the selected session advertises
that capability; they do not reconnect the source artists. Use a separate session for each compiled figure in this slice. The caller owns the
session and its lifetime.

## Twin and secondary axes

Twin axes, secondary axes and top/right axis sides follow ARCH-AXES-2 and the GSP `axes2` records:

- **`twinx()`/`twiny()`.** The twin becomes an `AxisDomain` on its host's `View2D`, so the pair is one panel. The twin's artists bind to the domain through their attachment (`x_domain_id`/`y_domain_id`). Their positions, and DATA text, stay in the twin's own units and are never remapped onto the host range. The domain keeps the twin's limits and scale (log included), and its guide sits on the right or top.
- **Draw order.** Axes zorder (including `delta_zorder`), then axes insertion, then artist order. Only the bottom-most axes of a twin group contributes its background patch, as in Matplotlib.
- **`tick_right()`, `tick_top()`, `set_label_position()`.** These set the primary guide's side. Ticks on both sides, or a label on the other side from its ticks, are refused.
- **`secondary_xaxis`/`secondary_yaxis` on `"top"`/`"bottom"`/`"left"`/`"right"`.** These are imported only when `(forward, inverse)` is recognised as a registry chain. Recognition samples 257 points over the parent's visible range, widened four times, in the parent's scaled space. It tries, in order:
  1. affine;
  2. reciprocal;
  3. `log10` then affine;
  4. affine then `exp10`;
  5. affine, reciprocal, affine.

  A candidate is accepted within 1e-9 for both the forward and the inverse, and must be strictly monotone on each defined interval of the visible range. A view crossing a reciprocal pole is therefore kept, and the guide shows its valid parts. The chosen chain is recorded as `mpl.axes.secondary.converter.recognised`. Anything else (`np.interp`, polynomials) becomes [static secondary ticks](#static-transform-fallback-x5).
- **A secondary axis over a log parent** (GSP-SCENE-054). It is imported when the converted range is finite and positive and the secondary keeps Matplotlib's automatic base-10 `LogLocator` and `LogFormatterSciNotation`. GSP then ticks the decades of the converted range, as Matplotlib does. GSP converter guides have no minor ticks, so call `minorticks_off()` on the secondary axis.

Planned refusals, each with its code in the `SemanticImportError` message:

| Source | Code |
|---|---|
| Three or more axes on one dimension, or a twin plus a secondary axis | `mpl.axes.twin.count.unsupported` |
| Two axes on one side | `mpl.axes.side.duplicate.unsupported` |
| Ticks on both sides, or the label on the other side | `mpl.axes.side.mixed.unsupported` |
| Numeric or transform secondary location | `mpl.axes.secondary.location.unsupported` |
| Secondary axis over a symlog, logit or other nonlinear parent, or over a log parent whose converted range is not finite and positive | `mpl.axes.secondary.parent_scale.unsupported` |
| Secondary axis on a twin | `mpl.axes.secondary.parent.unsupported` |
| Offset spines | `mpl.axes.spine.offset.unsupported` |
| `axes_grid1`/`axisartist` host and parasite axes | `mpl.axes.parasite.unsupported` |
| Twin shared with a third axes | `mpl.axes.twin.link.unsupported` |
| Twin on an equal-aspect host | `mpl.axes.twin.aspect.unsupported` |
| Twin with its own anchor, drawn in a different box from its host | `mpl.axes.twin.position.unsupported` |
| Secondary ticks that are neither automatic linear nor fixed, or not the automatic base-10 decades over a log parent | `mpl.axes.secondary.ticks.unsupported` |
| A visible patch on an upper twin; a title, colorbar or shared axis drawn by a twin | `mpl.axes.twin.patch.unsupported`, `mpl.axes.twin.decoration.unsupported` |
| Grid lines or minor ticks on a twin or secondary axis (call `minorticks_off()` on a log twin or on a secondary over a log parent) | `mpl.axes.extra_guide.grid.unsupported`, `mpl.axes.extra_guide.minor.unsupported` |

Twin data painted above axes text in the group is refused, as for single axes. GSP axis styles have no tick-label or axis-label colour, so coloured labels (as in the `two_scales` gallery example) stay refused by the existing style rule.

## Static transform fallback (X5)

Some transforms are outside the named registry (ARCH-XFORM-1 section F, stage X5, F-21). For these, Matplotlib evaluates the transform once, at import. The panel then shows Matplotlib's projected plane as an ordinary linear `View2D`. This applies to:

- `FuncScale` axes (`set_xscale("function", ...)`, `"functionlog"`) on stock rectilinear axes.
- Registered projections other than polar, such as the stock `hammer`/`aitoff`/`mollweide`/`lambert` and custom ones from `register_projection`.
- Cartopy `GeoAxes`, recognised only when Cartopy is already imported.
- `axisartist` axes with a `GridHelperCurveLinear`.
- Secondary axes whose functions are not a registry chain.

Polar is not a static case. It has its own named registry entry; see [Polar axes](#polar-axes-p7).

| Aspect | Behaviour |
|---|---|
| Geometry | Each artist path goes through Matplotlib's own `transData.transform_path_non_affine()` in float64, including its curve interpolation (Hammer lines arrive as Matplotlib's interpolated curves). The remaining affine part maps the projected plane onto the plot box, so geometry matches Matplotlib at import. Source artists, data and item ids (`mpl:artist:<axes>:<child>`, one item per source row) are unchanged. |
| Families | Lines (with markers), segments, contour lines, scatter markers and DATA text. Bars and rectangles are included on function scales, where the axes stay separable and a rectangle stays a rectangle. Other families are refused (`mpl.transform.static.family.unsupported`). |
| Ticks and grid | Function scales keep native axis guides with explicit ticks: Matplotlib's drawn positions, projected, with its labels and grid flags. Projections and curvilinear helpers have curved guides. Their boundary, grid, ticks and tick labels are recorded from Matplotlib's own draw as ordinary DATA paths, triangle fills and text in the projected plane, in Matplotlib's paint order. `\mathdefault` number labels become the plain text Matplotlib draws (U+2212 minus). Nothing regenerates after import. |
| Layout | A panel with curved guides keeps Matplotlib's outer plot edges as GSP-VIEW-012 margins, because its recorded guides take no native band. |
| Navigation | Pan and zoom act on the projected plane, and only when `ax.can_pan()` and `ax.can_zoom()` allow them. No Python runs during a gesture. |
| Read-out | Source coordinates under the cursor need Matplotlib's inverse, so `canvas.source_readout(panel, view_xy)` reports `InverseStatus.UNSUPPORTED` with no coordinates. Picking still returns the exact source row. |
| Labelling | `CompiledFigure.adaptations` holds one `transform.producer_static.v1` record per static panel, with the transform name (`y:scale:function`, `projection:hammer`, `axisartist:curvilinear`, `secondary:function`). The same message is in the report. A figure with such a record is never counted as live native support. |

**Static secondary ticks (F-21).** A secondary axis with unrecognised functions keeps Matplotlib's drawn ticks. Each tick position goes through the secondary's own data transform and back through the parent's inverse into parent coordinates, and each tick keeps Matplotlib's label. GSP e92 has no converter-free extra guide, so the explicit positions use the identity converter: a tick `t` sits at parent value `t`, and the source function is never evaluated again. The parent panel stays a live linear panel and reads out exactly. Minor ticks stay refused, as for every extra guide.

Refusals, each with its code in the `SemanticImportError` message:

| Source | Code |
|---|---|
| `logit`, `asinh` and other scales with no approved static path | the existing nonlinear-scale refusal, naming the scale |
| Affine part that rotates or shears the projected plane | `mpl.transform.static.affine.unsupported` |
| Artist families without exact projected geometry (images, meshes, general patches, outline edges, and rectangles on non-separable transforms) | `mpl.transform.static.family.unsupported` |
| Non-finite projected vertices, or projected coordinates beyond float32 precision | `mpl.transform.static.undefined.unsupported` |
| Geometry reaching past a non-rectangular axes boundary that clips it | `mpl.transform.static.clip.unsupported` |
| Recorded guide strokes past the plot box (outward or corner ticks), hatched or image guides, guides cut by a non-rectangular clip | `mpl.transform.static.guide.unsupported` |
| Shared axes or a box aspect on a static panel | the shared-axes and box-aspect messages, naming the static transform |

GSP-SCENE-026 grants the panel clip scope to DATA and AXES text. Recorded guide strokes therefore keep the plot clip. A stroke on the plot-box edge loses any width past the box, and the report says how many strokes are affected. Outward ticks are refused until GSP allows the panel clip scope for paths.

## Polar axes (P7)

A stock `PolarAxes` (`projection="polar"`) becomes a live projected `View2D` (`VIEW2D_PROJECTED`) with a GSP polar transform (`transform.polar.v1`) and one `PolarAxisGuide` (`guide.polar.v1`). Positions stay in DATA `(theta, r)` coordinates; the engine projects them. Nothing is evaluated through Matplotlib at import, and the figure records no `transform.producer_static.v1` adaptation.

| Aspect | Behaviour |
|---|---|
| Frame | Theta offset and direction, the angle limits (full circle or sector), radius limits, `r_origin` (an inner hole when the origin sits below `rmin`) and the radius scale (linear, log, symlog) map to the view and its projection. The view keeps Matplotlib's equal aspect, box adjustment and anchor. |
| Geometry | Source arrays are passed unchanged and keep their paint order. Radii below the origin are hidden and break lines, as in Matplotlib. A path whose source sets `_interpolation_steps > 1` (bars, and lines that ask for it) attaches `Interpolation.DATA` so it follows arcs. Other paths use `CHORD`, the straight segments Matplotlib draws. Bar fills are split into angle steps of at most 0.25 degrees, because the reference adapter follows the projection only for paths and segments. Each polar bar is its own visual, so translucent bars keep their order. |
| Families | Lines (with markers), scatter markers, bars and rectangles, plain DATA text and legends. Artists keep Matplotlib's default clip to the polar patch. |
| Guide | Automatic angle ticks, automatic linear, log or symlog radius ticks, fixed ticks with their formatter labels, the radius label angle, grid visibility, and grid, spine and tick-label size styles. GSP picks its own automatic tick steps, which can differ from Matplotlib's. |
| Grid order | The polar grid is drawn below the data. Where Matplotlib puts a visible grid above data, the importer reports `native-polar-grid-order`. The polar grid setter is outside the current GRID-ORDER-1 build scope. |
| Navigation | GSP v1 refuses live navigation and retained range updates on projected views, so the panel is static after it is drawn (`native-polar-view`). A changed view or guide record can be rendered again; retained point updates work. |

Refusals, each with its code in the `SemanticImportError` message:

| Source | Code |
|---|---|
| A polar face colour that differs from the figure face | `mpl.polar.face.unsupported` |
| Reversed radius (`set_rlim(2, 0)`, negative `rsign`) | `mpl.polar.r.reversed.unsupported` |
| A non-linear angle scale | `mpl.polar.theta.scale.unsupported` |
| Radius scales other than linear, log and symlog | `mpl.polar.r.scale.unsupported` |
| Non-finite or empty limits, an origin above `rmin`, a non-positive log origin, an angle span over a full turn | `mpl.polar.limits.unsupported` |
| Twin, inset or secondary axes on a polar axes | `mpl.polar.twin.unsupported` |
| Shared axes involving a polar axes | `mpl.polar.shared.unsupported` |
| Polar subclasses and other artist families (fills, images, error bars, general patches, bars below the origin) | `mpl.polar.family.unsupported` |
| Tick marks, math, rotated or coloured tick labels, split grid styles, round grid caps, dashed spines, hidden labels with visible ticks, offset formatters | `mpl.polar.guide.unsupported` |
| Unclipped artists, a clip other than the polar patch, text outside the drawn region | `mpl.polar.clip.unsupported` |
| Axis labels on a polar axes | named in the message |

`axisartist` polar helpers stay refused as parasite axes (`mpl.axes.parasite.unsupported`).

## Text outside the plot

For unclipped `ax.text(..., transform=ax.transAxes)` and axes-fraction annotations,
the importer checks the entire Matplotlib text box, including offsets and all lines.
A box crossing the plot edge must fit inside the panel allocation. The attachment
then uses `ClipScope.PANEL`, as for DATA text. Text inside the plot keeps
`ClipScope.PLOT`. Clipped text crossing the plot edge and text crossing the panel
edge are refused.

`CoordinateSpace.AXES` keeps the anchor relative to the current plot rectangle
through navigation and resize. Line offsets stay in display pixels. Labels may
overlap guides. They reserve no extra space and cannot paint beyond the panel.
The fit check uses the source size and font metrics. A smaller runtime panel or
different font metrics can bring glyphs up against the panel clip.

Native sessions must advertise `LayoutCapability.panel_clip_axes_text` for these
PANEL attachments. Missing or false support raises
`mpl.text.panel_clip_axes_text.capability.missing`. If falling back to an
unaligned grid would discard explicit plot margins, the importer refuses with
`mpl.text.panel_clip_axes_text.margins.unsupported`.

## Math text

Matplotlib mathtext follows PLAN-MATH-1 stage M5 and the GSP `TextMarkup` records. For each visible source `Text`, VisPy2 reads the original string with its `usetex` and `parse_math` flags exactly as Matplotlib 3.11 draws it: `Text._preprocess_math` applied to each line. It then sends the string Matplotlib draws, with its markup:

- Axis labels (including secondary axes), panel titles, `suptitle`, legend titles and entries, the colorbar label, axes `text`/`annotate`, and mplot3d axis labels and titles carry `MATHTEXT` when Matplotlib typesets them, that is, when a line has an even, positive count of unescaped `$` and `parse_math` is on. The string is sent **unchanged**. Mixed plain and math (`"time $t$ (s)"`) is one string.
- Otherwise the text is `PLAIN`, and Matplotlib draws it with every `\$` shown as `$`. VisPy2 sends a **detached display copy** with exactly that normalization (`str.replace(r"\$", "$")`): `r"Price \$5 $"` is sent as `"Price $5 $"`. The copy is never re-read as math, even when it then holds two dollars, so price text needs no formula engine. Odd dollar counts, escape-only strings and lines that each hold one dollar are all plain this way.
- `parse_math=False` sends the string verbatim, backslashes included, as Matplotlib draws it.
- Source artists and strings are never modified; only the semantic copy of a plain reading differs from the source string.
- Tick labels never take markup. They keep the plain path, including log decades (`10²`), get the same `\$` normalization (unless their `parse_math` is off), and other math tick labels stay refused.

Formulas are checked by the renderer, never by VisPy2. For a figure containing MATHTEXT, a session without `text.markup.mathtext.v1` is refused before drawing. Plain-only figures do not require this capability. Other refusals carry these codes:

| Source | Code |
|---|---|
| `usetex` | `mpl.text.usetex.unsupported` |
| Session without `text.markup.mathtext.v1` (old runtimes, the native formula gate off) | `mpl.text.mathtext.capability.missing` |
| Renderer refusal of one formula (deferred `\substack`, `\widehat`, `\widetilde`, `\widebar`; `matrix`, `cases`; unknown commands) | `mpl.text.mathtext.<construct>.unsupported`, with the GSP message, owner and byte offset |
| DATA formula on a log, symlog or twin panel, where the renderer cannot anchor it | `mpl.text.mathtext.data_anchor.unsupported` |
| Math on several lines (MC1): a math line in a multi-line string | `mpl.text.mathtext.multiline.unsupported` |
| `math_fontfamily`/`mathtext.fontset` other than `dejavusans`, or `mathtext.default` other than `normal` | `mpl.text.mathtext.fontset.unsupported`, `mpl.text.mathtext.default_style.unsupported` |
| Math colorbar tick labels | `mpl.text.mathtext.tick_label.unsupported` |

Formulas Matplotlib itself cannot parse fail in the source figure first. There is no dummy glyph, raster or Unicode substitute. A formula `suptitle` reserves at least Matplotlib's measured extent. VisPy2's own plotting API (`vispy2.Figure`) still sends plain strings.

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
