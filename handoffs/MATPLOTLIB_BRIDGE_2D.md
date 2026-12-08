> Historical handoff: the hybrid bridge/controller/backend described here was
> retired on 2026-12-08 after approval of the semantic importer and native pyplot
> backend. See `docs/matplotlib-native.md` for the supported current integration.
> Old measurements and issue records remain evidence, not runnable instructions.

# Bounded 2D Matplotlib bridge design

Status: bounded offscreen scatter/image extraction and bridge implemented,
7 December 2026. See [the experimental API and qualification command](../docs/matplotlib-bridge.md).
The implementation preserves source state, emits explicit CPU fallback reasons and
prepares eager navigation frames, including ordinary shared axes. Resize, bounded source
mutation and GUI/backend hosting remain follow-up milestones; the broader acceptance
criteria below are not claims about the current implementation. GSP implements
figure layers under ADR-0039 and `scene.frame_updates.v1` under ADR-0040:
synchronous preparation, matching view/layer/layout commits, safe resize and
hosted navigation. Datoviz engine fixes/performance remain in the
independent RC4 lane. This design does not add a release blocker.

Startup now uses the guarded public `Figure.draw_without_rendering()` path, with
`fast_layout=False` for the full Agg control and `startup_report` for its decision.
The producer restores scalar limits, mapped colors and subplot defaults on success
and failure. `tools/profile_mpl_bridge.py` separates producer work from imports and
native first capture. This does not claim that image resampling is eliminated or
that the active RC4 engine has been measured; preserved identified wheels are used.

AI inspection found a native composition gap: a translucent image rendered over
opaque points despite the source painter order requiring those points in front.
The broad whole-figure difference threshold missed this. The bridge now routes
translucent images through CPU figure layers when other typed data shares the axes,
and the native qualification example checks the foreground point colors directly.
Points remain typed when the layer sandwich is valid; opaque overlapping images
and points were independently checked. This is a declared portable fallback.
Restoring typed mixed transparency requires a separate GSP/native ordering proof:
the current native lowering puts 2D visuals at z_layer=0 and mixed alpha modes need
qualification across runtime passes. No engine change is included in this work.

The companion GSP `handoffs/MATPLOTLIB_BRIDGE_CONTRACTS.md` specifies layer,
retained-update and synchronous preparation semantics, failure recovery and
implementation acceptance. Its reproducible probe passed on published RC3 and
the preserved `9a4178116` development wheel, including alpha/order, coordinated
updates, failed-preparation draw suppression and fractional DPI. Existing native
APIs suffice for this bounded path; implementation can proceed independently of
unrelated RC4 handoffs. Release qualification must still use the final identified
RC4 artifact. Offscreen proof does not establish hosted presentation or startup
performance.

## Outcome

Display an existing Matplotlib figure with faithful GPU-routed 2D scatter/image data and Matplotlib-rendered decorations through a caller-owned GSP session. Preserve the source figure's limits, ticks, text, legends, order and unsupported CPU content. Report what is accelerated and why other content falls back.

This is a compatibility bridge, distinct from VisPy2's native plotting conveniences and from GSP's existing Matplotlib reference adapter. No direct Datoviz calls belong in VisPy2. Ordinary VisPy2 import and producer-only construction remain independent of Matplotlib and concrete adapters.

## First supported slice

- Rectilinear, linear 2D axes; begin qualification with one axes, then ordinary non-overlapping panels.
- Opaque solid scatter markers with explicitly supported shapes, sizes, colors, alpha and transforms. Initially route per-marker edges, unsupported strokes, arbitrary clipping and non-DATA transforms to CPU.
- Scalar or RGBA images with explicitly supported extent, origin and nearest sampling. Evaluate the artist's actual cmap/norm behavior into the declared image payload; preserve the source scalar values for any future query semantics. A matching colormap name is not sufficient.
- Matplotlib raster decorations, including titles, labels, ticks, legends, grids and unsupported data content, only when their actual stacking can be represented faithfully.
- Coherent pan/zoom, inversion, explicit resize/layout refresh and bounded artist mutation. Unsupported compositions fall back with a reason; the first slice does not promise all animation or Matplotlib backend events.

Nonlinear axes, polar/SubFigure layouts, overlapping compositions, hatches/dashes, arbitrary path clips, contours with holes and all 3D remain CPU-routed initially. Transparent scatter is admitted only after separate blending/ordering tests. Transparent image texels are required for correct decoration compositing.

## Extraction and source lifetime

Use lazy optional Matplotlib integration. A separate bridge controller retains the caller's Matplotlib figure, detached extraction IR, source-generation counter, route report, GSP session reference and subscription handles. VisPy2 semantic `Figure`/`Scene` records do not retain native resources or arbitrary artist objects.

At extraction, read source limits, active axes rectangles, transforms, clip/alpha/order state, visibility, sizes and actual cmap/norm objects. Preserve float64 coordinates before conversion. Normalize gaps into existing finite subpaths when line support is later admitted. Evaluate source behavior in the bridge; GSP snapshots contain typed data, not executable Matplotlib normalization objects.

