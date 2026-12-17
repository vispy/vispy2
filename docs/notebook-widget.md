# Explore a native VisPy2 plot in Jupyter

The kernel renders the plot with Datoviz. The browser sends pointer movements
and receives images through Jupyter's existing connection. The kernel host
needs a working Vulkan driver. The browser can display the result without WebGPU.

The experimental widget is for native VisPy2 figures. For pyplot, use the
[Matplotlib inline backend](matplotlib-native-notebook.md).

## Start with a lossless image

Use the matching local wheels described in the [installation guide](../README.md#install).
Install `anywidget>=0.9,<1` in the kernel environment and restart JupyterLab.
The `notebook` extra includes the widget and the Datoviz adapter.

```python
import numpy as np
import vispy2 as vp

fig, ax = vp.subplots()
x = np.linspace(0, 20, 2000)
ax.plot(x, np.sin(x))
ax.fit_data()
fig.show()
```

Drag inside the axes to pan. Scroll to zoom. Double-click to reset. Use
**Close** before replacing a live output to free its rendering session.
In terminal Python, the same call opens a desktop window.

The initial view also travels with the notebook as a static PNG. It does
not track your last camera position. Without anywidget, or for views without
supported navigation, the default output is static. A live view needs a
running kernel and a widget-capable frontend. Use a single frontend per view.

## Try video during motion

Install PyAV (`av>=14`) with a working libx264 encoder in the kernel environment.
The `video` extra includes PyAV. Replace the last line of the previous cell with

```python
from vispy2.notebook import view

widget = view(fig, video=True)
widget
```

Leave the widget as the final expression. Its label shows the transport and
frame size. During a drag, the renderer can send raw pixels directly to the
encoder. Chrome decodes H.264 with WebCodecs over HTTPS or localhost. This
saves bandwidth and can help on slower connections. Small local plots may
respond faster with PNG.

A final lossless image replaces the video when you stop moving. The viewer
falls back to PNG if the codec is unavailable or fails. Use even dimensions
up to 1920 × 1080 for video. Call `widget.close()` when finished.

## Current limits

Rendering runs on the kernel thread. Slow frames can delay other cells.
Viewers share the kernel's graphics resources. Reopen a view after restarting
the kernel. Use a separate session for a native desktop window.

Native 3D interaction remains experimental. Start the kernel with
`GSP_DATOVIZ_ENABLE_EXPERIMENTAL_VIEW3D_NAV=1` to try it. Otherwise a 3D
figure displays a still image. Use PNG for inspecting fine lines and colors.
