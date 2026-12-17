import { plotProgress } from './progress.js';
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
      const meta = await get('first.json').then((r) => r.json());
      const packets = async () => {
        if (meta.brotli) {
          const r = await fetch('first.bin.br', { signal: stop.signal });
          if (r.ok && r.headers.get('Content-Encoding') === 'br') return r.arrayBuffer();
        }
        const r = await get('first.bin.gz');
        return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      };
      const [bin, { acquireWebGPU }, { Drp2WebGpuRuntime }] = await Promise.all([
        packets(),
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
  const launch = root.querySelector('#livePlot');
  const message = root.querySelector('.live-row span');
  let session, interactive, progress;
  const bar = document.createElement('progress');
  bar.className = 'boot';
  bar.max = 100;
  bar.value = 0;
  bar.hidden = true;
  bar.setAttribute('aria-label', 'Estimated plot progress');
  launch?.before(bar);
  function endLive(text) {
    progress?.stop();
    progress = null;
    bar.hidden = true;
    const active = session;
    session = null;
    interactive?.remove();
    interactive = null;
    root.querySelector('.zoom-row').hidden = false;
    active?.stop();
    if (launch) {
      launch.textContent = 'Go live';
      message.textContent = text;
    }
  }
  if (launch)
    launch.onclick = async () => {
      if (interactive) return endLive('Pan and zoom with Python');
      const target = document.createElement('canvas');
      target.hidden = true;
      target.setAttribute(
        'aria-label',
        'Live spiral. Drag to pan, scroll to zoom, double click to reset.',
      );
      interactive = target;
      bar.hidden = false;
      bar.value = 0;
      progress = plotProgress(bar);
      root.querySelector('.plot-frame').append(target);
      root.querySelector('.zoom-row').hidden = true;
      launch.textContent = 'Cancel';
      message.textContent = 'Starting Python…';
      try {
        const { start } = await import('./engine/runtime.js');
        if (closed || target !== interactive) return;
        session = start({
          canvas: target,
          onBusy() {},
          onOutput() {},
          onStatus(text) {
            if (closed || target !== interactive) return;
            if (text.startsWith('Failed')) endLive('Live view unavailable');
            else if (target.hidden) {
              message.textContent = text;
              progress?.status(text);
            }
          },
          onFrame() {
            if (closed || target !== interactive) return;
            progress?.stop(true);
            progress = null;
            bar.hidden = true;
            target.hidden = false;
            launch.textContent = 'Exit live';
            message.textContent = 'Drag to pan · Scroll to zoom · Double-click to reset';
          },
        });
        target.ondblclick = () => session?.resetView();
        await session.run(first);
      } catch {
        if (target === interactive) endLive('Live view unavailable');
      }
    };
  return () => {
    closed = true;
    if (interactive) endLive('');
    observer.disconnect();
    stop.abort();
    if (!busy) release();
  };
}
