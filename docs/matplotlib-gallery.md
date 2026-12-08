# Matplotlib gallery adaptations

This is the first expansion beyond the initial line/scatter/image examples. The native pyplot compiler now accepts solid step plots with pre, post and midpoint placement, plus complete regular grids of up to nine independent rectilinear axes. These use ordinary GSP paths and explicit panel allocations; no new protocol or Datoviz API is introduced.

The examples are independently authored adaptations of gallery themes, not copies of upstream scripts or claims that those scripts run unchanged. The same authoring function runs on the native backend and ordinary Matplotlib. Native themes, tick placement, fonts and plot reserves remain documented adaptations. There is no implicit raster fallback.

| Case | Upstream theme | Deliberate scope |
| --- | --- | --- |
| `steps` | [Step Demo](https://matplotlib.org/stable/gallery/lines_bars_and_markers/step_demo.html) | Three stacked panels; pre/post/mid corners. Sample markers use separate circular scatters. No legends or shared limits. |
| `gaps` | [Masked and NaN values](https://matplotlib.org/stable/gallery/lines_bars_and_markers/masked_demo.html) | Four panels compare full data, removed samples, masked samples and NaNs. Separate panels replace the upstream legend/line-style comparison. |
| `stacked` | [Creating subplots](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subplots_demo.html) | Three independent signal panels with native guides; no shared-axis links or figure-level title. |
| `grid` | [Creating subplots](https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subplots_demo.html) | Four independently navigable panels, including inverted X. No spanning axes. |
| `images` | [Image interpolation examples](https://matplotlib.org/stable/gallery/images_contours_and_fields/interpolation_methods.html) | Four nearest-sampled images with different colormaps and alternating origins. This does not qualify the upstream collection of interpolation methods. |
| `scatter` | Gallery scatter styling | Four independently generated data sets with scalar colors and varied circular marker areas. No edges, transparency or legends. |

```sh
python examples/matplotlib_gallery.py --case steps
python examples/matplotlib_gallery.py --case steps --backend matplotlib
python examples/matplotlib_gallery.py --case images --output build/gallery/images-native.png
python examples/matplotlib_gallery.py --case images --backend matplotlib --output build/gallery/images-reference.png
```

The six cases are also listed in the existing review catalog as `mpl-gallery-steps`, `mpl-gallery-gaps`, `mpl-gallery-stacked`, `mpl-gallery-grid`, `mpl-gallery-images` and `mpl-gallery-scatter`. No attended review is launched automatically. Compiler tests cover all six, step corner positions and gaps, grid coverage and rejection of ambiguous layouts. Retained authored updates keep the existing topology restriction: changing expanded vertex count or gap partition requires recreating the figure.

## Next increments before RC4 freeze

| Increment | Compatibility target | Acceptance needed |
| --- | --- | --- |
| Bars and histograms | Rectangle geometry, baselines, widths, orientation and painter order | Unchanged source geometry, native/reference captures, data updates and translucent-grid ordering checks. |
| Bands and polygons | `fill_between`, masks, crossings, alpha and layering | Correct polygon topology and holes; explicit limits rather than silent triangulation or raster substitution. |
| Error bars and segment collections | Asymmetric errors, caps, multiple segments and scalar styles | Preserve each independent segment and endpoint; retained updates and clipping checks. |
| Nonlinear axes | Log/symlog transforms, ticks, invalid-domain values and navigation | A documented GSP view/guide contract, not pretransformed data with misleading limits. |
| Scalar meshes and contours | `pcolormesh`, contour geometry, normalization and colorbars | Explicit supported topology, sampling/levels and native scientific encodings. |
| 3D and animation | Projection/depth/lifetime and source-event contracts | Separate bounded designs; not implied by the 2D gallery results. |

These are subsequent compatibility slices, not completed features or automatic new Datoviz release gates. Keep source conversions, native acceleration coverage, visual differences, automated checks and maintainer acceptance separate. The first gallery batch does not close the overall RC4 inventory.
