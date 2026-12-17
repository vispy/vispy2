# Desktop benchmarks

These benchmarks compare ordinary Matplotlib (`QtAgg`) with `vispy2.enable_matplotlib()` on the same seeded pyplot figure and the same scripted zoom. They report the latency of each **completed** frame. Throughput counts completed updates over the entire measured loop, including per-frame view checks, then takes the median across processes. This measures application throughput independently of physical display refresh.

## Run

Run from the `vispy2` directory, in an environment with Matplotlib, Pillow, PySide6, `gsp-core`, `gsp-datoviz` and Datoviz. `--output` must be new or empty.

CPU-only smoke test, without native rendering:

```console
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m benchmarks.desktop \
  --output /tmp/bench-cpu --backends qtagg --scenarios offscreen-authored \
  --sizes 10000 --repeats 1 --warmup 1 --frames 4 --steps 4
```

Minimal GPU smoke test, opening windows:

```console
PYTHONPATH=src python -m benchmarks.desktop --output /tmp/bench-smoke \
  --sizes 10000 --repeats 1 --warmup 2 --frames 8 --steps 8
```

Publication run, on an idle machine with windows floating, unscaled and unobscured:

```console
PYTHONPATH=src python -m benchmarks.desktop --output ../qualification/desktop-benchmark \
  --workloads scatter scatter-colors line image --sizes 10000 100000 1000000 \
  --repeats 5 --warmup 10 --frames 120 --steps 60 --present-mode mailbox \
  --host-label "CPU, GPU, driver version, display and refresh rate"
```

Then check that `publication.ready` is true in `results.json`, and look at the paired files in `images/`. The exit status is 1 if any process failed. Failed cases stay in the JSON, with logs in `runs/`.

The optional `window-wheel` scenario injects real wheel events through XTest. It moves the pointer and takes focus, so use a dedicated X11 display:

```console
PYTHONPATH=src python -m benchmarks.desktop --output /tmp/bench-wheel \
  --backends native --scenarios window-wheel --sizes 1000000 --allow-input-injection
```

Tests: `PYTHONPATH=src python -m pytest benchmarks/tests`

## Scenarios

| Scenario | QtAgg | Native | Timed work |
| --- | --- | --- | --- |
| `offscreen-authored` | yes | yes | `set_xlim`/`set_ylim`, `canvas.draw()`, PNG readback |
| `offscreen-resident` | no | yes | GSP view update, PNG readback |
| `window-authored` | yes | yes | `set_xlim`/`set_ylim`, `canvas.draw_idle()`, completed window frame |
| `window-resident` | no | yes | GSP view update, completed window frame |
| `window-wheel` | no | yes | X11 wheel event, native controller, completed window frame |

- **Authored** scenarios run the same script on both backends. The native backend recompiles the figure for every limit change. This is the like-for-like comparison.
- **Resident** scenarios change the view through the public GSP session, as retained navigation does, without recompiling. The reference is authored QtAgg, because QtAgg redraws the figure for any view change. Say so when you quote these ratios (`same_script: false`).
- **Offscreen** results are redraw plus readback times. Do not call them interactive.

## Completed frames

- **QtAgg, offscreen:** the Agg draw has returned and its pixels are encoded as PNG.
- **Native, offscreen:** `capture()` has returned GPU pixels encoded as PNG. Both sides use zlib level 1 without row filters.
- **QtAgg, window:** the Agg draw has finished, and a later Qt paint event has been processed. Exactly one Agg draw per frame is required.
- **Native, window:** `process_events()` has returned. In the Datoviz source, a one-frame `dvz_app_run` submits the frame, then waits for the device to be idle. Because that call hides dropped frames, the child runs with `DVZ_APP_FRAME_TIMING=1` and fails unless each event-loop turn produced one accepted-frame report. The reporting cost is included in native times.

After each frame, outside the timed interval, the live view must match the requested one.

## Method

Every case and repetition is a separate process, in seeded shuffled order within each repetition. Warmup frames are discarded. Summaries give percentiles over all frames and the spread of process medians. p99 is omitted below 100 samples. Both backends use an empty `matplotlibrc`, a 900×600 figure and a Qt scale factor of 1.

`scatter` uses one colour, which lets Agg use its fast marker path; `scatter-colors` gives every point its own colour. `size` counts points, line vertices or image pixels.

The data hash, read back from the Matplotlib artist, must match across runs. Three views per case are captured in the first repetition. Blank or differently sized images fail validation. Block correlation below 0.8 asks for a visual review; this threshold is a heuristic, not a pixel-parity test.

