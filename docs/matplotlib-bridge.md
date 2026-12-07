# Experimental Matplotlib figure bridge

`vispy2.mpl_bridge` converts an existing Matplotlib Figure into a typed GSP scene.
It is an explicit producer for a fixed source figure, rendered offscreen or hosted
in a window. The caller owns the rendering session. This is an early production
slice of the compatibility study; it does not install a Matplotlib canvas, manager
or GUI backend.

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

A translucent image sharing an axes with other accelerated data uses CPU figure
layers to preserve painter order across native opaque/blended passes. Other data
can stay accelerated if the layer sandwich remains valid. Image-only alpha and
opaque image/scatter compositions remain eligible for typed data rendering.

Large offsets, such as timestamps near 1.7e9, fall back when float32 view precision
would exceed a quarter pixel. Navigation checks precision again and rejects a
zoom that invalidates the existing accelerated representation. Rebuild the bridge
at the intended source limits to obtain the appropriate CPU fallback.

## Controller, ownership and display

`bridge_figure(source, ownership="snapshot")` returns a `MatplotlibController`.
The same controller serves offscreen and hosted use:

- `bridge.render(session)` renders offscreen.
- `bridge.display(session, block=False)` opens a hosted window with pan, zoom and
  resize. Call `session.run()` to enter the event loop, or pass `block=True`.
- `bridge.resize(session, width, height, device_scale=1.0)` requests a new size.
- `bridge.close()` ends only the producer's frame subscription. The session stays open.

A controller attaches to one session. The session must advertise
`scene.frame_outcomes.v1` in both ownership modes; older sessions are rejected with
a `TypeError` rather than run without outcome reporting.

Each accepted frame carries CPU decorations, plot rectangles and views for the
same limits and size. Shared-axis limits propagate through the producer;
contradictory limits are rejected. Data visuals and their immutable payloads stay
retained through navigation and resize. Full-size decoration layers are replaced.

### Snapshot ownership (default)

The source figure is left as it was. The controller borrows it to prepare each
frame, then restores its canvas, visibility, limits, positions, layout policy,
resolved scalar limits, mapped collection colors and subplot defaults, including
when a source draw fails.

```python
with gsp.open_session("datoviz") as session:
    with bridge_figure(source) as bridge:
        bridge.render(session)
        bridge.resize(session, 733, 437, device_scale=1.25)
        print(source.get_size_inches())  # unchanged
```

### Live ownership

With `ownership="live"`, the source figure follows what the session accepts:

```python
with gsp.open_session("datoviz") as session:
    with bridge_figure(source, ownership="live") as bridge:
        bridge.display(session, block=False)
        session.run()
```

Preparation still borrows and restores the source. Limits, layout, scalar mappings
and size are published to it only after the matching frame outcome is `COMMITTED`;
cancelled or failed frames publish nothing. The source's x/y limit callbacks run
after the complete state has been applied, so a callback does not see half of a
pan or resize.

The source keeps its canvas object, reference DPI and layout engine. Its size in
inches is the logical pixel size divided by the reference DPI; the output scale
affects only a temporary Agg target. Live ownership currently rejects a source
canvas whose device pixel ratio is not 1.

Reflow starts from the same initial layout state every time, so repeated resizes
do not drift under engines such as tight layout.

Use the controller from the thread that created it. Close it before its session.

### Scenes and layout

`bridge.scene` is the standalone, immutable initial export. `bridge.frame_scene`
holds the same initial data with stable outer panel allocations, which hosted and
offscreen rendering use. `bridge.initial_layout` is the initial resolved layout and
`bridge.layout_snapshot` is the latest accepted one.

### Requesting a view

Navigation goes through the session's coordinated frame extension:

```python
view = replace(bridge.scene.views2d[0], x_range=(-1, 3))
session.refresh_frame(
    scene_id=bridge.scene.id,
    expected_revision=session.scene_revision(bridge.scene.id),
    source_generation=0,
    views2d=(view,),  # supply every scene view, in scene order
    reason=FrameReason.NAVIGATION,
)
```

A returned receipt means the session accepted the frame. It does not show that a
window has presented it on screen. Offscreen capture reads back the accepted frame.

### Limits and failures

Keep source data, styles and artist topology fixed while the controller is open.
Source edits require closing it and creating another one. `SOURCE` frame requests
are rejected, and picking, lines and 3D acceleration are outside this scope.

Panel allocations are fixed when the controller is built. Some grid layouts,
particularly reflowing layouts with uneven pixel-sized margins, cannot hold the
plot rectangle inside its allocation at another size. Such a request fails
explicitly; the bridge does not freeze the layout or reduce quality to hide it.
A figure whose initial allocations are unsupported uses CPU layers, with the
reason in `route_report`.

A request rejected during preparation raises and leaves the accepted frame and
source unchanged. A failure while the backend applies a frame, or in publishing the
outcome, holds that scene; a failed resize of a hosted window can hold it too. To
recover, close the controller and render again with a new one.

