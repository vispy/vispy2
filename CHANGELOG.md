# Changelog

This file records user-visible VisPy2 changes. The project is not yet published; the version below
describes the current experimental candidate rather than a package-index release.

## Unreleased

- Added an experimental, optional pyplot backend, `module://vispy2.mpl_backend`, for bounded
  scatter and image scripts: owned per-figure GSP sessions (Datoviz by default), nonblocking show,
  `pause` and `draw_idle`, independent close, CPU `savefig` and completed-readback capture.
- Added opt-in `bridge_figure(..., ownership="live", updates=True)` source updates. Same-shape
  scatter and image changes are retained; other changes re-render explicitly. `updates` defaults
  to `False`, which keeps the fixed-source behavior.
- Added a pyplot backend example, profiler and review case.
- Added `MatplotlibController` for the experimental bridge: offscreen or hosted display, resize,
  and a choice of source-preserving `snapshot` (default) or `live` figure ownership. It requires
  GSP `scene.frame_outcomes.v1` sessions.
- Added a hosted Matplotlib controller example and its review case.

- Resolve qualified Matplotlib bridge layouts without an initial Agg data raster, with a
  full-draw override, diagnostic fallbacks, phase timings and fresh-process profiling.
- Restore source scalar normalization, mapped colors and subplot defaults after bridge capture.

- Added an experimental offscreen Matplotlib Figure bridge with detached scatter/image
  extraction, explicit CPU routing, eager coordinated navigation and independent Agg checks.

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
