import { acquireWebGPU } from './drp2/context.js';
import { Drp2WebGpuRuntime } from './drp2/webgpu.js';

// One outstanding request. Coalesce input *before* emission, since DRP2 updates
// depend on the preceding packet set having been executed in order.
export function start({ canvas, onStatus, onOutput, onBusy }) {
  let worker, gpu, runtime, drag;
  const pending = [];
  let active = false;
  let busy = false;
  let scale = 1;

  function stop(message = 'Stopped') {
    worker?.terminate();
    worker = null;
    active = busy = false;
    pending.length = 0;
    drag = null;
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
          canvas, capabilities, browserPresentFormat: 'rgba16float', transparentOutput: false,
        });
      }
      await runtime.executePacketSet(packets, { reset });
      if (owner !== worker) return;
      active = true;
      busy = false;
      onStatus(`WebGPU · ${width} × ${height} · frame ${packets.frame_index}`);
      if (pending.length) send({ kind: 'input', events: pending.splice(0) });
      else onBusy(false);
    } catch (error) {
      if (worker === owner) fail(error);
    }
  }

  function input(action) {
    if (!active) return;
    if (!busy) return send({ kind: 'input', events: [action] });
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
    busy = true;
    onBusy(true);
    worker.postMessage({ ...action, scale, capabilities: JSON.stringify(gpu.capabilities) });
  }

  async function run(source) {
    if (busy) return;
    busy = true;
    onBusy(true);
    active = false;
    drag = null;
    runtime?.destroy();
    runtime = null;
    onStatus('Starting WebGPU…');
    try {
      worker ??= new Worker('./worker.js', { type: 'module' });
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
          if (owner === worker) fail(info.message || 'WebGPU device lost');
        });
        gpu.device.addEventListener('uncapturederror', event => {
          if (owner === worker) fail(event.error.message);
        });
      }
      scale = Math.min(2, window.devicePixelRatio || 1);
      send({ kind: 'run', source });
    } catch (error) {
      if (owner === worker) fail(error);
    }
  }

  function point(event) {
    const rect = canvas.getBoundingClientRect();
    return { x: (event.clientX - rect.left) / rect.width, y: (event.clientY - rect.top) / rect.height };
  }
  canvas.addEventListener('pointerdown', event => {
    if (!active || event.button || !event.isPrimary) return;
    canvas.setPointerCapture(event.pointerId);
    drag = point(event);
    input({ kind: 'press', ...drag });
  });
  canvas.addEventListener('pointermove', event => {
    if (!drag || !canvas.hasPointerCapture(event.pointerId)) return;
    drag = point(event);
    input({ kind: 'move', ...drag });
  });
  canvas.addEventListener('pointerup', event => {
    if (drag && event.isPrimary) drag = point(event);
  });
  canvas.addEventListener('lostpointercapture', event => {
    if (drag && event.isPrimary) input({ kind: 'release', ...drag });
    drag = null;
  });
  canvas.addEventListener('wheel', event => {
    if (!active) return;
    event.preventDefault();
    const delta = event.deltaY * (event.deltaMode ? 30 : 1);
    input({ kind: 'zoom', ...point(event), steps: -delta / 100 });
  }, { passive: false });
  onStatus('Ready · run to load Python');
  return { run, stop, resetView() { input({ kind: 'reset' }); } };
}
