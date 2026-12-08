> Historical handoff: the hybrid bridge/controller/backend described here was
> retired on 2026-12-08 after approval of the semantic importer and native pyplot
> backend. See `docs/matplotlib-native.md` for the supported current integration.
> Old measurements and issue records remain evidence, not runnable instructions.

# Matplotlib compatibility handoff for VisPy2

Status: reconciled planning, 7 December 2026. The research prototype is not production code and is not to be merged wholesale. Datoviz-specific correctness/performance changes remain in the independent RC4 lane.

Companions: GSP `handoffs/MATPLOTLIB_COMPAT.md`, this repository's [bounded 2D design](MATPLOTLIB_BRIDGE_2D.md), and Datoviz `agents/now/HANDOFF_MATPLOTLIB_COMPAT_RC4.md` with its addendum.

## Research evidence and its limits

Study worktree: `vispy2-mpl-compat`, branch `research/matplotlib-compat`, revision `b0657a6`. Read `experiments/matplotlib_compat/README.md`, `UPSTREAM_ISSUES.md`, the dashboard classifications and benchmark-method notes. Original results used GSP `a9a19f8`; the current downstream reconciliation starts at GSP `4972c82` and VisPy2 `ee185b0`.

The hybrid reported 28 Supported and 4 Approximate figures in a 32-figure corpus. Some Supported figures are wholly CPU-routed. Report fidelity and acceleration coverage separately. Retained scatter/image/3D view changes showed substantial workload-specific speedups; line gains were smaller. Early timings measured submission only; the later discrete-GPU suite uses explicit completion. Do not turn either into universal product latency claims.

## Production boundary

The maintainer selected planning around a bridge that extracts Matplotlib artists into GSP scenes and image layers, executed by a caller-owned GSP session. VisPy2 must not import `gsp_datoviz` or call native Datoviz directly. The direct-engine prototype remains research evidence.

Keep the bridge optional and lazy: ordinary producer-only import/construction must not import Matplotlib or an adapter. Existing VisPy2 `Figure` objects remain semantic. A separate caller-owned bridge/display controller may retain the source Matplotlib figure, subscriptions and session references for its lifetime, then disconnect them deterministically.

`vp.show(matplotlib_figure)` is a proposed convenience, not an already implemented API. Its blocking/explicit-session lifecycle must match existing ownership rules. The bounded first implementation is specified in `MATPLOTLIB_BRIDGE_2D.md`.

## V1 Extraction and route reporting

Extract float64 data, source transforms, clip/alpha/order state and the artist's actual cmap/norm behavior into a private IR. Freeze detached GSP snapshots at submission. Do not put arbitrary Matplotlib objects into GSP core or scene records.

Each artist receives an explicit route (`gpu`, `cpu`, `approximate`) and reason, with an axes/figure fallback when dependencies make artist-local routing unsafe. Supported output is not necessarily accelerated output. Keep unsupported styles and projections on their tested CPU path.

Preserve finite protocol geometry by splitting masked/NaN line data into existing subpaths. GSP already accepts float64 positions; avoid the producer's premature float32 conversion. Rendering rebasing and inverse coordinate mapping must use the shared GSP contract, not hidden label offsets.

## V2 First image and interaction performance

Removing the initial full-data Agg draw is a hypothesis to test, not a proven optimization. Resolve limits/layout/colors without rasterizing large data artists where possible, restoring the source figure after temporary changes. Verify that layout, legends, autoscaling and classification stay correct.

Measure construction/extraction, decoration rasterization, uploads, first completed/presented frame and warm view changes separately. Include at least one integrated and one discrete GPU when available; record unavailable hardware honestly. Keep retained data uploads at zero for supported view-only changes, while reporting decoration texture traffic separately.

## V3 Source authority and frame synchronization

Matplotlib limits are the source authority for the initial 2D bridge. Freeze an extracted layout until an explicit resize/layout refresh; freezing must not disable later resize correctness. Apply shared/twin group changes once and read each axes' limits back.

Use a public GSP precommit navigation/frame boundary (G12), not private binding introspection or a post-presentation observer. Commit matching views, layouts and decoration layers together. Query/picking support is bounded separately; exact overlays do not imply native Matplotlib event or picking parity.

## V4 Artist mutation and teardown

Audit actual setter behavior for `set_offsets`, `set_array`, `set_clim`, visibility, transforms and style changes. `pchanged` alone is not a universal data-change signal. Preserve/chain existing stale callbacks, track a source generation, avoid recursive invalidation, and restore subscriptions on close.

An unsupported mutation must rebuild/fall back explicitly before stale GPU data is displayed. A supported update keeps stable resources where possible. Shape/format changes have an explicit replacement path. Start with deterministic mutations; general animation compatibility is later acceptance, not an automatic claim.

## V5 Layering and decoration latency

Two CPU decoration planes cannot preserve arbitrary CPU/GPU artist interleaving. The first slice falls back for compositions it cannot represent exactly. More ordered layer groups are a later extension with explicit costs.

Default presentation is coherent. Do not display new data under stale ticks or viewport decorations and call that exact. Asynchronous/deferred decorations are a later opt-in interaction policy, with specified allowed lag and clear support reporting.

## V6 Verification

Port a bounded, newly maintained corpus rather than importing the experiment wholesale. Record source provenance for any code actually imported. Use opaque scatter and image controls, source geometry extents, alpha samples, per-column extrema, ink-masked differences and deliberate failure controls. Include pan, zoom, inversion, shared limits, resize, DPI and mutations.

Count retained uploads with a positive control; report CPU fallback coverage. Repeat AI visual inspection before maintainer review. Existing 32-figure results guide fixtures but do not qualify changed implementations or wheels.

## V7 First production slice

Start with linear rectilinear 2D axes, ordinary scatter and nearest-sampled images. CPU decorations preserve ticks/text/legends. Route unsupported styles, projections, overlaps and interleaving safely. GSP prerequisites are G6 (figure layers/updates), G12 (coherent navigation/frame transactions), G13 (capabilities), and verified alpha/precision behavior.

G3 NaN support can use existing finite subpaths. G7 projective 3D is not a blocker for this 2D slice. See the bounded design for the intended commit sequence and acceptance checks.

GSP `handoffs/MATPLOTLIB_BRIDGE_CONTRACTS.md` now contains the proposed contracts
and public-API feasibility results on published RC3 and the preserved development
wheel. The synchronous 2D profile needs GSP implementation, but no blocking new
native API was found. Other RC4 handoffs can continue independently; final native
artifact qualification remains necessary before release acceptance.

## Deferred work and RC4 integration

- **V8 3D:** projective view support and centroid matching do not establish depth, translucent marker sorting or shading equivalence. Keep explicit fallbacks and Matplotlib-version checks around private extraction details.
- **V9 Resource hints:** optional optimization after the RC4 owner's public API is identified; hints never define update correctness.
- **V10 Dense lines:** retain exact fallback until selected native fixes pass. Min/max reduction is optional, view-dependent and limited to supported signal topology; it is not universal preservation of every sample, and must not silently affect exports or queries.
- **V11 Notebook/export:** needs qualified transparent capture, explicit DPI/output sizing and supported routing; interactive success alone is insufficient.
- **V12 Workaround removal:** remove one at a time against the selected artifact and its positive/negative controls. Never infer support from a newer version label alone.

Stop after the reconciled design and verified downstream fixes are reviewable and integrated with green CI. The broader bridge and general plotting roadmap remain proposed work until selected. Do not interfere with the RC4 or research worktrees.
