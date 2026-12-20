// Finalize a staged, isolated Pages engine after all package and bytecode changes.
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

// This function runs in the parent page. Its arguments come from the build,
// never from the interpreter. The opaque worker has no URL request interface.
export async function loadAsset(url, integrity) {
  url.searchParams.set('integrity', integrity);
  let cache;
  try {
    cache = await caches.open('vispy2-engine-v1');
    const hit = await cache.match(url);
    if (hit) {
      const bytes = await hit.arrayBuffer();
      const digest = await crypto.subtle.digest('SHA-256', bytes);
      if ('sha256-' + btoa(String.fromCharCode(...new Uint8Array(digest))) === integrity) {
        return bytes;
      }
    }
  } catch {
    // Storage can be disabled or evicted. Fetch still enforces integrity.
  }
  const response = await fetch(url, { credentials: 'omit', redirect: 'error', integrity });
  if (!response.ok) throw Error(`HTTP ${response.status}`);
  const bytes = await response.arrayBuffer();
  if (cache) {
    try {
      await cache.put(url, new Response(bytes));
      // Leave other engines and unrelated origin storage alone.
      for (const key of await cache.keys(url, { ignoreSearch: true })) {
        if (key.url !== url.href) await cache.delete(key);
      }
    } catch {
      // Quota errors must not prevent use of the verified response.
    }
  }
  return bytes;
}

function replaceOnce(source, marker, replacement) {
  const parts = source.split(marker);
  if (parts.length !== 2) throw Error(`Unexpected isolated engine or already finalized: ${marker}`);
  return parts[0] + replacement + parts[1];
}

export async function finalize(engine) {
  const read = name => readFile(join(engine, name), 'utf8');
  let runtime = await read('runtime.js');
  let worker = await read('worker.js');
  if (!runtime.includes("frame.setAttribute('sandbox', 'allow-scripts')") ||
      !worker.includes('export function connect(channel)')) {
    throw Error('Expected the isolated website engine');
  }
  const hashes = {};
  for (const name of ['packages.zip', 'libdatoviz.so']) {
    const bytes = await readFile(join(engine, name));
    hashes[name] = 'sha256-' + createHash('sha256').update(bytes).digest('base64');
  }
  const manifest = 'const assetIntegrity = ' + JSON.stringify(hashes) + ';\n';
  runtime = manifest + loadAsset.toString() + '\n' + replaceOnce(runtime,
    '  const channel = new MessageChannel();', `  const channel = new MessageChannel();
  const assets = new MessageChannel();
  let first = true;
  Promise.all(Object.entries(assetIntegrity).map(async ([name, integrity]) =>
    [name, await loadAsset(new URL(name, import.meta.url), integrity)]
  )).then(entries => {
    assets.port1.postMessage(Object.fromEntries(entries), entries.map(([, bytes]) => bytes));
  }, () => assets.port1.postMessage(null)).finally(() => assets.port1.close());`);
  runtime = replaceOnce(runtime, 'postMessage: (data) => channel.port1.postMessage(data),',
    `postMessage(data) {
      if (!first) return channel.port1.postMessage(data);
      first = false;
      channel.port1.postMessage({ ...data, assets: assets.port2 }, [assets.port2]);
    },`);
  runtime = replaceOnce(runtime, 'channel.port1.close();', 'channel.port1.close();\n      assets.port1.close();');

  // Attach a one-way port to the first command so Pyodide starts concurrently.
  // An older parent sends no port. Keep its direct fetch integrity-checked too.
  worker = manifest + replaceOnce(worker, 'async function binary(name) {\n  const response = await fetch(new URL(name,import.meta.url));',
    `async function binary(name, assets) {
  if (assets) {
    const bytes = (await assets)?.[name];
    if (!(bytes instanceof ArrayBuffer)) throw Error('Could not verify or load ' + name);
    return new Uint8Array(bytes);
  }
  const response = await fetch(new URL(name, import.meta.url), {
    credentials: 'omit', redirect: 'error', integrity: assetIntegrity[name],
  });`);
  worker = replaceOnce(worker, 'async function boot(nativeOnly) {', `async function boot(nativeOnly, channel) {
  const assets = channel && new Promise(resolve => {
    channel.onmessage = ({ data }) => { channel.close(); resolve(data); };
    channel.onmessageerror = () => { channel.close(); resolve(null); };
  });`);
  worker = replaceOnce(worker, "binary('packages.zip'), binary('libdatoviz.so')",
    "binary('packages.zip', assets), binary('libdatoviz.so', assets)");
  worker = replaceOnce(worker, 'boot(data.nativeOnly)', 'boot(data.nativeOnly, data.assets)');
  await writeFile(join(engine, 'runtime.js'), runtime);
  await writeFile(join(engine, 'worker.js'), worker);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length !== 3) throw Error('Usage: node cache-runtime.mjs ENGINE_DIRECTORY');
  await finalize(resolve(process.argv[2]));
}
