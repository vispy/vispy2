# Experimental Matplotlib figure bridge

`vispy2.mpl_bridge` converts an existing Matplotlib Figure into a typed GSP scene.
It is an explicit offscreen producer for a fixed source figure. The caller owns
the rendering session. This is the first production slice of the compatibility
study; it does not yet install a Matplotlib GUI backend.

```python
from dataclasses import replace

import gsp
from gsp import FrameReason
from matplotlib.figure import Figure
from vispy2.mpl_bridge import bridge_figure

source = Figure(figsize=(6, 4), dpi=100)
ax = source.subplots()
ax.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
ax.set_title("Measured response")

with gsp.open_session("datoviz") as session:
    with bridge_figure(source) as bridge:
        result = bridge.render(session)
        print(bridge.route_report)
        view = replace(bridge.scene.views2d[0], x_range=(-1, 3))
        session.refresh_frame(
            expected_revision=0,
            source_generation=0,
            views2d=(view,),
            reason=FrameReason.NAVIGATION,
        )
```

Install Matplotlib to supply source figures, and the GSP adapter for the session
you select. Importing ordinary `vispy2`, or importing `vispy2.mpl_bridge`, loads
neither Matplotlib nor a concrete adapter. The bridge never calls Datoviz directly.
Use the source figure's owning thread for construction, rendering, navigation and
closure. Close the bridge before its session; closing it leaves the session open.

## Supported data and explicit fallback

The accelerated slice is deliberately bounded:

- Linear, rectilinear 2D axes, including inverted limits and shared-axis navigation.
- Circular, opaque scatter with finite positions, per-point colors and sizes.
  An opaque edge in the face color is represented by its painted diameter;
  different edge colors, dashed edges and transparent scatter remain on the CPU.
- Images with explicit `interpolation="nearest"` or `"none"`, either origin,
  ordinary data transforms and finite extents. Scalar colormaps and image alpha
  are baked into an owned RGBA image. Image sides above 4096 pixels, horizontally
  flipped extents and per-pixel alpha arrays remain on the CPU.

The detached snapshot owns immutable array copies and keeps coordinate precision.
It holds no source artists, transforms, colormaps or renderer handles. GSP points
use screen-pixel diameter; Matplotlib marker area is converted using the source
DPI. Image extent and origin remain separate semantic values.

`bridge.route_report` returns dictionaries containing `artist_id`, `route` and
`reason`. The `gpu` route means the artist became typed GSP data; the selected
adapter determines its actual execution. Selecting the Matplotlib adapter still
uses Matplotlib to draw that data. CPU artists remain in Agg figure layers.
An all-CPU result has no typed data visuals, so it must not be reported as a
successful acceleration.

Unsupported projections, nonlinear scales, overlapping axes, subfigures and
unsafe figure-level painter ordering use a complete CPU figure. A CPU artist
between accelerated artists forces the affected data back to CPU rendering.
This preserves painter order instead of drawing every unsupported artist on top.
Ticks, grid lines, spines, titles and legends keep Matplotlib's draw ordering.

Large offsets, such as timestamps near 1.7e9, fall back when float32 view precision
would exceed a quarter pixel. Navigation checks precision again and rejects a
zoom that invalidates the existing accelerated representation. Rebuild the bridge
at the intended source limits to obtain the appropriate CPU fallback.

## Navigation and ownership

The bridge subscribes to GSP's coordinated frame extension. Each accepted view
change includes freshly rendered CPU decorations for the same view. Shared-axis
limits propagate through the producer; contradictory limits are rejected.
Data visuals and their immutable payloads remain retained during navigation.
`bridge.scene` is the initial immutable scene; accepted navigation state belongs
to the session and its frame receipts.
The source canvas, visibility, limits, positions and layout policy are restored
after capture, including when a source draw fails.

Keep the source figure's data, styles and artist topology fixed while the bridge
is open. Source edits require closing it and creating another bridge. General
mutation, resize, GUI hosting, picking, lines and 3D are outside this milestone.
The bridge rejects source/resize frame requests explicitly. No Matplotlib global
backend or source-window event loop is changed.

## Verification and performance

Run the independent Agg comparison with either adapter:

```console
python examples/matplotlib_bridge.py --backend matplotlib --output output/bridge-mpl
python examples/matplotlib_bridge.py --backend datoviz --output output/bridge-dvz
```

The script saves initial and navigated captures, independent references and a
JSON route/timing report. Image interior controls check orientation and alpha;
typed-visual controls prevent an all-CPU path from passing as acceleration.
Inspect actual candidate images on both backends before release acceptance.

Construction currently includes a full Agg data draw for layout, followed by
decoration capture. That first draw remains a startup cost. The report separates
it from decoration time and warm navigation; end-to-end timings include capture
and GPU readback where applicable. These are not GPU-only frame timings or a
cross-machine speed guarantee. Skipping data during the initial layout draw is
a separate experiment requiring fidelity evidence.

The December 7 development qualification passed 32 bridge contract tests and
the complete 369-test VisPy2 suite from installed wheels. Initial and navigated
scatter, upper/lower images and shared axes were compared with independent Agg
references on Matplotlib, published Datoviz RC3 and the preserved `9a4178116`
development wheel. AI inspection found no clipping, overlaps or seams after
increasing the shared-axis fixture's spacing. This is development evidence;
final RC4 release acceptance still requires its exact artifact.

In two fresh-process runs of a 100,000-point, 600 × 400 scatter on the development
machine (i9-14900K and RTX 5090), bridge first content took about 1.8 s,
versus 0.65–0.68 s for Agg.
Warm navigation took 40–43 ms with native PNG capture/readback, versus 302–312 ms
for Agg redraw. Imports and the full initial Agg draw are included in first
content; OS/driver/font disk caches were not flushed. Startup remains unresolved.
These small samples establish a useful development baseline, not a general
performance claim. Local raw reports and capture identities are preserved under
`qualification/2026-12-07-mpl-bridge/` in the workspace.

The source study is the read-only `research/matplotlib-compat` checkout at
`670b2874a03897ad4f9fd0d056b90860bdf44951`. Module docstrings record exact reference
paths and blobs. Research code was not merged, and the active Datoviz RC4 lane
is independent of this producer implementation.
