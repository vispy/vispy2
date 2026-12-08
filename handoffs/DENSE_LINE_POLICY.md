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
wheel/native qualification, review handoff, commits and publication. That policy delivery did not change engine source.

Raw installed-wheel/native and visual/browser evidence is in workspace
`qualification/2026-12-08-path-policy/`. The isolated runtime wheel is Datoviz
source `8b9cc5d72844690f23718ed79ee6a7df2c881b14`, wheel SHA256
`dae177e21a73958e79451a633959bef7bfc3fdfa02170f405abd6a84b6638d08`,
loaded library SHA256
`a950783335b4447b908c438fbfbf44be47760ac52580b84a515aa6c8e5ee2fcb`.
This is feature qualification, not a final engine release acceptance or a default
mode change. Original approved environments/artifacts and feedback remain retained.

## Bounded profiling continuation

The maintainer authorized a bounded calibration/profiling pass after acceptance. Workspace `qualification/2026-12-08-auto-profile/REPORT.md` records 64 primary runs, 16 explicit low-density controls and 14 corrected first-content observations on RTX 5090 and Intel integrated graphics, using the exact accepted installed source/library. At one million samples, completed authored-data output medians (including RGBA readback) fall from 844 to 87 ms on RTX and from 961 to 111 ms on Intel with explicit ENVELOPE. These are workload-specific measurements, not resident FPS or a universal multiplier. Zero source recompiles are verified for resident transactions. Process RSS reductions do not prove GPU memory placement.

RTX passes 120 Hz mixed-scene input acceptance in both ENVELOPE and AUTO. Intel offscreen and real-desktop first-content checks pass; isolated Xvfb interaction cannot establish resize/progress because Intel Vulkan presentation requires unavailable DRI3 support. The original generic-color startup observer was invalidated after visual inspection; only corrected plot-specific observations enter the report. Raw failures and observations remain retained.

At the end of that profiling pass, dense AUTO remained STROKED/native_uncalibrated for this consumer setup. Low-density explicit controls expose device/phase-dependent break-even costs, so this pass does not qualify a new native row or change the advisory density gate. Profiling identifies native changed-data render/emission and repeated producer extraction/immutable copies as follow-up targets. New native calibration still requires matching completed borrowed-frame measurements, grouped fitting, held-out workloads and cold/warm transition replay. That pass did not change product code, runtime pins, defaults or the deployed review candidate.

## Native consumer calibration candidate

Native commit `a88237393` adds render-aware row selection, letting the original linear-sRGB/1.5-pixel profiles coexist with two new measured pyplot profiles, one for each GPU. The consumer rows require Linux x86_64 Release, exact device/driver/settings keys, legacy sRGB plus depth, a two-point line at 100 DPI/scale 1, one path attachment and the recorded sample/raster/work bounds. Other configurations retain STROKED fallback. Disabled warning budgets avoid source/style scans. GSP and VisPy2 product code, defaults and runtime pins are unchanged.

Workspace `qualification/2026-12-08-consumer-auto/REPORT.md` records 248 frozen fixed-mode measurements, training-only fitting with reserved workloads, 104 private and 104 production-table cold/warm replay runs, eight installed-wheel consumers, 14 plot-specific first-content observations and four live dense-scene input runs. All 52 AUTO capture pairs match their fixed effective mode in each replay generation. The full native scene suite passes 1,071 cases; installed-wheel GSP passes 1,283 with 32 skips and VisPy2 passes 459 with nine skips. Four normal/inverted real-desktop input runs pass across both GPUs, including Intel DRI3 presentation, resize and progress. Single-panel checks do not claim panel isolation or multiwindow coverage.

The local qualification wheel SHA256 is `bbb35ec4ef28ffb1083c834ad2fa6921937b503cc2f87669f9349c2fd4df5ab7`; its loaded main library is `d519ba13eba430e9875f577ac049270289f178c185ea5521200d9dc8d0a76275`. The rebuilt main library is combined with the retained original wheel components; this is a local Linux feature fixture, not a final manylinux or cross-platform release artifact. Provenance separates those components and the frozen measurement source from the later table addition.

Production completed-frame medians for one-million-sample full updates are 24.43 ms with cold-entry AUTO versus 810.60 ms fixed STROKED on RTX, and 49.85 versus 890.57 ms on Intel. The interval includes native execution and completion but excludes authoring, presentation and readback. AUTO is not always faster: cached cold entry on RTX is 2.60 versus 1.74 ms; the largest refusal-case ratio is 1.576. Intel's reserved timings include five ENVELOPE-upper and ten STROKED-lower bound misses. Both devices have zero false ENVELOPE wins among 15 state-comparable reserved counterfactuals each. Those empirical results do not guarantee timing bounds or justify tuning against reserved cases.

All 50 static candidate captures are byte-identical to the previous review bundle. New actual AUTO motion pairs with QtAgg and desktop/narrow offline-page checks pass. AI visual inspection found matching plot extents and sparse-reference placement without clipping or overlaps; known stroke, tick and grid-compositing differences remain. No new human runtime acceptance is inferred. The original mpl-dense approval and deployed review remain tied to their original candidate. Raw reports, source hashes and an offline review page are retained locally; no push, deployment or CI result is claimed for this candidate.

## Next milestones, in order

1. Completed: the maintainer accepted `mpl-dense` at 2026-12-08T18:58:09+00:00 and confirmed that approval in the continuation conversation. The saved feedback identifies the exact accepted candidate and case; qualification provenance records both fingerprints. Keep AUTO opt-in.
2. Completed within the bounded Linux consumer domain: native AUTO calibration and exact-source local qualification. Review the native candidate and its recorded timing misses/regressions. Broader devices/styles and remaining startup/authored-update allocation costs need separate slices; the native owner controls calibration and memory placement, and process RSS alone cannot prove placement.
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

Stop at the locally committed native consumer candidate and its qualification record. Publication, final RC4 packaging/pin changes and subsequent compatibility work require their own authorized scope. The original mpl-dense approval does not authorize publishing a different runtime.
