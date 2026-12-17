# VisPy2

[Choose a plotting workflow](plotting-workflows.md) for desktop Python, Jupyter, a web browser or a publication. The guide includes an example prompt and implementation checklist for coding agents.

- [Install VisPy2](installation.md) and draw your first figure below.
- [Keep your Matplotlib code](matplotlib-native.md) and use the GPU backend.
- [Build native 2D and 3D plots](user-guide.md) or [compare output formats](plotting-workflows.md#notebook-and-export-options).

```python
import vispy2 as vp

figure, axes = vp.subplots()
axes.scatter([0, 1], [1, 0])
axes.autoscale(margin=1.5)
figure.show()
```

The default window uses Datoviz (`vispy2[datoviz]`). With `vispy2[matplotlib]`, use
`figure.show(backend="matplotlib")` or export with `figure.savefig("figure.png")`.

## Review the current implementation

Start with the [user guide](user-guide.md) and [public API reference](api-reference.md), then use
the [gallery](gallery.md) and [capability matrix](capability-matrix.md) to compare the Matplotlib
and Datoviz implementations.

For the complete human-in-the-loop review before an experimental release, follow the
[manual pre-release review workbook](manual-pre-release-review.md) from beginning to end.

## Documentation ownership

This site documents the VisPy2 plotting API. The GSP documentation separately owns protocol,
scene, capability, query, conformance, and backend-adapter contracts.
