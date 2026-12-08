# Plan: one-line native Matplotlib acceleration

Status: the bounded native facade is implemented following the accepted detached
scatter/image slice. See the [native backend contract](matplotlib-native.md) and
review the `mpl-native` entry point separately. Broader coverage and hybrid retirement
remain planned; no legacy API is removed in this delivery.

## Product direction and review evidence

The primary Matplotlib integration will compile authored figures into ordinary GSP
scenes. GSP and the selected native adapter will own rendering, guides and interaction.
The user should enable this with one backend-selection call and retain their existing
Matplotlib plotting code.

On 2026-12-08 the maintainer reported that Matplotlib semantic import works great;
the dashboard's `mpl-semantic` assessment is accepted for candidate
`9c53c54595ded3fa942d306491bd092b174bc78c476e372ad742504aaf8f20dd`.
The maintainer also reported that the legacy hybrid remains horribly slow.
These observations support the semantic direction; they do not imply acceptance of
unimplemented artists, an eventual pyplot wrapper or a universal performance claim.

The hybrid's measured per-input layout and Agg work explains its poor responsiveness.
That is a known architectural limitation, not an acceptable performance target or a
reason to pursue another optimization campaign on that path.

We do not need two permanent Matplotlib implementations. Freeze hybrid feature and
performance development. Keep its explicit entry points temporarily as comparison and
migration references, then retire them once the native facade covers the agreed use
cases. No native mode will silently fall back to hybrid rendering.

This plan records the intended direction; it does not remove existing APIs now.

## User API

Preferred convenience spelling, selected before importing pyplot or creating figures:

```python
import vispy2
vispy2.use_matplotlib_backend()

import matplotlib.pyplot as plt

plt.scatter(x, y)
plt.xlabel("Time")
plt.show()
```

Standard Matplotlib spelling for the same native backend:

```python
import matplotlib
matplotlib.use("module://vispy2.mpl_native")
```

The helper/module names are `use_matplotlib_backend` and `vispy2.mpl_native`.
The helper will select a Matplotlib backend; it will not patch global artist methods.
It must reject switching an active figure/session rather than partially migrating it.
The current `module://vispy2.mpl_backend` remains hybrid until an explicit, documented
migration changes or removes it. No current example should suggest it selects the new
native implementation.

## Runtime contract

1. Matplotlib is the authoring frontend. Compile at the first supported draw/show
   boundary, extracting data, typed primitives, views, axes and labels.
2. The compiler returns owned, immutable scene payloads with explicit adaptations.
   Native camera motion, guide layout, pan, zoom and resize use GSP/native state.
   They invoke no Matplotlib layout, transforms, rasterization or producer preparation,
   and cause no Python-facing point/image payload uploads.
3. The pyplot manager may retain the authored Figure for subsequent Python edits,
   as users expect. Native rendering must not depend on that Figure's lifetime.
   The standalone compiler must continue passing source-collection/poisoned-Matplotlib
   acceptance; retaining a source in a manager must not reintroduce a hybrid hot loop.
4. Explicit authored changes enter a separate reconciliation path. Compare against
   the last authored snapshot, classify data/style/topology/view changes and submit
   supported retained GSP updates. Preserve native navigation when the user has not
   explicitly changed limits; do not reset a panned view on an unrelated data update.
   Unsupported updates fail explicitly before replacing the last valid scene.
5. Use public GSP session APIs, view state and event contracts. Inventory missing
   view-observation/lifecycle hooks before implementation; add focused public GSP
   support where required. Do not build the product around private renderer fields,
   native pointer inspection or test instrumentation.
6. Unsupported artists, transforms and callbacks receive actionable diagnostics.
   There is no implicit raster fallback. Native styling/layout differences are
   reported; visual equivalence requirements must be explicit.

### Navigation versus source state

Decide the initial `ax.get_xlim()`/`get_ylim()`, toolbar history and callback contract
before publishing the facade. A detached native view is authoritative for interaction;
the authored Figure may otherwise still contain its original limits.

Where supported, reconcile coalesced view state at explicit Python synchronization
boundaries such as draw/pause. Do not call Matplotlib setters or callbacks for every
pointer event. Until a behavior is implemented and qualified, document or reject it
explicitly; do not imply ordinary Matplotlib callback or limit-query parity.
Reconciliation must distinguish unchanged authored limits from explicit user edits,
with deterministic precedence when data and native view state both changed.

### Figure lifecycle and output

Define and test `show(block=True)`, `show(block=False)`, repeated show/draw, multiple
figures, close-one/close-all, resource cleanup and failure recovery. Each manager owns
its GSP session. Blocking multi-window operation must service every open session;
nonblocking operation must state how the supported host event loop is integrated.

