# Changelog

This file records user-visible VisPy2 changes. Versions marked unpublished below
record historical development candidates.

## 2.0.0a1 — 2026-12-19

- Published the first public alpha on PyPI with GSP `1.0.0a1` and Datoviz `0.4.0rc4`.

- Compatible Datoviz runtimes enable 3D orbit, pan, zoom and reset by default.
  Desktop windows, browser examples and notebook widgets use the same capability checks.

- Blocking `Figure.show()` now defaults to Datoviz. Use `show(backend="matplotlib")`
  for the previous behavior. Both `show()` and `savefig()` accept a backend name.
  File export still defaults to Matplotlib.

- Set the first preview version to `2.0.0a1`, with exact `gsp-core==1.0.0a1` and
  `gsp-matplotlib==1.0.0a1` / `gsp-datoviz==1.0.0a1` extra pins. The `0.2.0a1` section below
  and earlier qualification records remain historical.

- Import nested Matplotlib GridSpecs (`GridSpecFromSubplotSpec`, `subgridspec`) as
  one aligned grid per GridSpec instead of one grid inferred from every axes box.
  Each nested group is laid out inside its parent cell with its own ratios, spans
  and gaps (`demo_constrained_layout`, `gridspec_nested`). Sibling groups size
  their guide bands separately, so their plot edges are not aligned with each other.

- Import stock Matplotlib polar axes as native GSP projected views with a polar
  guide, instead of refusing them. Offset, direction, sectors, holes, log and
  symlog radii, and fixed ticks and labels carry over; bars follow their arcs.
  Reversed radii, non-linear angles, twins and other unsupported cases are
  refused by name.

- Import Matplotlib dashes as GPU dashes: dashed lines, collections, contours, patch
  edges, grid lines, spines and legend handles keep their resolved pattern and
  offset (`GSP-VIS-022`, `GSP-SCENE-028`) instead of being refused. Dashes are never
  drawn solid or split on the CPU; engines without GPU dashing refuse them.

- Add opt-in per-line dense-path preferences to the native Matplotlib helper,
  with one grouped, suppressible performance warning per figure. STROKED remains
  the default; AUTO/ENVELOPE require a compatible RC4 runtime.

- Added bounded solid `plot()` lines, finite gaps and mixed line/scatter semantic
  import, with stable painter order and retained authored path-value updates.
  New review cases compare ordinary QtAgg with native interaction; unsupported
  line styles and structural updates fail explicitly.

- Removed the experimental hybrid Matplotlib backend, live bridge/controller, raster
  composition, examples, profilers and review cases after approval of the semantic
  importer and native pyplot backend. Use `vispy2.enable_matplotlib()` for
  ordinary supported pyplot scripts, or `compile_figure` for detached scenes.
- Added detached scatter/image semantic import and a native pyplot backend with
  retained GSP navigation and authored value transactions.

- Added a Datoviz installation extra for the coordinated first alpha and six runnable scientific starting examples.
- Repair CI checkout-layout assumptions and qualify explicit Datoviz source revisions or hash-verified candidate wheels.

### Producer conveniences

- Added subplot grids with squeezing, mixed projections, and custom normalized panel allocations;
  single-axes construction and ordinary `add_axes()` horizontal strips remain compatible.
- Added explicit 2D `fit_data()` / `autoscale()` with finite geometry bounds and inline transforms.
- Added transitive programmatic linked x/y limits through `link_axes`, `sharex`, and `sharey`;
  native linked navigation remains deferred.
- Added triangle-based bars, weighted/density/cumulative histograms, non-crossing filled bands,
  and reference lines/spans capturing the current ranges.
- Added optional retained point updates through caller-owned `PointUpdateSession`, preserving
  visual topology and updating producer state only after session success.
- Split the producer implementation into focused internal modules while keeping public imports.
- Semantic records own immutable array payloads, so caller mutations cannot alter a snapshot.

### Protocol architecture

- Emit identity-only GSP panels plus explicit full-target panel layout intent.
- Move clipping policy to visual attachments through `Axes.set_clip_scope`.
- Expose typed local `EmissionFeature` values for textured-unlit mesh and linear-filter emission;
  these values are non-wire producer information and never session capabilities.

### Documentation

- Documented the opt-in Matplotlib approximate-depth adapter option, explicit sphere shading,
  live layout refresh, and single-click review decisions with automatic note saving.
- Recorded the integrated December review baseline separately from the published RC3 runtime
  checks and the pending qualification of the finished RC4 build.

- Defined the coordinated first alpha scope and added six headless launch examples for measurements, distributions, scalar images, linked subplot grids, fitted 3D geometry and retained point updates. Each selects Matplotlib or Datoviz through an explicit session; Matplotlib supports PNG/SVG/PDF output and Datoviz supports PNG.

- Publish checked-in gallery PNGs in the documentation site and resolve repository source links
  to GitHub while retaining local review links.

- Reconciled historical qualification reports with subsequent owner acceptance.
- Expanded the user guide to cover the complete public 2D surface, scalar images, color scales,
  colorbars, guides, lighting, output, sessions, and limitations.
- Added a compact public API reference plus installation and development guidance.

## 0.2.0a1 — unpublished candidate

### Added

- Backend-neutral `Figure`, `Axes`, and `Axes3D` producers for typed GSP scene snapshots.
- Points, markers, pixels, segments, paths, vectors, bounded primitives, text, meshes, and images.
- Scalar color scales, scalar point/marker encoding, image mapping, and colorbar guide intent.
- Semantic axes labels, titles, explicit ticks, grids, ranges, and canvas size.
- Perspective and orthographic View3D cameras with fit, orbit, pan, zoom, and reset reducers.
- DATA-space spheres, vectors, primitives, pixels, and screen-facing text billboards in View3D.
- Bounded mesh textures and flat-Lambert lighting with ambient and directional light state.
- Explicit caller-owned GSP sessions, resolved-layout forwarding, and bounded query forwarding.
- Matplotlib one-shot `savefig` and blocking `show` conveniences.
- Cross-backend galleries, live paired review, exact-wheel validation, and portable evidence.

### Boundaries

- Scene execution accepts one or more 2D or 3D axes, including mixed figures, and emits an
  explicit deterministic left-to-right panel layout.
- VisPy2 imports `gsp-core` but no concrete adapter.
- Non-blocking and interactive execution requires an explicit caller-owned session.
- Datoviz DATA-space scalar images and linked colorbars are supported on the qualified retained
  View2D path; image-texel readback and comprehensive 3D/item/glyph queries remain unsupported.
- Live Datoviz View3D navigation remains experimental and opt-in.
