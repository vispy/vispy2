# Dense-line rendering policy and next milestones

Date: 2026-12-08

## Delivered scope

The native pyplot helper keeps STROKED by default and exposes `line_rendering`,
`warn_dense_lines`, `dense_line_min_samples`, and `dense_line_samples_per_pixel`.
The preference is global; eligibility and density are evaluated per PathVisual by
GSP. Warnings are grouped once per figure, name the Matplotlib lines, expose
fallback reasons, and recommend ENVELOPE only when the runtime/data support it.
AUTO remains native-calibrated. No artist-private attributes or Matplotlib kwargs
are repurposed. Custom factories own their public GSP session configuration.

GSP core/session policy and reports are separate from adapter native calls.
Reports distinguish requested and effective modes, including not-yet-emitted
state. Geometry/style checks run at publication/authored replacement; native
navigation never scans source artists or payloads. Retained transitions reset
non-default mode before incompatible uploads. Queries on ENVELOPE are unsupported,
not fabricated segment hits. GSP ADR-0042 records the boundary.

The `mpl-dense` review case explicitly opts into ENVELOPE for a 200,000-sample
signal while retaining a sparse stroked reference. Its displayed user script
includes the exact selection call. Other examples/default selection remain
STROKED. The opt-in requires the RC4 path line-mode API. Runtime installation and
CI pins are not promoted to an unpublished RC4 wheel by this work.

## Validation and ownership

Claude via the personal `claude-cr` profile, Sonnet 5.5, medium effort implemented
the bounded GSP part. Codex reviewed/integrated it and owns the producer, warnings,
wheel/native qualification, review handoff, commits and publication. No engine
source files were changed.

Raw installed-wheel/native and visual/browser evidence is in workspace
`qualification/2026-12-08-path-policy/`. The isolated runtime wheel is Datoviz
source `8b9cc5d72844690f23718ed79ee6a7df2c881b14`, wheel SHA256
`dae177e21a73958e79451a633959bef7bfc3fdfa02170f405abd6a84b6638d08`,
loaded library SHA256
`a950783335b4447b908c438fbfbf44be47760ac52580b84a515aa6c8e5ee2fcb`.
This is feature qualification, not a final engine release acceptance or a default
mode change. Original approved environments/artifacts and feedback remain retained.

## Next milestones, in order

1. Maintainer reviews `mpl-dense`: extent, sparse reference, fast pan/zoom and
   resize. Record any defects against this exact candidate. Keep AUTO opt-in.
2. Expand native AUTO calibration on representative devices/workloads and profile
   remaining startup/authored-update allocation costs. The native owner controls
   calibration and GPU memory placement; process RSS alone cannot prove placement.
   Report time to first content, resident navigation and authored updates separately.
3. Qualify an exact final RC4 wheel across Linux, Mac and available Windows devices,
   then deliberately update dependency/runtime pins. Preserve default STROKED until
   a separate decision and evidence justify changing it.
4. Extend semantic compatibility by independent bounded feature slices: line styles,
   legends, subplot layouts and bars/bands. Each needs extraction/support diagnostics,
   ordinary GSP scenes, authored-update rules, native interaction checks and paired
   visual review. Do not revive the hybrid path.
5. Coordinate packaging, installation documentation and supported-profile examples.
   Any one-line speed claim must name the measured workload/device and metric;
   100x/1000x remains a goal, not an outcome asserted by this delivery.

Stop after publishing and qualifying this policy/review candidate. These subsequent
milestones are planning, not authorization for an unbounded implementation backlog.
