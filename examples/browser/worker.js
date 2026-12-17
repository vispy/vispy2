import { loadPyodide } from './pyodide/pyodide.mjs';

async function binary(name) {
  const response = await fetch(name);
  if (!response.ok) throw Error(`Could not load ${name} (HTTP ${response.status})`);
  return new Uint8Array(await response.arrayBuffer());
}

let remaining = 0;
function output(text, isError = false) {
  // A runaway print loop must leave the page responsive enough to stop it.
  if (remaining <= 0) return;
  postMessage({ text: text.slice(0, remaining), isError });
  remaining -= text.length + 64;
  if (remaining <= 0) postMessage({ text: 'Output truncated.', isError: true });
}

async function boot() {
  postMessage({ status: 'Loading Python…' });
  // Start loading wheels as soon as Python is ready, even on a slow library download.
  async function python() {
    const py = await loadPyodide({
      stdout: text => output(text),
      stderr: text => output(text, true),
    });
    postMessage({ status: 'Loading NumPy and Matplotlib…' });
    await py.loadPackage(['numpy', 'matplotlib', 'platformdirs', 'requests'], { messageCallback() {} });
    return py;
  }
  const [packages, library, py] = await Promise.all([
    binary('packages.zip'), binary('libdatoviz.so'),
    python(),
  ]);
  postMessage({ status: 'Preparing Datoviz…' });
  py.FS.writeFile('/libdatoviz.so', library);
  py.unpackArchive(packages, 'zip');
  if (py.FS.analyzePath('startup-bytecode.zip').exists) {
    py.runPython(`
import zipfile
with zipfile.ZipFile('startup-bytecode.zip') as cache:
    cache.extractall('/')
`);
    py.FS.unlink('startup-bytecode.zip');
  }
  py.runPython("import os; os.environ['GSP_DATOVIZ_ENABLE_EXPERIMENTAL_VIEW3D_NAV'] = '1'");
  return py.pyimport('lab_backend');
}

let backend, count, index;
self.onmessage = async ({ data }) => {
  try {
    if (data.kind === 'run') remaining = 64000;
    backend ??= await boot();
    const begin = performance.now();
    if (data.kind !== 'input') {
      postMessage({ status: 'Running Python…' });
      try {
        index = data.index;
        if (data.kind === 'run') count = backend.execute(data.source, data.mode, index);
        else backend.select(index);
      } catch (error) {
        postMessage({ error: String(error), recoverable: error.name === 'PythonError' });
        return;
      }
    } else {
      for (const event of data.events) backend.navigate(JSON.stringify(event));
    }
    if (data.kind !== 'input') postMessage({ status: 'Rendering the plot…' });
    const ready = performance.now();
    const result = backend.frame(data.capabilities, data.scale);
    try {
      const frame = result.toJs({ dict_converter: Object.fromEntries, create_pyproxies: false });
      const transfers = [];
      for (const key of ['setup', 'update', 'frame']) {
        for (const field of ['packet', 'arena']) {
          const span = frame.packets[key];
          // Pyodide normally returns standalone, owned typed arrays for bytes.
          // Copy only borrowed views, shared buffers or aliased spans.
          const src = span[field];
          if (!(src instanceof Uint8Array) || src.byteOffset || src.byteLength !== src.buffer.byteLength ||
              !(src.buffer instanceof ArrayBuffer) || transfers.includes(src.buffer)) {
            span[field] = new Uint8Array(src);
          }
          transfers.push(span[field].buffer);
        }
      }
      if (frame.motion) {
        // Detach only our own buffers, never the interpreter's heap.
        frame.motion.axes = new Uint8Array(frame.motion.axes);
        transfers.push(frame.motion.axes.buffer);
      }
      const metrics = { python: ready - begin, encode: performance.now() - ready,
        bytes: transfers.reduce((sum, buffer) => sum + buffer.byteLength, 0) };
      postMessage({ frame, count, index, kind: data.kind, metrics }, transfers);
    } finally {
      result.destroy();
    }
  } catch (error) {
    postMessage({ error: String(error) });
  }
};
