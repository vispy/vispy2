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

```sh
python examples/matplotlib_gallery.py --case steps
python examples/matplotlib_gallery.py --case steps --backend matplotlib
python examples/matplotlib_gallery.py --case images --output build/gallery/images-native.png
python examples/matplotlib_gallery.py --case images --backend matplotlib --output build/gallery/images-reference.png
```

The eight cases are also listed in the existing review catalog as `mpl-gallery-steps`, `mpl-gallery-gaps`, `mpl-gallery-stacked`, `mpl-gallery-grid`, `mpl-gallery-images`, `mpl-gallery-scatter`, `mpl-gallery-bars` and `mpl-gallery-histograms`. No attended review is launched automatically. Compiler tests cover all eight, step corner positions and gaps, grid coverage and rejection of ambiguous layouts. Retained authored updates keep the existing topology restriction: changing expanded vertex count or gap partition requires recreating the figure.

### Bars and histograms

Each stock, visible, unrotated, filled, opaque `Rectangle` in data coordinates (from `bar`, `barh` or `hist(histtype="bar")`) becomes two DATA-space triangles with its exact source corners, so baselines (`bottom`/`left`), signed heights and widths, alignment and orientation are unchanged. Painter-adjacent rectangles in one axes are concatenated into a single `PrimitiveVisual` triangle list in Matplotlib draw order; a line or scatter between them in z-order starts a new visual. The opaque triangles are not pixel-snapped or edge-antialiased, unlike Agg.

Explicit refusals: transparent faces, edge strokes (use `edgecolor="none"`; default bars have none), hatching, unfilled or rotated rectangles, forced snapping, and polygon histograms (`step`/`stepfilled`). Bar labels, error bars and legends remain unsupported artists.

Retained authored updates are refused for figures containing bars: GSP's `scene.update.retained_2d.v1` covers point, image and path visuals only. An unchanged redraw is accepted as a no-op; any changed draw raises `SemanticImportError` before native mutation and the last accepted scene stays visible. Recreate the figure for new bar data. Lifting this needs a GSP request, not a Datoviz change: extend the retained 2D profile and the Datoviz adapter's frame-data update to same-topology, same-vertex-count `PrimitiveVisual` position/color replacement. Translucent-bar ordering is not qualified because translucent faces are refused.

## Next increments before RC4 freeze

| Increment | Compatibility target | Acceptance needed |
| --- | --- | --- |
| Bar updates and translucency | Retained `PrimitiveVisual` value updates; translucent faces and edges | GSP retained-profile extension; translucent ordering checks. |
| Bands and polygons | `fill_between`, masks, crossings, alpha and layering | Correct polygon topology and holes; explicit limits rather than silent triangulation or raster substitution. |
| Error bars and segment collections | Asymmetric errors, caps, multiple segments and scalar styles | Preserve each independent segment and endpoint; retained updates and clipping checks. |
| Nonlinear axes | Log/symlog transforms, ticks, invalid-domain values and navigation | A documented GSP view/guide contract, not pretransformed data with misleading limits. |
| Scalar meshes and contours | `pcolormesh`, contour geometry, normalization and colorbars | Explicit supported topology, sampling/levels and native scientific encodings. |
| 3D and animation | Projection/depth/lifetime and source-event contracts | Separate bounded designs; not implied by the 2D gallery results. |

These are subsequent compatibility slices, not completed features or automatic new Datoviz release gates. Keep source conversions, native acceleration coverage, visual differences, automated checks and maintainer acceptance separate. The first gallery batch does not close the overall RC4 inventory.
