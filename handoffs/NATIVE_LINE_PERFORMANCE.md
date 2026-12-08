# Native line performance checkpoint — 2026-12-08

A later exact RC4 comparison is recorded in
[RC4_CONSUMER_COMPARISON.md](RC4_CONSUMER_COMPARISON.md). It preserves this baseline
and distinguishes the unchanged STROKED path from an explicit ENVELOPE diagnostic.

The solid-line/mixed-scatter implementation is functional and qualified. This
checkpoint records a performance limit, not a request to change semantics or
silently decimate data. The next performance owner should profile the exact
native frame preparation/render path before selecting a buffer or geometry fix.

## Exact inputs

- GSP: `e85789a6735f1c415fb38f75b633f359d510bcf3`.
- VisPy2 implementation: `e389dec6a9a0508ab870db0ad9bbc67bedb5892e`.
- Frozen Datoviz source: `29801905050837509fa47ee46b7471f56f8384d6`;
  library SHA256 `4a1b52445dc1680e479205cbe97b12034c1e0618bf12a35373f33c8b38691abc`.
- Fractal: RTX 5090, NVIDIA 595.112.07. Repeat explicitly selects
  `/usr/share/vulkan/icd.d/nvidia_icd.json` through both Vulkan driver variables.
- `examples/matplotlib_lines.py`, `case="mixed"`, one million vertices per line,
  two lines and 50,000 scatter samples. Ordinary QtAgg retains default Matplotlib
  path simplification. Native theme/layout are adapted, without pixel parity.
- Local evidence: `qualification/2026-12-08-native-lines/` in the Viz workspace.
  Scripts `benchmark_lines.py`, `profile_updates.py`, `qtagg_live.py`,
  `native_live.py`; results in `benchmark-native-nvidia`, `benchmark-qtagg`,
  `profile-native`, `lines-native-live`, and `lines-qtagg-live`.

## Observations

Three-sample medians include completed PNG/readback snapshots:

| Operation | Native (NVIDIA pinned) | Ordinary QtAgg |
| --- | ---: | ---: |
| Resident view change + snapshot | 24.6 ms | 297 ms |
| Authored range + compile/draw + snapshot | 104 ms | 299 ms |
| One line's full data replacement + draw + snapshot | 1.14 s | 310 ms |
| Peak process RSS | about 5.17 GiB | about 239 MiB |

Resident native changes use the public GSP retained view transaction; QtAgg uses
normal setters/draw. These are framework-level completed snapshots, not physical
FPS, input-to-photon timing or a universal acceleration claim. The first-output
harness uses show, explicit draw and flush (including redundant startup work),
so its approximately 3.0 s native / 0.63 s QtAgg observations are not a cold
first-presentation benchmark. A separate lifecycle benchmark should remove that
ambiguity before making a startup claim. Peak RSS is host process memory, not a
GPU-allocation measurement.

During actual 1.2 s, 120 Hz injected dragging, a 30 Hz window-crop observer saw
33 changes natively versus two with QtAgg. This establishes progress in the
sampled crop, not a refresh-rate or latency ratio. Native line qualification also
passes exact endpoints, zoom, resize, inversion, mixed-family pixel occlusion,
line-only position/color/width replacement, retained handles, and zero uploads or
Matplotlib operations during native navigation.

## Profiling boundary and next investigation

The three authored-data snapshots took about 3.61 s under Python profiling:
about 2.99 s was inside the native completed-frame render call reached through
`gsp_datoviz.capture_execution._render_offscreen_frame`; approximately 0.15 s
was detached extraction and 0.04 s retained scene reconciliation. Repeating the
unprofiled benchmark with NVIDIA explicitly selected produced similar latency.
The profile does not distinguish native geometry rebuild, allocation, upload,
GPU execution or synchronization. No engine root cause is claimed yet.

Next, measure native path dirty processing and buffer lifetime, CPU/GPU allocation
and frame completion for the same fixed vertex counts. Separate initial path
creation, camera-only frames, same-count data edits and capture/presentation.
Correlate memory over repeated edits after GPU completion. Compare the selected
new RC4 Release wheel against this frozen baseline; do not infer performance from
another source checkout or provisional buffer API. Keep copied-write ownership
and current failure semantics until an exact runtime contract is qualified.

This work does not require restoring the retired Matplotlib hybrid. Any proposed
optimization must preserve gaps, stroke width/caps/joins, painter order, clipping,
resource identity, data ownership and native input independence.
