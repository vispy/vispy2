# First alpha scope

VisPy2 `2.0.0a1`, the first public alpha, produces typed GSP scenes for Python 3.13 or later. It pins GSP `1.0.0a1` (`gsp-core`, plus `gsp-matplotlib` or `gsp-datoviz` through the matching extra). The alpha targets Datoviz 0.4.0rc4. Qualify the exact RC4 wheels together with the downstream alpha wheels. Stable releases require separate acceptance. VisPy2, GSP and Datoviz RC4 were published on PyPI on 19 December 2026. See [installation](installation.md) for index-only installation.

The alpha covers measured lines and points, explicit text, histograms, filled bands, scalar images and colorbars, subplot grids, programmatic linked limits, static 3D geometry and camera fitting, and retained point updates. Figures hold semantic state; caller-owned GSP sessions hold rendering resources and control their lifetime. See the [capability matrix](capability-matrix.md) for the full supported surface and adaptations.

Matplotlib writes PNG, SVG and PDF. Datoviz writes PNG with `figure.savefig(path, backend="datoviz")` and requires the compatible `gsp-datoviz` adapter and Datoviz runtime. These backends share scene semantics, but their pixels and native interaction behavior can differ. The Matplotlib 3D path uses documented adaptations; it is not a full native 3D renderer.

## Six examples

From a checkout with the [local wheels installed](installation.md), run any example without opening a window:

```console
python examples/launch_measurements.py --backend matplotlib --output output/measurements.png
python examples/launch_distribution.py --backend matplotlib --output output/distribution.png
python examples/launch_scalar_image.py --backend matplotlib --output output/scalar-image.png
python examples/launch_linked_grid.py --backend matplotlib --output output/linked-grid.png
python examples/launch_geometry3d.py --backend matplotlib --output output/geometry3d.png
python examples/launch_retained_points.py --backend matplotlib --output output/retained-points.png
```

Replace `matplotlib` with `datoviz` to use the GPU backend. Datoviz needs a working Vulkan runtime even for offscreen output; some environments also require a virtual display. For Matplotlib vector output, change the output suffix to `.svg` or `.pdf`. The scripts reject unsupported suffixes before rendering. Output directories are created as needed.

| Example | What to inspect |
| --- | --- |
| Measurements | Samples over a reference line, with an explicit text annotation. |
| Distribution | Histogram counts and a separate mean curve inside a filled uncertainty band. |
| Scalar image | Nearest-sampled scalar field, its linked colorbar, and point overlays in DATA coordinates. |
| Linked grid | Three 2D panels and one 3D panel; setting the first panel's x limits also changes the second panel. |
| Geometry3D | Mesh, bounded spheres, vectors and labels fitted by a semantic camera; reuses the perspective gallery scene. |
| Retained points | A `-before` image and the requested output image after a point update through the same explicit session. |

The existing [scientific-grid check](../examples/check_scientific_grid.py) and [retained-update check](../examples/check_retained_updates.py) provide stronger pixel, identity and query assertions. The launch examples are short entry points, not substitutes for exact-wheel qualification or live review.

## Limits to keep visible

- Datoviz panel titles are unsupported. These examples omit them; explicit text annotations remain available.
- Linked limits apply to producer setters and fitting. Native mouse navigation across linked panels is deferred.
- Datoviz enables 3D navigation when the runtime supports retained camera updates, readback and input.
- Ordinary native-layout windows refresh navigation after resize. A caller-supplied fixed layout must be rerendered after resize or a device-scale change; navigation pauses and queries report stale until then.
- Retained point updates preserve point count and structure. They do not provide general scene mutation or streaming.
- General frontmost multi-mesh picking, exact image texel identity, legends and a command server are outside this alpha scope. Bounded query support remains capability-gated.

The [manual review](manual-pre-release-review.md) and shared release checks must pass against the actual artifact set before publication. Source-tree smoke results and historical captures identify useful regressions, but do not qualify changed wheels.
