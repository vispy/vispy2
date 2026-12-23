# VisPy2 website preview

The site is a static build. Search, filters, saved examples, reference images
and the comparison slider work without Python. The independent WebGL cover
has a static canvas fallback. **Live** runs the original source for the selected
figure. **Edit code** opens a browser-local draft. Only run code you trust.
Never host this on an origin with user credentials or other sensitive data.
Python running in a worker still has access to browser APIs.

For a gallery-only host, enforce `worker-src 'none'` with an additional
Content Security Policy and block the engine entry points at the server.
Set `X-VisPy2-Mode: preview` on all JSON responses to hide interactive controls
and leave the source editor available. The header only changes the UI.
Keep the normal CSP, asset allowlist and access checks on every route.

## Assemble a local preview

Start in the directory containing the VisPy2, GSP and Datoviz checkouts.
Use the [browser lab prerequisites](../examples/browser/README.md), Node 22,
Python with Pillow and the audited gallery candidate directory. The candidate
must contain the render manifest and still have access to the corpus it names.
Neither the corpus nor the generated site belongs in Git.

Use a trusted Pyodide Matplotlib 3.11.2 wheel matching Python 3.14 and
pyemscripten 2026.0. To build it, unpack the upstream Matplotlib 3.11.2 sdist
(SHA-256 `cec596316640f2b394b8f0daa0ea61a8eae82d017b620b9f202befb972a59ea4`),
activate the matching Emscripten 5.0.3 SDK and run in the unpacked source tree
with a fresh Python 3.14 virtual environment.

```sh
uv pip install pyodide-build==0.39.4 pip
pyodide xbuildenv install 314.0.8
pyodide build --exports pyinit -Ccompile-args=-j6
```

Set `MPL_WHEEL` to the absolute wheel path under `dist/` and `CANDIDATE`
to the absolute candidate path. Return to the parent of the three checkouts
with the lab tools activated.

```sh
out=$(mktemp -d)
site=$out/site
npm install --prefix "$out" --ignore-scripts pyodide@314.0.8 playwright-core@1.66.0
python datoviz/tools/build_pyodide.py "$out/build"
python vispy2/examples/browser/build.py --datoviz datoviz --gsp gsp \
  --library "$out/build/libdatoviz.so" --pyodide "$out/node_modules/pyodide" \
  --matplotlib-wheel "$MPL_WHEEL" --out "$site/engine"
(cd gsp && just docs-build-check)
cd vispy2/website
npm ci --ignore-scripts
node build.mjs "$site" ../../gsp/site
python examples.py "$site"
python catalog.py "$CANDIDATE" "$site"
python helpers.py "$CANDIDATE" "$site"
printf '%s' '{"live":[],"reasons":{}}' > "$site/live.json"
python serve.py "$site" &
preview=$!
```

