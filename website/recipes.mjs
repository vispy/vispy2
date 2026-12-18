// Each lab uses the exact gallery program for its source, figure and live view.
export const recipes = {
  curves: ['Lines and annotations', 'learn_line_plot', 'show_neural_traces',
    'Use one line per signal when there are only a few. For recordings with many channels, concatenate the vertices and keep a separate count for each trace.',
    'Each sample has a time and an amplitude. The three curves share the same time array. Changing the damping changes the envelope without changing the frequency. Text anchors use data coordinates, so a label follows its curve during a pan.',
    'Double the sampling interval without changing the time span. Compare the peaks before and after. Once a period contains only a few samples, a line between samples can hide the actual amplitude.',
    'The recording stores each channel in a contiguous block. The counts passed to path must add up to the number of vertices. If you see a diagonal line between channels, check those boundaries before changing the camera.'],
  uncertainty: ['Intervals and error bars', 'learn_confidence_band', 'learn_bar_chart',
    'A band works well for a continuous model. Error bars work well for a few measurements at known positions. In both cases tell readers what the interval represents.',
    'Compute the upper and lower bounds on the same ordered grid as the fit. Draw the translucent region first, then the line, then the observations. The diamonds mark measurements. A model value at a grid point need not coincide with a diamond.',
    'Change the factor multiplying error on both boundaries from two to one. The curve should stay fixed. A narrower band alone says nothing about whether the model fits better.',
    'Bars and error bars share numeric positions. Keep the labels attached to those positions when reordering the categories. For measured data, distinguish the spread of observations from the uncertainty in a mean.'],
  distributions: ['Comparing distributions', 'learn_histogram', 'show_clifford_attractor',
    'Count observations in fixed intervals to compare populations. For two continuous variables, count them in a grid and display the result as an image.',
    'Here 61 edges divide the interval into 60 bins. The groups have different sample counts. With density enabled, the sum of height times bin width is one for each group within the selected range. A tall bar indicates concentration, even if its group is smaller.',
    'Reduce the edge count from 61 to 16. Look at how the apparent separation changes. Keep the edges common to both groups and check how many observations fall outside them.',
    'The attractor revisits some locations far more often than others. Accumulating visits before drawing makes the distribution visible. You can no longer identify an individual visit from a pixel. Keep the underlying samples if you need that operation.'],
  encoding: ['Size and color', 'learn_scatter_colors', 'show_rain_shadow',
    'Start with two coordinates. Add a scalar color scale when you want readers to compare a third variable across points.',
    'Temperature and growth determine position. Humidity supplies one scalar per point. Passing the same scale to scatter and colorbar keeps the legend consistent. The explicit range from 0 to 100 lets a second dataset use the same colors for the same percentages.',
    'Replace the age array with a constant point size. Check which clusters become easier to see. Then narrow the color range and inspect the endpoints for saturation.',
    'The climate map combines two measurements into a single color. A one-dimensional colorbar cannot explain that mapping. Read the two-dimensional key along each axis separately before interpreting mixtures.'],
  rasters: ['Images in physical units', 'learn_image_colorbar', 'show_cell_microscopy',
    'When each array entry represents a sampled location, choose the physical extent and origin before adding labels or measurements.',
    'In a two-dimensional array the first index selects a row and the second a column. This example places hours horizontally and days vertically. The extent gives the outer bounds. A pixel center lies half a pixel inside those bounds.',
    'Reverse the vertical origin. Check where January appears relative to the labels. If you transpose the input, change the extent and the labels as well.',
    'The microscopy overlay uses lines and text in the same coordinates as the image. For experimental data derive the scale bar length from the calibrated pixel spacing. Test it after zooming, especially if horizontal and vertical spacing differ.'],
  panels: ['Linked panels', 'learn_linked_panels', 'show_wave_dashboard',
    'Use shared limits to compare the same observations under different encodings. Keep independent limits when two panels measure different quantities.',
    'Both panels receive the same point coordinates. One uses a color per group and the other a scalar for local density. Link the axes before setting the final limits. This lets one Python call establish the same region in both panels.',
    'Move the left x limits inward. Find a point near the new boundary and check that it stays aligned in the right panel. Remove the link and compare again.',
    'The dashboard derives several views from one field. A profile samples a line, a histogram discards position, and arrows encode slope. A histogram count has different units from a spatial coordinate, so sharing every axis would be misleading.'],
  fields: ['Arrows and streamlines', 'learn_vector_field', 'show_vortex_street',
    'Arrows show a local direction at a set of positions. Streamlines show how the direction changes along a path. They answer different questions about the same field.',
    'The arrays x and y locate each arrow. The components u and v determine its displacement. This plot computes speed before compressing the displayed lengths. The colors still represent the original speed. Centering the arrow keeps the sample location at its midpoint.',
    'Remove the length compression and inspect the slow regions. For real data mask zero speeds before dividing by the magnitude, or use a masked division with an explicit zero result.',
    'A streamline joins successive positions along a field. Look at how the alternating vortices bend the curves. A steady flow illustration does not establish a particle trajectory through a changing field.'],
  events: ['Event times and rates', 'show_spike_raster', 'show_neural_traces',
    'Use a raster for discrete events and traces for a continuously sampled signal. The two examples simulate different stages of a neural recording.',
    'Each event produces one short segment. Its horizontal position is time and its row identifies the simulated neuron. The population curve uses a smoothed count, scaled into a strip above the raster. Its vertical coordinate is for display, so do not read it as an absolute firing rate.',
    'Change the smoothing width while leaving the simulated events fixed. A wider window reduces noise but makes short bursts look longer. Keep the original spikes visible to check that interpretation.',
    'Voltage traces preserve the waveform and the differences between nearby contacts. A channel indexes a recording site. It does not necessarily correspond to one neuron.'],
  perspective: ['Camera and perspective', 'learn_perspective', 'show_molecular_lattice',
    'Set the camera direction first. Then choose a field of view and fit the geometry. Two images can fill exactly the same area while giving very different impressions of depth.',
    'The eye is the position of the observer. The target defines the viewing direction and the up vector fixes roll. A wide vertical field of view allows a closer eye. Near objects then look much larger than distant objects of the same radius.',
    'Give both panels the same field of view and fit each camera again. The size gradient should become similar. If faces vanish while orbiting, check the near and far clipping distances.',
    'In a lattice the repeated cell provides a scale reference. The cutaway reveals interior geometry without relying on semi-transparent layers. Rotate the model to distinguish an actual missing cell from an occluded one.'],
  topology: ['Indexed geometry', 'learn_indexed_edges', 'show_folded_terrain',
    'Store each vertex once and describe the connections with integer indices. This is useful when several edges and faces meet at the same location.',
    'A line list consumes pairs of indices. A triangular surface consumes triples. Both can reference the same position array. A closed icosahedron has 12 vertices, 30 edges and 20 faces. The counts satisfy the Euler relation 12 − 30 + 20 = 2.',
    'Hide the spheres and look for gaps at the corners. Then draw just one edge. Check that the selected indices are zero-based and smaller than the number of positions.',
    'The terrain combines a surface with exposed sides. Reuse the boundary positions so adjacent surfaces meet. When an edge must have a sharp lighting discontinuity, the two sides can share positions but need different normals.'],
  lighting: ['Light and normals', 'learn_smooth_lighting', 'show_harmonic_sculpture',
    'A triangle mesh defines shape. Normals and illumination determine how easily the eye can read that shape.',
    'The two tori share geometry. One uses a normal per triangle. The other computes a smooth lighting value at each vertex and stores it in the color. Interpolation smooths the interior of a triangle but cannot change its silhouette.',
    'Reduce the number of samples around the tube. Look at the outline and then the highlights. A smooth highlight on a polygonal edge is a useful clue that geometry needs more samples.',
    'The sculpture uses color for radial displacement and bakes the lighting into vertex colors. Changing a scene light alone will not recompute those colors. Keep the unshaded scalar values if you need quantitative readout.'],
  frames: ['Orienting a space curve', 'learn_moving_frame', 'show_trefoil',
    'A direction tells you where a curve is heading. To place objects around it you also need two directions perpendicular to that tangent.',
    'Differentiate position with respect to the curve parameter and normalize the result. The cross product of velocity and acceleration gives a binormal. Crossing that with the tangent gives the normal. All three are local to the sample.',
    'Increase the spacing between samples and inspect how the arrows turn. At a straight section the cross product can approach zero. Check its norm before dividing and carry a previous orientation across a degenerate section.',
    'The knot distributes strands around the centerline. Watch for sudden twists or a seam where a closed curve returns to its starting point. The gallery knot and the million-point film study use different sample counts.'],
  surfaces: ['Parametric surfaces', 'show_seashell', 'show_folded_terrain',
    'A surface can begin as a rectangular grid of parameters. Each pair of parameter values maps to one position in space.',
    'The shell sweeps a changing cross-section along a spiral. There are two independent resolutions, along the spiral and around the opening. Adjacent grid samples form quads that split into triangles. The opening must join smoothly around its perimeter.',
    'Reduce sampling along just one parameter. Look for an angular opening or visible steps along the spiral. Enlarging a screenshot cannot recover geometric detail missing from the mesh.',
    'For a height field, two coordinates come directly from the grid and the third is measured height. Check winding when moving between grid conventions. A reversed row order can reverse the orientation of every face.'],
  particles: ['Dense point clouds', 'show_star_cluster', 'show_spiral_galaxy',
    'Choose a representation by asking what matters at the current scale. A few nearby objects can justify shaded spheres. A distant population may need only a pixel per sample.',
    'The star cluster combines several kinds of geometry. Compare a dense central region with the outskirts. Projected density rises when you zoom out, although the number of simulated stars stays constant.',
    'Temporarily hide the orbit lines. Check whether the point cloud still conveys the structure. When you need counts rather than brightness, bin the samples in a grid and display a calibrated density scale.',
    'Small bright groups in spiral arms show a different distribution from the diffuse disk. This is a synthetic illustration. Its colors and intensities should not be read as calibrated astronomical measurements.'],
  flow: ['3D flow and ribbons', 'show_vortex_ring', 'show_nucleosome',
    'Curves can represent a sampled field or a physical structure. Decide which properties of the line have a scientific meaning before choosing the thickness and color.',
    'The ring combines motion around a core with motion along it. Projecting the result onto a plane can make distinct paths appear to intersect. Orbit the scene and compare two viewpoints before interpreting a crossing.',
    'Inspect how the mesh follows the streamlines. Reduce the number of paths while keeping the samples per path fixed. This changes visual density without changing how accurately each curve is traced.',
    'The DNA illustration follows a different constraint. The two strands must stay in register around the spool. Use a frame attached to the curve to place paired features consistently along it.'],
};

