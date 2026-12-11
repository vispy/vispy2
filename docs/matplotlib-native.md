# Native Matplotlib backend

Enable the bounded native backend before importing pyplot:

```python
import vispy2
vispy2.use_matplotlib_backend()

import matplotlib.pyplot as plt

figure, axes = plt.subplots()
points = axes.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
axes.set(xlim=(-1, 3), ylim=(-1, 2), title="Measurements")
plt.show()
```

The equivalent standard selection is
`matplotlib.use("module://vispy2.mpl_native")`, before pyplot or figure creation.
The convenience helper rejects late selection rather than closing existing figures.
Use paired development GSP/VisPy2 wheels: this backend requires GSP's
`scene.update.retained_2d.v1` extension and an installed native adapter.
The legacy `module://vispy2.mpl_backend` and live hybrid bridge have been removed.

## Ownership and interaction

The canvas compiles at an explicit draw/show boundary using the
[detached semantic importer](matplotlib-semantic.md). A manager owns one GSP
session, which renders an ordinary scene with native views and guides. Native
pan, zoom and resize do not call Matplotlib drawing, layout, transforms or a
producer frame preparer. Native navigation makes no Python-facing point/image
payload uploads. No hybrid controller is imported or used.

Pyplot retains the authored Figure for subsequent Python edits. The compiled
scene contains no source references; native interaction uses native state only.
The manager closes its session on native window close or `plt.close()`.
`plt.show()` services all native windows until closed, following Matplotlib's
blocking defaults. `plt.show(block=False)` opens windows and returns. In a script,
use `plt.pause(...)` or `figure.canvas.flush_events()` to service them while doing
other work. There is no background GUI thread or automatic notebook/IPython input
hook in this profile. Canvas operations require their owning thread. For static
native images in notebooks, see [Native figures in notebooks](matplotlib-native-notebook.md).

## Authored updates and native limits

`figure.canvas.draw()` compiles an authored change immediately. `draw_idle()`
coalesces requests until the next event-loop turn, flush or pause. Supported
same-shape point/image/path value updates retain native resources. Unchanged payloads
are reused. Data updates preserve the current native pan/zoom unless an authored
axis range explicitly changed. Each range is reconciled independently. Public source limit-change signals are
observed during authoring, so an explicit same-value `set_xlim`/`set_ylim` can reset
a native pan. Source edits made with `emit=False` are detected by changed values;
same-value requests with signals suppressed have no observable source change.

This initial profile rejects changes to panel layout, guides/titles, topology,
point count, path vertex count/gap partition, bar count/grouping, stroke cap/join style, image dimensions or storage kinds. Clearing/replacing source axes
after show also requires recreating the figure. Unsupported changes are rejected
before native mutation, leaving the last accepted scene visible. Fix the source
and draw again, or close and recreate the figure for a different structure.
A native mutation failure closes the session, rather than presenting partially
committed semantic state; recreate the figure after such a failure.

Matplotlib limit getters report authored limits. They do not automatically track
native dragging. Read `figure.canvas.native_views` for current native `View2D`
values. At an explicit Python boundary, `figure.canvas.sync_native_limits()`
copies native limits into source axes without emitting axes callbacks. It requires
that no authored changes are pending. This is intentionally outside the input loop.
Native resize does not rewrite the authored Figure size.

## Supported profile and output