`draw_idle()` must coalesce authoring updates, independently of native navigation.
CPU Matplotlib `savefig()` may remain an explicit export route with its format behavior
documented and tested. Native capture, export and live presentation are distinct
operations; do not silently substitute one for another.

## Intended implementation commits

One integration owner coordinates these commits; no provider/model/account is fixed by
this document. Independent contributors can own compiler coverage or qualification
once the runtime contract and file ownership are settled. Use at most two workers with
nonoverlapping writes, and obey each repository's identity and pre-commit rules.

| Commit | Scope and owner | Acceptance / stopping point |
| --- | --- | --- |
| 1. Specify the native backend contract | VisPy2 integration owner: API names, supported entry points, limits/events, output and unsupported behavior; inventory public GSP gaps. | Runnable acceptance cases and explicit non-goals agreed; no general compatibility claim. |
| 2. Isolate shared import machinery | VisPy2 compiler owner: separate detached extraction, source transaction and compile-time layout from hybrid runtime code; preserve current imports where needed. | Existing compiler tests, source collection and poisoned-runtime checks pass; no hybrid controller/raster runtime dependency in native import. |
| 3. Add native pyplot canvas and manager | VisPy2 backend owner: `mpl_native` and lazy backend-selection helper; compile the existing scatter/image subset and display through ordinary sessions. | Existing authored scripts work with only backend selection added; unsupported plots fail clearly; no source/frame coordinator in native navigation. |
| 4. Complete lifecycle and event-loop handling | Backend owner; targeted GSP owner only if public hooks are missing. | Blocking/nonblocking, repeated show, multiple figures, close and cleanup pass through supported public APIs and real desktop windows. |
| 5. Reconcile explicit authored updates | Backend owner: coalesced draw/draw-idle, supported scatter/image replacements and explicit limits; preserve the current native view on unrelated updates. | Retained payload updates occur only for actual changes; resize/navigation stay source-independent; failed updates preserve the last valid scene. |
| 6. Qualify and publish the bounded facade | Qualification/docs owner: installed wheels, real continuous input, comparison media, one-line examples and explicit scope. | CI and native acceptance pass; maintainer reviews the one-line entry point itself; benchmark claims meet the rules below. |
| 7. Retire the hybrid implementation | Integration owner, after replacement coverage and caller inventory. | Migrate owned examples/tests, remove obsolete hybrid entry points with migration notes, and preserve independent GSP protocol coverage. |

Commit 6 is the first useful delivery: a one-line native facade for the already validated
scatter/image subset. It does not depend on general Matplotlib compatibility.
Ordinary lines, multiple supported artists per axes, paths/collections, bars and bands
are subsequent semantic coverage increments, selected from actual user scripts.
They should not delay the first bounded facade or acquire an implicit raster escape hatch.

The work is primarily in VisPy2. GSP changes are limited to demonstrated public API gaps;
Datoviz C changes require a separate evidenced engine need and coordination with the RC4
owner. This plan does not authorize edits to another active lane.

## Hybrid retirement boundaries

Inventory `mpl_backend.py`, `mpl_bridge` controllers, examples, review cases, docs and
qualification callers before removal. `compile_figure` currently shares extraction,
source-transaction and compile-time startup helpers with that package, so deleting the
whole package would break the native importer. Isolate shared compiler helpers first.

Preserve useful compiler/layout tests, independent Agg reference generation and GSP
figure-layer/frame protocol tests. Their existence does not require shipping a live
hybrid Matplotlib product. Remove obsolete controller-specific machinery only after
its remaining callers are migrated. Archive measurements and human issue records;
retirement must not rewrite them as fixed or approved.

## Performance claims and qualification

The intended message is: enable the native backend with one line to accelerate supported
Matplotlib plots. An eventual “100×” or “1000×” claim must name the operation, supported
plot profile and measured workload. One-line configuration is an API property;
acceleration is a measured result, not a universal multiplier.

Compare against ordinary Matplotlib Agg and live QtAgg as appropriate, not just against
our slow hybrid. Keep import, first completed frame, steady interaction, data updates,
export, memory and transfer costs separate. Qualify continuous input, completed window
content, event delivery age, final release, zoom, resize, post-resize drag and close.
Repeat source-independence and no-navigation-data-upload checks from installed wheels.

The current roughly 208× result is for completed navigation snapshots of one million
points plus a 1024² image, including readback and PNG encoding, on one Linux/NVIDIA host.
It is not a measured 208× live FPS improvement over QtAgg. The roughly 98× data-replacement
result is similarly workload-specific. Native styling/layout is adapted. A 1000× result
is a target to demonstrate, not an established result. See the
[semantic qualification](matplotlib-semantic.md#initial-performance-qualification).

Documentation and marketing must preserve those distinctions, disclose unsupported
semantics and include representative workloads where the gain is smaller.