export const recipeSnippets = {
  "curves": [
    "axes.plot([0, 10], [0, 0], color=[60, 66, 96, 70], width=1)",
    "for damping, color in [(0.08, indigo), (0.25, jade), (0.7, coral)]:\n    axes.plot(time, np.exp(-damping * time) * np.cos(3 * time), color=color, width=3)"
  ],
  "uncertainty": [
    "axes.fill_between(x, fit + 2 * error, fit - 2 * error, color=[82, 88, 214, 60])",
    "axes.plot(x, fit, color=[82, 88, 214, 255], width=3)",
    "axes.markers(\n    dose,\n    response,\n    shape=\"diamond\",\n    color=[242, 102, 80, 255],\n    size=12,\n    stroke_color=[252, 248, 238, 255],\n    stroke_width=1.5,\n)"
  ],
  "distributions": [
    "axes.hist(control, bins=bins, density=True, color=[255, 116, 92, 165])",
    "axes.hist(trained, bins=bins, density=True, color=[48, 211, 163, 165])"
  ],
  "encoding": [
    "scale = axes.color_scale(cmap=\"plasma\", clim=(0, 100))\naxes.scatter(temperature, growth, c=humidity, color_scale=scale, size=age, alpha=0.85)\naxes.colorbar(scale, label=\"Humidity (%)\", ticks=[0, 25, 50, 75, 100])"
  ],
  "rasters": [
    "scale = axes.color_scale(cmap=\"inferno\", clim=(-5, 30))\naxes.imshow(\n    temperature,\n    extent=(0, 24, 0, 365),\n    origin=\"lower\",\n    interpolation=\"linear\",\n    color_scale=scale,\n)\naxes.colorbar(scale, label=\"Temperature (°C)\", ticks=[0, 10, 20, 30])"
  ],
  "panels": [
    "left.scatter(points, color=palette[group], size=5)",
    "right.scatter(points, c=neighbors, cmap=\"viridis\", clim=(0, 70), size=5)",
    "plot.link_axes(left, right)\nleft.set_xlim(-3.5, 3.5)\nleft.set_ylim(-3, 3.8)"
  ],
  "fields": [
    "axes.quiver(x, y, u, v, color=color, width=2, anchor=\"center\")",
    "axes.scatter([-1.6, 1.6], [0, 0], color=[255, 116, 92, 255], size=12)"
  ],
  "events": [
    "axes.segments(start, end, color=palette[row], width=1.25)\naxes.fill_between(\n    time, curve, 254, color=[255, 229, 174, 255] if LIGHT_THEME else [96, 78, 54, 255]\n)\naxes.plot(time, curve, color=[159, 78, 0, 255] if LIGHT_THEME else [250, 200, 92, 255], width=2)"
  ],
  "perspective": [
    "    ax.spheres(x, y, z, radius=0.19, color=color, shading=\"lambert\")\n    ax.set_lighting(\n        ambient_light_intensity=0.35,\n        direction_to_light=(-0.4, -0.7, 0.8),\n        directional_light_intensity=0.75,\n    )",
    "    ax.set_camera(eye=(1.2, -3.0, 0.8), target=(0.0, 0.0, 0.0), up=(0.0, 0.0, 1.0))\n    ax.set_perspective(fov_y_degrees=field_of_view)\n    ax.fit_camera(margin=1.0)"
  ],
  "topology": [
    "ax.primitives(points, topology=\"line_list\", indices=edges.ravel(), color=[250, 204, 120, 255])",
    "ax.mesh(\n    0.62 * points,\n    faces,\n    color=[44, 164, 140, 255],\n    shading=\"flat_lambert\",\n    normal_mode=\"face\",\n    normal_generation=\"face_flat\",\n)",
    "ax.set_lighting(\n    ambient_light_intensity=0.32,\n    direction_to_light=(0.2, -0.7, 0.8),\n    directional_light_intensity=0.75,\n)"
  ],
  "lighting": [
    "light = np.array([0.0, -0.6, 0.8])",
    "ax.mesh(\n    torus - [1.6, 0, 0],\n    faces,\n    color=[*coral, 1.0],\n    shading=\"flat_lambert\",\n    normal_mode=\"face\",\n    normal_generation=\"face_flat\",\n)",
    "ax.set_lighting(\n    ambient_light_intensity=0.35, direction_to_light=light, directional_light_intensity=0.65\n)",
    "brightness = 0.35 + 0.65 * np.clip(normal.reshape(-1, 3) @ light, 0, 1)\nsmooth = np.column_stack([brightness[:, None] * jade, np.ones(len(torus))])\nax.mesh(torus + [1.6, 0, 0], faces, color=smooth, color_mode=\"vertex\")"
  ],
  "frames": [
    "ax.spheres(*curve[:-1].T, radius=0.075, color=[54, 56, 112, 255], shading=\"lambert\")\nax.set_lighting(\n    ambient_light_intensity=0.45,\n    direction_to_light=(0.3, -0.5, 1.0),\n    directional_light_intensity=0.65,\n)",
    "for direction, color in (\n    (tangent, [226, 88, 74, 255]),\n    (normal, [22, 140, 118, 255]),\n    (binormal, [214, 150, 36, 255]),\n):\n    ax.vectors(*curve[sample].T, *direction[sample].T, scale=0.62, width=3.5, color=color)"
  ],
  "surfaces": [
    "    ax.mesh(shell.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode=\"vertex\")",
    "ax.set_camera(eye=(1.6, -11.0, 2.0), target=(0.0, 0.0, -1.75), up=(0.0, 0.0, 1.0))\nax.set_perspective(fov_y_degrees=21.5, near=1.0, far=40.0)"
  ],
  "particles": [
    "ax.pixels(\n    stars,\n    color=np.column_stack([rgb, np.full(count, 255)]).astype(np.uint8),\n    size=1.0 + 2.2 * brightness,\n)",
    "    ax.primitives(path, topology=\"line_strip\", color=trail)\n    ax.spheres(*path[-1:].T, radius=0.06, color=[*color, 255], shading=\"unlit_rgba\")"
  ],
  "flow": [
    "    ax.mesh(tube.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode=\"vertex\")",
    "ax.vectors(\n    distance * np.cos(angle),\n    distance * np.sin(angle),\n    zero,\n    zero,\n    zero,\n    speed,\n    anchor=\"center\",\n    width=3.0,\n    color=[255, 214, 130, 255],\n)"
  ]
};

