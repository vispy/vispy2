# Native figures in notebooks

The inline backend shows pyplot figures in IPython and Jupyter as static PNG
images rendered by the native GPU backend. It uses the same semantic importer and
the same GSP sessions as the [native Matplotlib backend](matplotlib-native.md).
The images are not interactive and no window opens.

In a Python 3.13 notebook with a Vulkan-capable kernel host, run this cell
and restart the kernel.

```text
%pip install "vispy2[datoviz,matplotlib]==2.0.0a1" "datoviz==0.4.0rc4"
```

Select the inline backend before creating figures, either in code:

```python
import matplotlib
matplotlib.use("module://vispy2.mpl_native_inline")

import matplotlib.pyplot as plt

figure, axes = plt.subplots(figsize=(4, 3), dpi=100)
axes.plot([0, 1, 2], [0, 1, 0])
axes.set_title("Measurements")
```

or with the IPython magic, in a cell of its own:

```text
%matplotlib module://vispy2.mpl_native_inline
```

At the end of the cell the figure appears as a 400×300 PNG. IPython must be
installed; VisPy2 does not depend on it. Outside a running IPython session,
`plt.show()` raises an error that suggests `module://vispy2.mpl_native` or
`figure.canvas.capture_png_bytes()` instead.

## What is displayed

Each image is one offscreen frame read back from the figure's GSP session with
`figure.canvas.capture_png_bytes()`. The inline backend never calls
`print_figure`, never draws with Agg and never composites an Agg image with
native pixels. The compile step still uses Matplotlib's Agg renderer to resolve
layout, as it does for the window backend; those pixels are never shown.

The image size is the figure size in pixels at the figure's dpi, without the
`bbox_inches="tight"` cropping that matplotlib-inline applies. The PNG metadata
records the logical width and height.

## Display rules

These follow matplotlib-inline:

- At the end of each cell, every new or changed figure is displayed once, in
  pyplot order.
- `plt.show()`, `figure.show()`, `display(figure)` and a trailing `figure`
  expression display the figure immediately. The end-of-cell display then skips
  it unless it changed afterwards.
- By default, figures close after the cell that displayed them, which also
  closes their GSP sessions. A figure displayed again in a later cell, for
  example by ending a cell with `figure`, is rendered through a temporary
  session that is closed straight away.

Options are set with `configure`, before creating figures:

```python
from vispy2 import mpl_native_inline

mpl_native_inline.configure(close_figures=False, device_scale=2)
```

With `close_figures=False`, figures stay open across cells and keep their
sessions until `plt.close()`. A later cell that changes a figure displays it
again. Those changes follow the native backend's retained update rules, so an
edit that the window backend refuses, such as a new title, raises the same error
here. Close and recreate the figure in that case.

`device_scale=2` renders twice as many pixels in each direction for HiDPI
screens. The PNG metadata keeps the logical size, so notebooks show the image at
the same size, only sharper. Only 1 and 2 are accepted.

Sessions, the GSP backend and line rendering are configured with
`vispy2.mpl_native.configure`, as for the window backend.

## Unsupported figures

A figure that the semantic importer refuses produces an error output with the
importer's reason, and no image. There is no Agg fallback. To get an Agg image
of such a figure, select an ordinary Matplotlib backend for it.

When the end-of-cell display fails, the error appears in the cell output and
other figures still display. `plt.show()` raises the first refusal after
displaying the figures that succeeded. With `close_figures=False`, a refused
figure is not retried at the end of every later cell; display it explicitly once
it is fixed, or close it.

## Formatter integration

Selecting the backend inside IPython registers two callbacks, `pre_execute` and
`post_execute`, and wraps IPython's `Figure` formatters. The `image/png`
formatter captures native figures and passes any other figure to the formatter
that was registered before. The other `Figure` formatters, such as SVG or PDF
ones set up by `%matplotlib inline`, return nothing for native figures. Selecting
another backend removes the callbacks and restores the previous formatters at the
next cell.

`figure.savefig(...)` is unchanged: it writes with Matplotlib's CPU writers and is
not the native image.

## Limits

- Canvas operations require the thread that created the figure. A display from
  another thread, such as an ipykernel subshell, raises that error.
- The kernel needs a working Vulkan device. Without one, display fails with the
  Datoviz error; nothing falls back to Agg. No display server is needed.
- Live interactive notebook figures are a separate, undecided design and are not
  provided here.
