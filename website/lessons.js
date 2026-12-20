import { pythonCode } from './editor.js';
import { html, icon } from './ui.js';
import { lessonExamples, registerLesson } from './lesson-playgrounds.js';
export { lessonExamples };

const docs = 'https://github.com/vispy/vispy2/blob/main/docs/';
// Python blocks are extracted and checked by tests/test_website_lessons.py.
const py = (source, example) => {
  const code = `<pre class="vz-editor">${pythonCode(source.trim())}</pre>`;
  if (!example) return code;
  const id = registerLesson(source, example);
  return `<section class="lesson-playground" data-lesson="${id}"><div class="lesson-code">${code}</div><div class="lesson-preview"><img src="lessons/${id}.png" alt="${html(lessonExamples[id].label)}" loading="lazy" width="800" height="600"><a class="btn primary" href="#playground?example=${id}">${icon('CodeXml', 18)} Edit and run ${icon('ArrowUpRight', 16)}</a>${example.mode === 'vispy2' ? `<a download="${id}.py" href="data:text/plain;charset=utf-8,${encodeURIComponent(source.trim() + (/(?:plot|fig)\.show\(\)/.test(source) ? '\n' : '\nplot.show()\n'))}">Desktop Python ${icon('Download', 14)}</a>` : ''}</div></section>`;
};

