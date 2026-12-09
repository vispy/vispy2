"""Harness fixture: four figures across show, close-by-script and end boundaries.

Not an upstream example. It proves that every output figure is accounted for:
A and B at the first ``plt.show()``, C when the script closes it, D at the end.
"""

import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0.0, 1.0, 50)

fig_a, ax_a = plt.subplots()
ax_a.plot(x, x)
ax_a.set_title("A: first show")

fig_b, ax_b = plt.subplots()
ax_b.bar([1, 2, 3], [3, 1, 2])
ax_b.set_title("B: first show")

plt.show()

fig_c, ax_c = plt.subplots()
ax_c.scatter(x, x**2)
ax_c.set_title("C: closed by script")
plt.close(fig_c)

fig_d, ax_d = plt.subplots()
ax_d.plot(x, np.sin(6 * x))
ax_d.set_title("D: end of script")
