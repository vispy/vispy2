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
other work. There is no background GUI thread. Terminal IPython can service windows
between commands; see [Interactive terminal IPython](#interactive-terminal-ipython).
Canvas operations require their owning thread. For static
native images in notebooks, see [Native figures in notebooks](matplotlib-native-notebook.md).

## Interactive terminal IPython

`vispy2.enable_ipython()` is an opt-in for terminal IPython. It keeps native windows
responsive while the prompt waits for input:

```python
import vispy2
vispy2.use_matplotlib_backend()
vispy2.enable_ipython()

import numpy as np
import matplotlib.pyplot as plt

x = np.linspace(0, 10, 1000)
figure, axes = plt.subplots()
line, = axes.plot(x, np.sin(x))
points = axes.scatter([2, 5, 8], [0, 0, 0], edgecolors="none")
plt.show()
```

`plt.show()` returns immediately. Pan or zoom the window, then edit the same artists
in later commands:

```python
line.set_ydata(np.cos(x))
points.set_offsets([[2, 0.5], [5, -0.5], [8, 0.5]])
```

The same window updates when the prompt returns, with one draw per figure however many
artists the command changed. No `draw()` or `plt.ion()` call is needed, and the current
native pan and zoom are kept. `plt.show(block=True)` still blocks.

For ordinary Cartesian 2D figures, you can also add a line, change the number of
points or edit a title at the prompt. When the scene structure changes, VisPy2
opens a replacement native window before closing the earlier one. The Python
figure and artists stay live. The current view is kept on axes whose authored
limits have not changed. Window size, position and focus can reset.

This replacement happens only at the terminal prompt for a shown figure.
Explicit `draw()` and `flush_events()` follow the
[update limits](#authored-updates-and-native-limits). The same limits apply to
3D, polar and fixed-aspect views, adapted scenes, figure layers and axis domains.
Changing the axes layout or adding unsupported artists can still be refused.

A refused update prints one message above the prompt and leaves the last accepted scene
in place. It is tried again after the next edit to that figure, or when you call
`figure.canvas.draw()`, which raises the full error. If a window itself fails, it is no
longer serviced, and other windows continue. Close it with `plt.close()`.

`vispy2.disable_ipython()` removes the hook and leaves open windows alone. They freeze
until the hook is enabled again or the event loop runs some other way.

Limitations:

- Windows are serviced only while the prompt is idle. During a long command, call
  `plt.pause(...)` or `figure.canvas.flush_events()`.
- IPython runs one GUI hook at a time. `enable_ipython()` raises an error if another
  hook is active, such as one from `%gui qt`. Run `%gui` with no argument to remove that
  hook first. If this hook is later removed or replaced, `plt.show()` blocks again.
- Event processing shares the terminal thread, so a slow frame or a large update can
  delay typing.
- Jupyter, `--simple-prompt` and the plain Python prompt are not supported.
  `enable_ipython()` raises `RuntimeError` there. VisPy2 does not depend on IPython.

### Working directly with VisPy2 in terminal IPython

For a native figure, keep the session in a variable. The hook services its windows
while the prompt is idle. After showing the figure, run the update separately.

```python
import vispy2 as vp
import numpy as np
from dataclasses import replace

vp.enable_ipython()
session = vp.open_session("datoviz")
fig, ax = vp.subplots()
points = ax.scatter([.2, .8], [.2, .8], size=40)
fig.show(session=session, block=False)
```

```python
positions = np.array([[.2, .8], [.8, .2]], dtype=points.positions.dtype)
fig.update_point(session, replace(points, positions=positions))
```

The session belongs to you. Run `vp.disable_ipython()` and `session.close()`
when finished. After disabling and re-enabling, show the session again to resume
event processing. A blocking `fig.show()` continues to manage its own session.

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
opaque solid lines, scatters and line markers with exact disc/square/diamond/thin diamond/triangle shapes, bars/bar histograms with optional opaque mitred edges, unfilled step histograms/stairs, flat rectilinear pcolormesh, [solid area fills](matplotlib-gallery.md#bands-and-stacked-areas) including translucent `fill_between`, `fill_betweenx` and `stackplot` bands, unlabelled line contours and tricontours, flat and Gouraud tripcolor triangles, [colour-scaled meshes, scatters and images](matplotlib-gallery.md#colorbars-and-colour-scales) and segment collections (including capped error bars, hlines and vlines) (including multiple artists per axes), or
nearest images with scalar or per-pixel alpha, regular or spanning (GridSpec/`subplot_mosaic`) nonoverlapping grids within the [layout limits](matplotlib-semantic.md#bounded-contract), linear/inverted
views, native labels and guides. Lines preserve finite runs separated by NaN/masked
gaps, widths, solid caps and joins. Step plots support pre, post and mid placement through expanded native path geometry. Supported dashed strokes preserve their pattern. Translucent lines require one
monotone run. A mixed-coordinate reference line must be axis-aligned. For conditional
shading, rectangular bands can span a fraction of the plot in one dimension.

Open crosses, plus signs, stars, polygons and limit carets can use additional
pixel-sized strokes or triangles. Their shape stays fixed on zoom. Line markers also support
unfilled outlines and two-tone fills with a second visible face. Complex paths
and translucent overlapping outlines may be refused. Markers built
from triangles can have different edge antialiasing from Agg.

String categories use the axis mapping, including categories shared between
plots. Offset annotations can use font-relative distances. Figure titles can
align left, centre or right inside a reserved band. Unclipped labels can use
subplot margins. Frameless plots in a row can share the whitespace between
them when the measured labels fit. Supported `axes_grid1` dividers can
position a colour bar next to an image.

For vector fields, `ax.quiver` can draw filled UV arrows at data positions.
Pan and zoom move their anchors. Arrow dimensions are resolved at import,
so recreate the figure to recompute them after a resize. Quiver keys are
unsupported.

Use `ax.add_artist(first_legend)` before creating a second legend.
Keep their boxes separate. Plain legend labels can span multiple lines.

Standard error bars can combine a line, marker, intervals and caps in one legend
entry. A two-value legend anchor can use an explicit outer margin on a single
automatic-aspect plot. Reserve room with `fig.subplots_adjust(right=.7)` before
`ax.legend(loc="upper left", bbox_to_anchor=(1, 1))`. Placement is checked at
the initial size. Recreate the figure if a resize leaves too little room.

For native VisPy2, `ax.errorbar(x, y, yerr=.2, capsize=4)` adds the intervals
and returns their segment visuals. Cap half-length and stroke width are canvas
pixels. Add the central measurements with `ax.scatter(x, y)` or `ax.plot(x, y)`.
Use two rows of nonnegative distances for asymmetric errors.
Unsupported plots raise a diagnostic; there is no implicit raster fallback.

Matplotlib mouse/key/draw/resize callbacks, axes limit callbacks, toolbar/history
parity, picking, canvas timers, `FuncAnimation` and live notebook figures are not provided;
3D is limited to the [mplot3d profile](#mplot3d-native-3d) below.
User canvas callback registration is rejected except for `close_event`. The
ordinary Matplotlib backend remains the appropriate choice for callback-driven
scripts. This backend does not patch Matplotlib artist classes globally.

## mplot3d (native 3D)

Figures whose axes are all `Axes3D` compile to native 3D panels with the same
one-line backend entry. Each axes becomes one `View3D` with a `DataBox3D` and one
`Axes3DGuide`. The data box is the axes limits, including Matplotlib's margins,
together with `_box_aspect`. Source coordinates stay float64 and are never
projected on the CPU. The camera ports Matplotlib's elevation, azimuth, roll,
focal length and `dist` to an orthographic or perspective camera that matches
Matplotlib's data projection. Native navigation then orbits that camera.

The camera fills the whole native panel, which is larger than the axes box so
that guide text fits. Panel edges are whole pixels. An orthographic camera is
exact for any panel. GSP perspective has no lens shift, so a perspective panel is
centred on the point where Matplotlib's view axis meets the screen. That point
sits slightly off the box centre, because Matplotlib's projected window is not
symmetric. The camera then looks along Matplotlib's view axis, and projected
points land within 0.05 px of Matplotlib's. If an axes box touches the figure
edge, no such panel can cover it. That panel stays centred on the box, the
camera aims at the box centre (under 1 px), and the importer reports the
adaptation.

Both GSP backends project 3D data across the allocated plot viewport rather
than adding Matplotlib's default subplot inset. A panel title reserves a band
above that viewport; camera aspect and reference projection use the resulting
plot rectangle. Native and reference title metrics can reserve different band
heights, so compare projected points against each backend's actual plot rectangle.

Supported:

- `Axes3D.bar` for planar rectangles at fixed depths. Solid `bar3d` boxes remain unsupported.
- `plot` lines with NaN gaps and disc/square/diamond markers;
- one stock axes legend linked to plotted 3D lines per panel. Matplotlib resolves
  `loc="best"` at import. The named location stays fixed during orbit and the
  session must support `guide.legend.v1`. Matplotlib keeps copies of the handles.
  A proxy with the same label and matching style in the same position is
  indistinguishable from the plotted line and links to that line.
- `scatter` with per-point colour, size and face-coloured edge, kept in source order;
- stock unfilled `contour` and `tricontour` with solid opaque lines. The importer
  reads the original 3D vertices after Matplotlib applies `zdir` and `offset`.
  Disjoint runs remain separate, closed loops keep a round seam join, and
  empty levels consume their colour and width slots without drawing a path.
  Open miter joins retain each level's width-dependent miter limit. The live
  camera projects those DATA coordinates during orbit. Collection offsets
  applied after projection must be a single unmasked zero pair.
- simple planar `Poly3DCollection` fills, including concave `fill_between` regions.
  Triangulation uses a local projection to choose indices into the original
  float64 DATA vertices. It keeps face winding and RGBA, so a translucent fill
  contributes once at each interior point. Consecutive duplicates and repeated
  closing points are ignored when choosing triangles. Rings requiring ear clipping
  are limited to 4096 distinct consecutive vertices per face. Convex surface
  quads and nonplanar surface faces retain their triangle fans.
- `plot_surface`, `plot_trisurf` and `plot_wireframe` with flat face colours
  (including shaded colours).

Faces and opaque data are depth-tested natively. Matplotlib's painter
approximation is not emulated, so intersecting surfaces cut correctly.

The native guide owns panes, grids, tick labels and axis labels. Labels follow
their native placement rule: for example, Z ticks sit on the leftmost projected
edge. Ticks are native camera-dependent auto ticks unless the script set them
explicitly. A stock major `LinearLocator` without presets also becomes explicit
ticks. Its 1 to 64 values and visible plain labels stay fixed as the camera
moves around the imported data box. Each locator must belong to one axis.
Minor ticks, offset text and labels exceeding 127 UTF-8 bytes are refused
on this path. Automatic tick labels show absolute values. Matplotlib's offset text
(such as `+1e5`) is not drawn, and the importer reports that as an adaptation.
Titles are native text at Matplotlib's title anchor. Each panel clips its guide
text. In tightly packed multi-axes figures, a label that Matplotlib would let
spill into the neighbouring axes can therefore be cut at the panel edge.

A completed one-shot `fig.tight_layout()` can leave a stock inactive placeholder.
The importer keeps the resulting axes boxes when they fit inside the figure and
the panels do not overlap. Active layout engines remain unsupported.

Rejected with a stable `mpl.mplot3d.*.unsupported` code (there is no 2D or
raster fallback):

- reversed limits;
- a non-Z vertical axis;
- `axlim_clip`;
- nonlinear scales;
- `computed_zorder=False`;
- `depthshade`;
- translucent lines and markers, or translucent fills without native depth ordering;
- dashed lines;
- stroked polygon edges, compound paths and self-intersecting, self-touching or numerically ambiguous planar fills;
- unmatched proxy, non-line and custom 3D legends, shadows and explicit legend anchors;
- figure-level titles and artists;
- filled or labelled contours, custom clipping, dashed or translucent contours,
  and closed loops with non-round joins;
- `text`, `bar3d`, `voxels` and `quiver`;
- math tick labels and major locators other than `AutoLocator`, `FixedLocator`
  and the supported `LinearLocator` (math axis labels and titles carry
  GSP `MATHTEXT`; see [math text](matplotlib-semantic.md#math-text));
- untested Matplotlib versions (`mpl.mplot3d.version.untested`).

Old runtimes without `view3d.data_box.v1` and `guide.axes3d.v1` are refused
with `mpl.mplot3d.capability.missing`. Authored updates of 3D figures are refused.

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

## Twin and secondary axes

[Twin and secondary axes](matplotlib-semantic.md#twin-and-secondary-axes) and top/right sides need a session that advertises the three GSP capabilities: `view2d.multi_axis.v1`, `view2d.secondary_axis.v1` and `guide.axis.sides.v1`. A session without them refuses the figure at start with `mpl.axes.capability.missing`, naming the missing GSP codes. The importer never grants a capability itself. The current Datoviz runtime does not advertise them yet: the native AXES-2 audit items are still open.

Once a session supports them, native navigation moves each twin range with its view, as GSP's `navigate_axis_domains` rule prescribes. An authored change to a twin range, an axis side or a secondary axis after the figure is shown is refused with `mpl.axes.update.unsupported`; recreate the figure instead.

## Static transform panels

[Static panels](matplotlib-semantic.md#static-transform-fallback-x5) are ordinary linear views over Matplotlib's projected plane. `figure.canvas.adaptations` lists their `transform.producer_static.v1` records. Such a figure is never counted as live native support.

- **Navigation.** It follows `ax.can_pan()` and `ax.can_zoom()`. GSP e92 has no per-View2D navigation policy, and the Datoviz adapter enables pan and zoom on every view at `show()`. A window for a static panel that forbids either gesture is therefore refused with `mpl.transform.static.navigation.unsupported` (the Hammer and other geographic projections forbid both). Offscreen capture and `savefig` still work. Panels that allow both gestures pan and zoom the projected plane, and their ticks stay frozen.
- **Read-out.** `figure.canvas.source_readout(panel, view_xy)` returns exact source coordinates for linear panels. A static panel gets `InverseStatus.UNSUPPORTED` and no coordinates.
- **Limit sync.** `sync_native_limits()` is refused with `mpl.transform.static.sync.unsupported`, because projected limits are not source limits.

## Polar axes

[Polar axes](matplotlib-semantic.md#polar-axes-p7) need a session that advertises `transform.polar.v1` and `guide.polar.v1`. The panel draws live projected geometry from DATA `(theta, r)` positions, and `figure.canvas.adaptations` stays empty.

- **Navigation.** GSP v1 turns native polar navigation off and skips projected views when it enables pan and zoom, so a polar panel does not respond to gestures. VisPy2 does not emulate them.
- **Query.** A DATA-scope query reports the source row and the exact float64 `(theta, r)` under the cursor. Points in the hole or outside a sector miss.
- **Authored updates.** GSP refuses retained range updates on fixed-aspect views (`GSP_VIEW2D_ASPECT_UNSUPPORTED`), so changing a polar axes after the figure is shown is refused; recreate the figure instead.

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
