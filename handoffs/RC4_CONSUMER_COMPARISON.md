# RC4 consumer comparison — 2026-12-08

## Gallery expansion continuation

The maintainer requested more Matplotlib gallery conversions before freezing RC4 and transferred combined consumer-lane ownership to the continuing agent. The first batch adds native pre/post/mid step geometry and complete regular grids of up to nine independent axes. Six independently authored gallery adaptations cover steps, removed/masked/NaN samples, stacked signals, a four-panel signal grid with inverted X, nearest images and scalar/size-mapped scatters. The [gallery notes](../docs/matplotlib-gallery.md) link the upstream themes and state each deliberate adaptation; the original upstream scripts are not claimed to work unchanged.

No GSP protocol or Datoviz engine change was required: the compiler uses existing paths and explicit panel allocations. Source limits, guide identities, retained ownership and explicit refusal of unsupported semantics remain in force. Shared axes, incomplete grids, overlaps/spans, legends, bars/bands, error bars, nonlinear scales and 3D remain separate work. The native translucent-grid ordering finding remains open. RC4 is not ready to freeze merely because this batch passes.

Source and isolated installed-wheel VisPy2 suites each pass 490 tests with 15 skips. The five opt-in native-layout skips were then exercised in a focused native-enabled run: all 25 review-media tests pass. The other ten skips are GUI-specific source-script qualification, not human acceptance. Strict documentation, repository lint/format and whitespace checks pass. The native review-media capture route also passes for the new four-image case at its declared 1000 by 800 dimensions.

All six cases render on both backends. Scripted first-panel pan and authored value updates pass for every case; native navigation does not recompile the producer, native handles remain stable, and the other panels' view states remain unchanged. AI inspection covers all six initial pairs, representative step/grid pan/update pairs, and the offline review at desktop and narrow widths. Native styling, tick spacing and guide reserves remain visible adaptations; no pixel-parity, performance or physical-input claim is made. The page offers initial/pan/update states and full-size captures. Human review remains deferred.

Evidence is in sibling `qualification/2026-12-08-gallery-expansion/`: `review.html`, captured images, `motion-results.json`, `browser-qa.json`, package hashes, installed module/compiler hashes, JUnit output and scripts. This uses the Linux feature wheel from the native AUTO qualification at `a88237393`, GSP `251bbf6` wheels and the new VisPy2 wheel. It does not substitute for an exact combined RC4 platform artifact. Pins, default rendering mode and deployed review/feedback remain unchanged; nothing was pushed or published.

## Earlier source-bound comparison

Status: isolated Linux consumer checks pass against the exact RC4 candidate.
No runtime pin, production default, approved review runtime or Datoviz source
was changed. This is consumer evidence, not release promotion or cross-platform
qualification. The earlier baseline is preserved in
[NATIVE_LINE_PERFORMANCE.md](NATIVE_LINE_PERFORMANCE.md).

## Exact artifacts and scope

- Candidate source: `8b9cc5d72844690f23718ed79ee6a7df2c881b14`.
- Candidate wheel SHA256:
  `dae177e21a73958e79451a633959bef7bfc3fdfa02170f405abd6a84b6638d08`.
- Loaded candidate library SHA256:
  `a950783335b4447b908c438fbfbf44be47760ac52580b84a515aa6c8e5ee2fcb`.
- Baseline native source: `29801905050837509fa47ee46b7471f56f8384d6`;
  library `4a1b52445dc1680e479205cbe97b12034c1e0618bf12a35373f33c8b38691abc`.
- Unchanged project wheels: GSP `e85789a6735f1c415fb38f75b633f359d510bcf3`,
  VisPy2 product `e389dec6a9a0508ab870db0ad9bbc67bedb5892e`.
- Fractal / RTX 5090 / NVIDIA 595.112.07; NVIDIA ICD explicitly selected through
  `VK_DRIVER_FILES` and `VK_ICD_FILENAMES`. See the saved Vulkan enumeration.
- Local immutable wheel copy, scripts, hashes and raw evidence:
  `qualification/2026-12-08-rc4-consumer/` in the Viz workspace.

The snapshot avoids changes in the active RC4 checkout invalidating a run. Native
package imports resolve inside the new isolated environment. All four project
wheel digests match the preceding approved experiment. Optional borrowed upload
interfaces and provisional engine APIs were not adopted by the production consumer.

## Compatibility

- GSP installed-wheel suite: 1,267 passed, 32 skipped.
- VisPy2 installed-wheel suite: 451 passed, 8 skipped.
- Actual 120 Hz input, release, wheel, resize and post-resize endpoints pass for
  normal/inverted mixed line/scatter/image scenes; no Matplotlib work, recompiles
  or data uploads occur during native navigation.
- Line-only position/color/width changes, coalescing, retained handles, unchanged
  visual reuse, explicit/same-value limits, reject/preserve behavior, multiple
  windows and mixed-family pixel occlusion pass.
- All 24 candidate images on each backend match the preceding baseline PNGs
  byte-for-byte. This supplements AI visual inspection; it is not its substitute.
- AI inspected the native contact sheet, actual paired windows, desktop/narrow
  review page and native/QtAgg motion frames. No new clipping, guide spacing,
  overlaps, legibility or seam regression was found. Existing native theme/grid
  adaptations remain as documented.
- Isolated browser QA passes Run Both/Stop Both, launch guards and narrow layout.
  It uses separate state. The live review server and maintainer feedback stay intact.

These checks apply to the existing rendering path. They do not automatically
qualify a new adaptive representation, picking behavior, another platform or a
later binary.

## Performance comparison

