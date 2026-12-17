"""Add an uncertainty band to a fitted curve

Combine three visuals to show measurements and a model together. They appear in the order
in which you create them: the translucent band first, then the curve, then the markers.
The band covers two standard errors on each side of a quadratic fit.
"""

import numpy as np
import vispy2 as vp

rng = np.random.default_rng(12)
dose = np.linspace(0.3, 9.7, 32)
response = 1.5 + 2.1 * dose - 0.15 * dose**2 + rng.normal(0, 0.8, dose.size)

# Fit a quadratic curve and compute its standard error everywhere.
coefficients, covariance = np.polyfit(dose, response, 2, cov=True)
x = np.linspace(0, 10, 200)
powers = np.vander(x, 3)
fit = powers @ coefficients
error = np.sqrt(np.sum((powers @ covariance) * powers, axis=1))

plot, axes = vp.subplots()
axes.fill_between([-100, 100], -100, 100, color=[252, 248, 238, 255])
axes.fill_between(x, fit + 2 * error, fit - 2 * error, color=[82, 88, 214, 60])
axes.plot(x, fit, color=[82, 88, 214, 255], width=3)
axes.markers(
    dose,
    response,
    shape="diamond",
    color=[242, 102, 80, 255],
    size=12,
    stroke_color=[252, 248, 238, 255],
    stroke_width=1.5,
)
axes.set_xlim(0, 10)
axes.set_ylim(0, 11)
axes.set_xlabel("Dose (mg)")
axes.set_ylabel("Response")
axes.set_title("Quadratic fit with uncertainty")

plot.show()
