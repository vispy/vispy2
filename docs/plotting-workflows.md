# Choose a plotting workflow

Start with the data, the view you want and where the result will run. Use [the installation guide](installation.md) for the current alpha dependencies. In the website playground the runtime is already installed.

| Goal | Use | What the viewer needs |
| --- | --- | --- |
| Keep a Matplotlib script | [GPU backend](matplotlib-native.md) before pyplot | Datoviz and Vulkan on desktop |
| Build a native 2D or 3D scene | [VisPy2 figures and axes](user-guide.md) | Datoviz for the default desktop window |
| Edit a live desktop figure | Terminal IPython with `vispy2.enable_ipython()` | An active terminal session |
| Show a plot in Jupyter | [Inline Matplotlib backend](matplotlib-native-notebook.md) | The kernel renders a static GPU PNG. Saved PNG output remains visible offline. |
| Publish an image | [Save a supported figure](user-guide.md) as PNG, SVG or PDF | An image or document viewer. Some vector exports contain raster layers. |
| Edit an example online | Website playground with Python and WebGPU | A compatible browser. No notebook kernel. |

## Notebook and export options

| Output | Where rendering happens | Interaction | Running kernel | Availability |
| --- | --- | --- | --- | --- |
| Inline PNG | Kernel host GPU | Static | Only to regenerate | Available for pyplot |
| Remote live | Kernel host sends PNG frames | Rotate and zoom | Yes | Widget prototype |
| Compact HTML | Canvas 2D or WebGL2 | Selected camera controls | No | Two demo scenes |
| Full Python bundle | Browser Python and GPU | Edit and run | No | Export prototype. The website already runs Python. |
| PNG, SVG or PDF | Desktop or server | Static | No | Available |
| MP4 | Recording host | Playback | No | Scripted prototype |

Only available options have public VisPy2 APIs. Do not generate calls to prototype features. For a saved notebook, check that outputs remain visible with the kernel stopped. For a live session, verify Vulkan on the kernel host.

Datoviz has built-in MP4 capture and an optional NVIDIA NVENC hardware encoder on supported systems. Check the build and hardware before planning a recording. Live recording and scripted MP4 export through a high-level VisPy2 API are planned. Use only the export methods listed in the [public API](api-reference.md).

## Plot with a coding agent

VisPy2's examples and API reference are designed for people and coding agents. Give the agent the array shapes, column names, units and the result you want. A small synthetic sample often suffices. Keep sensitive data local.

> I have two equal-length NumPy arrays, time_s and voltage_mv. Make a VisPy2 line plot with labeled axes, save a PNG and open a desktop window. Use the installed public API. Test the file export with synthetic data before loading my recording.

A minimal answer for a desktop environment with both adapters installed is

```python
import numpy as np
import vispy2 as vp

time_s = np.linspace(0, 1, 1000)
voltage_mv = np.sin(2 * np.pi * 8 * time_s)

fig, ax = vp.subplots()
ax.plot(time_s, voltage_mv)
ax.set_xlabel("Time (s)")
ax.set_ylabel("Voltage (mV)")
fig.savefig("trace.png")
fig.show()
```

### Implementation checklist

1. Check the installed version, available adapters and [capability matrix](capability-matrix.md). Use the [public API](api-reference.md) for signatures. Check a matching [example](gallery.md) before writing code.
2. Keep the two workflows distinct. Use `import vispy2` and `vispy2.use_matplotlib_backend()` before pyplot for desktop Matplotlib. Use `vp.subplots()` directly for native VisPy2. In the website playground use the selected template.
3. For file-only runs omit the blocking `fig.show()`. Native VisPy2 `fig.savefig("trace.png")` uses Matplotlib by default. Choose `backend="datoviz"` for a GPU PNG. In a notebook select the inline backend before pyplot.
4. Verify dimensions, units, axis orientation and a few known values. Check the actual exported file and disclose untested interactions. If a capability is unavailable, state the limitation and offer a supported route.
