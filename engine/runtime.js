const assetIntegrity = {"packages.zip":"sha256-nKjgVWYjbepYzUNXG0LVQkezl4DJMLylCTEWXU38e2A=","libdatoviz.so":"sha256-FuymCzdBeUmJ1ci41t6QGuQsheIPp78A0VJraPlMst8="};
async function loadAsset(url, integrity) {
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
import { orbitParticles } from './motion.js';
import { acquireWebGPU } from './drp2/context.js';
import { Drp2WebGpuRuntime } from './drp2/webgpu.js';

// A spare belongs to this page only. It has never received any user code.
let spare, expiry;
// The runner has an opaque origin. All traffic stays on a per-worker port.
function createWorker() {
  const frame = document.createElement('iframe');
  frame.hidden = true;
  frame.setAttribute('sandbox', 'allow-scripts');
  frame.title = 'Isolated Python runtime';
  const channel = new MessageChannel();
  const assets = new MessageChannel();
  let first = true;
  Promise.all(Object.entries(assetIntegrity).map(async ([name, integrity]) =>
    [name, await loadAsset(new URL(name, import.meta.url), integrity)]
  )).then(entries => {
    assets.port1.postMessage(Object.fromEntries(entries), entries.map(([, bytes]) => bytes));
  }, () => assets.port1.postMessage(null)).finally(() => assets.port1.close());
  function failed(e) {
    if (e.source === frame.contentWindow && e.data === 'python-start-failed') {
      api.onerror?.({message:'Isolated Python worker failed'});
    }
  }
  window.addEventListener('message',failed);
  const api = {
    postMessage(data) {
      if (!first) return channel.port1.postMessage(data);
      first = false;
      channel.port1.postMessage({ ...data, assets: assets.port2 }, [assets.port2]);
    },
    terminate() {
      window.removeEventListener('message',failed);
      channel.port1.close();
      assets.port1.close();
      frame.remove();
      clearTimeout(timer);
    },
  };
  channel.port1.onmessage = event => {
    if (event.data?.ready) { clearTimeout(timer); return; }
    api.onmessage?.(event);
  };
  const timer = setTimeout(() => api.onerror?.({message:'Python runtime failed to start'}), 30000);
  frame.onload = () => {
    frame.contentWindow.postMessage('start', '*', [channel.port2]);
    frame.onload = null;
  };
  frame.src = new URL('./isolated.html',import.meta.url);
  document.body.appendChild(frame);
  return api;
}
function discardSpare() {
  clearTimeout(expiry);
  spare?.terminate();
  spare = null;
}
export function preparePython() {
  if (spare || document.hidden || !navigator.gpu || navigator.connection?.saveData) return;
  try {
    spare = createWorker();
    spare.onerror = discardSpare;
    spare.onmessage = ({ data }) => { if (data.error) discardSpare(); };
    spare.postMessage({ kind: 'prepare' });
    expiry = setTimeout(discardSpare, 60000);
  } catch {
    // Surface worker creation failures only on an explicit Run.
    discardSpare();
  }
}
function takeWorker() {
  const worker = spare ?? createWorker();
  clearTimeout(expiry);
  spare = null;
  return worker;
}

// One outstanding request. Coalesce input *before* emission, since DRP2 updates
// depend on the preceding packet set having been executed in order.
export function start({ canvas, onStatus, onOutput, onBusy, onFrame = () => {} }) {
  let worker, gpu, runtime, drag;
  const pending = [];
  let active = false;
  let busy = false;
  let scale = 1;
  let started;
  let motion, animation, drawing, update;
  let playing = false, capturing = false, elapsed = 0, last;
  function clearMotion() {
    cancelAnimationFrame(animation);
    update?.resolve();
    motion?.destroy();
    motion = animation = drawing = update = last = null;
    playing = capturing = false;
    elapsed = 0;
  }
  function schedule() {
    if (animation == null && !capturing && (update || playing))
      animation = requestAnimationFrame(tick);
  }
  function play(value) {
    playing = Boolean(value && motion);
    last = null;
    schedule();
  }
  // busy tracks the Python round trip. Only an in-flight GPU operation
  // excludes animation. A packet set already draws the frame, so advance
  // particles before submitting it instead of drawing a second time.
  function tick(now) {
    animation = null;
    if (capturing || !active) return;
    if (drawing) return schedule();
    const camera = update;
    update = null;
    const owner = runtime;
    if (!camera && !playing) return;
    if (!camera && !canvas.isConnected) {
      // The editor can temporarily move the canvas between containers.
      last = null;
      return schedule();
    }
    try {
      if (playing) {
        // Match Datoviz's 100 ms real-time cap after interruption.
        if (last != null) elapsed += Math.min(0.1, Math.max(0, now - last) / 1000);
        last = now;
        motion.step(elapsed);
      }
      if (camera) motion.setLightScale(camera.lightScale);
      const frame = camera
        ? owner.executePacketSet(camera.packets, { reset: false })
        : owner.renderFrame();
      drawing = frame.then(
        () => camera?.resolve(),
        error => { if (camera) camera.reject(error); else if (runtime === owner) fail(error); }
      ).finally(() => { if (runtime === owner) drawing = null; });
      schedule();
    } catch (error) {
      if (camera) camera.reject(error);
      else fail(error);
    }
  }

  function stop(message = 'Stopped') {
    worker?.terminate();
    worker = null;
    active = busy = false;
    pending.length = 0;
    drag = null;
    clearMotion();
    runtime?.destroy();
    runtime = null;
    gpu?.context.unconfigure();
    gpu?.device.destroy();
    gpu = null;
    onBusy(false);
    onStatus(message);
  }

  function fail(error) {
    onOutput(String(error), true);
    stop('Failed · see output');
  }

  async function receive(owner, data) {
    if (owner !== worker) return;
    if (data.status) return onStatus(data.status);
    if ('text' in data) return onOutput(data.text, data.isError);
    if (data.recoverable) {
      // A regular Python exception during authoring needs no new interpreter.
      gpu.context.unconfigure();
      busy = false;
      onBusy(false);
      onOutput(data.error, true);
      onStatus('Failed · see output');
      return;
    }
    if (data.error) return fail(data.error);
    try {
      const { width, height, packets } = data.frame;
      const reset = !runtime;
      if (reset) {
        const { device, context, format, capabilities } = gpu;
        canvas.width = width;
        canvas.height = height;
        canvas.style.setProperty('--aspect', String(width / height));
        context.configure({ device, format, alphaMode: 'opaque' });
        runtime = new Drp2WebGpuRuntime(device, context, format, {
          softHighlights: data.frame.softHighlights === true,
          canvas, capabilities, browserPresentFormat: 'rgba16float', transparentOutput: false,
        });
      }
      const submitted = performance.now();
      if (motion && !reset) {
        // One request is outstanding until the corresponding frame completes.
        await new Promise((resolve, reject) => {
          update = { packets, lightScale: data.frame.lightScale ?? 1, resolve, reject };
          schedule();
        });
      } else {
        await runtime.executePacketSet(packets, { reset });
      }
      if (owner !== worker) return;
      if (reset && data.frame.motion) {
        motion = orbitParticles(gpu.device, runtime, data.frame.motion);
        if (motion.setLightScale(data.frame.lightScale ?? 1)) await runtime.renderFrame();
        if (owner !== worker) return;
        play(!matchMedia('(prefers-reduced-motion: reduce)').matches);
      }
      active = true;
      busy = false;
      onStatus(`WebGPU · ${width} × ${height} · frame ${packets.frame_index}`);
      const now = performance.now();
      onFrame({ width, height, animated: !!motion, playing, index: data.index, count: data.count, kind: data.kind,
        total: now - started, gpu: now - submitted, ...data.metrics });
      if (pending.length) send({ kind: 'input', events: pending.splice(0) });
      else onBusy(false);
    } catch (error) {
      if (worker === owner) fail(error);
    }
  }

  function input(action) {
    if (!active) return;
    if (!busy && !capturing) return send({ kind: 'input', events: [action] });
    const last = pending.at(-1);
    // Keep press/release boundaries and the latest absolute pointer position.
    if (action.kind === 'move' && last?.kind === 'move') pending.pop();
    if (action.kind === 'zoom' && last?.kind === 'zoom') {
      action.steps += last.steps;
      pending.pop();
    }
    pending.push(action);
  }

  function send(action) {
    started = performance.now();
    busy = true;
    onBusy(true);
    worker.postMessage({ ...action, scale, capabilities: JSON.stringify(gpu.capabilities) });
  }

  async function run(source, { mode = 'matplotlib', index = 0, nativeOnly = false } = {}) {
    if (busy || capturing) return;
    busy = true;
    onBusy(true);
    active = false;
    drag = null;
    const previous = runtime;
    if (drawing) await drawing;
    if (runtime !== previous) return;
    clearMotion();
    runtime?.destroy();
    runtime = null;
    onStatus('Starting WebGPU…');
    try {
      worker ??= takeWorker();
    } catch (error) {
      return fail(error);
    }
    const owner = worker;
    owner.onmessage = event => receive(owner, event.data);
    owner.onerror = event => { if (owner === worker) fail(event.message || 'Worker failed'); };
    try {
      if (!gpu) {
        const acquired = await acquireWebGPU(canvas);
        if (owner !== worker) return acquired.device.destroy();
        gpu = acquired;
        gpu.device.lost.then(info => {
          if (owner === worker) fail('WebGPU connection lost. Try running again. ' + info.message);
        });
        gpu.device.addEventListener('uncapturederror', event => {
          if (owner === worker) fail(event.error.message);
        });
      }
      scale = Math.min(2, window.devicePixelRatio || 1);
      send({ kind: 'run', source, mode, index, nativeOnly });
    } catch (error) {
      if (owner === worker) fail(gpu ? error : 'WebGPU could not start. Try again or use the desktop version. ' + error);
    }
  }

  function point(event) {
    const rect = canvas.getBoundingClientRect();
    return { x: (event.clientX - rect.left) / rect.width, y: (event.clientY - rect.top) / rect.height };
  }
  // Some browser gestures consume the secondary button. Shift-drag is equivalent.
  canvas.addEventListener('contextmenu', event => {
    if (!active) return;
    event.preventDefault();
    event.stopPropagation();
  });
  canvas.addEventListener('pointerdown', event => {
    if (!active || !event.isPrimary || ![0, 2].includes(event.button)) return;
    const right = event.button === 2 || event.shiftKey;
    if (right) {
      event.preventDefault();
      event.stopPropagation();
    }
    canvas.setPointerCapture(event.pointerId);
    drag = { position: point(event), right, id: event.pointerId };
    input({ kind: 'press', right, ...drag.position });
  });
  function move(event) {
    if (!drag || drag.id !== event.pointerId || !canvas.hasPointerCapture(event.pointerId)) return;
    const position = point(event);
    if (position.x === drag.position.x && position.y === drag.position.y) return;
    drag.position = position;
    input({ kind: 'move', right: drag.right, ...position });
  }
  canvas.addEventListener('pointermove', move);
  canvas.addEventListener('pointerup', move);
  canvas.addEventListener('lostpointercapture', event => {
    if (!drag || drag.id !== event.pointerId) return;
    input({ kind: 'release', right: drag.right, ...drag.position });
    drag = null;
  });
  canvas.addEventListener('dblclick', event => {
    if (!active || event.button !== 0) return;
    event.preventDefault();
    input({ kind: 'reset' });
  });
  canvas.addEventListener('wheel', event => {
    if (!active) return;
    event.preventDefault();
    const delta = event.deltaY * (event.deltaMode ? 30 : 1);
    input({ kind: 'zoom', ...point(event), steps: -delta / 100 });
  }, { passive: false });
  onStatus('Ready · run to load Python');
  async function select(index) {
    if (busy || capturing || !worker) return;
    busy = true;
    active = false;
    const previous = runtime;
    if (drawing) await drawing;
    if (runtime !== previous) return;
    drag = null;
    clearMotion();
    runtime?.destroy();
    runtime = null;
    send({ kind: 'select', index });
  }

  return { run, stop, select, play,
    async capture() {
      if (!active || busy || capturing) throw Error('Wait for a complete frame');
      const owner = runtime;
      capturing = true;
      let imageData;
      try {
        if (drawing) await drawing;
        if (owner !== runtime) throw Error('Scene closed');
        imageData = await owner.captureRgba();
        if (owner !== runtime) throw Error('Scene closed');
      } finally {
        if (owner === runtime) {
          capturing = false;
          last = null;
          schedule();
          if (pending.length) send({ kind: 'input', events: pending.splice(0) });
        }
      }
      const { width, height, data } = imageData ?? {};
      if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height) ||
          width <= 0 || height <= 0 || data?.length !== width * height * 4)
        throw Error('Invalid capture dimensions or buffer length');
      // The presentation target is opaque. Even a black scene has nonzero alpha.
      let pixel = 3;
      while (pixel < data.length && !data[pixel]) pixel += 4;
      if (pixel >= data.length) throw Error('Empty GPU readback');
      const image = new OffscreenCanvas(width, height);
      image.getContext('2d', { willReadFrequently: true }).putImageData(new ImageData(new Uint8ClampedArray(data), width, height), 0, 0);
      return image.convertToBlob({ type: 'image/png' });
    },
    resetView() { input({ kind: 'reset' }); } };
}