/** Practical guide pages: route → [label, body]. */
export const lessons = {
  start: [
    'Getting started',
    `<p>VisPy2 is an open-source Python library for GPU plots. Try a Matplotlib script or build a 3D scene with the native API. VisPy2 uses WebGPU in the browser and Vulkan on the desktop.</p>
  <p><a href="#guide/installation">Install VisPy2 on desktop</a> · <a href="#guide/agents">Plot with a coding agent</a> · <a href="#guide/outputs">Compare notebook and export options</a></p>
  <div data-live-guide><h2>Try it in the browser</h2><p>There is nothing to install. Open the playground and press <kbd>Shift</kbd> + <kbd>Enter</kbd>. Drag inside the axes to pan and scroll to zoom. Reset view returns to the original limits.</p></div>
  ${py(`
import matplotlib.pyplot as plt
import numpy as np

plt.style.use("dark_background")
plt.rc(("figure", "axes"), facecolor="#121a2c")
t = np.linspace(0, 9 * np.pi, 30_000)
r = t + np.random.default_rng(42).normal(size=t.size)
x, y = r * np.cos(t), r * np.sin(t)
plt.scatter(x, y, c=t, s=4, cmap="plasma", linewidths=0)
plt.show()
`, { id: 'lesson-first', mode: 'matplotlib' })}
  <a class="btn primary" href="#playground?example=first">Run this example ${icon('ArrowRight')}</a>
  <h2>Open a desktop window</h2><p>On the desktop, add two lines before you import pyplot. The same script then opens a native Vulkan window.</p>
  ${py(`
import vispy2
vispy2.enable_matplotlib()

import matplotlib.pyplot as plt
import numpy as np

plt.style.use("dark_background")
plt.rc(("figure", "axes"), facecolor="#121a2c")
t = np.linspace(0, 9 * np.pi, 30_000)
r = t + np.random.default_rng(42).normal(size=t.size)
x, y = r * np.cos(t), r * np.sin(t)
plt.scatter(x, y, c=t, s=4, cmap="plasma", linewidths=0)
plt.show()
`)}
  <p>You need a <a href="#guide/installation">local installation</a> for this step. The alpha packages are available on PyPI.</p>
  <h2>Choose your path</h2>
  <nav class="guide-paths" aria-label="Choose your path">
    <a href="#guide/matplotlib">${icon('ChartNoAxesCombined')}<strong>Use a Matplotlib script</strong><span>Keep your pyplot code and see which plots VisPy2 can draw on the GPU.</span>${icon('ArrowRight', 18)}</a>
    <a href="#guide/vispy2">${icon('Braces')}<strong>Start with VisPy2</strong><span>Build a figure from NumPy arrays with the native Python API.</span>${icon('ArrowRight', 18)}</a>
    <a href="#guide/native3d">${icon('Box')}<strong>Explore 3D data</strong><span>Draw surfaces, meshes and spheres, then set the camera.</span>${icon('ArrowRight', 18)}</a>
    <a href="#guide/architecture">${icon('Layers')}<strong>Build a plotting tool</strong><span>See how VisPy2, GSP and Datoviz fit together in your application.</span>${icon('ArrowRight', 18)}</a>
  </nav>
  <p>Browse examples in the <a href="#gallery">Matplotlib gallery</a> or the <a href="#native">native VisPy2 gallery</a>.</p>
  <h2>Using the gallery</h2><p>Start with <a href="#gallery?show=live">live figures</a>. Select Compare and drag the divider to see Matplotlib on the left and VisPy2 on the right. Live runs the original example. Edit code opens your own copy.</p>
  <p>Press <kbd>/</kbd> to search. On a figure page, use the arrow keys to browse. <kbd>M</kbd>, <kbd>V</kbd>, <kbd>C</kbd>, <kbd>L</kbd> and <kbd>E</kbd> open the available views. Save a favorite with the heart button.</p>`,
  ],
  outputs: [
    'Notebooks & sharing',
    `<p>Choose what the reader should be able to do after you share a plot. For a paper, <a href="#guide/export">save a PNG, SVG or PDF</a>. For an editable example today, try the <a href="#playground">browser playground</a>.</p>
    <div class="output-matrix" tabindex="0" role="region" aria-label="Notebook and export options"><table><thead><tr><th>Output</th><th>Where it runs</th><th>What the reader can do</th><th>Status</th></tr></thead>
    <tbody>
    <tr><th>Inline PNG</th><td>Kernel host</td><td>View a saved image after the kernel stops</td><td><a href="#guide/interaction">Available for pyplot</a></td></tr>
    <tr><th>Remote live</th><td>Kernel host</td><td>Pan and zoom with PNG or optional H.264 during motion</td><td>Experimental native widget</td></tr>
    <tr><th>Compact HTML</th><td>Browser</td><td>Pan, zoom or orbit without Python</td><td>Two demo scenes</td></tr>
    <tr><th>Full Python bundle</th><td>Browser Python and GPU</td><td>Edit and run the code without a notebook kernel</td><td>Prototype</td></tr>
    <tr><th>PNG, SVG or PDF</th><td>Desktop or server</td><td>Read or print a snapshot</td><td><a href="#guide/export">Available</a></td></tr>
    <tr><th>MP4</th><td>Recording host</td><td>Play a fixed sequence</td><td>Scripted prototype</td></tr>
    </tbody></table></div>
    <p>Choose an option marked available for your own projects. The compact prototypes replay a scene without Python. Editing the script in the browser requires Python and WebGPU.</p>
    <h2>Which notebook should I send?</h2>
    <p>For a colleague reading your results, run the cells and save the notebook with its PNG outputs. Reopen it without a kernel to check the images. For someone changing the data, include your inputs and package versions. They’ll need a Vulkan driver on the machine running the kernel.</p>
    <h2>Record a video</h2><p>Datoviz has built-in MP4 capture. On supported NVIDIA systems, a build with NVENC can encode video on the GPU. A VisPy2 API for recording live interaction and rendering scripted animations is planned.</p>
    <p>For a responsive desktop window while you work at the prompt, use <a href="#guide/interaction">terminal IPython</a>.</p>`,
  ],
  agents: [
    'Plot with an AI agent',
    `<p>Give your coding agent the column names, units and array shapes. Describe what you want to compare and where the plot should run. A few rows of synthetic data let the agent test the code while you keep the original data private.</p>
    <h2>Try this request</h2><blockquote>I have two equal-length NumPy arrays, time_s and voltage_mv. Make a VisPy2 line plot with labeled axes, save a PNG and open a desktop window. Test the export using synthetic data first.</blockquote>
    <h2>Give your agent the right context</h2><p>Share the <a href="plotting-workflows.md">plain Markdown guide</a>, <a href="api.json">API signatures in JSON</a> and a <a href="#native">similar example</a>. Ask the agent to check your installed version and use public methods. If you have an existing script, point it to the <a href="#guide/matplotlib">Matplotlib backend</a>.</p>
    <h2>Check the result</h2><p>Verify the axis units, orientation and a few known values. Open the saved file. Ask which interactions the agent actually tested.</p>`,
  ],
  installation: [
    'Installation',
    `<div data-live-guide><p>To try VisPy2 now, <a href="#playground?example=first">open the playground</a>. All you need is a browser with WebGPU.</p></div>
  <h2>Install on desktop</h2>
  <p>VisPy2 2.0.0a1, GSP 1.0.0a1 and Datoviz 0.4.0rc4 were published on PyPI on 19 December 2026. Run this command in a fresh Python 3.13 or newer environment. Interactive windows need a Vulkan driver.</p>
  <pre class="install-command">python -m pip install "vispy2[datoviz,matplotlib]==2.0.0a1" "datoviz==0.4.0rc4"</pre>
  <details class="browser-path"><summary>Which packages do I need? ${icon('ChevronDown')}</summary>
  <p>The extras install the matching GSP adapters. Pip selects a Datoviz wheel for your platform. The command above pins the published RC4 runtime; RC3 lacks features these examples use.</p>
  <p>Building from source? Follow the <a href="${docs}installation.md">developer installation guide</a>.</p></details>
  <h2>Check the result</h2>
  ${py(`
import gsp

for backend in gsp.discover_backends(probe=True):
    print(backend.name, backend.available, backend.diagnostics)
`)}
  <p><code>datoviz</code> opens GPU windows. <code>matplotlib</code> handles the default VisPy2 file export. The <a href="${docs}installation.md">full installation guide</a> covers smaller environments, exact-wheel checks and source development.</p>`,
  ],
  playground: [
    'Playground',
    `<div data-live-guide><p><a href="#playground?example=first">Open the playground</a> to edit and run Python locally. You don’t need a Python installation or a remote notebook server.</p></div>
  <h2>How your code reaches the GPU</h2>
  <p><strong>Python runs in your tab.</strong> Pyodide is a version of Python compiled to WebAssembly. It runs your script, NumPy and the plotting libraries in a background worker so you can keep using the page.</p>
  <p><strong>VisPy2 describes the scene.</strong> It takes your Matplotlib figure or native VisPy2 plot and describes the points, lines and axes using <a href="#guide/architecture">GSP</a>.</p>
  <p><strong>Datoviz draws it.</strong> The WebAssembly build of Datoviz turns that scene into drawing commands. The browser sends them to your GPU through WebGPU. You can pan and zoom without running the script again.</p>
  <div data-live-guide><p>The first run downloads and starts Python. Keep this tab open to reuse it between edits. Opening a new tab starts Python again and may repeat the download.</p>
  <h2>Writing Python</h2><p>Use a current WebGPU browser on localhost or HTTPS. Run only code you trust. Python can access browser APIs on this origin. There is no remote Python execution server.</p>
  <p>Press <kbd>Shift</kbd> + <kbd>Enter</kbd> or <kbd>Ctrl</kbd> + <kbd>Enter</kbd> to run an edit. The console displays prints and exceptions. Stop terminates the worker. Use Tab to indent, or Escape then Tab to leave the editor. Edits and favorites stay in this browser.</p>
  <p>Each run uses fresh script globals. Imported modules and their state can persist. Use <code>plt.show()</code> for each plot or leave figures open at the end. Use the figure tabs to switch between results. Switching recompiles the selected figure and resets its camera.</p>
  </div><h2>Choose an entry point</h2>
  <p><a href="#playground?example=multiple">Matplotlib</a> uses ordinary pyplot calls. You do not need to select a backend here. Some artists, transforms and desktop callbacks are unavailable.</p>
  <p><a href="#playground?example=vispy2">VisPy2</a> creates plots directly. Assign the figure to <code>plot</code>.</p>
  ${py(`
import numpy as np
import vispy2 as vp

plot, axes = vp.subplots()
x = np.linspace(0, 4 * np.pi, 1_000)
axes.plot(x, np.sin(x))
axes.fit_data()
`)}
  <p><a href="#playground?example=gsp">GSP</a> accepts a scene in <code>plot</code>. Both GSP and VisPy2 also accept lists of outputs.</p>
  <p><a href="#playground?example=datoviz">Datoviz</a> accepts a single raw figure in <code>plot</code> and the owning <code>scene</code>. Leave an optional <code>router</code> for input. The host manages their lifetimes.</p>
  <div data-live-guide><h2>Interaction and diagnostics</h2><p>In 2D, drag to pan. Right-drag horizontally to zoom along x, vertically to zoom along y, or diagonally to change both. In 3D, drag to orbit and right-drag to pan. Scroll to zoom and double-click to reset. Embedded plots allow up to 10× zoom in or out in 2D and 5× in 3D. If a browser extension uses right-drag, hold Shift and drag with the left button. Polar and other specialized plots may be static. Hover over the frame timing to inspect Python, encoding and GPU submission times. These figures describe individual frames, not sustained FPS. See <a href="#performance">performance</a> for how to read timings.</p></div>`,
  ],
  matplotlib: [
    'Matplotlib scripts',
    `<p>Keep using pyplot to set up your figure, axes and styles. When you call <code>show()</code>, the VisPy2 backend converts the figure into a GPU scene.</p>
  <h2>Select the backend first</h2><p>Call <code>enable_matplotlib()</code> before importing pyplot or creating a figure. A late call raises an error instead of closing figures you already have.</p>
  ${py(`
import vispy2
vispy2.enable_matplotlib()

import matplotlib.pyplot as plt
import numpy as np

rng = np.random.default_rng(7)
x = np.linspace(0, 10, 200)

fig, (left, right) = plt.subplots(1, 2, figsize=(9, 4))
left.plot(x, np.exp(-x / 4) * np.cos(3 * x), label="response")
left.set(title="Damped response", xlabel="Time (s)", ylabel="Amplitude")
right.scatter(rng.normal(size=500), rng.normal(size=500), s=12, edgecolors="none")
right.set(title="Samples", xlabel="x", ylabel="y")
plt.show()
`)}
  <p>Drag to pan and scroll to zoom. The window moves the GPU view directly, without redrawing the Matplotlib figure.</p>
  <h2>What carries over</h2><p>The backend supports common lines, scatters, bars, histograms, filled bands, images, contours, meshes, colorbars, legends and subplot grids, within documented limits. Many 3D figures work too. The <a href="#gallery">gallery</a> shows individual results, and <a href="#guide/coverage">coverage</a> breaks them down by topic.</p>
  <h2>When a figure is not supported</h2><p>VisPy2 raises an error that names the unsupported feature. It never quietly substitutes a Matplotlib image. Try simplifying that part of the plot or running the original script with Matplotlib.</p>
  <p>We’re actively expanding <a href="#guide/coverage">Matplotlib coverage</a>. If a missing feature blocks your work, <a href="https://github.com/vispy/vispy2/issues/new">open a GitHub issue</a> with a small example and the error message. Your use case helps us decide what to support next.</p>
  <h2>Change data in a script</h2><p>Edit the artists, then let the window process events with <code>plt.pause()</code>. This works when the number of points and the figure structure stay the same.</p>
  ${py(`
import vispy2
vispy2.enable_matplotlib()

import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 2 * np.pi, 500)
fig, ax = plt.subplots()
(line,) = ax.plot(x, np.sin(x))
ax.set_ylim(-1.2, 1.2)

for phase in np.linspace(0, 4 * np.pi, 120):
    line.set_ydata(np.sin(x + phase))
    plt.pause(0.02)

plt.show()
`)}
  <p><code>FuncAnimation</code> and Matplotlib mouse or key callbacks are not available. See the <a href="${docs}matplotlib-native.md">native backend reference</a> for the exact contract.</p>`,
  ],
  cookbook: [
    'Plotting cookbook',
    `<p>Choose a plot from the 2D or 3D recipes, run it in your browser, then adapt the Python to your own data. Each recipe explains what to look for and suggests a change to try.</p>`,
  ],
  vispy2: [
    'VisPy2 API',
    `<p>The VisPy2 API is a small, explicit way to describe scientific plots. Create a figure, add visuals to its axes, fit the view, then show or save it.</p>
  <p>Start with a worked example in the <a href="#guide/cookbook">plotting cookbook</a>, browse the <a href="#native">native gallery</a> or look up a method in the <a href="#guide/api">API reference</a>.</p>
  <h2>Lines and points</h2>
  ${py(`
import numpy as np
import vispy2 as vp

x = np.linspace(0, 10, 500)
plot, ax = vp.subplots()
ax.plot(x, np.sin(x), color=[40, 110, 220, 255], width=2)
ax.scatter(x[::25], np.sin(x[::25]), size=9, color=[230, 80, 50, 255])
ax.set_xlabel("Time (s)")
ax.set_ylabel("Signal")
ax.grid()
ax.fit_data()
`, { id: 'lesson-lines', mode: 'vispy2' })}
  <p>Colors are RGBA integers from 0 to 255. Marker sizes and line widths are in canvas pixels. <code>fit_data()</code> fits the limits once, so call it after adding your data.</p>
  <h2>Several panels</h2><p><code>subplots()</code> returns one axes or an array. Linked axes share limits that you set or fit from Python.</p>
  ${py(`
import numpy as np
import vispy2 as vp

rng = np.random.default_rng(7)
x = np.linspace(0, 10, 200)

plot, axes = vp.subplots(2, 2)
axes[0, 0].plot(x, np.sin(x))
axes[0, 1].plot(x, np.cos(x))
axes[1, 0].hist(rng.normal(size=1_000), bins=30)
axes[1, 1].fill_between(x, np.sin(x) - 0.2, np.sin(x) + 0.2)
for ax in axes.flat:
    ax.fit_data()
plot.link_axes(axes[0, 0], axes[0, 1])
`, { id: 'lesson-panels', mode: 'vispy2' })}
  <p>Mouse navigation stays in the panel under the pointer. It does not move linked panels yet.</p>
  <h2>Images and color</h2><p>Share one color scale between an image and its colorbar. <code>clim</code> sets the values at both ends.</p>
  ${py(`
import numpy as np
import vispy2 as vp

y, x = np.mgrid[-2:2:200j, -3:3:300j]
plot, ax = vp.subplots()
scale = ax.color_scale(cmap="viridis", clim=(0, 1))
image = ax.imshow(
    np.exp(-(x**2) - y**2),
    extent=(-3, 3, -2, 2),
    origin="lower",
    color_scale=scale,
)
ax.colorbar(scale, label="Intensity", linked_visual_ids=[image.id])
ax.fit_data()
`, { id: 'lesson-image', mode: 'vispy2' })}
  <h2>Error bars</h2><p>Add the intervals and the measurements separately.</p>
  ${py(`
import vispy2 as vp

x, y = [1, 2, 3, 4], [2.1, 3.9, 6.2, 7.8]
plot, ax = vp.subplots()
ax.errorbar(x, y, yerr=0.4, capsize=4)
ax.scatter(x, y, size=10)
ax.fit_data(margin=1.3)
`, { id: 'lesson-errors', mode: 'vispy2' })}
  <p>Browse the <a href="#native">native examples</a> for more, or look up a method in the <a href="#guide/api">API reference</a>.</p>`,
  ],
  native3d: [
    'Native 3D',
    `<p>In a native 3D scene, positions stay in three dimensions all the way to the GPU. Surfaces hide what is behind them, including where they intersect.</p>
  <h2>Start from Matplotlib</h2><p>Figures made with <code>projection="3d"</code> use the same two-line setup.</p>
  ${py(`
import vispy2
vispy2.enable_matplotlib()

import matplotlib.pyplot as plt
import numpy as np

y, x = np.mgrid[-3:3:60j, -3:3:60j]
z = np.sin(np.hypot(x, y))

fig, ax = plt.subplots(subplot_kw={"projection": "3d"})
ax.plot_surface(x, y, z, cmap="viridis")
ax.set(xlabel="x", ylabel="y", zlabel="z")
plt.show()
`)}
  <p>Lines, scatters, surfaces, wireframes and unfilled contours are supported within limits. <code>bar3d</code>, <code>voxels</code>, 3D text and 3D quiver are not supported through Matplotlib.</p>
  <h2>Build a scene with VisPy2</h2><p>The VisPy2 API adds meshes, spheres, vectors and labels in data coordinates. <code>fit_camera()</code> frames everything, including sphere radii.</p>
  ${py(`
import vispy2 as vp

plot, ax = vp.subplots(projection="3d")
ax.mesh(
    [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]],
    [[0, 1, 2], [0, 2, 3]],
    color=[70, 130, 220, 255],
)
ax.spheres(
    [-0.4, 0.5],
    [0.0, 0.2],
    [0.4, 0.25],
    radius=[0.4, 0.25],
    color=[[230, 57, 70, 255], [244, 162, 97, 255]],
)
ax.vectors([0], [0], [0], [0], [0], [1.2], width=3)
ax.text([0], [0], [1.3], ["z"])
ax.fit_camera(margin=1.2)
`, { id: 'lesson-scene3d', mode: 'vispy2' })}  <h2>Make dense clouds glow</h2>
  <p>On a dark background, use <code>ax.scatter(xyz, color=rgba, size=2, blend="additive")</code> on 3D axes. Each point adds light in proportion to its alpha. Keep alpha low where many points overlap or the colors will saturate. Try it for stars or particles. A bright crossing shows overlap, not which point is closer.</p>
  <p>Use the default <code>blend="source_over"</code> for Matplotlib output. Additive points require the Datoviz backend.</p>
  <h2>Control the camera</h2><p>Set a viewpoint yourself, then orbit or zoom from Python. Orbit angles use radians. The perspective field of view uses degrees.</p>
  ${py(`
