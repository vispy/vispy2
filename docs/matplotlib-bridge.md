# Migrating from the retired Matplotlib bridge

The experimental hybrid bridge has been removed. `bridge_figure`,
`MatplotlibBridge` and `MatplotlibController` are no longer available.

For an existing Figure, use [`compile_figure`](matplotlib-semantic.md) to create a
detached GSP scene. For ordinary pyplot scripts, use the
[native Matplotlib backend](matplotlib-native.md). These paths support the documented
line/scatter/image subset and reject unsupported semantics explicitly.

The hybrid controller, raster composition, examples, profiling tools and review
cases were removed after maintainer approval of the semantic and native examples.
Existing review notes remain archived; they are not approvals of another candidate.
