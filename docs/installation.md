# Installation

VisPy2 `2.0.0a1` was published on PyPI on 19 December 2026 with GSP `1.0.0a1`
and Datoviz `0.4.0rc4`. Python 3.13 or newer is required. The base package pins
`gsp-core==1.0.0a1`; extras select the matching adapters.

## Install from PyPI

In a fresh Python environment, install both renderers:

```console
python -m pip install "vispy2[datoviz,matplotlib]==2.0.0a1" "datoviz==0.4.0rc4"
```

For scene construction alone, install `vispy2==2.0.0a1`. For PNG, SVG and PDF export
without a GPU, install `vispy2[matplotlib]==2.0.0a1`. Native windows and native PNG
export need a Vulkan driver and a Datoviz wheel for your platform. The pyplot bridge
uses Matplotlib **3.11.2**. The notebook widget additionally needs
`vispy2[notebook]==2.0.0a1` in the kernel environment.

The local-wheel instructions below are for source development and exact-artifact
qualification. Do not mix source-tree imports with an environment intended to qualify wheels.

## Build the local wheels

The commands below assume sibling `vispy2` and `gsp` checkouts and start in the VisPy2 repository.
Shell examples use POSIX syntax. On Windows, virtual-environment Python is under `Scripts`
rather than `bin`; environment-variable syntax also depends on the shell.

```console
python -m pip install "build>=1,<2"
mkdir -p ../wheels

python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-core
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-matplotlib
python -m build --wheel --outdir ../wheels .
```

Use a clean output directory when exact artifact identity matters. The checked-in qualification
harness accepts explicit wheel paths and verifies hashes rather than selecting an arbitrary wheel
from a directory. Build `gsp-datoviz` as well for the Datoviz combination below. Both rendering combinations are supported. The wheel names here match the published alpha versions.

## Producer-only installation

A producer-only environment proves that semantic scene construction does not require an adapter:

```console
python -m venv .venv-producer
.venv-producer/bin/python -m pip install \
  ../wheels/gsp_core-1.0.0a1-py3-none-any.whl \
  ../wheels/vispy2-2.0.0a1-py3-none-any.whl
.venv-producer/bin/python examples/semantic_scene.py
```

`gsp_matplotlib` and `gsp_datoviz` should not be importable in this environment.

## Matplotlib installation

Install all three wheels in one resolver transaction:

```console
python -m venv .venv-matplotlib
.venv-matplotlib/bin/python -m pip install \
  ../wheels/gsp_core-1.0.0a1-py3-none-any.whl \
  ../wheels/gsp_matplotlib-1.0.0a1-py3-none-any.whl \
  ../wheels/vispy2-2.0.0a1-py3-none-any.whl
.venv-matplotlib/bin/python examples/static_mesh3d.py matplotlib
```

This installs the Matplotlib reference adapter. Use `fig.show(backend="matplotlib")`
for a Matplotlib window. `fig.savefig("figure.pdf")` uses this adapter by default.
A plain `fig.show()` opens a Datoviz window and needs the Datoviz adapter below.

PNG, SVG and PDF export do not require a Datoviz runtime. Set `MPLBACKEND=Agg` for headless
Matplotlib export. Interactive Matplotlib needs a working GUI backend; the local review
setup uses PySide6. Mixed 3D
figures can explicitly select
[approximate depth ordering](user-guide.md#approximate-depth-with-matplotlib).

## Datoviz installation

Place the matching Datoviz 0.4.0rc4 wheel for your platform in the
clean wheels directory above. Check that the filename includes your platform.
A wheel ending in `py3-none-any.whl` lacks the native Datoviz library.

If you build Datoviz yourself, first compile the native library and follow the
[release wheel instructions](https://github.com/datoviz/datoviz/blob/main/docs/contributors/release-wheels.md).
Pass `-Cdatoviz.release-wheel=true` to `uv build --wheel` and set
`-Cdatoviz.native-build-dir=/absolute/path/to/build` to your CMake build directory.

The native window uses Vulkan. To run existing
pyplot code through the VisPy2 backend, install Matplotlib **3.11.2** alongside
the native adapter. This version pin applies to the pyplot bridge. Pure VisPy2
scripts with the Datoviz adapter can omit Matplotlib.

```console
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-datoviz
python -m venv .venv-datoviz
.venv-datoviz/bin/python -m pip install \
  ../wheels/gsp_core-1.0.0a1-py3-none-any.whl \
  ../wheels/gsp_datoviz-1.0.0a1-py3-none-any.whl \
  ../wheels/vispy2-2.0.0a1-py3-none-any.whl \
  ../wheels/datoviz-*.whl "matplotlib==3.11.2"

GSP_DATOVIZ_SOURCE=none \
.venv-datoviz/bin/python examples/launch_measurements.py --backend datoviz --output measurements.png
```

Use `fig.savefig("scene.png", backend="datoviz")` for native PNG export.
Use RC4 for the alpha; older RC3 installations lack capabilities used here, including
native Lambert shading and retained panel titles. Record the
exact runtime wheel hash for qualification. Disable source bootstrap with
`GSP_DATOVIZ_SOURCE=none` and remove `PYTHONPATH`, `DATOVIZ_LIBRARY` and
`DVZ_WHEEL_RUNTIME_DIRS` to avoid loading a different build.

For source development, `GSP_DATOVIZ_SOURCE=/absolute/path/to/datoviz` selects a checkout with a compatible native build. This is separate evidence from installed-wheel compatibility. The gallery harness accepts `--datoviz-source` and an expected `--datoviz-source-revision`; it records the imported binding, native library hash and checkout state.

The `--datoviz-runtime-wheel` qualification mode checks the runtime version, disables source bootstrap, and verifies that the binding and native library came from the isolated wheel site. The historical `--pre-rc3-runtime` opt-in is for older development artifacts, not first-alpha acceptance. Check 3D controls using the [gallery guide](gallery.md).

## Verify provider discovery

Probe after installation so missing dependencies and unavailable binding surfaces produce
diagnostics:

```python
import gsp

for backend in gsp.discover_backends(probe=True):
    print(backend.name, backend.available, backend.diagnostics)
```

Metadata discovery is lazy. Probing performs provider dependency and API checks; opening a session
also enforces the requested capabilities.

## Exact-wheel qualification

The commands above are for development and exploration. Release evidence checks all four project wheels with the exact Datoviz runtime wheel, records their hashes, and keeps source-development evidence separate.
The [gallery guide](gallery.md) records the broader exact-wheel native procedure.