// The same gallery program can illustrate several recipes. Keep one excerpt per program.
export const companionSnippets = {
  "show_neural_traces": [
    "vertices = np.column_stack((np.tile(time, channels), (signal + depth).ravel()))",
    "axes.path(vertices, [samples] * channels, color=color, width=1.1, join=\"bevel\")"
  ],
  "learn_bar_chart": [
    "axes.bar(range(5), species, width=0.68, color=colors)",
    "axes.errorbar(range(5), species, uncertainty, capsize=6, width=2, color=[34, 38, 66, 255])"
  ],
  "show_clifford_attractor": [
    "axes.imshow(image.reshape(height, width, 4), extent=extent, origin=\"lower\", interpolation=\"linear\")"
  ],
  "show_rain_shadow": [
    "axes.imshow(image, extent=(0, 400, 0, 300), origin=\"lower\", interpolation=\"linear\")",
    "axes.pixels(\n    22 + 62 * wet.ravel()[sample],\n    22 + 62 * warm.ravel()[sample],\n    color=[12, 14, 40, 190],\n    size=2,\n)"
  ],
  "show_cell_microscopy": [
    "axes.imshow(image, extent=(0, 180, 0, 135), origin=\"lower\", interpolation=\"linear\")"
  ],
  "show_wave_dashboard": [
    "height.imshow(field, extent=(-6, 6, -4, 4), origin=\"lower\", cmap=\"magma\", clim=(-1.6, 1.6))",
    "height.segments([[-6, 0], [-6, 2]], [[6, 0], [6, 2]], color=[jade, gold], width=2)"
  ],
  "show_vortex_street": [
    "vertices = np.concatenate(\n    [\n        trail[length * piece : length * (piece + 1) + 1].transpose(1, 0, 2).reshape(-1, 2)\n        for piece in range(pieces)\n    ]\n)",
    "axes.path(vertices, [length + 1] * len(color), color=color, width=width, join=\"bevel\")"
  ],
  "show_molecular_lattice": [
    "octahedra = (centers[:, None, None] + 0.50 * triangles).reshape(-1, 3)",
    "ax.mesh(\n    octahedra,\n    np.arange(len(octahedra)).reshape(-1, 3),\n    color=np.column_stack([face_rgb, np.ones_like(fade)]),\n    color_mode=\"face\",\n    shading=\"flat_lambert\",\n    normal_mode=\"face\",\n    normal_generation=\"face_flat\",\n)",
    "ax.spheres(*corners.T, radius=0.20, color=GOLD, shading=\"lambert\")"
  ],
  "show_folded_terrain": [
    "ax.mesh(\n    top.reshape(-1, 3),\n    grid_faces(301, 301),\n    color=strata(top, light).reshape(-1, 4),\n    color_mode=\"vertex\",\n)"
  ],
  "show_harmonic_sculpture": [
    "ax.mesh(surface.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode=\"vertex\")"
  ],
  "show_trefoil": [
    "xyz = curve(t) + radius[:, None] * (np.cos(u)[:, None] * normal + np.sin(u)[:, None] * binormal)",
    "ax.pixels(xyz, color=color, size=1 + glint)"
  ],
  "show_spiral_galaxy": [
    "xyz = np.column_stack((u, v, h))",
    "points = ax.scatter(xyz, blend=\"additive\", color=color, size=size * 1.1)"
  ],
  "show_nucleosome": [
    "    ax.mesh(surface.reshape(-1, 3), faces, color=rgba.reshape(-1, 4), color_mode=\"vertex\")",
    "ax.spheres(\n    *beads.T,\n    radius=0.36,\n    color=np.column_stack([rgb, np.ones(len(rgb))]),\n    shading=\"lambert\",\n)"
  ]
};
