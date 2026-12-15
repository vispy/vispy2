# Producer and backend boundary

VisPy2 builds typed, backend-neutral `gsp.Scene` snapshots. A `Figure` and its `Axes` never retain a
Matplotlib figure, a Datoviz handle, an open session, or backend capability state.

```python
import vispy2 as vp

figure, axes = vp.subplots()
axes.scatter([0, 1], [1, 0])
scene = figure.to_scene()
```

Backend packages register providers in the `gsp.backends` entry-point group. Discovering metadata
is lazy; probing or opening a session performs dependency and API checks. Selection is explicit:

```python
import gsp

print(gsp.discover_backends())
print(gsp.discover_backends(probe=True))

with gsp.open_session("datoviz", require={"visual.points"}) as session:
    figure.display(session, block=True, frame_count=2)
```

Blocking `Figure.show()` manages a Datoviz session by default and drives its event loop until
the window closes. `Figure.savefig()` manages a Matplotlib session by default. Both accept
`backend=` to override the default. Use a caller-owned session for non-blocking display or
when subsequent operations need the same renderer.

`Figure.to_scene()` requires at least one axes. Figures may contain multiple `Axes` and `Axes3D`
instances in any order. Each axes retains its own panel, view, visuals, attachments, and guides;
the producer emits explicit normalized panel allocations for the complete figure. Ordinary
`add_axes()` uses equal-width horizontal strips; `subplots(nrows, ncols)` uses a row-major grid.
Custom outer allocations remain GSP `NormalizedRenderTargetRect` intent, not backend layout state.

## Producer conveniences and linked limits

2D `fit_data()` / `autoscale()` computes finite DATA bounds once. Bars, histograms, and filled
bands lower to existing GSP triangle-list `PrimitiveVisual` records; reference lines lower to
`SegmentVisual`. They introduce no protocol visual family, native object, automatic legend, or
new renderer capability. Providers still require their existing primitive/segment contracts.

`Figure.link_axes`, `Axes.sharex`, and `Axes.sharey` maintain producer-owned groups of 2D limits.
Setters and fitting propagate selected dimensions, preserving separate immutable views and view
IDs. Links are not serialized as a GSP link contract. Native session navigation does not update
other linked panels; programmatic changes require redisplay after rendering. Native linked
navigation remains deferred.

Internal implementation modules may be refactored early as responsibilities grow. Keep the public
producer imports/API, semantic behavior, tests, and authoritative GSP contracts stable through
those changes. Figure/layout, axes, input conversion, fitting, and scientific geometry have
separate responsibilities. Concrete adapter imports remain outside VisPy2.

## Optional retained point-update session

`Figure.update_point(session, visual)` delegates to GSP's optional `PointUpdateSession`, advertised
as `scene.update.points.v1`. The figure's scene must already be rendered in that same open session.
The operation preserves visual topology, attachment, coordinate space, transform, and scalar-color
binding, while replacing positions, colors/scalar values, or sizes. Hidden attachments are outside
the extension. Changes to point count, guides, views, or resources require full rendering.

VisPy2 validates before forwarding the stable scene ID, then replaces its semantic visual only
after session success. It retains no session. Earlier snapshots remain unchanged. Calling
`session.update_point` directly affects only renderer/session state, so callers must separately
manage their producer state if they bypass the figure convenience.

Session `scene_revision(scene_id)` starts at zero for the first successful render and increases
with successful rerenders/updates. Rejected updates do not advance it. This is separate from a
View3D camera revision and from any producer link state. Querying updated values remains governed
by the provider's independent query capability and the current retained view.

## Minimal public query

Open and retain a caller-owned session, render the figure into that same session, then pass a GSP
`QueryRequest` to `Figure.query()`:

```python
from gsp.protocol import QueryPayload, QueryRequest

request = QueryRequest(
    id="query:point",
    panel_id=axes.panel.id,
    coordinate=(0.0, 0.0),
    requested_payload=(QueryPayload.IDENTITY,),
)
with vp.open_session("matplotlib", require={"query.panel"}) as session:
    figure.display(session, block=False)
    result = figure.query(session, request)
```

`Figure.query()` neither creates, runs, nor closes a session. It rebuilds the semantic snapshot,
forwards the request with the figure's stable scene ID, returns the session's `QueryResult`
unchanged, and retains neither object. The caller owns the session for the entire display/query
sequence and must redisplay after changing figure state. Calling `session.query(request)` directly
targets that session's latest rendered scene; an explicit `scene_id=...` selects another render
that is still owned by the same open session.

