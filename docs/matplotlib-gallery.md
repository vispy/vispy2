# Matplotlib gallery adaptations

This is the first expansion beyond the initial line/scatter/image examples. The native pyplot compiler now accepts solid step plots with pre, post and midpoint placement, plus nonoverlapping grids of independent rectilinear axes within the [layout limits](matplotlib-semantic.md#bounded-contract) (regular grids, and since Q08 GridSpec spans and `subplot_mosaic`). These use ordinary GSP paths and explicit panel allocations; no new protocol or Datoviz API is introduced. A second slice adds opaque bars and bar-type histograms as ordinary GSP triangle-list primitives.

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
| `line-markers` | [Marker reference](https://matplotlib.org/stable/gallery/lines_bars_and_markers/marker_reference.html), [Line plot styles](https://matplotlib.org/stable/gallery/lines_bars_and_markers/line_demo_dash_control.html) | `plot` format strings `o-`, `s-`, `D-` with the default face-coloured edge, marker-only triangles (`markeredgewidth=0`, deliberate difference) and NaN gaps that keep finite markers. Index-based `markevery` selects original vertices before gap filtering. |
| `bar-outlines` | [Bar chart with labels](https://matplotlib.org/stable/gallery/lines_bars_and_markers/bar_label_demo.html), [Histograms](https://matplotlib.org/stable/gallery/statistics/hist.html) | Signed bars with black edges, unfilled `barh` with `left` offsets, a histogram with white bin edges and stacked bars whose edges follow their own fills. No labels, legends, hatching or transparency. |
| `step-histograms` | [Histogram types](https://matplotlib.org/stable/gallery/statistics/histogram_histtypes.html), [Stairs Demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/stairs_demo.html) | `hist(histtype="step")` single, overlaid and stacked/horizontal; `stairs` with NaN gaps, with and without a baseline, and horizontal orientation. No `stepfilled`, fills, legends or transparency. |
| `pcolormesh` | [pcolormesh](https://matplotlib.org/stable/gallery/images_contours_and_fields/pcolormesh_levels.html), [pcolormesh grids and shading](https://matplotlib.org/stable/gallery/images_contours_and_fields/pcolormesh_grids.html) | Uniform and nonuniform flat cells, a masked region and `shading="nearest"` on an inverted Y axis. No colorbars, Gouraud shading, curvilinear grids or edges. |
| `pcolormesh-norms` | [Colormap normalizations](https://matplotlib.org/stable/gallery/images_contours_and_fields/colormap_normalizations.html) | `LogNorm`, `TwoSlopeNorm`, `BoundaryNorm` and under/over/opaque-bad colours on linear axes; colours are Matplotlib's resolved RGBA. No colorbars. |
| `fill-between` | [Fill the area between two lines](https://matplotlib.org/stable/gallery/lines_bars_and_markers/fill_between_demo.html), [fill_betweenx](https://matplotlib.org/stable/gallery/lines_bars_and_markers/fill_betweenx_demo.html) | Crossing curves, `where=` with `interpolate=True`, a step fill with a NaN gap, and `fill_betweenx`. Opaque fills only; the upstream translucent and edge-stroked fills are deliberate differences. |
| `stackplot` | [Stackplots and streamgraphs](https://matplotlib.org/stable/gallery/lines_bars_and_markers/stackplot_demo.html) | Stacked layers with zero, symmetric and wiggle baselines, plus opaque overlapping bands in z-order. No legends or transparency. |
| `contours` | [Contour demo](https://matplotlib.org/stable/gallery/images_contours_and_fields/contour_demo.html) | Colour-mapped levels, explicit per-level colours and widths, a nonuniform grid and a monochrome inverted-Y panel. Unlabelled and solid only: the upstream `clabel` labels and dashed negative levels are deliberate differences (the monochrome panel sets `negative_linestyles="solid"`). |
| `contour-overlays` | [Contour image](https://matplotlib.org/stable/gallery/images_contours_and_fields/contour_image.html) | Contours over a pcolormesh, colour-mapped contours over a grey mesh, wide closed loops and contours under a line. Uses `pcolormesh` instead of `imshow` (an image cannot share an axes in the current profile); no colorbar. |
| `colorbars` | [Colorbar](https://matplotlib.org/stable/gallery/color/colorbar_basics.html) | Scatters with fixed and autoscaled limits, an image clipped to its limits and a grey upper-origin image, each with a vertical colorbar and label. Named GSP colormaps only; the upstream `RdBu`/`Blues` maps, horizontal bars and `extend` are deliberate differences. |
| `colorbar-ranges` | [Colorbar tick labelling](https://matplotlib.org/stable/gallery/ticks/colorbar_tick_labelling_demo.html) | An asymmetric negative range, large values, explicit colorbar ticks and grey points. No tick offsets, custom tick labels or extensions. |
| `triplot-steps` | [Triplot demo](https://matplotlib.org/stable/gallery/images_contours_and_fields/triplot_demo.html), [Step demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/step_demo.html) | Delaunay edges with and without node markers, `drawstyle="steps"` and a step line beside an invisible line. Independently generated points; no masked triangles or dashed edges. |
| `categorical` | [Plotting categorical variables](https://matplotlib.org/stable/gallery/lines_bars_and_markers/categorical_variables.html) | Bars, horizontal bars, a line over categorical X and a scatter over categorical Y. Separate panels replace the upstream shared-axes figure. |
| `image-overlays` | [Image demo](https://matplotlib.org/stable/gallery/images_contours_and_fields/image_demo.html) | Opaque images under a line and a scatter, between bars and a line, and above a line. Independently generated fields; no interpolation, alpha or clipping paths. |
| `image-contours` | [Contour image](https://matplotlib.org/stable/gallery/images_contours_and_fields/contour_image.html) | `imshow` fields with contour overlays and colorbars, a grey image under coloured contours and an image with a line. Named GSP colormaps and solid levels only. |
| `eventplot` | [Eventplot demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/eventplot_demo.html) | Horizontal rows, per-row offsets, lengths, widths and colours, a vertical eventplot and events under a line. Solid ticks only. |
| `multicolored-lines` | [Multicolored lines](https://matplotlib.org/stable/gallery/lines_bars_and_markers/multicolored_line.html) | Segments coloured by derivative, value and position (one with varying width) and whole paths coloured by a final value. Fixed limits; no colorbar. |
| `filled-stairs` | [Stairs Demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/stairs_demo.html) | `stairs(fill=True)` with a NaN gap, stacked stairs with a per-bin baseline, horizontal stairs crossing the baseline, and a fill under its outline and a line. Opaque unstroked fills only. |
| `stepfilled-histograms` | [Histogram types](https://matplotlib.org/stable/gallery/statistics/histogram_histtypes.html) | `hist(histtype="stepfilled")` single, stacked and horizontal, and a stepfilled histogram under its step outline. No edges, transparency or legends. |
| `axis-visibility` | [Axis off](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/axes_props.html), [Image demo](https://matplotlib.org/stable/gallery/images_contours_and_fields/image_demo.html) | `axis("off")` on an image and a scatter, `set_xticks([])` on an unlabelled axis, and bars with no ticks on either axis. Labels survive an empty tick record. Hiding an individual Cartesian axis removes its ticks, labels and grid while preserving the visible spine. |
| `axis-grids-spines` | [Spines](https://matplotlib.org/stable/gallery/spines/spines.html), [Grid](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/axes_props.html) | `grid(axis="y")` on bars, `grid(axis="x")` on horizontal bars, all spines hidden, and a Y grid without the left spine. |
| `subplot-mosaic` | [subplot_mosaic](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subplot_mosaic.html) | A mosaic with a two-column line, a two-row bar chart, an empty cell next to a scatter and a full-width stairs row. |
| `gridspec-spans` | [GridSpec multicolumn](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/gridspec_multicolumn.html) | `add_gridspec(2, 3, width_ratios=[1, 2, 1])` with an image over two rows, a line over two columns, a histogram and a scatter. |
| `tripcolor` | [tripcolor demo](https://matplotlib.org/stable/gallery/images_contours_and_fields/tripcolor_demo.html) | Flat face values, point values (flat-averaged), a masked annulus and tripcolor under `triplot` edges. No Gouraud shading or edges. |
| `tricontour` | [tricontour demo](https://matplotlib.org/stable/gallery/images_contours_and_fields/tricontour_demo.html) | Colour-mapped and single-colour tricontours, tricontours over tripcolor and over triplot. Solid unlabelled lines only; no `tricontourf`. |
| `segments` | [hlines and vlines](https://matplotlib.org/stable/gallery/lines_bars_and_markers/vline_hline_demo.html), [Line collections](https://matplotlib.org/stable/gallery/shapes_and_collections/line_collection.html) | `hlines`/`vlines` with cycled colors and widths, a zero baseline, and a direct `LineCollection`. No dashes, color mapping or offsets. |

```console
python examples/matplotlib_gallery.py --case steps
python examples/matplotlib_gallery.py --case steps --backend matplotlib
python examples/matplotlib_gallery.py --case images --output build/gallery/images-native.png
python examples/matplotlib_gallery.py --case images --backend matplotlib --output build/gallery/images-reference.png
```

The thirty-six cases are also listed in the existing review catalog as `mpl-gallery-steps`, `mpl-gallery-gaps`, `mpl-gallery-stacked`, `mpl-gallery-grid`, `mpl-gallery-images`, `mpl-gallery-scatter`, `mpl-gallery-bars`, `mpl-gallery-histograms`, `mpl-gallery-errorbars`, `mpl-gallery-segments`, `mpl-gallery-markers`, `mpl-gallery-line-markers`, `mpl-gallery-bar-outlines`, `mpl-gallery-step-histograms`, `mpl-gallery-pcolormesh`, `mpl-gallery-pcolormesh-norms`, `mpl-gallery-fill-between`, `mpl-gallery-stackplot`, `mpl-gallery-contours`, `mpl-gallery-contour-overlays`, `mpl-gallery-colorbars`, `mpl-gallery-colorbar-ranges`, `mpl-gallery-triplot-steps`, `mpl-gallery-categorical`, `mpl-gallery-image-overlays`, `mpl-gallery-image-contours`, `mpl-gallery-eventplot`, `mpl-gallery-multicolored-lines`, `mpl-gallery-filled-stairs`, `mpl-gallery-stepfilled-histograms`, `mpl-gallery-axis-visibility`, `mpl-gallery-axis-grids-spines`, `mpl-gallery-subplot-mosaic`, `mpl-gallery-gridspec-spans`, `mpl-gallery-tripcolor` and `mpl-gallery-tricontour`. No attended review is launched automatically. Compiler tests cover all thirty-six, step corner positions and gaps, grid coverage, spanning layouts and rejection of overlapping, misaligned or shared-axis layouts. Retained authored updates keep the existing topology restriction: changing expanded vertex count or gap partition requires recreating the figure.

### Error bars and line segments

Each stock, visible `LineCollection` in data coordinates (from `errorbar`, `hlines`, `vlines` or `add_collection`) becomes one GSP `PathVisual` with one open subpath per segment. Endpoints are copied exactly, so asymmetric lower/upper errors and signed extents are preserved, and segments are never joined. Matplotlib's cycling of shorter color and width sequences is applied per segment; widths are always stored per segment so retained width edits keep the same storage. Collections without an explicit style use Matplotlib's renderer defaults: butt caps and round joins. Painter order with other artists follows the source z-order.

`eventplot` creates `EventCollection`s, a `LineCollection` subclass, and they compile the same way: one two-point subpath per event, positions, offset and length copied exactly in either orientation.

A colour-mapped `LineCollection` (`array=` with a colormap) compiles with Matplotlib's resolved RGBA for each segment, as `to_rgba(array)` gives it. Unset norm limits autoscale when the figure is drawn, exactly as in Matplotlib; a collection whose limits are still unresolved is refused. These colours are baked: they carry no GSP colour scale, so a colorbar on such a collection is refused and the `native-baked-colours` diagnostic records this. Retained `set_array` updates recolour the same segments in place.

Explicit refusals: error-bar caps (`capsize > 0` creates pixel-sized `_`/`|` markers; there is no screen-space cap contract, and caps are not converted into data-space lengths), transparent segments, colour-mapped collections with a colorbar or unresolved norm limits, offsets, non-data transforms, filled collections, curves or closed paths, and masked/nonfinite vertices (Matplotlib's `get_segments()` would drop these silently).

Segment endpoints, colors and widths update in place through the existing retained path transaction when the segment count and vertex counts stay the same; adding or removing segments is rejected before native mutation.

### Bars and histograms

Each stock, visible, unrotated, filled `Rectangle` in data coordinates (from `bar`, `barh` or `hist(histtype="bar")`) becomes two DATA-space triangles with its exact source corners, so baselines (`bottom`/`left`), signed heights and widths, alignment and orientation are unchanged. Painter-adjacent rectangles in one axes are concatenated into a single `PrimitiveVisual` triangle list in Matplotlib draw order; a line or scatter between them in z-order starts a new visual. The opaque triangles are not pixel-snapped or edge-antialiased, unlike Agg.

The importer refuses non-mitred rectangle edges, translucent dashed strokes, hatching and forced snapping. Filled step histograms are described under Filled stairs. Bar labels, error bars and legends remain unsupported artists.

### Bar outlines and step outlines

An opaque solid mitred rectangle edge becomes a GSP `PathVisual` closed corner loop in DATA coordinates with a point-sized width (`linewidth * dpi / 72` pixels). GSP paths are open, so the loop repeats its first corner and uses square end caps: at the 90-degree closing corner these paint exactly the square a mitred join would. Unfilled rectangles (`fill=False`) are outline only. A zero-height or zero-width rectangle (for example an empty histogram bin) is painted by Agg as one butt-capped band between its two distinct corners, and is compiled that way. Matplotlib paints each patch's fill and then its edge before the next patch, so a stroked rectangle closes its fill batch: fill, outline, next fills. Fills are never all batched before outlines, because a constant-pixel stroke overlaps neighbouring fills differently at every zoom.

A translucent line can follow one continuous data path with strictly increasing or decreasing x or y. This restriction prevents intersections from blending twice. The line can have circular markers with independent face and edge opacity. Other plotted lines can still appear in the legend.

Solid translucent outlines keep their own opacity on bars, patches and filled bands. The importer draws each edge immediately after its fill. It closes translucent rectangles at a side midpoint with butt caps so the start and end cannot darken a corner twice. Native sessions need ordered 2D blending when another visual follows a translucent stroke.

Unfilled `hist(histtype="step")` polygons and `stairs` (`StepPatch`) become open `PathVisual` subpaths with exact DATA vertices, the patch's RGBA edge colour, width, joins and caps. MOVETO breaks (NaN values in `stairs`) stay separate subpaths, and repeated consecutive vertices are removed rather than joined. Closed unfilled polygons are refused (filled steps are described below); hatching and translucent dashed strokes are refused as well. Agg pixel-snaps rectilinear strokes; native strokes are not snapped, so a sub-pixel edge can show a lighter anti-aliased fringe. Outline vertices, colours and widths update in place when the vertex counts and outline presence are unchanged.

Bar values update in place. An explicit draw that keeps the same rectangle count and grouping replaces positions and colors of the existing native primitive, using GSP's `scene.update.retained_2d.v1` value transaction, and keeps the current native pan/zoom. This requires the paired GSP wheels with retained primitive support; older GSP rejects bar updates before mutation. Adding or removing bars, or changing which artists are painter-adjacent, changes vertex count or visual topology and is rejected before native mutation; recreate the figure. Translucent-bar ordering is not qualified because translucent faces are refused.

### Filled stairs and stepfilled histograms

A filled `StepPatch` (`stairs(fill=True)`) becomes one exact DATA rectangle per finite bin, read from `get_data()`: bin edges, value and the scalar or per-bin baseline, in either orientation. The bins are disjoint, so this equals Matplotlib's nonzero fill even where a value falls below its baseline; NaN bins are left empty, as in Matplotlib. A filled `Polygon` from `hist(histtype="stepfilled")` is accepted only when it is a single closed ring whose edges are all axis-aligned and which is a monotone band along X or Y. It is then split exactly into strips by the same band triangulation as `fill_between`, and empty bins keep degenerate strips, so the vertex count depends only on the bins. Every strip is two triangles in one opaque `PrimitiveVisual`, with the `native-filled-steps` diagnostic. Tests check area equality with the bins and single coverage at interior points.

Explicit refusals: edge strokes on fills (the edge would add a pixel-sized footprint), transparency, hatching, filled stairs without a baseline, and general or non-monotone polygons (`fill`). A polygon that is monotone along both axes uses X strips. If a retained update changes the strip axis or bin count, the figure has to be recreated.

### Triangles and tricontours

A flat `tripcolor` returns a `PolyCollection` of closed triangles. Every path must be exactly one closed straight triangle, and a triangle is always simple and convex, so each becomes one exact DATA triangle with Matplotlib's resolved face colour when there is no linked colorbar. See [colorbars and colour scales](#colorbars-and-colour-scales) for scalar triangles. Masked triangles are already absent from the collection. Fully transparent (bad-valued) faces paint nothing and are skipped, like empty mesh cells. Without a colorbar, retained `set_array` updates recolour the same triangles in place.

`tricontour` (`TriContourSet`) uses the same line-contour path as `contour`.

Explicit refusals: Gouraud shading (`TriMesh`), triangle edges, translucent faces, `tricontourf`, and any other `PolyCollection`.

### Marker shapes

Markers map only to existing qualified shapes, matched exactly from the source marker path rather than from its name: a disc without a distinct edge stays an ordinary `PointVisual`, and `s` (square), `D` (diamond), `d` (thin diamond) and `^`/`v`/`<`/`>` (one triangle rotated by quarter turns) become a GSP `MarkerVisual` with a screen-pixel extent. Sizes stay point-sized on screen during pan/zoom; Matplotlib's `D` path is a square rotated by 45 degrees, so its diagonal is `sqrt(2)` times the marker size. The thin diamond has the same height and 60% of that width. A mitred edge of width `w` adds `w * sqrt(34) / 3` to its height. An opaque edge in the face colour is kept only where it is exactly a larger marker of the same shape: discs, and squares/diamonds with mitred corners (Line2D markers). Each `Line2D` keeps its stroke first and its markers immediately after, at every finite vertex (gaps keep isolated markers).

A stock disc scatter with opaque faces may have one distinct, opaque, solid edge colour and width. For marker area `s` and edge width `w` in Matplotlib point units, the GSP `MarkerVisual` uses outer diameter `(sqrt(s) + w) * dpi / 72` and inset stroke width `w * dpi / 72`. Each disc paints its face and edge together in source order. Masked offsets are omitted after matching per-point properties by original index. A compatible colorbar binds scalar values to the marker fill, leaving the edge constant. Single-marker legend handles keep their own scaled diameter, face and edge.

Native pyplot requires `markervisual.disc.opaque_inset.v1` for a distinct scatter disc outline on the plot or in a legend. Older runtimes can expose the same marker API yet draw the wrong inner edge. The canvas checks the host before rendering or applying retained updates. Plain discs and existing line markers keep their previous requirements.

The scatter importer refuses distinct edges on other shapes, varying distinct edges, dashed edges, unfilled discs and strokes over translucent faces. Other marker refusals include unsupported shapes (`P`, `X`, `p`, `h`, `8`, `*`, `+`, `x`, paths and text markers), partially filled markers, stroked triangles (the stroke grows about the incentre and moves the painted centre), round-joined scatter edges on cornered shapes (default for scatter; use `linewidths=0`), display-distance `markevery`, markers on step drawstyles and translucent edge strokes. Agg pixel-snaps marker centres; native markers are not snapped.

Direct-colour marker positions, face colours and sizes update in place through GSP's retained marker transaction (paired GSP wheels required). Changing the finite marker count, shape, orientation, edge style or scalar-mapped marker data requires recreating the scene.

### Flat rectangular meshes

A stock `QuadMesh` from `pcolormesh` with flat shading (including `shading="nearest"`, which Matplotlib resolves to centred flat cells) and a rectilinear grid (X constant per column, Y constant per row) becomes one GSP `PrimitiveVisual` triangle list in DATA coordinates: two triangles per cell with that cell's exact source boundaries, in row-major source order. Without a colorbar, colours are Matplotlib's own resolved per-cell RGBA after its colormap and normalization, including under/over and opaque bad colours. Linked meshes follow the [scalar colorbar contract](#colorbars-and-colour-scales). Cells resolved fully transparent (masked with the default bad colour) are omitted, never filled. The native cells are not antialiased, so Agg's faint seams between cells are absent.

The bridge refuses non-convex flat cells, pixel-snapped QuadMesh edges, hatching, offsets and meshes over 250,000 cells. Without a colorbar, changing values with the same mask updates cell colours in place. A change to the number of drawn cells requires recreating the figure.

### Bands and stacked areas

Stock `FillBetweenPolyCollection` artists (`fill_between`, `fill_betweenx` and `stackplot` layers) become one GSP `PrimitiveVisual` triangle list per collection. Each path keeps its resolved RGBA and source order, so overlapping translucent paths blend separately. NaN gaps and omitted `where=` intervals remain empty. A region reduced to one sample with no width keeps its endpoints as a zero-area triangle. Interpolated endpoints that enclose area still contribute to the fill.

The bridge first checks whether the ring splits into two chains monotone along X or Y. Consecutive breakpoints define strips, each represented by two triangles. When the chains cross, the triangles meet at the computed intersection. Steps and end caps use the left and right limits of each chain. This decomposition keeps the vertex count stable when only the values change at fixed breakpoints.

For a ring that doubles back on both axes, the bridge uses the patch tessellator to verify simplicity and triangle area. This fallback accepts up to 4096 vertices across those rings per collection. Changes to the triangle count require a new scene. The bridge refuses self-contact in the fallback, compound rings, holes, curves, edge strokes, hatching, colour mapping and offset placement. Use `facecolor=` to set the fill alone. Native triangles have no edge antialiasing.

### Line contours

Stock `QuadContourSet` artists from `ax.contour` (unfilled, unlabelled) become GSP `PathVisual`s in DATA coordinates. Each level path is split at `MOVETO` into runs, and level order is kept. Each run carries its level's resolved RGBA (from a colormap or an explicit colour list) and point width. A run ending in `CLOSEPOLY` is a closed loop. Agg strokes such a loop with joins only, and with the default round join this is exactly an open run that repeats its first vertex with round caps, because a round cap at the closure is the same disc as the join. Closed loops therefore use round caps, and open runs that leave the domain keep the source cap (butt by default). Consecutive runs of the same kind share one visual. Within one level, which has one colour and one width, runs may be regrouped without changing painted pixels; levels are never reordered. Tests compare the emitted runs with Matplotlib's own paths level by level.

Colours are prebaked from Matplotlib's current cmap/norm (no live colour scale). Changing the colormap or widths with the same contour runs updates in place. Explicit refusals: `clabel` labels (the label texts and broken paths), filled contours (`contourf`), translucency, hatching, offsets, curved paths and closed loops with non-round joins.

### Colorbars and colour scales

A stock `Colorbar` becomes a guide of its mappable’s panel. The bridge preserves the resolved
palette, scalar values, normalisation, extreme colours, tick readings and the side of the guide.
Native layout measures the guide beside the plot, so panel geometry can differ from Matplotlib.

The bridge supports stock `Normalize`, `LogNorm` and `BoundaryNorm` with compatible listed or
segmented colormaps, including reversed and resampled tables. It checks row selection at source
precision before import. Scalar images retain masked and nonfinite texels. The guide supports
uniform and proportional intervals, explicit boundaries on continuous mappables, inversion,
triangular or rectangular ends, shrink, anchor, minor ticks and supported math labels. Filled
contours carry their original interval representatives and face identities.

Supported scalar mappables include disc scatters, scalar images, segment collections, supported
filled contours, flat and Gouraud `tripcolor`, and flat `pcolor` and `pcolormesh`. Mesh guides
require `primitivevisual.scalar_color.v1`. Each flat quad emits two triangles with one shared
source cell ID. Gouraud triangles interpolate mapped colours and have no unique flat scalar
reading. Hosts must advertise `gsp.color-plan@0.2` for the extended colour semantics.

The bridge refuses arbitrary non-linear norms, ambiguous precision, unsupported masks outside
scalar images, per-artist translucency, shared or multiple guides per axes, added guide lines,
drawn interval edges, rotated tick labels, offset text, line-only contour guides, painted mesh
edges and Gouraud quads. The latter average mapped colours at their centres.

The retained pyplot update path keeps scalar mesh encodings fixed and accepts RGBA image
updates only. Recompile for a changed scale, palette or masked image. GSP sessions with
`scene.update.color_plan.v1` can replace a complete offscreen colour scene transactionally.

### Line completeness and category axes

`drawstyle="steps"` is Matplotlib's alias of `steps-pre`, and `Line2D.get_path()` expands both identically. A `Line2D` with neither a line style nor markers paints nothing in Matplotlib, so it is skipped and reported as `native-invisible`. This makes default `triplot` compile: its edge line keeps NaN separators, so each edge becomes one two-vertex subpath, and its empty marker line is skipped. Tests check that the emitted edge set equals `Triangulation.edges`, each edge exactly once.

Stock string categories (`StrCategoryConverter` with its own locator and formatter) place categories at 0..n−1 in data space, and the category locator always returns every category. They therefore become an explicit native `TickSpec` with Matplotlib's labels, reported as `native-category-ticks`. Adding categories later changes the guides and requires recreating the figure. Custom category formatters, dates and other unit converters are refused.

### Images with other artists

Images retain their source painter order relative to other images, lines, scatters, bars and contours. The bridge can also resolve [per-pixel alpha on nearest images](matplotlib-semantic.md#bounded-contract). The earlier native GPU probe covered opaque images with strokes and fills in both orders, including the visible fractions of covered lines and bars (`resume-20261209/gallery/Q07/probe-out`). Per-pixel transparency needs separate native visual review.

## Next increments before RC4 freeze

| Increment | Compatibility target | Acceptance needed |
| --- | --- | --- |
| Bar translucency and hatching | Translucent faces and edges, hatching | Translucent ordering checks and a hatch representation. |
| General polygons and translucent bands | `fill`, polygons with holes, alpha bands | A proven general tessellation and qualified translucency ordering. |
| Error-bar caps and limit markers | Pixel-sized caps and arrow markers | A screen-space marker or segment-extent contract; caps are refused rather than baked into data-space lengths. |
| Nonlinear axes | Log/symlog transforms, ticks, invalid-domain values and navigation | A documented GSP view/guide contract, not pretransformed data with misleading limits. |
| Filled contours, labels and wider colour scales | `contourf`, `clabel`, log/two-slope/boundary norms, other colormaps, missing values, scalar image updates | Filled contour tessellation, label placement/path breaking, and GSP colour-scale/missingness/image-update contract extensions (proposal). |
| 3D and animation | Projection/depth/lifetime and source-event contracts | Separate bounded designs; not implied by the 2D gallery results. |

These are subsequent compatibility slices, not completed features or automatic new Datoviz release gates. Keep source conversions, native acceleration coverage, visual differences, automated checks and maintainer acceptance separate. The first gallery batch does not close the overall RC4 inventory.