import vispy2 as vp

plot, ax = vp.subplots(projection="3d")
ax.spheres([0, 1], [0, 0], [0, 0.5], radius=0.4, color=[69, 123, 157, 255])
ax.set_camera(eye=(4, -4, 3), target=(0.5, 0, 0.25), up=(0, 0, 1))
ax.set_perspective(fov_y_degrees=35)
ax.fit_camera()
ax.orbit(yaw_radians=0.4, pitch_radians=0.1)

`, { id: 'lesson-camera', mode: 'vispy2' })}  <h2>Orbit with the mouse</h2><p>Drag to orbit, right-drag to pan, scroll to zoom and double-click to reset. Try the same gestures in a desktop window and in the live browser example.</p>
  <p>Matplotlib exports of a VisPy2 3D scene approximate depth. Use <code>backend="datoviz"</code> when surfaces must hide each other correctly. See the <a href="#native">native examples</a> for complete scenes.</p>`,
  ],
  interaction: [
    'Interaction & IPython',
    `<p>Native windows pan and zoom 2D plots without running your script again. From a terminal IPython session, you can also change a plot while its window stays open.</p>
  <h2>Windows in a script</h2><p>For a VisPy2 figure, <code>fig.show()</code> blocks by default. In a Matplotlib script, use <code>plt.show()</code> to run the event loop until the windows close. With Matplotlib, <code>plt.show(block=False)</code> returns at once, but you must call <code>plt.pause()</code> regularly to keep the window responsive.</p>
  <h2>Live plots in IPython</h2><p>Enable the prompt hook once, right after choosing the backend.</p>
  ${py(`
import vispy2
vispy2.enable_matplotlib()
vispy2.enable_ipython()

import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 10, 1_000)
fig, ax = plt.subplots()
(line,) = ax.plot(x, np.sin(x))
plt.show()
`)}
  <p>The prompt returns immediately. Pan or zoom the window, then enter another command. The plot updates and keeps your view.</p>
  ${py(`line.set_ydata(np.cos(x))`)}
  <p>For ordinary 2D figures, you can also add a line or edit a title. VisPy2 may open a replacement window when the structure changes. Figures with 3D or polar axes must be created again. <code>vispy2.disable_ipython()</code> turns the hook off.</p>
  <h2>Update VisPy2 points</h2><p>A session owns the window and its GPU data. Keep it open to replace point values in place. The number of points must not change.</p>
  ${py(`