The supported artists, layout, ticks and adaptations are exactly the bounded
[semantic import contract](matplotlib-semantic.md#bounded-contract): qualified
opaque solid lines, scatters and line markers with exact disc/square/diamond/triangle shapes, bars/bar histograms with optional opaque mitred edges, unfilled step histograms/stairs, flat rectilinear pcolormesh, opaque fill_between/stackplot bands, unlabelled line contours and tricontours, flat tripcolor triangles, colour-scaled scatters/images with vertical colorbars and uncapped segment collections (error bars, hlines/vlines) (including multiple artists per axes), or
one nearest image per axes, regular or spanning (GridSpec/`subplot_mosaic`) nonoverlapping grids of up to nine axes, linear/inverted
views, native labels and guides. Lines preserve finite runs separated by NaN/masked
gaps, widths, solid caps and joins. Step plots support pre, post and mid placement through expanded native path geometry. Dashed lines, other marker shapes,
transparent lines and translucent or masked images mixed with other artists are rejected (one opaque image per axes may share it with other opaque artists).
Unsupported plots raise a diagnostic; there is no implicit raster fallback.

Matplotlib mouse/key/draw/resize callbacks, axes limit callbacks, toolbar/history
parity, picking, canvas timers, `FuncAnimation`, live notebook figures and 3D are not provided.
User canvas callback registration is rejected except for `close_event`. The
ordinary Matplotlib backend remains the appropriate choice for callback-driven
scripts. This backend does not patch Matplotlib artist classes globally.

`figure.savefig(...)` explicitly uses Matplotlib's CPU writers, including PNG,
SVG and PDF. It does not open a native session and promises no pixel parity with
the adapted native window. It exports authored limits; synchronize them explicitly
if native limits are wanted. `figure.canvas.capture_png_bytes()` instead returns
a completed native PNG readback. Readback is not a physical presentation timestamp.

Use `python examples/matplotlib_native.py` for the one-line entry point itself.
The review case `mpl-native` compares it with ordinary Matplotlib, while
`mpl-semantic` remains the accepted explicit-compiler example. The reference uses
standard QtAgg controls: select its toolbar Pan/Zoom tools for interaction.

The backend selection is one call, not a universal speed guarantee. See the
[implementation plan](matplotlib-native-plan.md#performance-claims-and-qualification)
for required comparisons against ordinary Matplotlib, and the scoped existing
[snapshot measurements](matplotlib-semantic.md#initial-performance-qualification).

Bar heights, positions and face colors update in place when the rectangle count and grouping stay fixed.

See [the gallery adaptations](matplotlib-gallery.md) for ten runnable comparisons and the next compatibility increments. Shared axes, spanning/overlapping panels and incomplete grids remain unsupported.

## Initial facade performance

A 2026-12-08 Linux/NVIDIA qualification used one million opaque points with varied
colors and a 1024² image. Three-sample medians, including completed PNG readback
and encoding, were:

| Operation | Native facade | Ordinary Agg |
| --- | --- | --- |
| Resident view navigation snapshot | 17.6 ms | 3.50 s |
| Source-authored limit change, draw and snapshot | 204 ms | 3.48 s |
| Source-authored point/image replacement, draw and snapshot | 201 ms | 3.47 s |

Resident native navigation updates native view state without recompilation. That
approximately 200× snapshot result is distinct from the approximately 17× authored
update results: explicit source draws still compile the bounded Figure. Native
first completed output took 511 ms after source authoring, including 202 ms of
compilation, versus 3.77 s Agg. These are observational single-host timings with
adapted native styling/layout, not pixel parity or universal acceleration claims.

A separate real-window 120 Hz drag over 1.2 seconds observed 33 content changes
on the native path and none during motion with ordinary QtAgg, sampled at 30 Hz.
This establishes visible progress for this large workload, not an FPS multiplier.
Small QtAgg figures can already be responsive.

Keeping the authored Matplotlib Figure has a memory cost: peak process RSS for
this qualification was about 776 MiB native versus 307 MiB Agg. Source data,
immutable scene copies and driver allocations remain resident; this is not a
zero-copy claim. The native runtime was the same frozen RC4 development library
identified in the semantic qualification. Source-driven incremental compilation
and host-memory reductions are subsequent work, separate from the input loop.

## Solid lines and mixed samples

The same backend-selection call supports ordinary `axes.plot(...)`. Multiple
opaque solid lines and separate scatter artists preserve Matplotlib's stable
painter order (z-order, then insertion order). Finite line runs become independent
GSP subpaths; isolated vertices do not draw a line. Line geometry and stroke
widths/colors update on explicit draws while native camera movement stays source-free.
The vertex count and each subpath length must remain fixed during retained updates;
changing gap structure or adding/removing artists requires a new figure.

```console
python examples/matplotlib_lines.py --case lines --backend datoviz
python examples/matplotlib_lines.py --case mixed --backend matplotlib
```

The `mpl-lines` and `mpl-mixed` review cases compare ordinary QtAgg with this native
path. This extension has automated qualification; earlier scatter/image approvals
do not imply maintainer acceptance of the new line cases.

For two million total line vertices plus 50,000 scatter samples, a Fractal RTX 5090
checkpoint measured about 25 ms native versus 297 ms ordinary QtAgg for completed
resident-view snapshots. Full authored data replacement was slower natively
(about 1.14 s versus 310 ms), and peak process RSS was substantially higher.
These are three-sample completed-readback observations with adapted native layout,
not FPS or a universal speed claim. See the [line performance checkpoint](../handoffs/NATIVE_LINE_PERFORMANCE.md)
for exact revisions, methodology, profiling boundaries and the remaining native
frame/memory investigation.

## Dense lines and opt-in representations

The default is STROKED. A figure emits at most one
`vispy2.DenseLinePerformanceWarning` when dense lines remain stroked. It names the
lines, counts their samples and explains eligibility or native fallback reasons.
A figure that starts sparse may warn after a later authored update. No Matplotlib
work or source-array scan is added to native navigation.

For eligible dense signals, select before importing pyplot:

```python
import vispy2
vispy2.use_matplotlib_backend(line_rendering="envelope")
import matplotlib.pyplot as plt
```

This preference is global, but each line is assessed separately. Sparse and
ineligible lines retain STROKED. ENVELOPE requires a recent RC4 runtime exposing
Datoviz's path line-mode API; older runtimes reject the explicit opt-in rather
than silently accepting it. The default continues to work on RC3.

ENVELOPE is a reduced display representation for monotone-x, planar, uniformly
styled opaque lines in a native 2D view. It is not a guarantee of matching stroke
caps, joins or anti-aliasing, and it does not support item picking. Native queries
on the envelope return UNSUPPORTED. Data remains available for authored updates.

`line_rendering="auto"` lets Datoviz use its calibrated choice. It may keep STROKED
when the particular workload/device is uncalibrated. The warning then explains
that fallback; it never promises a performance multiplier.

Both density tests must pass: 100,000 samples and 100 samples per framebuffer
pixel of panel width by default. These are configurable advisory heuristics, not
latency predictions. Width is fixed at publication, using the panel allocation
(or a consumed plot layout); resizing does not recompute the density policy.

```python
vispy2.use_matplotlib_backend(
    dense_line_min_samples=200_000,
    dense_line_samples_per_pixel=150,
    warn_dense_lines=False,  # Optional suppression; ordinary warnings filters also work.
)
```

Advanced callers can configure `gsp.PathRenderingOptions` on their own session
factory. Do not combine a factory with `mpl_native.configure(path_rendering=...)`:
the factory owns its session configuration. Optional public
`gsp.PathRenderingSession.path_rendering_reports()` distinguishes the policy,
requested mode, effective emitted mode and fallback reason per visual. Effective
mode is unknown until the current values have been emitted. Eligibility is
recomputed only during publication/authored value replacement.
