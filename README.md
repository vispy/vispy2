# VisPy2

**Scientific plots in Python, drawn on your GPU.**

Keep your Matplotlib scripts and open them in a native window, or build 2D and 3D figures
with a small Python API. VisPy2 runs on the desktop with Vulkan and in the browser with WebGPU.

> **Installation.** [Build local wheels](#install) until VisPy2 is available on PyPI.
> The API and the range of supported plots are still growing.

[![Stars, terrain, traces, a vortex, an attractor, a shell, orbits and cells drawn in VisPy2](docs/native-gallery.webp)](examples/native/README.md)

[Explore the native gallery](examples/native/README.md) · [Browse Matplotlib examples](docs/matplotlib-gallery.md) · [Run the benchmarks](benchmarks/README.md)

## Use it with Matplotlib

Add two lines before importing pyplot:

```python
import vispy2
vispy2.use_matplotlib_backend()

import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 4 * np.pi, 10_000)
plt.plot(x, np.sin(x))
plt.show()
```

`plt.show()` opens a desktop Vulkan window. Drag to pan and scroll to zoom. The window moves the
GPU view without redrawing the Matplotlib figure.

Many common plots work, including lines, scatters, bars, images, contours, colorbars and 3D
surfaces. An unsupported figure raises a clear error instead of switching to a Matplotlib image.
See the [native backend guide](docs/matplotlib-native.md) for what is supported.

## Use the VisPy2 API

```python
import numpy as np
import vispy2 as vp

x = np.linspace(0, 10, 500)
fig, ax = vp.subplots()
ax.plot(x, np.sin(x), color=[40, 110, 220, 255], width=2)
ax.scatter(x[::25], np.sin(x[::25]), size=9, color=[230, 80, 50, 255])
ax.set_xlabel("Time (s)")
ax.set_ylabel("Signal")
ax.fit_data()
fig.show()
```

Save the same figure as a PNG, SVG or PDF, or ask the GPU for a PNG:

```python
fig.savefig("figure.pdf")
fig.savefig("figure.png", backend="datoviz")
```

The [user guide](docs/user-guide.md) covers subplots, histograms, images, colorbars and linked
limits.

## Plot in native 3D

Positions stay in three dimensions on the GPU, so surfaces hide what is behind them.

```python
import vispy2 as vp

fig, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[70, 130, 220, 255],
)
ax.spheres([0], [0], [0.5], radius=0.5, color=[230, 57, 70, 255])
ax.fit_camera()
fig.show()
```

Matplotlib figures made with `projection="3d"` use the same two-line setup as 2D figures.
Mouse orbiting in desktop windows is experimental and
[off by default](docs/first-release.md#limits-to-keep-visible).

## Explore large datasets

The [desktop benchmarks](benchmarks/README.md) measure QtAgg and Vulkan on the
same seeded plots. They separate updating axis limits in Python from moving
the view over data already on the GPU. The distinction matters when adapting
an interactive application. Recompiling a large figure on every Python update
can take longer than drawing it with Agg.

## Work interactively

In terminal IPython, call `vispy2.enable_ipython()` after selecting the backend. Windows stay
responsive while you type, and edits to your artists appear in the open window. Jupyter can show
static GPU images. Native VisPy2 figures can also use an experimental
[interactive notebook widget](docs/notebook-widget.md) with optional H.264 during motion. See [terminal IPython](docs/matplotlib-native.md#interactive-terminal-ipython)
and [notebooks](docs/matplotlib-native-notebook.md).

## Run it in the browser

The [website](website/README.md) includes a Matplotlib gallery and a Python playground. Python
runs in the page through Pyodide, with no remote Python server. It is currently a local preview
that you build from source.

## Install

You need Python 3.13 or newer, a working Vulkan driver, and [GSP](https://github.com/vispy/gsp)
checked out next to this repository. In a clean virtual environment, run:

```console
python -m pip install "build>=1,<2"
mkdir -p ../wheels
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-core
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-datoviz
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-matplotlib
python -m build --wheel --outdir ../wheels .
```

Add the matching Datoviz 0.4 development wheel to that fresh directory, then install the set:

```console
python -m pip install ../wheels/*.whl matplotlib==3.11.2
```

The [installation guide](docs/installation.md) explains Datoviz versions, smaller installs and how
to check your setup.

## How it works

VisPy2 describes a plot. GSP carries that description to a renderer. Datoviz draws it.

~~~mermaid
flowchart TD
    M[Matplotlib script] --> V[VisPy2]
    A[VisPy2 API] --> V
    V -->|scene| G[GSP session]
    G --> D[Datoviz]
    G --> R[Matplotlib adapter]
    D --> W[Desktop window · Vulkan]
    D --> B[Browser · WebGPU]
    R --> F[PNG · SVG · PDF]
~~~

- **VisPy2** is the plotting library: figures, axes, visuals and cameras.
- **[GSP](https://github.com/vispy/gsp)** defines the scene format, rendering sessions and feature checks.
- **[Datoviz](https://datoviz.org/)** is the GPU rendering engine.

Figures hold no windows or GPU data, so you can build a plot without a renderer and choose one
later. [Producers and backends](docs/producer-and-backends.md) explains this boundary.

## Know the limits

- Matplotlib support is a tested subset. Fonts, ticks and spacing can differ.
- Matplotlib mouse and key callbacks and `FuncAnimation` are not available.
- Linked VisPy2 axes follow limits set from Python, not mouse navigation.
- Interactive figures inside Jupyter are not available.

The [capability matrix](docs/capability-matrix.md) and
[release scope](docs/first-release.md) give the full picture.

## Find your way

| I want to… | Go to |
| --- | --- |
| Learn the API | [User guide](docs/user-guide.md) |
| Look up a method | [API reference](docs/api-reference.md) |
| Run example scripts | [Examples](examples/README.md) |
| Compare Matplotlib figures | [Matplotlib gallery](docs/matplotlib-gallery.md) |
| Follow the release | [Release readiness](docs/release-readiness.md) and [changelog](CHANGELOG.md) |
| Contribute | [Development guide](DEVELOPMENT.md) |
| Review a candidate | [Review dashboard](docs/review-dashboard.md) and [project review](docs/review.md) |

Found a problem? [Open an issue](https://github.com/vispy/vispy2/issues) with a short script and
the full error.

VisPy2 grew out of the experimental `gsp_vispy2` package in `vispy/GSP_API`.
[Provenance](PROVENANCE.md) records its history. It is available under the
[BSD 3-Clause license](LICENSE).
