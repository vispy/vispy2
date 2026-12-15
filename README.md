# VisPy2

For the first-alpha review, use the [local dark dashboard](docs/review-dashboard.md): compare captures and scripted videos, inspect source, launch desktop examples and save assessments.

VisPy2 is a high-level scientific plotting producer for GSP scenes.

The [first alpha scope and six launch examples](docs/first-release.md) describe the coordinated GSP, VisPy2 and Datoviz v0.4 release target, supported output formats and current limits.

Figures and axes own semantic plotting state only. Backend selection, capabilities, native
resources, windows, event loops, and displays belong to GSP sessions. VisPy2 depends on `gsp-core`
and never imports a concrete backend adapter.

Each scene contains explicit full-target panel layout intent. Panels are scene-scoped identities,
visual attachments own clipping scope, and `vispy2.EMISSION_FEATURES` reports only what this
producer can construct—it never substitutes for renderer session capabilities.

```python
import vispy2 as vp

figure, axes = vp.subplots()
axes.scatter([0, 1], [1, 0])
axes.autoscale(margin=1.5)
figure.show()  # Datoviz
```

Install `vispy2[datoviz]` for the default window and `vispy2[matplotlib]` for the default
`figure.savefig("figure.png")` export. Override either with `figure.show(backend="matplotlib")`
or `figure.savefig("figure.png", backend="datoviz")`.

For supported Matplotlib scripts, select the [native backend](docs/matplotlib-native.md)
before importing pyplot. Solid lines, circular scatter and nearest images compile
into GSP scenes; native navigation does not call Matplotlib.

```python
import vispy2
vispy2.use_matplotlib_backend()
import matplotlib.pyplot as plt

plt.plot([0, 1, 2], [0, 1, 0])
plt.show()
```

Create a grid, fit its data once, and link programmatic limits:

```python
figure, grid = vp.subplots(2, 2, squeeze=False)
grid[0, 0].hist([1, 2, 2, 3], bins=[0, 1, 2, 3, 4])
grid[0, 1].bar([1, 2], [3, -1])
grid[1, 0].fill_between([0, 1, 2], [0, 1, 0])
for axes in grid.flat:
    if axes.visuals:
        axes.fit_data()
figure.link_axes(grid[0, 0], grid[0, 1], x=True, y=False)
```

`subplots()` keeps its single-axes return. Larger grids return an object array, with singleton
rows/columns squeezed by default; `squeeze=False` keeps two dimensions. Links apply to producer
setters and fitting. Native mouse navigation across linked axes is deferred.

For a static 3D scene, request an `Axes3D`, add a DATA-space mesh, and fit the semantic camera:

```python
figure, axes = vp.subplots(projection="3d")
axes.mesh(
    [[-1, -1, 0], [1, -1, 0], [0, 1, 0]],
    [[0, 1, 2]],
    color=[70, 130, 220, 255],
)
axes.fit_camera()
```

For bounded DATA-space spheres, use `Axes3D.spheres()`. Camera fitting includes radii:

```python
figure, axes = vp.subplots(projection="3d")
axes.spheres(
    [0.0, 1.0],
    [0.0, 0.0],
    [0.0, -0.5],
    radius=[0.5, 0.25],
    color=[[230, 57, 70, 255], [69, 123, 157, 255]],
)
axes.fit_camera()
```

Use an explicit caller-owned session for non-blocking display, retained updates, or queries. See [Producer and backend boundary](docs/producer-and-backends.md).

For an end-to-end introduction, see the [user guide](docs/user-guide.md), the
[public API reference](docs/api-reference.md), the [installed-wheel gallery](docs/gallery.md),
the exact [capability matrix](docs/capability-matrix.md), and the
[interactive project review](docs/review.md).

Local wheel commands are in [Installation](docs/installation.md). Contributors should read
[Developing VisPy2](DEVELOPMENT.md), and user-visible changes are recorded in the
[changelog](CHANGELOG.md).

The first alpha targets both the `matplotlib` and `datoviz` rendering combinations. The Datoviz combination requires compatible adapter and runtime artifacts to pass installed-wheel qualification before publication. Source-checkout selection through `GSP_DATOVIZ_SOURCE` remains a development workflow; it does not establish wheel compatibility.

This repository has a fresh history curated from the experimental `gsp_vispy2` producer in
`vispy/GSP_API`. Its source repository is [vispy/vispy2](https://github.com/vispy/vispy2); the
package is not yet published.

During this experimental phase, refactor growing implementation modules early. Preserve the
public producer API, its tests, and the authoritative GSP contracts while separating figure/layout,
2D axes, 3D axes, conversion, fitting, and scientific geometry. Internal file locations are not
compatibility promises; VisPy2 continues to import no concrete adapters.