Lifecycle errors and query capability results are distinct. Querying through a session that is
closed, or before that stable scene ID has been rendered into the session, raises the backend's
session-state error unchanged. Once lifecycle state and request structure are valid, a rendered
visual family without a proven query path returns a structured `QueryResult` with
`status=UNSUPPORTED`; it is not converted into an exception. Supported paths may return `HIT`,
`MISS`, or another protocol status.

The Matplotlib-only installed-wheel example `examples/minimal_query.py` verifies one point `HIT`
and the current structured `UNSUPPORTED` result for a scene containing a sphere and vector. This
is a bounded integration example, not a claim of comprehensive picking, 3D occlusion picking, or
sphere/vector item queries.

## Static View3D and camera

Use `projection="3d"` to create an `Axes3D`. It owns semantic camera and projection state only:

```python
figure, axes = vp.subplots(projection="3d")
axes.mesh(
    [[-1, -1, 0], [1, -1, 0], [0, 1, 0]],
    [[0, 1, 2]],
    color=[70, 130, 220, 255],
)
axes.fit_camera()
scene = figure.to_scene()
```

`set_camera()`, `set_perspective()`, `set_orthographic()`, `orbit()`, `pan()`, `zoom()`,
`reset_camera()`, and `fit_camera()` each update canonical `View3D` state and increment its
revision. Orbit, pan, and zoom use the GSP reducers; they do not retain a backend or claim live
backend navigation support.

Perspective fitting preserves view direction, targets the DATA bounds center, contains the
bounding sphere at the limiting vertical/horizontal field of view, and resolves positive
near/far planes. Orthographic fitting projects all bounds corners into the camera basis, preserves
reversed x/y limits, and resolves a non-degenerate depth range. The margin must be finite and at
least one. Fitting without a finite DATA-space 3D visual is an explicit error.
`Axes3D.mesh()` requires `(N, 3)` positions; visual transforms are explicitly rejected in this
static slice because a 3D transform model is outside M275.

Static mesh rendering requires:

- `meshvisual.positions3d.data.view3d.v1`;
- `view3d.static.perspective.v1` or `view3d.static.orthographic.v1`;
- the backend's ordinary `visual.mesh` surface.

Matplotlib provides deterministic reference rendering with its documented 3D depth adaptation.
Datoviz uses the public v0.4 View3D binding and advertises strict retained DATA-space/depth behavior
only when the installed binding proves those capabilities. Unsupported projections and mesh
behavior must be surfaced by capability checks or backend diagnostics; VisPy2 does not silently
adapt them.

The installed-wheel example `examples/static_mesh3d.py` builds both projections and captures PNGs
through either backend.

## Sphere visuals

`Axes3D.spheres(x, y, z, radius=..., color=...)` creates DATA-space `SphereVisual` values.
`radius` accepts one strictly positive DATA-space radius or one radius per sphere; `color` accepts
one RGBA value or one RGBA value per sphere. Camera fitting includes the full
`position - radius` to `position + radius` extent rather than fitting sphere centers alone.

Opening a session for the sphere example requires the provider capability `visual.sphere`.
Datoviz lowers spheres to its public raycast-impostor visual and advertises
`spherevisual.analytic_surface_depth.v1` only when that binding surface is available. Matplotlib
advertises only `spherevisual.v1`: it draws projected circles in far-to-near center-depth order,
and perspective radius projection is a view-plane approximation rather than exact sphere
silhouette or analytic surface depth. Datoviz's raycast spheres therefore have native shading and
analytic surface depth that intentionally differ from Matplotlib's flat projected-circle
adaptation. This is a backend realization difference, not a new sphere material contract.

The installed-wheel example `examples/spheres_3d.py` builds perspective and orthographic scenes.
Its historical M278 evidence is Matplotlib-only. M283 gallery 2 subsequently qualified a Datoviz
sphere capture in the exact installed-wheel runtime. Later M284 evidence completed repeated static
and live lifecycle stress for that recorded runtime.

## Vector visuals

`Axes.vectors(x, y, u, v, ...)` and `Axes3D.vectors(x, y, z, u, v, w, ...)` create
straight DATA-space `VectorVisual` values. `scale` and `anchor="tail"|"center"|"head"` resolve
canonical endpoints before backend lowering. Widths are logical canvas pixels; colors and widths
may be uniform or per item. Caps are visual-wide and limited to the GSP `VectorCap` vocabulary.

`Axes.quiver(...)`, `Axes3D.quiver(...)`, and module-level `vispy2.quiver(...)` are thin aliases
over the same semantic record. They deliberately do not emulate Matplotlib's `quiver` keyword
surface.

