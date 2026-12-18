// Public builds contain only original procedural data. Private atlas input is opt-in.
export const firstAtlas = typeof FIRST_ATLAS !== 'undefined' ? FIRST_ATLAS :
  typeof process !== 'undefined' && Boolean(process.env.VISPY_FIRST_ATLAS);
export const firstCaption = firstAtlas
  ? 'Allen Brain Cell Atlas · 250,000 sampled cells · published UMAP · 34 classes'
  : 'Procedural islands · 24,000 points · original NumPy example';
export function firstPlot(light) {
  const style = light ? 'plt.style.use("default")' : `plt.style.use("dark_background")\nplt.rc(("figure", "axes"), facecolor="#121a2c")`;
  const data = firstAtlas ? `# Download first-atlas.csv beside this script for desktop use.
data = np.loadtxt("first-atlas.csv", delimiter=",", dtype=np.float32)
x, y = data[:, :2].T
colors = data[:, 2:] / 255` : `# Original procedural islands; these are not biological measurements.
rng = np.random.default_rng(42)
k = np.repeat(np.arange(24), 1000)
a = k * 2.399963
r = 3 * np.sqrt(k)
x = r * np.cos(a) + rng.normal(0, .8, k.size)
y = .7 * r * np.sin(a) + rng.normal(0, .5, k.size)
colors = plt.cm.turbo(k / 23)`;
  return `import matplotlib.pyplot as plt
import numpy as np

${style}
${data}
${light ? "colors = colors[:, :3] * .8  # Contrast on white" : ""}
fig, ax = plt.subplots(figsize=(6, 4))
ax.scatter(x, y, c=colors, s=${firstAtlas ? ".2" : "2"}, linewidths=0)
ax.set_aspect("equal", adjustable="datalim")
ax.set_axis_off()
fig.tight_layout(pad=.4)
plt.show()
`;
}
// Pyodide runs in a worker. Load the optional same-origin CSV into its filesystem.
// Keep the editor a runnable desktop script and reuse the exact same data in baking.
export function firstRunSource(source, base = globalThis.location?.href) {
  if (!firstAtlas || !/['"]first-atlas\.csv['"]/.test(source)) return source;
  const url = new URL('first-atlas.csv', base).href;
  return `from pyodide.http import open_url\nfrom pathlib import Path\nPath("first-atlas.csv").write_text(open_url(${JSON.stringify(url)}).read())\n` + source;
}
export const first = firstPlot(false);