The preview serves only named build assets on loopback. Keep the output
directory separate from the results directory. The server reads its allowed
paths at startup, so restart it after changing package names or the catalog.
Rebuild the UI with `node build.mjs "$site"`. Open
[the preview](http://127.0.0.1:18320/) after qualifying the plots.

## Check the live set

Run on a display with a hardware WebGPU adapter. On Linux, add
`--use-angle=vulkan --enable-features=Vulkan` to the Node commands if needed.
Use a fresh results directory and the same build throughout. The scripts use
the local preview on port 18320. Stop any previous preview before starting.

```sh
export CHROME="$(command -v google-chrome)"
cp bake.mjs first.mjs qualify.mjs capture-lessons.mjs check.mjs bench.cjs "$out/"
node "$out/bake.mjs" "$site"
kill "$preview"
wait "$preview" || true
python serve.py "$site" &
preview=$!
node "$out/capture-lessons.mjs" "$out/guide" http://127.0.0.1:18320/
cp -r "$out/guide/lessons" "$site/"
node "$out/qualify.mjs" "$site" "$out/results"
python qualify_results.py "$out/results" "$site"
# Qualify the native gallery below before running the interaction checks.
node "$out/qualify.mjs" "$site" "$out/native" --native
cp "$out/native/native.json" "$site/"
cp "$out/native/samples/"*.webp "$site/samples/"
node "$out/qualify.mjs" "$site" "$out/light" --light
cp "$out/light/"{native.json,first-light.webp} "$site/"
cp "$out/light/samples/"*.webp "$site/samples/"
python native_thumbnails.py "$site"
node "$out/check.mjs"
node "$out/bench.cjs" > "$out/benchmark.jsonl"
kill "$preview"
```

The homepage shows a static poster until the first run. Rebuild the poster
after changing the example. The check edits and reruns the plot with the
same Python worker. Set `CHECK_FPS=1` to check the two homepage charts and three detailed
charts after generating the performance files.

The inventory counts **figures**, including unavailable entries from the
pinned plotting subset. The catalog checks source and screenshot hashes.
The scan tries each desktop-supported target and three native templates. It
runs the original Python, selects the requested output and checks for visible
variation in a readback from the GPU. It does not evaluate visual parity,
correct axis limits, interactivity or cross-browser support. Keep the JSONL
diagnostics private. Only IDs, fixed explanations and native preview images
are copied to the site. Requalify after changing the runtime or inputs.

The interaction check exercises favorites, compare, 3D orbit, PNG export,
fullscreen, all templates, output selection, edits, errors, stopping, recovery
and narrow layouts. Benchmark times are individual worker-to-frame intervals,
including checked GPU execution. They exclude page navigation and initial
device acquisition. Heap capacity is distinct from live allocations.

## Reusing the playground

The [shared runtime](../examples/browser/runtime.js) owns one canvas, worker
and GPU device. Pass source, mode and a zero-based output index to `run`.
Use `select` for another output, `capture` for a PNG, and `stop` to release
the session. The [templates](../examples/browser/templates.json) show the
VisPy2, GSP and Datoviz conventions. A different site can use the engine
directory without the gallery UI. Keep its worker, Pyodide assets, Python
packages, C module and DRP2 scripts together on a dedicated origin.

This build is for local evaluation. Distribution requires a separate review
of runtime and gallery licenses, hosting isolation, package provenance,
caching, browser support and accessibility.

## Native gallery and API index

The build above indexes the standalone scripts under `examples/native` before
the server starts. The server uses this inventory to allow only named previews.
The native qualification step runs each script without the final desktop window
call and reads back WebGPU pixels. Keep the results directory private.

Run `node test_arcball.mjs` to check the header camera controls.

Rebuild when the examples or renderer change. Verify the count and review each
image before using the gallery. The header illustration runs separately in
WebGL. Its title links to a native snapshot of the same mathematical knot.
The native example supports Datoviz camera interaction and has static particles.

## Performance page

Generate the site input from the [desktop suite](../benchmarks/README.md).
Use the same machine, environment and settings for all input documents. Select
`window-authored window-resident` for the scenarios. Include a million-point
scatter case for the homepage. Each workload and size must occur once.
The export creates a summary and a source archive for the download link.

```sh
(cd .. && python -m website.performance "$site" "$out/scatter/results.json" "$out/other/results.json" --fps "$out/fps/results.json")
```

A document with outstanding checks fails by default. For local visual review
only, `--draft` allows the image-review flag and labels the result. It cannot
override failed runs, missing frame counts or insufficient repetitions.
Generate the FPS file with the desktop throughput runner. Without it, the homepage omits the FPS charts.

## Landing page playback

The homepage uses only `first.webp` from the bake step. The compressed
packet sets remain available for export experiments. **Go live** loads
Python on demand. **Exit live** restores the poster and keeps the worker
and WebGPU device ready. Cancelling a run or leaving the page releases both.
The editor runs the same setup lines it copies for the desktop. The browser
host keeps its own session and applies rendering options to each new script.
The scatter example uses `zoom_scale=0.5`. Omit it for fixed-size points.

### Measure browser startup

Use a fresh build of the site. For the optimized variant, pass
`--bytecode-profile used.json` to the browser builder under the exact CPython
version pinned in [the bytecode instructions](../examples/browser/README.md).
Start the local server with `--cache-engine`.

```sh
PORT=18320 CHROME=/path/to/chrome TRIALS=3 node bench-startup.mjs \
  --use-angle=vulkan --enable-features=Vulkan > startup.jsonl
```

The benchmark opens a temporary Chrome profile for each workload and trial.
It times Run through WebGPU completion, then repeats the plot in the same
worker and a second tab. Browser launch and page load are excluded. Bytes
come from worker Resource Timing entries and exclude the page and worker
entry script. Compare matching browser, GPU, site and network configurations.
The native workload uses the bundled line example. The other workload uses
Matplotlib in the playground. Prewarming never runs user code.

### Cache the isolated Pages engine across tabs

For an isolated site staged with the Pages iframe, bridge and worker,
finalize the engine once after packaging and bytecode compilation.

```sh
node cache-runtime.mjs "$site/engine"
node --test ../tests/test_website_runtime_cache.mjs
```

The finalizer requires the unfinalized isolated scripts. It rejects the
local preview's direct worker. Keep the originals for rebuilds and stage
both generated scripts together. The parent pins SHA-256 digests of
`packages.zip` and `libdatoviz.so`, checks Cache Storage hits and uses Fetch
integrity on misses. A failed storage operation still allows startup. A
failed download or integrity check stops startup. The opaque interpreter
receives only those two buffers over a dedicated port.

To measure these downloads include parent requests in the server or browser
network log. Open the same live plot in two tabs sharing a fresh profile.
The second tab should make no request for either asset when storage works.
Pyodide and its wheels still load in the worker.

## Zoom comparison

The website includes a silent, five-second desktop recording (`atlas-zoom.mp4`)
and its opening frame (`atlas-zoom.webp`). The underlying data are from the
[Allen Brain Cell Atlas](https://alleninstitute.github.io/abc_atlas_access/descriptions/WMB-neighborhoods.html),
Allen Institute, [Yao et al. (2023)](https://doi.org/10.1038/s41586-023-06812-z).
The data and these adapted visuals are subject to
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).
Keep the attribution with the comparison when redistributing it.

Both panels use the same 100,000-cell sample of published mouse brain UMAP
coordinates (NumPy default_rng seed 42, without replacement) and adapted
cell-class colors. The captures use the same time-based camera path in separate
Linux Xvfb runs. We applied matching crops, joined the panels and resized the
result without changing playback speed. During the middle 4.5 seconds we
counted 16 and 255 visible updates, excluding the initial reference sample.
This recording is independent of the million-point benchmark.