from dataclasses import replace

import numpy as np
import vispy2 as vp

fig, ax = vp.subplots()
points = ax.scatter([0.2, 0.8], [0.2, 0.8], size=40)

with vp.open_session("datoviz") as session:
    fig.show(session=session, block=False)
    moved = np.array([[0.2, 0.8], [0.8, 0.2]], dtype=points.positions.dtype)
    fig.update_point(session, replace(points, positions=moved))
    session.run()
`)}
  <h2>Jupyter notebooks</h2><p>The Matplotlib inline backend displays GPU-rendered PNG images. Select the inline backend before creating figures.</p>
  ${py(`
import matplotlib
matplotlib.use("module://vispy2.mpl_native_inline")

import matplotlib.pyplot as plt

fig, ax = plt.subplots()
ax.plot([0, 1, 2], [0, 1, 0])
`)}
  <p>For a native VisPy2 figure, try the <a href="#guide/notebooks">interactive notebook widget</a>. The <a href="${docs}matplotlib-native-notebook.md">notebook guide</a> covers image resolution and display rules.</p>`,
  ],
  export: [
    'Save & export',
    `<p><a href="#guide/outputs">Compare notebook and sharing options</a>. Choose vector output for a paper, or a PNG drawn by the GPU when you want the native rendering.</p>
  <h2>From VisPy2</h2>
  ${py(`
import vispy2 as vp

fig, ax = vp.subplots()
ax.plot([0, 1, 2], [0, 1, 0], width=2)
ax.fit_data()
fig.savefig("figure.pdf")
fig.savefig("figure.svg")
fig.savefig("figure.png")
fig.savefig("figure-gpu.png", backend="datoviz")
`)}
  <p>The default writer uses Matplotlib and supports PNG, SVG and PDF. Datoviz writes PNG only. Fonts, antialiasing and spacing can differ between the two.</p>
  <h2>From Matplotlib figures</h2><p><code>fig.savefig()</code> still uses Matplotlib's own writers. Capture the canvas to save the native rendering.</p>
  ${py(`
from pathlib import Path

import vispy2
vispy2.enable_matplotlib()

import matplotlib.pyplot as plt

fig, ax = plt.subplots()
ax.plot([0, 1, 2], [0, 1, 0])
fig.savefig("figure.pdf")
Path("figure-gpu.png").write_bytes(fig.canvas.capture_png_bytes())
`)}
  <p>Matplotlib exports use the limits set in Python. After panning a linear 2D window, call <code>fig.canvas.sync_native_limits()</code> first if you want to export the current view.</p>
  <h2>From the browser</h2><p>Use Download PNG above the plot, or Download Python to keep the script.</p>
  <h2>On a server</h2><p>GPU export needs a working Vulkan driver even when no window opens. Some systems also need a virtual display. Default VisPy2 export needs neither.</p>`,
  ],
  migration: [
    'Coming from VisPy 1',
    `<p>Start with one view from your existing application. Keep the NumPy arrays that describe your data. Rebuild the view around a figure, an axes and the marks you want to draw.</p>
    <h2>Move a marker cloud</h2><p>If your old application called <code>Markers.set_data(pos)</code>, use the same positions as the input to <code>scatter</code>. This example draws a helix with 2,048 samples.</p>
    ${py(`
import numpy as np
import vispy2 as vp

t = np.linspace(0, 6 * np.pi, 2048)
xyz = np.column_stack((np.cos(t), np.sin(t), t / 6))
fig, ax = vp.subplots(projection="3d")
points = ax.scatter(xyz, size=6, color=[43, 177, 154, 255])
ax.fit_camera(margin=1.2)
fig.show()
`)}
    <p>Each row of <code>xyz</code> holds one position. The size is a diameter in pixels. The fourth color channel controls opacity. Set it to 255 for opaque markers.</p>
    <h2>What happens to my canvas?</h2>
    <p>A figure groups the views. Each axes describes a 2D or 3D view, including its camera. A session owns the running window and the GPU resources. For a script that ends with a plot, <code>fig.show()</code> manages that session for you.</p>
    <p>If you used a timer to push new data into a visual, try the <a href="#guide/interaction">point update example</a>. Keep the object returned by <code>scatter</code> and the session alive.</p>
    <h2>Before moving a whole application</h2><p>Check any custom shaders, canvas subclasses, Qt embedding and scene graph transforms individually. VisPy2 has a new API. An import change alone cannot port a VisPy 1 application. For an application that relies on custom rendering, keep a working VisPy 1 environment while you compare the results.</p>`,
  ],
  scale: [
    'A million samples',
    `<p>Use a single scatter call for a large array. This example samples a correlated distribution, then highlights a smaller population. The fixed random seed makes visual comparisons repeatable.</p>
    ${py(`
import numpy as np
import vispy2 as vp

rng = np.random.default_rng(42)
x, noise = rng.standard_normal((2, 1_000_000), dtype=np.float32)
y = 0.65 * x + 0.5 * noise
y[:10_000] += 2.5
fig, ax = vp.subplots()
ax.scatter(x, y, size=2, color=[44, 104, 190, 18])
ax.set_xlabel("Input")
ax.set_ylabel("Response")
ax.fit_data()
fig.show()
`)}
    <h2>Read the dense regions</h2><p>Look above the main diagonal band for the smaller population. A low alpha helps reveal sparse structure. Once many points overlap, the color saturates. If you need a quantity you can compare between regions, bin the observations and plot counts instead.</p>
    <h2>Measure the operation you care about</h2>
    <p><strong>Opening a figure.</strong> Time the first visible frame separately. Device initialization, array conversion and uploads all happen before you can interact.</p>
    <p><strong>Exploring a figure.</strong> Pan and zoom without changing the arrays. The renderer can reuse the positions already on the GPU. Measure how often a new view reaches the screen.</p>
    <p><strong>Receiving new data.</strong> Keep the point count fixed and <a href="#guide/interaction">replace the positions</a>. Include data preparation and upload when timing this path.</p>
    <h2>Budget memory</h2><p>Two million 32-bit coordinates take 8 MB before colors, temporary arrays and GPU storage. Pass contiguous arrays when practical. Keep only the history you need and close old figures before comparing peak memory.</p>`,
  ],
  notebooks: [
    'Jupyter, cell by cell',
    `<p>Use the inline backend to put a GPU-rendered image in the notebook output. The kernel machine needs a working Datoviz installation and graphics device. A reader can view the saved output without access to either.</p>
    <h2>Install in your notebook</h2>
    <p>Run this cell in a Python 3.13 notebook and restart the kernel. It installs both the Matplotlib backend and the native widget.</p>
    <pre class="install-command">%pip install "vispy2[matplotlib,notebook]==2.0.0a1" "datoviz==0.4.0rc4"</pre>
    <h2>1. Choose the backend</h2><p>Start in a fresh kernel. Run this cell before importing pyplot. Keep the figure open because the next cell will edit it.</p>
    ${py(`
import matplotlib
matplotlib.use("module://vispy2.mpl_native_inline")
from vispy2 import mpl_native_inline
mpl_native_inline.configure(close_figures=False, device_scale=1)

import matplotlib.pyplot as plt
fig, ax = plt.subplots()
line, = ax.plot([0, 1, 2], [0, 1, 0])
`)}
    <h2>2. Change the data</h2><p>Run the next line in a separate cell. A second PNG shows the inverted line. The first output stays in place. A cell that leaves the figure unchanged should produce no new plot.</p>
    ${py(`line.set_ydata([1, 0, 1])`)}
    <h2>3. Save and close</h2>
    ${py(`
fig.savefig("response.svg")
plt.close(fig)
`)}
    <p>For a sharper inline image, set <code>device_scale=2</code> before creating the figure. Doubling each dimension gives four times as many pixels to render and transfer. Return to <code>close_figures=True</code> for independent plots in each cell.</p>
    <h2>Explore a native figure in Jupyter</h2>
    <p>With the notebook extra installed, run this cell and drag to pan, scroll to zoom or double-click to reset. The kernel renders with Vulkan. The browser only needs to display images.</p>
    ${py(`
import numpy as np
import vispy2 as vp

fig, ax = vp.subplots()
x = np.linspace(0, 20, 2000)
ax.plot(x, np.sin(x))
ax.fit_data()
fig.show()
`)}
    <p>The notebook saves a PNG of the initial view. Without widget support, you still get the static image. Close the widget when you’re done to release the GPU session.</p>
    <h2>Use video while dragging</h2><p>For H.264, use <code>vispy2[matplotlib,video]==2.0.0a1</code> in the install command, restart the kernel and rerun the native plot code. Replace the last line with the following two lines. The kernel encodes H.264 during motion. The view switches back to lossless PNG at rest or if the browser cannot decode video.</p>
    ${py(`from vispy2.notebook import view
view(fig, video=True)`)}
    <p>The widget is experimental. See the <a href="${docs}notebook-widget.md">setup and troubleshooting guide</a> for 3D controls, encoder support and browser requirements.</p>
    <h2>Which kind of interaction do you need?</h2><p>For an editable prompt and a separate desktop window, follow <a href="#guide/interaction">terminal IPython</a>. For a plot that responds to dragging directly in your browser, open the <a href="#playground">playground</a>. Its Python process runs in the tab and has no access to your notebook variables. The inline backend produces still images.</p>`,
  ],
  accuracy: [
    'Check a converted plot',
    `<p>Pick a small, representative dataset. Render it once with your usual Matplotlib backend and once with VisPy2 in a fresh process. Keep the figure size, data and axis limits fixed.</p>
    <h2>Save the two renderings</h2>
    ${py(`
from pathlib import Path
import vispy2
vispy2.enable_matplotlib()
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(6, 4), dpi=100)
ax.errorbar([1, 2, 3], [3, 5, 4], yerr=[0.2, 0.6, 0.3], fmt="o")
ax.set(xlim=(0, 4), ylim=(2, 6), xlabel="Trial", ylabel="Response")
fig.savefig("reference.png")
Path("gpu.png").write_bytes(fig.canvas.capture_png_bytes())
plt.close(fig)
`)}
    <p>Matplotlib writes the reference. The second file captures the GPU canvas. In this example the top of the middle error bar should land at 5.6. Check data positions, limits, labels and uncertainty first. Then inspect clipping, marker edges, transparency and text.</p>
    <h2>Report a difference</h2><p>Reduce the script until removing any remaining line would hide the issue. Include the two images, package versions, operating system, GPU and expected result. Replace private data with a small synthetic example. For a navigation issue, include the gesture that triggers it.</p>
    <p>Use the <a href="#guide/coverage">coverage report</a> to see which gallery figures have been reviewed. Passing a related example cannot guarantee that every option in your own script works.</p>`,
  ],
  architecture: [
    'How it fits together',
    `<p>VisPy2 separates the description of a plot from its rendering. GSP forms the boundary between these two responsibilities.</p>
  <div class="guide-flow"><span>Matplotlib script or native VisPy2 plot</span>↓<strong>GSP scene</strong>↓<div><span>Datoviz<br>Vulkan · WebGPU</span><span>Matplotlib<br>PNG · SVG · PDF</span></div></div>
  <p><b>VisPy2</b> is the plotting library. It turns your figures into a description of points, lines, images, axes and cameras.</p>
  <p><b><a href="${GSP_DOCS ? 'gsp/' : 'https://github.com/vispy/gsp'}">GSP</a></b>, the Graphics Server Protocol, defines that description. It also opens rendering sessions and checks what each renderer supports.</p>
  <p><b><a href="https://datoviz.org/">Datoviz</a></b> is the GPU engine. It uses Vulkan for desktop windows and WebGPU in the browser. A separate Matplotlib adapter produces reference images and vector files.</p>
  <h2>Use the layers yourself</h2><p>A scene is an immutable snapshot. You can inspect it without a renderer, or pass it to a session that you control.</p>
  ${py(`
import gsp
import vispy2 as vp

fig, ax = vp.subplots()
ax.scatter([0, 1, 2], [0, 1, 0])
ax.fit_data()
scene = fig.to_scene()

with gsp.open_session("matplotlib", require={"output.file"}) as session:
    session.render(scene, target="scene.png")
`)}
  <p>Change the name to <code>"datoviz"</code> to draw the same scene on the GPU. The <code>require</code> set stops early if a feature is missing.</p>
  <h2>In the browser</h2><p>Python, NumPy and Matplotlib run in a worker using Pyodide. VisPy2 converts each supported plot into a GSP scene. Datoviz runs in WebAssembly and emits drawing commands that the browser executes with WebGPU.</p>
  <p>Read <a href="${docs}producer-and-backends.md">producers and backends</a> for session ownership, or read the <a href="${typeof GSP_DOCS !== "undefined" && GSP_DOCS ? 'gsp/specification/' : 'https://github.com/vispy/gsp'}">GSP specification</a>.</p>`,
  ],
  troubleshooting: [
    'Troubleshooting',
    `<p>Start with the error message. VisPy2 names unsupported features and missing packages.</p>
  <h2>The backend must be selected first</h2><p>Move <code>vispy2.enable_matplotlib()</code> above every pyplot import, including imports made by other libraries. In IPython, restart the session if pyplot is already loaded.</p>
  <h2>The Datoviz backend is unavailable</h2><p>Run the probe from <a href="#guide/installation">Installation</a> and read its diagnostics. Check your Vulkan driver, and install the pinned packages from the installation command. Remove old <code>PYTHONPATH</code> or <code>DATOVIZ_LIBRARY</code> settings that could select another build.</p>
  <h2>My VisPy2 data is out of view</h2><p>Call <code>ax.fit_data()</code> after adding 2D data, or <code>ax.fit_camera()</code> in 3D. Limits do not follow data added later.</p>
  <h2>My Matplotlib figure is refused</h2><p>The error identifies the artist or setting. Look for a related <a href="#gallery">gallery figure</a> that works, and remove one feature at a time. Choose an ordinary Matplotlib backend if you need that feature unchanged.</p>
  <h2>An update is refused</h2><p>In a script, keep the same number of points, artists and axes. Close and create the figure again to change its structure. The <a href="#guide/interaction">IPython hook</a> accepts more edits for 2D figures.</p>
  <h2>The window stops responding</h2><p>A non-blocking window needs regular calls to <code>plt.pause()</code> or <code>fig.canvas.flush_events()</code>. The IPython hook runs only while the prompt is idle.</p>
  <h2>IPython reports another GUI hook</h2><p>Run <code>%gui</code> with no argument, then call <code>vispy2.enable_ipython()</code> again. The hook needs terminal IPython. It does not support Jupyter or the plain Python prompt.</p>
  <h2>The 3D window does not rotate</h2><p>Open a live view and drag inside the plot. For desktop windows, check that you have matching VisPy2, GSP and Datoviz versions. See <a href="#guide/native3d">Native 3D</a>.</p>
  <h2>I see a dense line warning</h2><p>Very dense lines can use a lighter drawing mode. Try <code>enable_matplotlib(line_rendering="auto")</code>. See <a href="#performance">performance</a> and the <a href="${docs}matplotlib-native.md#dense-lines-and-opt-in-representations">dense line reference</a> for the tradeoffs.</p>
  <h2>The playground does not draw</h2><p>Update your browser, enable GPU acceleration and use localhost or HTTPS. Read the console below the plot. If a script never ends, press Stop and run again.</p>
  <p>If you are still stuck, <a href="https://github.com/vispy/vispy2/issues">open an issue</a> with a short script, the full error and the probe output.</p>`,
  ],
  limitations: [
    'Current limitations',
    `<p>These limits are the ones you are most likely to meet.</p>
  <h2>Matplotlib compatibility</h2><p>The backend supports a tested subset of Matplotlib. Unsupported figures raise an error. Colors and data positions are preserved where supported, but fonts, tick density, spacing and antialiasing can differ.</p>
  <p>Mouse, key, draw and resize callbacks, toolbar history, canvas timers and <code>FuncAnimation</code> are unavailable.</p>
  <h2>Interaction</h2><p>Linked VisPy2 axes follow limits set from Python, not mouse navigation. Polar panels do not pan or zoom.</p>
  <h2>3D</h2><p>The Matplotlib route does not support <code>bar3d</code>, <code>voxels</code>, 3D text, 3D quiver, nonlinear scales or reversed limits. Translucent lines and markers are refused. After a 3D Matplotlib figure is shown, changes to it require a new figure.</p>
  <h2>VisPy2 API</h2><p>There are no automatic legends. Retained updates cover point values with a fixed count. Panel titles need a recent Datoviz runtime. General picking and data streaming are outside the first alpha.</p>
  <h2>Notebooks and browser</h2><p>Matplotlib figures in Jupyter are static. Native VisPy2 figures can use the experimental interactive notebook widget. The browser needs WebGPU and uses the packages bundled with the site. Live gallery status comes from our Linux checks and does not guarantee the same result on every device.</p>
  <p>The <a href="${docs}capability-matrix.md">capability matrix</a> lists each feature, and <a href="${docs}first-release.md">release scope</a> describes the first published alpha. See <a href="#guide/coverage">gallery coverage</a> for Matplotlib examples.</p>`,
  ],
};
