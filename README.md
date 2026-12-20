# VisPy2

**Scientific plots in Python, drawn on your GPU.**

VisPy2 lets you open your existing Matplotlib scripts in a native GPU window. You can also build
2D and 3D figures with a small Python API. It runs on the desktop with Vulkan and in the browser
with WebGPU.

> **First alpha.** [Install VisPy2](#install) with Python 3.13 or newer. The API and the range of supported plots are still growing.

[![Stars, terrain, traces, a vortex, an attractor, a shell, orbits and cells drawn in VisPy2](https://raw.githubusercontent.com/vispy/vispy2/v2.0.0a1/docs/native-gallery.webp)](https://github.com/vispy/vispy2/blob/v2.0.0a1/examples/native/README.md)

[Explore the native gallery](https://github.com/vispy/vispy2/blob/v2.0.0a1/examples/native/README.md) · [Browse Matplotlib examples](https://github.com/vispy/vispy2/blob/v2.0.0a1/docs/matplotlib-gallery.md) · [Run the benchmarks](https://github.com/vispy/vispy2/blob/v2.0.0a1/benchmarks/README.md)

[Choose a plotting workflow](https://github.com/vispy/vispy2/blob/main/docs/plotting-workflows.md) · [User guide](https://github.com/vispy/vispy2/blob/main/docs/user-guide.md) · [API reference](https://github.com/vispy/vispy2/blob/main/docs/api-reference.md)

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

VisPy2 supports native 3D figures as well as 2D ones. The [user guide](https://github.com/vispy/vispy2/blob/main/docs/user-guide.md)
covers subplots, histograms, images, colorbars and linked limits. The
[API reference](https://github.com/vispy/vispy2/blob/v2.0.0a1/docs/api-reference.md) lists the full API.

## Work interactively

- **Terminal IPython:** call `vispy2.enable_ipython()` after you select the backend. Windows stay
  responsive while you type, and changes to your artists show up in the open window. See
  [terminal IPython](https://github.com/vispy/vispy2/blob/main/docs/matplotlib-native.md#interactive-terminal-ipython).
- **Jupyter with Matplotlib:** figures appear as static GPU-rendered images. See
  [notebooks](https://github.com/vispy/vispy2/blob/main/docs/matplotlib-native-notebook.md).
- **Jupyter with the VisPy2 API:** native figures can use an experimental
  [interactive notebook widget](https://github.com/vispy/vispy2/blob/main/docs/notebook-widget.md). It can optionally stream H.264 video
  while the view moves.

## Run it in the browser

In the [browser playground](https://vispy.org/vispy2/#playground), you can edit Python and run plots with WebGPU.
Pyodide runs your code in the browser. You don’t need a local Python installation.
Contributors can also [build the site locally](https://github.com/vispy/vispy2/blob/main/website/README.md).

## Install

For desktop plotting and file export, run these commands in a fresh Python 3.13 environment. GPU rendering requires a Vulkan driver.

```console
python -m pip install "vispy2[datoviz,matplotlib]==2.0.0a1" "datoviz==0.4.0rc4"
python -m pip check
```

For file export without a GPU, install `vispy2[matplotlib]==2.0.0a1`. The base package builds figures and scenes. The extras install the renderers.

## How it fits together

VisPy2 describes figures with the scene and session contract from
[GSP](https://github.com/vispy/gsp). [Datoviz](https://github.com/datoviz/datoviz) is the GPU
engine that draws them. For contributor setup, see [DEVELOPMENT.md](https://github.com/vispy/vispy2/blob/v2.0.0a1/DEVELOPMENT.md).

## Know the limits

- VisPy2 supports a tested subset of Matplotlib. Fonts, ticks and spacing can look different.
- Matplotlib mouse and key callbacks don't work yet, and neither does `FuncAnimation`.
- Linked VisPy2 axes follow limits that you set from Python. They don't follow mouse navigation.
- In Jupyter, Matplotlib figures are static. Only native VisPy2 figures can be interactive,
  through the experimental notebook widget.

For the full picture, see the [capability matrix](https://github.com/vispy/vispy2/blob/v2.0.0a1/docs/capability-matrix.md) and the
[release scope](https://github.com/vispy/vispy2/blob/main/docs/first-release.md).

## Feedback, history and license

Found a problem? [Open an issue](https://github.com/vispy/vispy2/issues) and include a short
script and the full error message.

VisPy2 started as the experimental `gsp_vispy2` package in `vispy/GSP_API`. Its history is
recorded in [PROVENANCE.md](https://github.com/vispy/vispy2/blob/v2.0.0a1/PROVENANCE.md). VisPy2 is released under the
[BSD 3-Clause license](https://github.com/vispy/vispy2/blob/v2.0.0a1/LICENSE).
