# Installation

VisPy2 declares Python 3.13 or newer; current qualification uses Python 3.13. It is an
unpublished `2.0.0a1` preview that pins `gsp-core==1.0.0a1` and, through its extras,
`gsp-matplotlib==1.0.0a1` or `gsp-datoviz==1.0.0a1`. Until ordinary
package publication, install freshly built local wheels for VisPy2, `gsp-core`, and any selected
adapter together. Do not mix source-tree imports with an environment intended to qualify wheels.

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
from a directory. Build `gsp-datoviz` as well for the Datoviz combination below. The coordinated first alpha targets both rendering combinations after exact-wheel and manual acceptance.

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

This is the intended local equivalent of the future `vispy2[matplotlib]` extra. `Figure.savefig`
and implicit blocking `Figure.show` require this provider.

PNG, SVG and PDF export do not require a Datoviz runtime. Set `MPLBACKEND=Agg` for headless
Matplotlib export. Interactive Matplotlib needs a working GUI backend; the local review
setup uses PySide6. Mixed 3D
figures can explicitly select
[approximate depth ordering](user-guide.md#approximate-depth-with-matplotlib).

## Datoviz installation

The first alpha targets a compatible `gsp-datoviz` adapter and `datoviz>=0.4.0rc3,<0.5` runtime. Final Datoviz v0.4, GSP and VisPy2 are planned to release together; candidate artifacts support testing before that shared release. Datoviz RC3 is available on PyPI. Install local adapter and producer wheels together and let the package index supply the runtime:

```console
python -m build --wheel --outdir ../wheels ../gsp/packages/gsp-datoviz
python -m venv .venv-datoviz
.venv-datoviz/bin/python -m pip install \
  ../wheels/gsp_core-1.0.0a1-py3-none-any.whl \
  ../wheels/gsp_datoviz-1.0.0a1-py3-none-any.whl \
  ../wheels/vispy2-2.0.0a1-py3-none-any.whl \
  "datoviz==0.4.0rc3"

GSP_DATOVIZ_SOURCE=none \
.venv-datoviz/bin/python examples/launch_measurements.py --backend datoviz --output measurements.png
```

For exact-artifact qualification, download the runtime wheel for your platform, record its SHA256 and supply its path instead of the version requirement. A Vulkan runtime is required. Datoviz output is PNG; Matplotlib also supports SVG and PDF. An installed-wheel acceptance environment must disable source bootstrap and remove `PYTHONPATH`, `DATOVIZ_LIBRARY`, `DVZ_WHEEL_RUNTIME_DIRS` and other native-library overrides that could select another build.

The RC3 command above is a compatibility baseline. Newer features such as explicit native
Lambert sphere shading and retained panel titles require compatible bindings and capability
checks; the reviewed RC4 development wheel is not a published final runtime. For RC4
qualification, install the exact wheel supplied by the engine lane and record its hash rather
than assuming the RC3 dependency range selects it. No final RC4 pin has been chosen here.

For source development, `GSP_DATOVIZ_SOURCE=/absolute/path/to/datoviz` selects a checkout with a compatible native build. This is separate evidence from installed-wheel compatibility. The gallery harness accepts `--datoviz-source` and an expected `--datoviz-source-revision`; it records the imported binding, native library hash and checkout state.

The `--datoviz-runtime-wheel` qualification mode checks the runtime version, disables source bootstrap, and verifies that the binding and native library came from the isolated wheel site. The historical `--pre-rc3-runtime` opt-in is for older development artifacts, not first-alpha acceptance. Keep experimental live View3D navigation disabled for ordinary rendering; its manual-review opt-in is described in the [gallery guide](gallery.md).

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
