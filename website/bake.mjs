// Run from the qualification folder with first.mjs and playwright-core.
import { chromium } from 'playwright-core';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { gzipSync, brotliCompressSync } from 'node:zlib';
import { firstPlot, firstRunSource } from './first.mjs';
const out = resolve(process.argv[2]);
const browser = await chromium.launch({
  executablePath: process.env.CHROME,
  headless: false,
  args: process.argv.slice(3),
});
try {
  const page = await browser.newPage();
  await page.goto('http://127.0.0.1:' + (process.env.PORT || 18320) + '/#guide');
  for (const light of [false, true]) {
  const source = firstRunSource(firstPlot(light), page.url());
  const result = await page.evaluate(async (source) => {
    const { acquireWebGPU } = await import('./engine/drp2/context.js');
    const { Drp2WebGpuRuntime } = await import('./engine/drp2/webgpu.js');
    const canvas = document.createElement('canvas');
    const { device, format, context, capabilities } = await acquireWebGPU(canvas);
    const worker = new Worker('./engine/worker.js', { type: 'module' });
    const spans = [],
      frames = [];
    let engine, poster;
    function send(action) {
      return new Promise((ok, fail) => {
        const timeout = setTimeout(() => fail(Error('No GPU packets after 45s')), 45000);
        worker.onerror = (e) => fail(Error(e.message));
        worker.onmessage = ({ data }) => {
          if (data.error) fail(Error(data.error));
          if (data.frame) {
            clearTimeout(timeout);
            ok(data.frame);
          }
        };
        worker.postMessage({ ...action, scale: 2, capabilities: JSON.stringify(capabilities) });
      });
    }
    for (let step = 0; step <= 12; step++) {
      const f = await send(
        step
          ? { kind: 'input', events: [{ kind: 'zoom', x: 0.51, y: 0.49, steps: 1 }] }
          : { kind: 'run', source, mode: 'matplotlib', index: 0 },
      );
      if (!step) {
        canvas.width = f.width;
        canvas.height = f.height;
        context.configure({ device, format, alphaMode: 'opaque' });
        engine = new Drp2WebGpuRuntime(device, context, format, {
          canvas,
          capabilities,
          browserPresentFormat: 'rgba16float',
          transparentOutput: false,
        });
      }
      await engine.executePacketSet(f.packets, { reset: step === 0 });
      if (!step) {
        const { width, height, data } = await engine.captureRgba();
        const c = document.createElement('canvas');
        c.width = width;
        c.height = height;
        c.getContext('2d').putImageData(
          new ImageData(new Uint8ClampedArray(data), width, height),
          0,
          0,
        );
        poster = c.toDataURL('image/webp', 0.94).split(',')[1];
      }
      for (const key of ['setup', 'update', 'frame'])
        for (const field of ['packet', 'arena']) {
          const b = f.packets[key][field];
          spans.push(b);
          f.packets[key][field] = b.byteLength;
        }
      frames.push(f);
    }
    const payload = await new Promise((ok) => {
      const r = new FileReader();
      r.onload = () => ok(r.result.split(',')[1]);
      r.readAsDataURL(new Blob(spans));
    });
    worker.terminate();
    engine.destroy();
    device.destroy();
    return { frames, payload, poster };
  }, source);
  const raw = Buffer.from(result.payload, 'base64');
  const data = gzipSync(raw);
  writeFileSync(out + (light ? '/first-light' : '/first') + '.bin.br', brotliCompressSync(raw));
  writeFileSync(out + (light ? '/first-light' : '/first') + '.bin.gz', data);
  writeFileSync(
    out + (light ? '/first-light' : '/first') + '.json',
    JSON.stringify({ source: firstPlot(light), brotli: true, frames: result.frames }),
  );
  writeFileSync(out + (light ? '/first-light' : '/first') + '.webp', Buffer.from(result.poster, 'base64'));
  console.log('Prepared', result.frames.length, 'frames in', data.length, 'bytes');
  }
} finally {
  await browser.close();
}
