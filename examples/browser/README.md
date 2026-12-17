# Local Matplotlib and WebGPU lab

Choose a script, edit it and press **Shift+Enter**. Leave one pyplot figure open.
`plt.show()` defers presentation until the script returns. Drag within a 2D
panel, scroll to zoom, or reset all panels. **Stop** terminates the worker and
releases the GPU device. Run starts a fresh worker after Stop. Switching examples
keeps unsaved edits until the page reloads.

Use trusted scripts only. Python can call JavaScript, access the origin's data
and make network requests. Use a dedicated loopback origin with no credentials,
secrets or unrelated files. A worker keeps the editor responsive but provides no
security boundary for running other people's code.

## Build

Use sibling Datoviz, GSP and VisPy2 checkouts. Start in the directory containing
all three with a Datoviz development Python environment, CMake, glslc, Node,
npm, uv and Emscripten 5.0.3 activated. Put the SDK's LLVM bin directory
(including llvm-nm) on PATH. The side module must match the Pyodide ABI.
The Datoviz checkout needs generated bindings matching its C sources.

```sh
lab=$(mktemp -d)
npm install --prefix "$lab" --ignore-scripts pyodide@314.0.8 playwright-core@1.66.0
python datoviz/tools/build_pyodide.py "$lab/build"
python vispy2/examples/browser/build.py \
    --pyodide "$lab/node_modules/pyodide" --library "$lab/build/libdatoviz.so" \
    --datoviz datoviz --gsp gsp --out "$lab/site"
python -m http.server 18316 --bind 127.0.0.1 --directory "$lab/site"
```

Open [the lab](http://127.0.0.1:18316/) in a WebGPU browser. The output directory
must be new. The builder copies the DRP2 runtime, assembles Python packages
from local wheels and Datoviz Python sources, and fetches missing Pyodide
dependencies using its lockfile and SHA-256 digests. First Run loads roughly
42 MiB from the local server. No Python server executes the script.

On Linux, if Chrome cannot acquire an adapter, a separate Chrome profile with
Vulkan enabled worked on the test machine.

```sh
google-chrome --user-data-dir="$(mktemp -d)" --use-angle=vulkan \
    --enable-features=Vulkan http://127.0.0.1:18316/
```

## Check

Run the following with the same lab directory, the server running and a display
available. Set CHROME to the path of a WebGPU-capable Chrome executable.
Pass any needed browser flags after the URL. The check saves PNGs in the
temporary directory, verifies rendered pixels and compares pan, zoom and reset
frames. It also exercises both subplots, reruns, errors, stdout, Stop and a
narrow viewport.

```sh
cp vispy2/examples/browser/check.mjs "$lab/"
(cd "$lab" && CHROME="$(command -v google-chrome)" node check.mjs http://127.0.0.1:18316/)
```

## Execution model and limits

A dedicated worker runs Pyodide, NumPy and Matplotlib 3.10.8 by default.
Use `--matplotlib-wheel` with a trusted 3.11.2 Pyodide wheel to match the
[gallery preview](../../website/README.md). The VisPy2
pyplot canvas compiles the authored figure into a GSP scene. The Datoviz
provider opens a scene-only session. The Python facade calls the C side module
through ctypes in the same WASM memory as Python. Datoviz emits WGSL DRP2
packets. Python copies each span before releasing the artifact, and the worker
transfers buffers to the page for ordered execution by the existing JavaScript
WebGPU runtime. This requires neither shared memory across workers nor a
SharedArrayBuffer. The page never uses a rendered Matplotlib PNG as a fallback.

Each Run gets fresh script globals and pyplot figures. Imports and other
interpreter state can persist. Reload to clear everything. Navigation reuses
the existing scene, with input coalesced before frame emission. The worker
round trip, packet copies and GPU submission still cost time per frame.
Device scale is capped at 2.

This experiment supports a subset of Matplotlib. The small lab displays the first
figure. The website uses the same runtime with figure selection, experimental
3D navigation and separate VisPy2, GSP and raw Datoviz templates. Desktop
windows, picking, animation loops and legends on aligned grids remain outside
the current host. Some gallery sources require
newer Matplotlib features, sample files or other packages. Rendering a frame
does not establish visual parity or interaction support for a whole example.

## Optional startup bytecode

Build normally for the smallest download. To trade extra transfer for faster
imports, run the builder under CPython 3.14.2 with
`--bytecode-profile used.json`. Alternatively, after a normal build, run once
against the fresh directory containing this worker and its packages.

```sh
uv run --no-project --python 3.14.2 vispy2/examples/browser/precompile.py "$lab/site" used.json
```

The profile is a JSON array of absolute Pyodide module paths. To capture one,
run a representative script in the lab and print the following in a second
script in the same worker. Save the resulting array to `used.json`.

```python
import json, sys

print(
    json.dumps(
        sorted(
            {
                p
                for m in list(sys.modules.values())
                if (p := getattr(m, "__file__", None))
                and p.startswith(("/home/pyodide/", "/lib/python3.14/site-packages/"))
                and p.endswith(".py")
            }
        )
    )
)
```

Only matching sources in the standard library, staged bundle and lock-verified
wheels are compiled. The standard library zip keeps each source next to its
checked bytecode so the interpreter can use it during initialization. The builder embeds a compressed cache inside `packages.zip`.
The worker unpacks it into ephemeral memory before importing the backend.
Python checks source hashes on import and can compile changed or missing
cache entries from source. These checks detect stale files, not malicious
code. Use only trusted build inputs. Rebuild from a fresh directory whenever
inputs change. The preview server versions the worker, Python distribution,
application archive and Datoviz library so unchanged downloads can survive a
site rebuild.

The website requests the smaller dependency set for its bundled native scenes.
The first Matplotlib example or edited script loads the plotting dependencies
in the existing worker. Normal runs use the full package set by default.
Editing may start an empty interpreter ahead of Run. An unused interpreter
expires after one minute. This never evaluates the draft, and pages never
share a running interpreter.
