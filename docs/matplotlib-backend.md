# Experimental pyplot backend

This page describes the legacy hybrid implementation. For native semantic
interaction use the [one-line native backend](matplotlib-native.md). The
[native backend plan](matplotlib-native-plan.md) makes detached semantic import the
primary direction and freezes further hybrid feature/performance work. Native mode
will not silently fall back to this backend. Existing APIs remain available pending
an explicit migration.

`module://vispy2.mpl_backend` is an optional Matplotlib backend that presents ordinary
pyplot figures through GSP sessions. It is experimental and bounded to scatter and image
scripts. Nothing selects it unless you do, and the semantic VisPy2 API and the
[caller-owned bridge](matplotlib-bridge.md) do not depend on it.

```python
import matplotlib

matplotlib.use("module://vispy2.mpl_backend")
import matplotlib.pyplot as plt

fig, ax = plt.subplots()
points = ax.scatter([0, 1, 2], [1, 0, 1], edgecolors="none")
ax.set_ylim(-0.5, 2.5)

plt.show(block=False)
points.set_offsets([[0, 0], [1, 2], [2, 0]])
plt.pause(0.1)
plt.show()  # block until the windows are closed
```

Install Matplotlib and a GSP adapter that matches this VisPy2 revision. Which artists
become typed GSP data, and which stay in CPU figure layers, follows the
[bridge's routing rules](matplotlib-bridge.md#supported-data-and-explicit-fallback).

## Sessions

Each figure owns one session, opened on its first draw or show. Datoviz is the default.
To choose another way of opening sessions, call `configure()` while no figure is open:

```python
import gsp
from vispy2 import mpl_backend

mpl_backend.configure(session_factory=lambda: gsp.open_session("datoviz"))
```

The factory takes no arguments and must return a **new** session each time. Ownership
transfers to the backend, which closes the session with its figure. `configure("name")`
selects a GSP backend by name.

The GSP Matplotlib reference adapter cannot show a window here: its windows go through
pyplot, which is this backend, so `show()` refuses it. Use `savefig` for a Matplotlib
rendering, or Datoviz for a window.

The source canvas keeps a device pixel ratio of 1, so figure size and DPI mean the same
on every monitor. Monitor scaling belongs to the GSP render target.

## Windows and redraws

- `plt.show(block=False)` opens windows and returns; `plt.show()` blocks until they close.
- `plt.pause(seconds)` processes window events and pending redraws.
- `fig.canvas.draw_idle()` requests one redraw at the next pause or event flush. Before the
  first render it does nothing, so plotting commands alone open no session.
- `plt.close(fig)`, or closing its window, releases that figure and its session. Other
  figures stay open.

Use each figure from the thread that created it. Its session must provide `show()`
and `process_events()` for a window, and `capture()` for capture.

If a presentation is held (`gsp.FrameHeldError` from event processing), the next
draw renders the figure again in full, and a shown window may reopen. If that render
fails, the next draw retries it with the preserved source changes.

## Updating data

Use ordinary setters such as `set_offsets`, `set_facecolor`, `set_sizes`, `set_data` and
`set_clim`. An in-place array edit does not mark the figure stale, so request it:

```python
offsets = points.get_offsets()
offsets[:, 1] += 0.1
fig.canvas.invalidate()
fig.canvas.draw_idle()
```

Same-shape scatter and image changes are retained. Structural, style or routing changes
are classified again and rendered in full; the shown window is then requested again and
may reopen. A resize that arrives while source changes are pending also leads to a full
render. See [source updates](matplotlib-bridge.md#source-updates).

Limits set in code, such as `ax.set_xlim`, are source changes published at the next
redraw. Pan and zoom in the window are navigation: accepted limits are written back
to the figure. Navigation is ignored while source changes are pending.

The figure keeps its first exported data and layers in memory while it is open, besides
the current ones. Allow for that cost with large arrays or images.

## Export and capture

`fig.savefig(...)` is Matplotlib's own CPU export of the source figure. It is not a capture
of the window and promises no parity with it.

`fig.canvas.capture_png_bytes()` returns a completed GSP readback encoded as PNG. It does
not show that a window has physically presented that frame.

## Diagnostics

- `canvas.route_report`: the `gpu` or `cpu` route of each data artist, with a reason.
- `canvas.timings`: durations of bridge stages, in seconds.
- `canvas.update_stats`: operation counts reported by the session. These are logical
  operations, not bytes transferred to a GPU. It is empty if the session reports none.
  Counts restart with each full render.
- `canvas.render_epoch`: zero before the first render, then increasing with each full
  render.
- `canvas.diagnostics`: reasons for full renders, and source limit callback or outcome
  listener failures. These failures do not reject the accepted frame.

## Limits

This is not a general interactive Matplotlib backend. Toolbars, picking, full Matplotlib
event delivery, canvas timers, `FuncAnimation` and 3D parity are deferred;
`canvas.new_timer()` raises `NotImplementedError`. `draw_event` is
emitted for accepted draws, but its `renderer` is `None`, so callbacks that draw with a
renderer will not work. A figure routed entirely to the CPU may have no semantic view, so
its window can be static, without pan or zoom.

## Example and profiling

```console
python examples/matplotlib_backend.py
python examples/matplotlib_backend.py --frames 50
python examples/matplotlib_backend.py --output output/pyplot-backend
python examples/matplotlib_backend.py --backend agg --output output/pyplot-agg
```

`--output` saves initial, navigation and data-update frames with a `report.json`, without
opening a window. The example is the `mpl-backend` review case, "Matplotlib pyplot
backend"; its Matplotlib column is the Agg run.

```console
python tools/profile_mpl_backend.py --strategy agg --output output/pyplot-profile
```

The profiler measures each run in a fresh process; `--strategy datoviz` selects this
backend. It takes no GPU lock, so wrap native runs in the shared `flock` lease.

The December 2026 installed-wheel qualification used three fresh processes per
workload and backend, with three warm samples per process. Median warm data-update
times, including setters, drawing and completed PNG readback, were:

| Workload | Agg | Datoviz |
|---|---:|---:|
| 100k scatter points | 388 ms | 153 ms |
| 1M scatter points | 2,993 ms | 278 ms |
| 256 × 256 scalar image | 62 ms | 93 ms |
| 1024 × 1024 scalar image | 126 ms | 182 ms |

These are results from one Linux host with an RTX 5090, Python 3.13 and Matplotlib
3.11, using the preserved development runtime. They are not portable performance
promises. All native series kept their render epoch and route classification;
source view updates added no point/image uploads, and data changes used retained
updates. Decoration layers still use CPU rendering. Source limit setters are
SOURCE frames, not measurements of native pan/zoom latency.

In that initial run, large scatter updates benefited, while images did not. First completed frames
also pay session and bridge setup: roughly 427 ms for 100k scatter and 371 ms for
the smaller image, compared with Agg's 401 ms and 94 ms. These measurements do not
establish physical presentation latency or raw GPU transfer bandwidth.


### Image capture follow-up

A separate profile found that much of the apparent image-update regression was
PNG encoding for the benchmark's completed readback. For a 1024 × 1024 source
image in an 800 × 600 figure, the old capture spent about 104 ms in compression,
compared with 68 ms preparing the source/decorations and 5 ms rendering/readback.
The preparation pass also resamples the source image before disabled drawing;
there is still useful CPU work to remove, with layout fidelity preserved.

GSP now uses zlib level 1 for low-latency, lossless PNG capture. It adds no
dependency, cache or invalidation policy. Identical pixel content was verified
across 54 before/after captures, including alpha. Encoded byte size may change;
the 256-image test PNG grew by about 22%, while the 1024-image PNG became smaller.

A paired rerun with the same host, preserved native runtime and three fresh
processes per backend/workload measured these median warm data updates:

| Source image | Agg | Old Datoviz capture | Fast lossless capture |
|---|---:|---:|---:|
| 256 × 256 | 62 ms | 90 ms | 70 ms |
| 1024 × 1024 | 126 ms | 184 ms | 113 ms |

These totals still include PNG readback. The change improves capture/export;
it does not speed up ordinary window updates, which do not encode screenshots.
The smaller image remains slower than Agg in this test. Upload/coordination work
is much smaller than CPU preparation and compression; no raw GPU bandwidth or
physical presentation claim follows from these measurements.


### Frame preparation and copying

Qualified stock 2D frame updates now resolve geometry through Matplotlib's public
layout-engine, aspect and tight-bounding-box APIs, instead of drawing source data
with output disabled. Initial export keeps the established path. No data artist
is hidden or has its drawing method replaced during geometry preparation.
Unresolved/custom scalar mappings, custom formatters/locators, effects, and artist property/stale callbacks
use the existing draw path. Colorbars and other locator-driven layouts also retain
that fallback.

Source payloads have controller-owned tokens. Matplotlib's `stale` flag alone is
not a revision: `set_array` can omit it, and an external draw can clear it. Tokens
hold source array references and scalar mapping metadata; buffers that setters can
retain, such as sizes and edge widths, receive content revisions. Contiguous style
buffers are hashed directly; strided style buffers may need a temporary copy.
Accepted tokens and detached payloads advance together only after a committed
frame. Failed frames keep the prior cache. Explicit invalidation and forced refresh
bypass reuse, and geometry, clipping, effects and routing are checked every frame.

View-only source updates can reuse immutable position/color/image snapshots and
typed visuals. Actual data replacement still converts and copies the new payload.
Use `invalidate_source()` or `canvas.invalidate()` after in-place array edits;
this remains the supported way to announce edits that normal setters do not expose.


In the paired installed-wheel follow-up (same host and runtime as above, three
fresh processes and three warm samples each), image data updates measured about
59 ms for 256² and 85 ms for 1024², versus Agg's 61 ms and 127 ms. The 1M-point
programmatic view update fell from 212 ms to 160 ms; replacing all of its data
remained around 250 ms. All 36 before/after frame pairs were pixel-identical and
kept the same render epoch. These remain capture-inclusive timings; the benefit
comes from preparation and reuse, with no change to GPU allocation policy.