## Output

`results.json` (`vispy2.desktop-benchmark.v1`) contains `settings`, `environment`, `summary`, `ratios`, `pixel_validation`, `publication`, `limitations` and raw `runs`. Use `summary` with `limitations`. Only publish results when `publication.ready` is true. The loopback development preview can explicitly opt into a flagged draft with visible review warnings.

Versions, the VisPy2 source hash and the loaded Datoviz library hash are recorded. The GPU and driver are not available through the public session API, so `--host-label` must name them.

## Limits

- Window completion is not the time when light leaves the display. Presentation pacing can dominate small native cases. `mailbox` avoids waiting for vertical sync where the driver supports it; the JSON records the requested mode, not the one the driver chose.
- Native window size is not exposed publicly. A tiling window manager could resize it unnoticed.
- The images come from captures after timing, not from the window surface.
- Native styling, layout and antialiasing differ from Agg.
- The wheel scenario depends on `tools/check_mpl_semantic.py`, `xwininfo`, `xprop` and XTest. It measures one event at a time, not a continuous gesture.

## Throughput in a changing desktop window

Run from the checkout root with the desktop dependencies above, Xvfb and libX11.
Use a dedicated display. The probe reads a 700 × 140 patch of the root window.

```sh
unset MPLBACKEND
export QT_API=pyside6 QT_QPA_PLATFORM=xcb QT_SCALE_FACTOR=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VISPY2_PRIVATE_XVFB=1
xvfb-run -a -s '-screen 0 1440x960x24 -noreset' python -m benchmarks.fps --output /tmp/vispy2-fps
```

Data update translates all scatter positions in NumPy and calls
`set_offsets` each frame. Navigation keeps the data fixed and changes the
view through the native camera or QtAgg axis limits. Each trial warms up
for five frames and times 48 updates including the wait for changed pixels.
We report the median frames per second across five fresh processes per
case and backend, with the full range. The runner shuffles case order,
checks inputs, counts draws or accepted frames and saves pixel checksums.
This includes readback overhead and measures virtual window throughput.
It does not measure monitor refresh or input latency. Keep the separate
redraw timings in milliseconds for diagnostics.

## Rendering without a monitor

Use a fresh Python process per run. Set MATPLOTLIBRC to the benchmarks/matplotlibrc
file, use the same release wheels throughout, and keep the GPU idle. For example,

```sh
export MATPLOTLIBRC="$PWD/benchmarks/matplotlibrc"
python -m benchmarks.offscreen native native.json --size 1000000
python -m benchmarks.offscreen mpl mpl.json --batch 12
```

The default measures 96 camera changes at 900 × 600. Each frame waits for the
device through the finite Datoviz app loop. With a batch of 12, eleven frames use
render-once and the last drains outstanding work. This measures sustained
throughput with fewer waits. It does not imply twelve GPU frames in flight.
Both tests clear DISPLAY and WAYLAND_DISPLAY. The Datoviz build can still probe
GLFW at startup. No window is created. The adapter probe uses private renderer
access because capture APIs would include readback.

- **direct** creates a point visual on a full Datoviz panel.
- **native** builds a VisPy2 figure with axes.
- **mpl** translates a Matplotlib figure once, then changes the GSP view.
- **bare** hides the Matplotlib axes to estimate the cost of decorations.

The four scenes share the scatter distribution and requested dimensions.
Their viewports, styles and guides differ. Compare a path against its own
baseline. These rates are neither scanout FPS nor timings for a Python edit.
The mpl path also accepts --workload line, image or scatter-colors.
At 10 million samples the zoom follows the outer distribution to avoid a
saturated, uniform center. Use the same center for any paired comparison.

The output includes each update and render duration in ms, aggregate FPS, peak
process RSS before verification (null on Windows), and setup through first
frame including path-specific imports. Run at least three times and report the
median and range. Record GPU, driver, build flags and commits alongside the JSON.
A serial check counts accepted frames. A separate untimed replay requires
distinct full-frame hashes for every zoom step. Compare hashes within the same
backend, build environment and hardware. Rasterization can vary across drivers.

Use the **agg** mode as a CPU control. It applies the limits through pyplot and
redraws with Agg. It runs synchronously, so only batch size one applies. The
VisPy2 mpl path updates the retained view after conversion. The two paths
answer different questions about the cost of navigation and redraw.
