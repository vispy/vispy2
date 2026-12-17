import { first } from './first.mjs';

// DRP2 updates are relative to the preceding resource version. Rewind from
// the initial packet set and never submit two updates concurrently.
export function preview(root) {
  const canvas = root.querySelector('canvas'),
    slider = root.querySelector('input'),
    status = root.querySelector('small');
  let closed = false,
    busy = false,
    device,
    engine,
    frames,
    index = -1;
  const stop = new AbortController();
  function release() {
    engine?.destroy();
    engine = null;
    device?.destroy();
    device = null;
  }
  function fallback() {
    slider.disabled = true;
    canvas.hidden = true;
    status.textContent = 'Plot preview · Open the playground to edit';
    release();
  }
  async function draw() {
    if (closed || busy || !engine) return;
    busy = true;
    try {
      while (!closed && index !== slider.valueAsNumber) {
        const next = index > slider.valueAsNumber ? 0 : index + 1;
        await engine.executePacketSet(frames[next].packets, { reset: next === 0 });
        index = next;
      }
      if (!closed) {
        canvas.hidden = false;
        canvas.dataset.zoom = String(index);
        slider.disabled = false;
        status.textContent = 'WebGPU · Prepared zoom';
      }
    } catch {
      fallback();
    } finally {
      busy = false;
      if (closed) release();
    }
  }
  async function init() {
    if (!navigator.gpu || !window.DecompressionStream) return fallback();
    try {
      const get = async (path) => {
        const response = await fetch(path, { signal: stop.signal });
        if (!response.ok) throw Error(path);
        return response;
      };
      const [meta, bin, { acquireWebGPU }, { Drp2WebGpuRuntime }] = await Promise.all([
        get('first.json').then((r) => r.json()),
        get('first.bin.gz').then((r) =>
          new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(),
        ),
        import('./engine/drp2/context.js'),
        import('./engine/drp2/webgpu.js'),
      ]);
      if (closed) return;
      if (meta.source !== first || !meta.frames.length) throw Error('Stale preview');
      frames = meta.frames;
      let offset = 0;
      for (const f of frames)
        for (const k of ['setup', 'update', 'frame'])
          for (const field of ['packet', 'arena']) {
            const n = f.packets[k][field];
            if (!Number.isSafeInteger(n) || n < 0) throw Error('Invalid span');
            f.packets[k][field] = new Uint8Array(bin, offset, n);
            offset += n;
          }
      if (offset !== bin.byteLength) throw Error('Invalid payload');
      const gpu = await acquireWebGPU(canvas);
      device = gpu.device;
      if (closed) {
        release();
        return;
      }
      device.lost.then(() => {
        if (!closed && device) fallback();
      });
      const { context, format, capabilities } = gpu;
      canvas.width = frames[0].width;
      canvas.height = frames[0].height;
      context.configure({ device, format, alphaMode: 'opaque' });
      engine = new Drp2WebGpuRuntime(device, context, format, {
        canvas,
        capabilities,
        browserPresentFormat: 'rgba16float',
        transparentOutput: false,
      });
      slider.max = frames.length - 1;
      slider.oninput = draw;
      await draw();
    } catch {
      fallback();
    }
  }
  const observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        observer.disconnect();
        init();
      }
    },
    { rootMargin: '80px' },
  );
  observer.observe(root);
  return () => {
    closed = true;
    observer.disconnect();
    stop.abort();
    if (!busy) release();
  };
}