Any imported research code needs source commit/path/blob provenance and adaptation tests. Do not copy the prototype or its workarounds wholesale.

Source figure access and Matplotlib drawing stay on their owning GUI thread. Background work may process detached immutable arrays, but must not concurrently read or mutate the live Matplotlib figure. Serialize invalidations and cancel queued work on teardown.

## Compositing and fallback

The first exact fast path has an underlay, eligible GPU data and an overlay. Derive their contents from actual source draw order. Do not classify all grids as underlay or every CPU-routed artist as overlay unconditionally: Matplotlib grid/image/patch ordering can interleave with data.

If an axes cannot be represented by these three phases, route its composition to CPU. If cross-axes overlap makes axes-local fallback insufficient, route the affected figure to CPU. This is safe output with zero or reduced acceleration, disclosed in the report. More ordered layer groups and overlapping-panel semantics are later work.

Use figure-space layers independently of semantic data-panel allocation. Their dimensions, origin, clipping, straight RGBA8 alpha and ordering are explicit. Native semantic axes are not emitted alongside Matplotlib decorations. Adapter defaults must not add another axis reserve or silently change the Matplotlib plot rectangle.

Prove decoration suppression on both adapters as part of the layer contract: the current Matplotlib reference can show default axes even without semantic axis guides. Omitting guide records alone is therefore not a sufficient production guarantee.

## View synchronization and frame transactions

Matplotlib limits are authoritative. GSP must expose a public precommit navigation/refresh boundary so the controller can synchronize shared axes, resolve source layout, rasterize matching decorations and commit the view/layers together. A post-presentation callback is insufficient.

Proposed state machine:

1. Receive navigation intent, resize or source invalidation; allocate generation N.
2. Apply the source operation once per shared group, then read each axes' actual limits and bounds. Guard against feedback loops.
3. Prepare route changes, rebased views, replacement resources and CPU layers for N. Preserve the old coherent frame while preparing.
4. Commit matching view/layout/layer resources for N, then present. Discard superseded work; never pair decorations from N-1 with data from N.
5. On failure, retain the previous coherent state or fail explicitly. Keep stale queries/navigation protected. On close, cancel preparation, detach callbacks and release only owned resources.

Default presentation is coherent. Deferred decoration rendering is outside the first slice; a later low-latency mode must define what may lag and label its adaptation. Resize re-resolves layout instead of permanently freezing the first draw's geometry.

## Retained resources and mutations

Supported view-only changes retain data resources; decoration rasters still upload. Count those independently. For source setters, audit actual behavior rather than assume `pchanged` covers all mutations. Preserve existing stale-callback chains, detect source generations, suppress recursive invalidations and restore hooks on teardown.

Support deterministic scatter offsets/colors/sizes and image array/clim updates within declared structural bounds. Changed dimensions/format or unsupported style triggers explicit replacement/rerouting. A stale accelerated copy must never remain visible after a source mutation has been accepted. General `FuncAnimation` support is a later claim with its own coverage.

In-place edits that trigger no source callback need an explicit bridge invalidation operation. Do not promise automatic detection of arbitrary array mutation. The exact public invalidation API belongs to the controller contract review.

## Coordinate precision

GSP already accepts float64 positions. Keep extraction in float64; the existing VisPy2 float32 conversion must not silently erase timestamp windows. Prove a rebase contract before native upload, including inverse queries, new limits, resize, updates and independent panels. Store the origin as coordinate metadata where required rather than modifying displayed labels to conceal lost precision.

The first slice may classify large-offset coordinates as CPU fallback until that contract is implemented; it must not claim GPU support with collapsed points. Log axes likewise stay CPU-routed until an explicit shared scale/transform contract qualifies.

## Minimum GSP contracts

These are proposals, not names of implemented interfaces.

| Contract | Required behavior | Proof before implementation |
|---|---|---|
| Figure-space RGBA layers (G6) | Explicit target coordinates, alpha/color policy, clipping and order relative to panel data | Pixel alignment and alpha0/half/opaque controls on both adapters, through resize/DPI |
| Retained image/layer replacement | Stable identity for equal shape/format; explicit replacement otherwise | Upload/resource counters, failure recovery, bounded memory and teardown |
| Navigation/frame transaction (G12) | Source operation before commit; view/layout/layers share a generation | No mismatched presented frames, shared-axis feedback-loop tests, cancellation and stale-query behavior |
| Capability negotiation (G13) | Explicit required paths and unsupported fallback | Missing-capability fixtures do not silently select private adapter APIs |
| Precision handling (G2) | Preserve source float64 and defined native rebasing | Subsecond timestamp window, ticks and inverse mapping; otherwise explicit CPU route |

Use existing public native APIs where they can satisfy the contract. If a necessary operation is missing, send a concrete gap to the RC4 owner rather than editing that lane or adding camera-cancelling hacks. G3 finite subpaths need no NaN schema change. G7 arbitrary 3D matrices are not prerequisites.

## Startup and performance acceptance

Prototype removal of the full-data Agg extraction draw before promising startup gains. Hiding data during layout resolution is a hypothesis; restore source state in `finally` and verify autoscaling, limits, legends, cmap/norm and layout. Avoid moving the same expensive work into another unmeasured phase.

