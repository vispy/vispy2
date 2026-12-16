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
  postMessage({ status: 'Loading Python and Matplotlib…' });
  const py = await loadPyodide({
    stdout: text => output(text),
    stderr: text => output(text, true),
  });
  const [packages, library] = await Promise.all([
    binary('packages.zip'), binary('libdatoviz.so'),
    py.loadPackage(['numpy', 'matplotlib', 'platformdirs', 'requests'], { messageCallback() {} }),
  ]);
  py.FS.writeFile('/libdatoviz.so', library);
  py.unpackArchive(packages, 'zip');
  return py.pyimport('lab_backend');
}

let backend;
self.onmessage = async ({ data }) => {
  try {
    if (data.kind === 'run') remaining = 64000;
    backend ??= await boot();
    if (data.kind === 'run') {
      postMessage({ status: 'Running Python…' });
      try {
        backend.execute(data.source);
      } catch (error) {
        postMessage({ error: String(error), recoverable: error.name === 'PythonError' });
        return;
      }
    } else {
      for (const event of data.events) backend.navigate(JSON.stringify(event));
    }
    const result = backend.frame(data.capabilities, data.scale);
    try {
      const frame = result.toJs({ dict_converter: Object.fromEntries, create_pyproxies: false });
      const transfers = [];
      for (const key of ['setup', 'update', 'frame']) {
        for (const field of ['packet', 'arena']) {
          const span = frame.packets[key];
          span[field] = new Uint8Array(span[field]);
          transfers.push(span[field].buffer);
        }
      }
      postMessage({ frame }, transfers);
    } finally {
      result.destroy();
    }
  } catch (error) {
    postMessage({ error: String(error) });
  }
};
