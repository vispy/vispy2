import { html, icon } from './ui.js';
export function guide(main, rows, page) {
  const mpl = rows.filter((r) => !r.mode),
    live = mpl.filter((r) => r.live).length,
    desktop = mpl.filter((r) => r.native).length;
  const count = (group) => group.filter((r) => r.live).length;
  const sections = {
    start: [
      'Getting started',
      `<p>VisPy2 translates Python graphics into scenes that a GPU can draw. Try a Matplotlib example in the browser or start with the native VisPy2 API.</p>
  <h2>Run your first plot</h2><p>Open the playground, press <kbd>Shift</kbd> + <kbd>Enter</kbd>, then drag inside the axes. Use the wheel or trackpad to zoom. Reset view returns to the original limits.</p>
  <pre>import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 4 * np.pi, 10_000)
plt.plot(x, np.sin(x))
plt.show()</pre>
  <a class="btn primary" href="#playground?example=first">Try this example ${icon('ArrowRight')}</a>
  <h2>What runs where?</h2>
  <p>Python, NumPy and Matplotlib run in a browser worker using Pyodide. VisPy2 converts each supported plot into a GSP scene. The Datoviz C library runs in WebAssembly and emits rendering commands that the browser executes on WebGPU.</p>
  <p>Navigation updates the retained scene. It does not rerun your Python every time the pointer moves. Use Run after changing data, styles or labels.</p>
  <h2>Using the gallery</h2><p>Start with <a href="#gallery?show=live">live figures</a>. Select Compare and drag the divider to see Matplotlib on the left and VisPy2 on the right. Live runs the original example. Edit code opens your own copy in the playground.</p>
  <p>Press <kbd>/</kbd> to search. On a figure page, use the arrow keys to browse. <kbd>M</kbd>, <kbd>V</kbd>, <kbd>C</kbd>, <kbd>L</kbd> and <kbd>E</kbd> open the available views. Save a favorite with the heart button.</p>`,
    ],
    playground: [
      'Playground',
      `<p>The first Run loads approximately 43 MiB of Python packages and graphics code. Subsequent runs reuse the interpreter until you press Stop or reload.</p>
  <h2>Writing Python</h2><p>Use a current WebGPU browser on localhost or HTTPS. Run only code you trust. Python can access browser APIs on this origin. There is no remote Python execution server.</p>
  <p>Press <kbd>Shift</kbd> + <kbd>Enter</kbd> or <kbd>Ctrl</kbd> + <kbd>Enter</kbd> to run an edit. The console displays prints and exceptions. Stop terminates the worker. Use Tab to indent, or Escape then Tab to leave the editor. Edits and favorites stay in this browser.</p>
  <p>Each run uses fresh script globals. Imported modules and their state can persist. Use <code>plt.show()</code> for each plot or leave figures open at the end. Use the figure tabs to switch between results. Switching recompiles the selected figure and resets its camera.</p>
  <h2>Choose an entry point</h2>
  <p><a href="#playground?example=multiple">Matplotlib</a> uses ordinary pyplot calls. Some artists, transforms and desktop callbacks are unavailable. Use the supported subset of Python and packages bundled here.</p>
  <p><a href="#playground?example=vispy2">VisPy2</a> creates plots directly. Assign the figure to <code>plot</code>.</p>
  <pre>import vispy2 as vp
import numpy as np

plot, axes = vp.subplots()
x = np.linspace(0, 4 * np.pi, 1_000)
axes.plot(x, np.sin(x))</pre>
  <p><a href="#playground?example=gsp">GSP</a> accepts a scene in <code>plot</code>. Both GSP and VisPy2 also accept lists of outputs.</p>
  <p><a href="#playground?example=datoviz">Datoviz</a> accepts a single raw figure in <code>plot</code> and the owning <code>scene</code>. Leave an optional <code>router</code> for input. The host manages their lifetimes.</p>
  <h2>Interaction and diagnostics</h2><p>Drag 2D panels to pan or supported 3D scenes to orbit. Polar and other specialized plots may be static. Hover over the frame timing to inspect Python, encoding and GPU submission times. These figures describe individual frames, not sustained FPS.</p>`,
    ],
    coverage: [
      'Gallery coverage',
      `<p>The audited plotting set has ${mpl.length} figures from 413 Matplotlib 3.11.2 scripts. Counts refer to figures. A single script can contain both working and unsupported plots.</p>
  <div class="numbers">${[
    ['Browser · WebGPU', live],
    ['Desktop · VisPy2', desktop],
    ['Matplotlib references', mpl.filter((r) => r.reference).length],
  ]
    .map(
      ([l, n]) =>
        `<div><small>${l}</small><strong>${n} / ${mpl.length}</strong><meter min="0" max="${mpl.length}" value="${n}"></meter>${((n / mpl.length) * 100).toFixed(1)}%</div>`,
    )
    .join('')}</div>
  <h2>What the labels mean</h2>
  <p><b>Live WebGPU</b> identifies figures that produced a nonblank WebGPU frame in our Linux browser checks. It does not guarantee identical appearance or navigation across devices. The three native templates are separate from the Matplotlib coverage count.</p>
  <p><b>Desktop only</b> means a desktop render exists and the browser has no confirmed live result. <b>Reference only</b> provides a Matplotlib image. <b>Unavailable</b> indicates a missing verified reference. Scripts blocked by the source audit cannot run from a figure page.</p>
  <h2>Coverage by category</h2><div class="table"><table><thead><tr><th>Topic</th><th>WebGPU</th><th>Desktop</th><th>Total</th></tr></thead><tbody>${[
    ...new Set(mpl.map((r) => r.category)),
  ]
    .sort()
    .map((key) => {
      const group = mpl.filter((r) => r.category === key);
      return `<tr><td><a href="#gallery?category=${key}">${html(key.replaceAll('_', ' '))}</a></td><td>${count(group)}</td><td>${group.filter((r) => r.native).length}</td><td>${group.length}</td></tr>`;
    })
    .join('')}</tbody></table></div>`,
    ],
    installation: [
      'Desktop preview',
      `<p>VisPy2 and GSP are developer previews. For a zero-install first run, start in the <a href="#playground">browser playground</a>.</p>
  <h2>Build local wheels</h2>
  <p>Use Python 3.13 or newer. From a VisPy2 checkout with a sibling GSP checkout, build the local packages together.</p><pre>python -m pip install "build&gt;=1,&lt;2"
mkdir -p ../wheels
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-core
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-datoviz
python -m build --wheel --outdir ../wheels .</pre>
  <p>Add the matching Datoviz 0.4 development wheel to that fresh directory. Install into a clean environment with NumPy and Matplotlib.</p>
  <pre>python -m pip install ../wheels/*.whl matplotlib==3.11.2</pre><p>See <a href="https://github.com/vispy/vispy2/blob/main/docs/installation.md">installation instructions</a> for release prerequisites and the Matplotlib reference adapter.</p>`,
    ],
    credits: [
      'Credits & licenses',
      `<p>VisPy2 uses GSP and the <a href="https://datoviz.org/">Datoviz</a> rendering engine. Python runs in WebAssembly through <a href="https://pyodide.org/">Pyodide</a>. The editor uses CodeMirror.</p><h2>Matplotlib gallery</h2><p>Examples and reference figures are from the <a href="https://matplotlib.org/stable/gallery/">Matplotlib gallery</a>, © Matplotlib Development Team and contributors. Sources are pinned to <a href="https://github.com/matplotlib/matplotlib/tree/d3ca9172e392048ec242b90e8423e88d1a3000b2/galleries/examples">Matplotlib 3.11.2</a>.</p><p>Scripts retain their original source. This site extracts metadata, creates thumbnails and presents alternative GPU renderings. Matplotlib and VisPy2 can differ in tick density, typography, spacing and rendering. The animated cover is a separate WebGL illustration.</p>
  <p><a href="LICENSE-matplotlib.txt">Matplotlib license</a> · <a href="notices.txt">Fonts, icons and editor licenses</a></p>`,
    ],
  };
  const [name, body] = sections[page] || sections.start;
  main.innerHTML = `<section class="wrap docs"><aside><div class="eyebrow">Documentation</div>${Object.entries(
    sections,
  )
    .map(
      ([id, [label]]) =>
        `<a href="#guide/${id}" ${label === name ? 'aria-current="page"' : ''}>${label}</a>`,
    )
    .join('')}</aside><article class="prose"><h1>${name}</h1>${body}</article></section>`;
}
