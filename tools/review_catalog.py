"""The two public review categories.

1. *Matplotlib gallery*: unchanged upstream gallery scripts (see ``review_upstream``).
2. *GSP / VisPy2 examples*: a few small programs written directly against the
   VisPy2 API, chosen here from the catalogued cases.

Every other catalogued case (gallery adaptations, focused qualification cases,
motion recordings, release decisions) is retired from the review UI. Its scripts,
media and saved verdicts are kept; it is simply not offered for review.
"""

from __future__ import annotations

CATEGORIES = {
    "gallery": "Matplotlib gallery",
    "api": "GSP / VisPy2 examples",
}

# Case id -> plain-language description of the API it shows (review order).
API_EXAMPLES = {
    "measurements": (
        "The basic plotting calls. vp.subplots() creates a figure with one set of axes. "
        "axes.plot() draws a line, axes.scatter() draws points and axes.text() places a "
        "label, all in data coordinates. set_xlim()/set_ylim() fix the visible range."
    ),
    "scalar-image": (
        "Images with a shared colour scale. axes.color_scale() defines a colormap and "
        "value range once. axes.imshow() draws a 2D array with it, and axes.colorbar() "
        "shows the same scale next to the plot. Points drawn on top use the same data "
        "coordinates as the image."
    ),
    "linked-grid": (
        "Several panels in one figure. vp.subplots(2, 2, projection=...) mixes 2D and "
        "3D panels. figure.link_axes() ties the x range of two panels together, and "
        "fit_data()/fit_camera() frame each panel's contents."
    ),
    "geometry3d": (
        "A 3D scene. A 3D panel holds a triangle mesh, spheres and arrows (vectors) with "
        "text labels, viewed through a perspective camera with explicit lighting."
    ),
    "retained-points": (
        "Updating a plot that is already drawn. The figure is rendered once in an "
        "explicit session (vp.open_session()). figure.update_point() then moves and "
        "recolours the same points in place, instead of drawing a new figure."
    ),
}
