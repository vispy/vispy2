# VisPy2

**Scientific plots in Python, drawn on your GPU.**

VisPy2 lets you open your existing Matplotlib scripts in a native GPU window. You can also build
2D and 3D figures with a small Python API. It runs on the desktop with Vulkan and in the browser
with WebGPU.

> **Alpha software.** VisPy2 is not on PyPI yet, so you need to [build local wheels](#install).
> The API and the range of supported plots are still growing.

[![Stars, terrain, traces, a vortex, an attractor, a shell, orbits and cells drawn in VisPy2](docs/native-gallery.webp)](examples/native/README.md)

[Explore the native gallery](examples/native/README.md) · [Browse Matplotlib examples](docs/matplotlib-gallery.md) · [Run the benchmarks](benchmarks/README.md)

## Use your Matplotlib scripts

Enable VisPy2 before you import `pyplot`:

```python
import vispy2
vispy2.enable_matplotlib()

import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 4 * np.pi, 10_000)
plt.plot(x, np.sin(x))
plt.show()
```

The rest of your script stays the same. VisPy2 supports a tested subset of Matplotlib. See
[Know the limits](#know-the-limits) for details.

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

You can save the same figure as a PNG, SVG or PDF. You can also render the PNG on the GPU:

```python
fig.savefig("figure.pdf")
fig.savefig("figure.png", backend="datoviz")
```

VisPy2 supports native 3D figures as well as 2D ones. The [user guide](docs/user-guide.md)
covers subplots, histograms, images, colorbars and linked limits. The
[API reference](docs/api-reference.md) lists the full API.

## Work interactively

- **Terminal IPython:** call `vispy2.enable_ipython()` after you select the backend. Windows stay
  responsive while you type, and changes to your artists show up in the open window. See
  [terminal IPython](docs/matplotlib-native.md#interactive-terminal-ipython).
- **Jupyter with Matplotlib:** figures appear as static GPU-rendered images. See
  [notebooks](docs/matplotlib-native-notebook.md).
- **Jupyter with the VisPy2 API:** native figures can use an experimental
  [interactive notebook widget](docs/notebook-widget.md). It can optionally stream H.264 video
  while the view moves.

## Run it in the browser

The [website](website/README.md) includes a Matplotlib gallery and a Python playground. Python
runs inside the page through Pyodide, so no remote Python server is involved. The website is
currently a local preview that you build from source.

## Install

You need:

- Python 3.13 or newer
- a working Vulkan driver
- [GSP](https://github.com/vispy/gsp) checked out next to this repository

Start in the VisPy2 checkout with a clean virtual environment and an empty or new `../wheels` directory.

```console
python -m pip install "build>=1,<2"
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-core
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-datoviz
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-matplotlib
python -m build --wheel --outdir ../wheels .
```

Copy the Datoviz 0.4.0rc4 wheel for your platform into the same new directory, then install all the
wheels:

```console
python -m pip install --find-links ../wheels "vispy2[datoviz,matplotlib]==2.0.0a1" "datoviz==0.4.0rc4" "matplotlib==3.11.2"
python -m pip check
```

The [installation guide](docs/installation.md) explains which Datoviz versions to use, how to do a
smaller install and how to check your setup.

## How it fits together

VisPy2 describes figures with the scene and session contract from
[GSP](https://github.com/vispy/gsp). [Datoviz](https://github.com/datoviz/datoviz) is the GPU
engine that draws them. For contributor setup, see [DEVELOPMENT.md](DEVELOPMENT.md).

## Know the limits

- VisPy2 supports a tested subset of Matplotlib. Fonts, ticks and spacing can look different.
- Matplotlib mouse and key callbacks don't work yet, and neither does `FuncAnimation`.
- Linked VisPy2 axes follow limits that you set from Python. They don't follow mouse navigation.
- In Jupyter, Matplotlib figures are static. Only native VisPy2 figures can be interactive,
  through the experimental notebook widget.

For the full picture, see the [capability matrix](docs/capability-matrix.md) and the
[release scope](docs/first-release.md).

## Feedback, history and license

Found a problem? [Open an issue](https://github.com/vispy/vispy2/issues) and include a short
script and the full error message.

VisPy2 started as the experimental `gsp_vispy2` package in `vispy/GSP_API`. Its history is
recorded in [PROVENANCE.md](PROVENANCE.md). VisPy2 is released under the
[BSD 3-Clause license](LICENSE).