Datoviz lowering uses public `dvz_vector` dense attributes plus `DvzVectorStyle`, preserving
source item identity. M279's isolated evidence did not include native capture; M283 gallery 2 now
provides one integrated installed-wheel capture. Matplotlib uses deterministic line-and-marker-cap
artists: endpoint placement, scale, color, and width are preserved, while head rasterization is
explicitly adapted. Its 3D path projects the canonical endpoints into a 2D overlay rather than
using native Matplotlib 3D axes. Curves, per-item caps, dashes, and backend-native style structures
are outside this API.

The older `examples/vectors_2d_3d.py` remains a Matplotlib reference example. M283 galleries 1 and
2 exercise Datoviz file output after checking the straight-vector, DATA-space View3D, and
triangle-head capabilities.

## Primitive visuals

`Axes.primitives(positions, topology=...)`, `Axes3D.primitives(...)`, and module-level
`vispy2.primitives(...)` produce the bounded `PrimitiveVisual` escape hatch. The only topologies
are `point_list`, `line_list`, `line_strip`, `triangle_list`, and `triangle_strip`. Its bounded
fields are an ID, topology, `(N, 2)` or `(N, 3)` real finite DATA-space positions, uniform or
per-public-vertex RGBA colors, optional flat public vertex indices, coordinate space, and the
existing 2D visual transform binding. Optional indices select from the public positions and colors;
topology cardinality is validated on that resolved sequence after indexing.

The API intentionally has no shader, pipeline, material, depth, culling, instancing, slot, or
native-handle parameters. Datoviz lowering uses the public `dvz_primitive` constructor, dense
position and color attributes, and optional public index binding. Matplotlib deterministically
adapts the five topologies to point, line, or triangle collections. Point colors remain
per-vertex; line and triangle colors are the mean of each primitive's vertex RGBA values rather
than interpolated GPU colors. The 3D path projects vertices to a 2D overlay, uses painter ordering
by mean projected depth for triangles, and does not claim native depth-buffer or exact raster
semantics.

The installed-wheel `examples/primitive_topologies.py` gallery includes all five topologies and
both indexed and unindexed inputs as a Matplotlib reference. M283 galleries 1 and 3 subsequently
qualified Datoviz primitive captures for the exact probed runtime.

The corrected gallery 3 deliberately uses a uniform primitive color, so it makes no cross-backend
per-vertex interpolation claim. Its pixel anchors are distinct from every primitive vertex and
offset in depth, avoiding coplanar or equal-depth positional ties.

## Text billboards in View3D

`Axes3D.text(x, y, z, texts, ...)` creates screen-facing `TextVisual` billboards anchored at
projected 3D DATA positions. Font size remains in logical pixels as camera distance changes.
Generic sans, serif, and monospace roles, layout-box anchors, display-plane rotation, RGBA color,
and integer `z_order` are semantic. Overlay ordering is stable: higher `z_order` values appear
above lower values, without claiming depth occlusion.

Matplotlib projects each DATA anchor into an axes-fraction overlay and maps generic roles through
its configured font-family aliases. Datoviz public lowering uses retained UTF-8 text, style, and
placement objects; because its public style takes a concrete font pointer rather than a generic
role, the adapter leaves that pointer unset and uses the backend default font. Historical M281
coverage was limited to lowering and a no-capture smoke path. M283 gallery 2 subsequently
qualified one integrated Datoviz billboard capture, and M284 completed repeated lifecycle stress
for its recorded runtime. Glyph parity remains outside those claims.

Exact fonts, glyph coverage, metrics, shaping, and rasterization vary by backend. Font files,
glyph IDs or atlases, rich text, per-glyph query, raster parity, and strict depth occlusion are not
part of this API. The historical Matplotlib-only `examples/text_billboards_3d.py` uses independent
sans, serif, and monospace labels. M283 gallery 2 is the cross-backend billboard journey.

## Pixel visuals

`Axes.pixels(x, y, color=..., size=...)` creates 2D DATA-space screen-aligned squares. `Axes3D.pixels(x, y, z, ...)` creates screen-facing squares anchored at projected 3D DATA positions, and `vispy2.pixels(...)` is the module-level 2D convenience. `size` is a strictly positive logical-pixel width, scalar or per item.

Matplotlib preserves deterministic square shape and logical width in 2D; its 3D path is an
explicit projected-square overlay adaptation without strict GPU depth occlusion. The Datoviz
adapter uses the public v0.4 `dvz_pixel` visual and its `pixel_size_px` attribute, with exact
lowering covered by binding tests and M283 galleries 1 and 3 providing installed-wheel captures.
M284 subsequently completed repeated native lifecycle stress for its recorded runtime.