Same mixed example: two lines with one million vertices each plus 50,000 scatter
samples. Default Matplotlib simplification remains enabled. Native theme/layout
are adapted. Three samples per snapshot phase, repeated baseline and candidate
under the same NVIDIA selection. Values below are medians, not FPS or a universal
speed ratio. Peak RSS is host process memory, not GPU memory or proof of a leak.

| Observation | Old runtime / STROKED | Candidate / STROKED | Candidate / explicit ENVELOPE diagnostic |
| --- | ---: | ---: | ---: |
| Completed resident-view snapshot | 24.3 ms | 23.7 ms | 14.8 ms |
| Authored range + draw + snapshot | 104 ms | 103 ms | 93.5 ms |
| One line's full data replacement + draw + snapshot | 1.137 s | 903 ms | 133 ms |
| Peak process RSS | 5.17 GiB | 5.17 GiB | 0.66 GiB |
| Show to first observed X11 plot content | 2.79 s | 2.23 s | 0.44 s |
| Observed mapped-window blank interval | 2.43 s | 1.87 s | 0.10 s |

The last two rows use a separate fresh-process probe: one show and normal event
pumping, without the older harness's redundant explicit draw or offscreen capture.
A parent samples a mapped, PID-owned X11 window for colored plot pixels. Resolution
is about 5 ms plus subprocess lookup overhead. This observes server-side content,
not physical monitor presentation; disk and driver caches are not cold-controlled.
All native startup runs compiled once. Three fresh processes per condition.

For the small version (600 vertices per line and 30 samples), show-to-content was
323 ms baseline, 337 ms candidate and 59 ms QtAgg. No small-scene startup speedup
is established. In the large QtAgg reference, show-to-content was 339 ms, data
snapshots 317 ms and peak RSS about 238 MiB. Native resident snapshots remain
faster; the default native full-data path remains slower than QtAgg.

In actual large-case dragging, the candidate showed 33 crop changes versus two
with QtAgg during 1.2 s of 120 Hz injected motion, sampled at 30 Hz. This is an
observed-progress check, not physical refresh rate or input-to-photon timing.

The candidate default data-update profile places about 2.26 of 2.79 seconds across
three profiled updates inside the native completed-frame render call, versus
about 0.15 s detached extraction and 0.04 s retained reconciliation. It still does
not separate native allocation, geometry rebuilding, GPU execution and waiting.

## Why replacing the wheel does not unlock the larger gain

`dvz_path_set_line_mode` explicitly documents STROKED as the default. The current
GSP consumer does not request another representation. A diagnostic AUTO request
resolved to STROKED with `UNCALIBRATED` (reason 17) on this workload/context. That
fallback is correct: production calibration rows have bounded execution, device,
render/style and workload domains. Do not remove those guards to obtain a number.

The explicit ENVELOPE diagnostic requested the mode after positions, subpaths,
colors and widths were set, before first attachment/emission. Initial requests
before data/style setup are correctly refused by eligibility validation. Effective
ENVELOPE status is confirmed in the large benchmark (roughly 3,250 submitted
instances per line instead of one million source samples; about 137 kB reported
per-line envelope GPU state, excluding other resources).

The diagnostic also passed the real-input normal/inverted qualifier, including
line-only updates, gaps, pixel occlusion and no input-loop uploads. These are
bounded preliminary checks, not complete adaptive-policy qualification. The
experiment uses process-local instrumentation, not a shipping API or an installed
file patch. Resource-address tracking was consumed at attachment so destroyed
figure addresses could not be mistaken for new path visuals.

ENVELOPE changes representation and item-query semantics. Its public contract
rejects unsupported visual state, can fall back for unsupported attachment views,
and reports item selection as unsupported rather than inventing segment IDs.
THIN additionally discards stroke width/caps/joins/anti-aliasing and is not an
acceptable implicit replacement for this profile. No mode or approval was silently
changed in the user-facing backend.

## Prepared next implementation boundaries

These are proposed follow-up commits, not implemented settings:

| Intended commit | Owner/scope | Acceptance and stopping point |
| --- | --- | --- |
| GSP: explicit path representation policy and status | Consumer adapter/core owner: define typed local-session rendering preferences and provider-independent effective/fallback diagnostics; keep native enums inside the Datoviz adapter. Select the requested mode after data/style preflight. Preserve the current default. | Reject unavailable explicit requests before native mutation; cover eligible/ineligible data edits, gaps, inversion, multiple attachments, query status, retained updates and failure behavior. No renderer-private access from VisPy2. |
| VisPy2: opt-in native line representation | Frontend owner: expose the agreed policy through the one-line backend helper using public GSP session configuration. Names/API require the preceding contract; no such keyword is supported today. | Existing no-argument scripts remain unchanged. Supported preview workloads use native representation and diagnostics; unsupported cases remain explicit. Installed wheels, real input and a dedicated maintainer review. |
| Datoviz/qualification: expand measured AUTO coverage | Existing engine owner plus consumer qualification: calibrate representative owned offscreen/live workloads, sizes, widths, update modes and devices; qualify extrema, clipping, gaps, style adaptations and query limitations. | Keep uncalibrated fallback. Compare exact Release artifacts and memory/first-content/update results; cross-platform acceptance precedes any broader default or marketing claim. No automatic baseline promotion. |

The immediate opportunity is explicit ENVELOPE for a qualified monotone opaque
series subset, followed by wider AUTO calibration. A full-data copied-write
frontend still pays extraction/copy costs; this work does not claim zero-copy,
streaming animation support or 100x/1000x universal acceleration. There is no need
to restore the retired Matplotlib hybrid or ask Matplotlib to handle native input.