Record extraction, decoration rendering, uploads, device setup, first completed/presented frame and warm view changes separately. Use GPU completion for timing, not submission-only calls. Separate cold and warm runs, retain exact source/wheel/device identities, and compare the same source figure and route coverage. Test an integrated and a discrete GPU when available; absent hardware stays an explicit gap.

Initial performance acceptance is evidence of avoided full-data redraw, zero retained-data uploads during supported view changes and bounded resource use. Agree concrete workload/latency thresholds from the measured baseline before implementation. This design does not promise the research study's speedups on all machines.

## Intended implementation commits

| Commit | Owner and content | Acceptance |
|---|---|---|
| 1. Specify minimal GSP bridge capabilities | GSP owner: layers, retained updates and navigation/frame transaction contracts | Reviewed state/failure/ownership semantics; no private adapter dependency; public native feasibility proof |
| 2. Implement GSP layers and retained updates | GSP adapters behind the accepted optional contracts | Alpha/coordinates/order, stable resources, resize and teardown on both adapters |
| 3. Implement coherent navigation/frame participation | GSP owner and adapter integration | Matching presented generations, shared axes, stale protection and failure controls |
| 4. Add optional extraction and route reporting | VisPy2 bridge module with lazy imports and detached IR | Reduced corpus classifications, float64 preservation, safe fallbacks; producer-only import remains clean |
| 5. Integrate first 2D scatter/image display | VisPy2 controller through public GSP contracts | Faithful stills, pan/zoom/inversion and shared limits without data re-upload |
| 6. Handle bounded mutation and layout refresh | VisPy2 controller with accepted GSP replacement path | Offsets/array/clim/style changes, resize/DPI, source preservation and callback cleanup |
| 7. Qualify startup and ship examples/docs | Integration owner | Completed-frame timings, exact wheels, reduced corpus/positive controls, AI and maintainer review, green CI |

This is a dependency order, not a promise of seven equally sized commits. Split adapter changes if needed for review. The first three steps are meaningful GSP infrastructure; the work is larger than porting an extractor. Do not silently add 3D, general filled paths, arbitrary overlap, automatic reduction or an asynchronous compositor.

## Validation and stopping point

The reduced corpus needs ordinary scatter/images, missing/transparent pixels, marker styles, multiple zorders, grids over images, unsupported interleaving, inversion, shared axes, timestamp precision, mutation and resize. Include deliberate failure controls that detect missing extrema and incorrect alpha. Use per-column extents, ink-masked differences and actual samples, not whole-image means alone.

Maintain one integration owner and at most two independent workers after interfaces are accepted. Keep extraction/corpus work independent from GSP adapter writes. Final integration needs exact-source installed wheels, truthful route/coverage reports, real still/motion visual inspection and identified native artifacts. Existing research results do not qualify the production implementation.

The GSP infrastructure is implemented independently of the extractor. Layer-only
use remains offscreen; `scene.frame_updates.v1` and a registered preparer enable
hosted navigation/resize. Picking remains unsupported. Ordinary navigation
retains data visuals and layer storage; native resize currently uses a completed
capture before retiring old fields. This is a conservative correctness path,
not an optimized resize-latency claim. The next slice is optional lazy VisPy2
extraction/routing through these public APIs, preserving source ownership and
explicit CPU fallback. The broader plotting roadmap remains deferred behind RC4.


## Shared controller milestone — 2026-12-07

Implemented paired `scene.frame_outcomes.v1` notifications and a shared VisPy2
`MatplotlibController`, with snapshot ownership by default and explicit live
ownership. Both modes use matching committed outcomes, rather than revision
inference. The caller owns the session; the controller owns only its producer
subscription. Hosted setup detaches that subscription on failure.

Navigation, shared/inverted axes, resize and fractional device scale prepare one
coherent view/layout/decoration frame. Reflow starts from a stable source layout
seed, avoiding accumulated tight-layout drift. Live publication preserves source
canvas identity, reference DPI and layout policy; data/style/topology edits and a
Matplotlib canvas/manager backend remain deferred. Layouts outside fixed panel
allocations fail explicitly. Live source canvases currently require DPR 1.

Native resize completion and retirement now follow canonical acceptance and its
producer outcome. A later completion failure holds the renderer while the already
accepted receipt remains committed; this is not physical presentation evidence.
The active Datoviz RC4 checkout was not edited or rebuilt for this milestone.

Reproduce the installed-wheel comparison with
`vispy2/examples/matplotlib_controller.py --backend matplotlib|datoviz --output DIR`.
Without `--output`, the example hosts the same live controller. The dark review
page adds **Matplotlib live controller**. Local evidence, exact wheel hashes,
independent Agg comparisons, GUI resize captures and isolated browser autosave
checks are in `qualification/2026-12-07-mpl-controller` in the shared Viz workspace.
The next compatibility step is the Matplotlib canvas/manager shell on this
controller; data mutations and further accelerated artist families remain separate
bounded follow-ups. Native upload performance stays with the independent RC4 lane.
