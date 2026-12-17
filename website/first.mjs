// One source for the landing page, the editable playground and the GPU preview.
export function firstPlot(light) {
  const style = light ? 'plt.style.use("default")' : `plt.style.use("dark_background")
plt.rc(("figure", "axes"), facecolor="#121a2c")`;
  return `import matplotlib.pyplot as plt
import numpy as np

${style}
t = np.linspace(0, 9 * np.pi, 30_000)
r = t + np.random.default_rng(42).normal(size=t.size)
x, y = r * np.cos(t), r * np.sin(t)
plt.scatter(x, y, c=t, s=4, cmap="plasma", linewidths=0)
plt.show()
`;
}
export const first = firstPlot(false);
