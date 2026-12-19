# Native VisPy2 examples

[![Eight scenes drawn by VisPy2](../../docs/native-gallery.webp)](../../website/README.md)

These programs use NumPy and VisPy2 directly. Each builds a figure named
`plot`. The last line opens a desktop window with the Datoviz renderer.
Install the published alpha with `python -m pip install "vispy2[datoviz,matplotlib]==2.0.0a1" "datoviz==0.4.0rc4"`.
See [installation](../../docs/installation.md) for requirements and smaller environments.
Run from the VisPy2 checkout with a GPU and a working Vulkan driver.

```sh
python examples/native/space/show_spiral_galaxy.py
python examples/native/space/show_folded_terrain.py
```

For a file instead of a window, replace the last line with
`plot.savefig("scene.png", backend="datoviz")`. Several 3D scenes use
per-vertex mesh colors and require this backend. The Matplotlib exporter
cannot represent every scene. In a 3D window, drag to orbit, right-drag to pan,
scroll to zoom and double-click to reset.
The [website](../../website/README.md) runs the same code in a WebGPU canvas,
omitting the final window call.

| Explore | Start here | Try changing |
| --- | --- | --- |
| [2D examples](plane) | [Colored scatter](plane/learn_scatter_colors.py) | Map size and color to different variables. |
| Dense recordings | [Neural traces](plane/show_neural_traces.py) | Change the phase lag between channels. |
| A million samples | [Spiral galaxy](space/show_spiral_galaxy.py) | Explore the core and dust lanes. |
| Multiple panels | [Interference](plane/show_wave_dashboard.py) | Move one of the wave sources. |
| [3D examples](space) | [Perspective](space/learn_perspective.py) | Adjust the field of view. |
| Geometry | [Trefoil](space/show_trefoil.py) | Change the number of strands and their twist. |
| Lighting | [Surface normals](space/learn_smooth_lighting.py) | Compare per-face and per-vertex shading. |
| Vector fields | [Vortex ring](space/show_vortex_ring.py) | Inspect the moving local frame. |

All datasets are generated. The recordings, cells, stars and geology are
illustrative simulations. Several scenes use fixed lighting baked into colors.
The 2D showcase backgrounds are filled shapes with finite data bounds.


## Four more scenes to explore

- [Genome ribbons](plane/show_genome_ribbons.py) trace relationships between genomic regions.
- [Rain shadow](plane/show_rain_shadow.py) combines terrain and weather.
- [Vortex street](plane/show_vortex_street.py) follows alternating vortices in a wake.
- [Nucleosome](space/show_nucleosome.py) wraps a DNA strand around a protein core.
