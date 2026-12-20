const assetIntegrity = {"packages.zip":"sha256-nKjgVWYjbepYzUNXG0LVQkezl4DJMLylCTEWXU38e2A=","libdatoviz.so":"sha256-FuymCzdBeUmJ1ci41t6QGuQsheIPp78A0VJraPlMst8="};
import { loadPyodide } from './pyodide/pyodide.mjs';

async function binary(name, assets) {
  if (assets) {
    const bytes = (await assets)?.[name];
    if (!(bytes instanceof ArrayBuffer)) throw Error('Could not verify or load ' + name);
    return new Uint8Array(bytes);
  }
  const response = await fetch(new URL(name, import.meta.url), {
    credentials: 'omit', redirect: 'error', integrity: assetIntegrity[name],
  });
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

const base = ['numpy', 'platformdirs', 'requests'];
async function boot(nativeOnly, channel) {
  const assets = channel && new Promise(resolve => {
    channel.onmessage = ({ data }) => { channel.close(); resolve(data); };
    channel.onmessageerror = () => { channel.close(); resolve(null); };
  });
  postMessage({ status: 'Loading Python…' });
  // Pyodide can fetch the wheels while it initializes the interpreter.
  async function python() {
    const packages = nativeOnly ? base : [...base, 'matplotlib'];
    const py = await loadPyodide({ indexURL:new URL('./pyodide/',import.meta.url).href,
      packages,
      stdout: text => output(text),
      stderr: text => output(text, true),
    });
    postMessage({ status: nativeOnly ? 'Loading NumPy…' : 'Loading NumPy and Matplotlib…' });
    await py.loadPackage(packages, { messageCallback() {} });
    return py;
  }
  const [packages, library, py] = await Promise.all([
    binary('packages.zip', assets), binary('libdatoviz.so', assets),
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
  const backend = py.pyimport('lab_backend');
  if (!nativeOnly) py.pyimport('lab_pyplot').destroy();
  return { py, backend, nativeOnly };
}

let initialization, count, index;
let port;
function postMessage(...args) { port.postMessage(...args); }
export function connect(channel) {
  port=channel;
  port.onmessage=handle;
  port.postMessage({ready:true});
};
const handle = async ({ data }) => {
  try {
    if (data.kind === 'run') remaining = 64000;
    const session = await (initialization ??= boot(data.nativeOnly, data.assets));
    const { py, backend } = session;
    if (data.kind === 'run' && session.nativeOnly && !data.nativeOnly) {
      postMessage({ status: 'Loading NumPy and Matplotlib…' });
      await py.loadPackage('matplotlib', { messageCallback() {} });
      // GSP 1.0.0a1 can cache a missing serif face during a native-only run.
      // Matplotlib has just installed DejaVu Serif in this same interpreter.
      py.runPython(`
def _refresh_font_lookup():
    import sys
    roles = sys.modules.get("gsp_datoviz._font_roles")
    clear = getattr(getattr(roles, "serif_path", None), "cache_clear", None)
    if clear is not None:
        clear()
_refresh_font_lookup()
del _refresh_font_lookup
`);
      session.nativeOnly = false;
    }
    if (data.kind === 'prepare') return;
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
