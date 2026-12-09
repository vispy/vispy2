# Matplotlib gallery adaptations

This is the first expansion beyond the initial line/scatter/image examples. The native pyplot compiler now accepts solid step plots with pre, post and midpoint placement, plus complete regular grids of up to nine independent rectilinear axes. These use ordinary GSP paths and explicit panel allocations; no new protocol or Datoviz API is introduced. A second slice adds opaque bars and bar-type histograms as ordinary GSP triangle-list primitives.

The examples are independently authored adaptations of gallery themes, not copies of upstream scripts or claims that those scripts run unchanged. The same authoring function runs on the native backend and ordinary Matplotlib. Native themes, tick placement, fonts and plot reserves remain documented adaptations. There is no implicit raster fallback.

| Case | Upstream theme | Deliberate scope |
| --- | --- | --- |
| `steps` | [Step Demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/step_demo.html) | Three stacked panels; pre/post/mid corners. Sample markers use separate circular scatters. No legends or shared limits. |
| `gaps` | [Masked and NaN values](https://matplotlib.org/stable/gallery/lines_bars_and_markers/masked_demo.html) | Four panels compare full data, removed samples, masked samples and NaNs. Separate panels replace the upstream legend/line-style comparison. |
| `stacked` | [Creating subplots](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subplots_demo.html) | Three independent signal panels with native guides; no shared-axis links or figure-level title. |
| `grid` | [Creating subplots](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subplots_demo.html) | Four independently navigable panels, including inverted X. No spanning axes. |
| `images` | [Image interpolation examples](https://matplotlib.org/stable/gallery/images_contours_and_fields/interpolation_methods.html) | Four nearest-sampled images with different colormaps and alternating origins. This does not qualify the upstream collection of interpolation methods. |
| `scatter` | Gallery scatter styling | Four independently generated data sets with scalar colors and varied circular marker areas. No edges, transparency or legends. |
| `bars` | [Grouped bar chart](https://matplotlib.org/stable/gallery/lines_bars_and_markers/barchart.html), [Stacked bar chart](https://matplotlib.org/stable/gallery/lines_bars_and_markers/bar_stacked.html), [Horizontal bar chart](https://matplotlib.org/stable/gallery/lines_bars_and_markers/barh.html) | Grouped signed bars, explicit `bottom` stacking, `barh` with `left`, and edge-aligned negative width. No labels, legends, error bars, edges or hatching. |
| `histograms` | [Histograms](https://matplotlib.org/stable/gallery/statistics/hist.html) | Bar-type histograms: counts, density with explicit edges, horizontal orientation and stacked datasets. No `step`/`stepfilled` polygons, transparency or legends. |
| `errorbars` | [Errorbar limit selection](https://matplotlib.org/stable/gallery/statistics/errorbar_limits.html), [Different ways of specifying error bars](https://matplotlib.org/stable/gallery/statistics/errorbar_features.html) | Uncapped (`capsize=0`, the default) asymmetric X/Y errors with separate scatter markers or a plain connecting line. No caps, limit arrows, embedded markers or transparency. |
| `markers` | [Marker reference](https://matplotlib.org/stable/gallery/lines_bars_and_markers/marker_reference.html), [Scatter plots with different markers](https://matplotlib.org/stable/gallery/lines_bars_and_markers/scatter_with_legend.html) | Square, diamond and four triangle orientations, plus discs, with varied sizes. Scatter shapes set `linewidths=0` (deliberate difference: Matplotlib's default round-joined scatter edge would round the corners). No other shapes, edges, transparency or legends. |
| `line-markers` | [Marker reference](https://matplotlib.org/stable/gallery/lines_bars_and_markers/marker_reference.html), [Line plot styles](https://matplotlib.org/stable/gallery/lines_bars_and_markers/line_demo_dash_control.html) | `plot` format strings `o-`, `s-`, `D-` with the default face-coloured edge, marker-only triangles (`markeredgewidth=0`, deliberate difference) and NaN gaps that keep finite markers. No legends, `markevery`, partial fills or dashes. |
| `bar-outlines` | [Bar chart with labels](https://matplotlib.org/stable/gallery/lines_bars_and_markers/bar_label_demo.html), [Histograms](https://matplotlib.org/stable/gallery/statistics/hist.html) | Signed bars with black edges, unfilled `barh` with `left` offsets, a histogram with white bin edges and stacked bars whose edges follow their own fills. No labels, legends, hatching or transparency. |
| `step-histograms` | [Histogram types](https://matplotlib.org/stable/gallery/statistics/histogram_histtypes.html), [Stairs Demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/stairs_demo.html) | `hist(histtype="step")` single, overlaid and stacked/horizontal; `stairs` with NaN gaps, with and without a baseline, and horizontal orientation. No `stepfilled`, fills, legends or transparency. |
| `pcolormesh` | [pcolormesh](https://matplotlib.org/stable/gallery/images_contours_and_fields/pcolormesh_levels.html), [pcolormesh grids and shading](https://matplotlib.org/stable/gallery/images_contours_and_fields/pcolormesh_grids.html) | Uniform and nonuniform flat cells, a masked region and `shading="nearest"` on an inverted Y axis. No colorbars, Gouraud shading, curvilinear grids or edges. |
| `pcolormesh-norms` | [Colormap normalizations](https://matplotlib.org/stable/gallery/images_contours_and_fields/colormap_normalizations.html) | `LogNorm`, `TwoSlopeNorm`, `BoundaryNorm` and under/over/opaque-bad colours on linear axes; colours are Matplotlib's resolved RGBA. No colorbars. |
| `fill-between` | [Fill the area between two lines](https://matplotlib.org/stable/gallery/lines_bars_and_markers/fill_between_demo.html), [fill_betweenx](https://matplotlib.org/stable/gallery/lines_bars_and_markers/fill_betweenx_demo.html) | Crossing curves, `where=` with `interpolate=True`, a step fill with a NaN gap, and `fill_betweenx`. Opaque fills only; the upstream translucent and edge-stroked fills are deliberate differences. |
| `stackplot` | [Stackplots and streamgraphs](https://matplotlib.org/stable/gallery/lines_bars_and_markers/stackplot_demo.html) | Stacked layers with zero, symmetric and wiggle baselines, plus opaque overlapping bands in z-order. No legends or transparency. |
| `segments` | [hlines and vlines](https://matplotlib.org/stable/gallery/lines_bars_and_markers/vline_hline_demo.html), [Line collections](https://matplotlib.org/stable/gallery/shapes_and_collections/line_collection.html) | `hlines`/`vlines` with cycled colors and widths, a zero baseline, and a direct `LineCollection`. No dashes, color mapping or offsets. |

```sh
python examples/matplotlib_gallery.py --case steps
python examples/matplotlib_gallery.py --case steps --backend matplotlib
python examples/matplotlib_gallery.py --case images --output build/gallery/images-native.png
python examples/matplotlib_gallery.py --case images --backend matplotlib --output build/gallery/images-reference.png
```

The eighteen cases are also listed in the existing review catalog as `mpl-gallery-steps`, `mpl-gallery-gaps`, `mpl-gallery-stacked`, `mpl-gallery-grid`, `mpl-gallery-images`, `mpl-gallery-scatter`, `mpl-gallery-bars`, `mpl-gallery-histograms`, `mpl-gallery-errorbars`, `mpl-gallery-segments`, `mpl-gallery-markers`, `mpl-gallery-line-markers`, `mpl-gallery-bar-outlines`, `mpl-gallery-step-histograms`, `mpl-gallery-pcolormesh`, `mpl-gallery-pcolormesh-norms`, `mpl-gallery-fill-between` and `mpl-gallery-stackplot`. No attended review is launched automatically. Compiler tests cover all eighteen, step corner positions and gaps, grid coverage and rejection of ambiguous layouts. Retained authored updates keep the existing topology restriction: changing expanded vertex count or gap partition requires recreating the figure.

### Error bars and line segments

Each stock, visible `LineCollection` in data coordinates (from `errorbar`, `hlines`, `vlines` or `add_collection`) becomes one GSP `PathVisual` with one open subpath per segment. Endpoints are copied exactly, so asymmetric lower/upper errors and signed extents are preserved, and segments are never joined. Matplotlib's cycling of shorter color and width sequences is applied per segment; widths are always stored per segment so retained width edits keep the same storage. Collections without an explicit style use Matplotlib's renderer defaults: butt caps and round joins. Painter order with other artists follows the source z-order.

Explicit refusals: error-bar caps (`capsize > 0` creates pixel-sized `_`/`|` markers; there is no screen-space cap contract, and caps are not converted into data-space lengths), dashed or transparent segments, color-mapped collections, offsets, non-data transforms, filled collections, curves or closed paths, and masked/nonfinite vertices (Matplotlib's `get_segments()` would drop these silently).

Segment endpoints, colors and widths update in place through the existing retained path transaction when the segment count and vertex counts stay the same; adding or removing segments is rejected before native mutation.

### Bars and histograms

Each stock, visible, unrotated, filled, opaque `Rectangle` in data coordinates (from `bar`, `barh` or `hist(histtype="bar")`) becomes two DATA-space triangles with its exact source corners, so baselines (`bottom`/`left`), signed heights and widths, alignment and orientation are unchanged. Painter-adjacent rectangles in one axes are concatenated into a single `PrimitiveVisual` triangle list in Matplotlib draw order; a line or scatter between them in z-order starts a new visual. The opaque triangles are not pixel-snapped or edge-antialiased, unlike Agg.

Explicit refusals: transparent faces, transparent/dashed/non-mitred edge strokes, hatching, rotated rectangles, forced snapping and filled polygon histograms (`stepfilled`). Bar labels, error bars and legends remain unsupported artists.

### Bar outlines and step outlines

An opaque solid mitred rectangle edge becomes a GSP `PathVisual` closed corner loop in DATA coordinates with a point-sized width (`linewidth * dpi / 72` pixels). GSP paths are open, so the loop repeats its first corner and uses square end caps: at the 90-degree closing corner these paint exactly the square a mitred join would. Unfilled rectangles (`fill=False`) are outline only. A zero-height or zero-width rectangle (for example an empty histogram bin) is painted by Agg as one butt-capped band between its two distinct corners, and is compiled that way. Matplotlib paints each patch's fill and then its edge before the next patch, so a stroked rectangle closes its fill batch: fill, outline, next fills. Fills are never all batched before outlines, because a constant-pixel stroke overlaps neighbouring fills differently at every zoom.

Unfilled `hist(histtype="step")` polygons and `stairs` (`StepPatch`) become open `PathVisual` subpaths with exact DATA vertices, the patch's opaque edge colour, width, joins and caps. MOVETO breaks (NaN values in `stairs`) stay separate subpaths, and repeated consecutive vertices are removed rather than joined. Filled (`stepfilled`) or closed polygons are refused until a qualified polygon fill exists; dashes, hatching and transparency are refused as well. Agg pixel-snaps rectilinear strokes; native strokes are not snapped, so a sub-pixel edge can show a lighter anti-aliased fringe. Outline vertices, colours and widths update in place when the vertex counts and outline presence are unchanged.

Bar values update in place. An explicit draw that keeps the same rectangle count and grouping replaces positions and colors of the existing native primitive, using GSP's `scene.update.retained_2d.v1` value transaction, and keeps the current native pan/zoom. This requires the paired GSP wheels with retained primitive support; older GSP rejects bar updates before mutation. Adding or removing bars, or changing which artists are painter-adjacent, changes vertex count or visual topology and is rejected before native mutation; recreate the figure. Translucent-bar ordering is not qualified because translucent faces are refused.

### Marker shapes

Markers map only to existing qualified shapes, matched exactly from the source marker path rather than from its name: the disc stays an ordinary `PointVisual`, and `s` (square), `D` (diamond) and `^`/`v`/`<`/`>` (one triangle rotated by quarter turns) become a GSP `MarkerVisual` with a screen-pixel extent. Sizes stay point-sized on screen during pan/zoom; Matplotlib's `D` path is a square rotated by 45 degrees, so its diagonal is `sqrt(2)` times the marker size. An opaque edge in the face colour is kept only where it is exactly a larger marker of the same shape: discs, and squares/diamonds with mitred corners (Line2D markers). Each `Line2D` keeps its stroke first and its markers immediately after, at every finite vertex (gaps keep isolated markers).

Explicit refusals: other shapes (`d`, `P`, `X`, `p`, `h`, `8`, `*`, `+`, `x`, paths and text markers), unfilled or partially filled markers, edge colours different from the face, stroked triangles (the stroke grows about the incentre and moves the painted centre), round-joined scatter edges on cornered shapes (default for scatter; use `linewidths=0`), `markevery`, markers on step drawstyles and transparency. Agg pixel-snaps marker centres; native markers are not snapped.

Marker positions, face colours and sizes update in place through GSP's retained marker transaction (paired GSP wheels required). Changing the finite marker count, shape or orientation is rejected before native mutation.

### Flat rectangular meshes

A stock `QuadMesh` from `pcolormesh` with flat shading (including `shading="nearest"`, which Matplotlib resolves to centred flat cells) and a rectilinear grid (X constant per column, Y constant per row) becomes one GSP `PrimitiveVisual` triangle list in DATA coordinates: two triangles per cell with that cell's exact source boundaries, in row-major source order. Colours are Matplotlib's own resolved per-cell RGBA after its colormap and normalization, including under/over and opaque bad colours. They are prebaked: there is no live GSP colour scale or colorbar yet (see the scalar-normalization queue item). Cells resolved fully transparent (masked with the default bad colour) are omitted, never filled. The native cells are not antialiased, so Agg's faint seams between cells are absent.

Explicit refusals: Gouraud shading, curvilinear or non-rectilinear grids, cell edges, hatching, translucent cells, offsets and meshes over 250,000 cells. Changing values with the same mask updates cell colours in place; a mask change alters the cell count and requires recreating the figure.

### Bands and stacked areas

Stock `FillBetweenPolyCollection` artists (`fill_between`, `fill_betweenx`, `stackplot` layers) become one GSP `PrimitiveVisual` triangle list each, in source polygon order. The decomposition is independently authored (`vispy2.mpl_bridge.bands`) and checks every polygon before using it. A closed ring must split into two chains that are monotone along X (or Y, for `fill_betweenx`). Every perpendicular line inside the band then crosses the boundary exactly twice, so the nonzero and even-odd fill rules both paint exactly the interval between the chains, including both lobes where the curves cross. Between consecutive chain breakpoints, each strip becomes two triangles: a trapezoid, or two triangles meeting at the computed crossing point. Vertical runs (steps, region ends) are handled as left/right limits. The vertex count depends only on the breakpoints, so value updates with the same breakpoints are retained. Tests compare the triangles with Matplotlib's own `Path.contains_points` on dense grids for random crossing bands, steps, gaps, interpolated `where=` regions and `fill_betweenx`.

Explicit refusals: translucent fills (`alpha < 1`, until the translucency item qualifies ordering), edge strokes (`color=` also sets the edge colour, so the gallery uses `facecolor=`), hatching, colour-mapped collections, offsets, curved or multi-ring paths, and any polygon that is not a monotone band (general polygons, holes). No unsafe fan triangulation or raster fallback is used. Separate `where=` regions and NaN gaps stay separate polygons, and nothing is filled across a gap.

## Next increments before RC4 freeze

| Increment | Compatibility target | Acceptance needed |
| --- | --- | --- |
| Bar translucency and hatching | Translucent faces and edges, hatching | Translucent ordering checks and a hatch representation. |
| General polygons and translucent bands | `fill`, polygons with holes, alpha bands | A proven general tessellation and qualified translucency ordering. |
| Error-bar caps and limit markers | Pixel-sized caps and arrow markers | A screen-space marker or segment-extent contract; caps are refused rather than baked into data-space lengths. |
| Nonlinear axes | Log/symlog transforms, ticks, invalid-domain values and navigation | A documented GSP view/guide contract, not pretransformed data with misleading limits. |
| Scalar contours and colorbars | Contour geometry, live normalization and colorbars | Explicit supported topology, sampling/levels and native scientific encodings. |
| 3D and animation | Projection/depth/lifetime and source-event contracts | Separate bounded designs; not implied by the 2D gallery results. |

These are subsequent compatibility slices, not completed features or automatic new Datoviz release gates. Keep source conversions, native acceleration coverage, visual differences, automated checks and maintainer acceptance separate. The first gallery batch does not close the overall RC4 inventory.