## Verification and performance

Run the hosted example, or its bounded offscreen checks for initial, navigation
and odd-sized 1.25-scale resize frames:

```console
python examples/matplotlib_controller.py --backend matplotlib
python examples/matplotlib_controller.py --backend datoviz --output output/controller-dvz
```

A hosted Matplotlib window needs an interactive Matplotlib backend. `--frames N`
closes the window after a short smoke run. The same example is the
`mpl-controller` case, "Matplotlib live controller", in the review page.

Published Datoviz RC3 and the preserved development wheel are qualified
separately; a pass on one says nothing about the other.

Run the independent Agg comparison with either adapter:

```console
python examples/matplotlib_bridge.py --backend matplotlib --output output/bridge-mpl
python examples/matplotlib_bridge.py --backend datoviz --output output/bridge-dvz
```

The script saves initial and navigated captures, independent references and a
JSON route/timing report. Image interior controls check orientation and alpha;
typed-visual controls prevent an all-CPU path from passing as acceleration.
Inspect actual candidate images on both backends before release acceptance.

Construction defaults to the guarded `Figure.draw_without_rendering()` path.
This public Matplotlib method resolves layout and scalar mappings without drawing
the initial figure pixels. It does not hide data artists or replace their draw
methods. Decoration capture still renders real Agg pixels afterward.

`bridge_figure(source, fast_layout=False)` forces the full Agg baseline.
`bridge.startup_report` explains the requested mode, actual `strategy` and reason.
Unqualified artist/layout types, recognized draw overrides, draw-event callbacks,
filters, nonlinear axes, rasterization settings or a missing layout-only API use
`full_agg`. Stock linear colorbars qualify; nonlinear colorbar axes conservatively
fall back. Arbitrary class-level monkeypatching of Matplotlib is outside this
qualification contract. Startup selection and CPU/GPU data routing are separate:
layout-only startup can still lead to an all-CPU figure.

Layout-only drawing still processes source data. In particular, Matplotlib
resamples images before its disabled image-output call, so this change primarily
improves scatter startup and makes no large-image speed guarantee.

`bridge.timings` separates initial layout/full drawing, extraction, routing,
decoration capture, scene construction, session rendering and subscription. The
unused initial-draw duration is zero; the selected duration includes qualification.
Use the fresh-process profiler for imports, session opening and waited first
capture as well:

```console
python tools/profile_mpl_bridge.py --backend matplotlib --strategy fast --output output/startup.json
```

Native profiling additionally requires `--gpu-lock` pointing to the shared lock
used by other GPU workstreams, and a display (or `xvfb-run`). `--strategy full`
selects the baseline, `--points 1000000` selects a larger scatter, `--case image`
selects a nearest-sampled image, and `--python` selects an installed candidate
environment. Every sample uses a new process; reports retain runtime stderr.
No timing threshold is used as a correctness test.

The December 7 startup qualification passed 37 new startup regressions and
the complete 406-test VisPy2 suite from installed wheels. Initial and navigated
scatter, upper/lower images and shared axes were compared with independent Agg
references on Matplotlib, published Datoviz RC3 and the preserved `9a4178116`
development wheel. Independent cases also cover unresolved norms, legends,
colorbars, tight/constrained layout, shared/inverted axes, draw failures and later
source edits. Matplotlib 3.10.9 and 3.11.2 passed. This is development evidence;
final RC4 release acceptance still requires its exact artifact.

Paired fresh-process measurements on an i9-14900K and RTX 5090, using the
preserved development wheel, reduce 100k-scatter bridge construction from about
378 ms to 71 ms and completed first capture from about 1.06 s to 0.74 s. For
one million points the corresponding figures are about 3.2 s to 0.23 s and
4.0 s to 0.96 s. Warm navigation remains roughly 42–44 ms, including PNG readback.
The 512²-image construction change is small (about 63 ms to 56 ms); image
resampling remains, and repeated development runs showed no consistent gain.

These are medians of three runs per mode, not a cross-machine or GPU-only claim.
The stage clock includes dependency imports but starts after Python startup and
the profiler's standard-library imports. OS/driver/font disk caches are not
flushed. Published RC3 still spends roughly 0.86–0.88 s in its first capture,
versus roughly 0.23 s in the preserved development wheel. That runtime difference
is separate from this producer optimization; the active RC4 checkout was not
measured or modified. Imports and remaining native first-frame work are still
material startup costs. Raw measurements, identities and captures are under
`qualification/2026-12-07-mpl-startup/` in the workspace.

The source study is the read-only `research/matplotlib-compat` checkout at
`670b2874a03897ad4f9fd0d056b90860bdf44951`. Module docstrings record exact reference
paths and blobs. Research code was not merged, and the active Datoviz RC4 lane
is independent of this producer implementation.
