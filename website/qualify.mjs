// Headed Chromium integration check. Run from a directory with playwright-core.
// Usage: node qualify.mjs SITE RESULTS [--use-angle=vulkan --enable-features=Vulkan]
import { firstPlot } from './first.mjs';
import { chromium } from 'playwright-core';
import { readFileSync, appendFileSync, mkdirSync, writeFileSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { resolve } from 'node:path';
import assert from 'node:assert/strict';

const [site, results, ...args] = process.argv.slice(2);
const light = args[0] === '--light';
const native = light || args[0] === '--native';
if (native) args.shift();
const url = 'http://127.0.0.1:' + (process.env.PORT || 18320) + '/';
const read = (p) => readFileSync(resolve(site, p));
const catalog = JSON.parse(read('catalog.json'));
let steps = native
  ? JSON.parse(read('native.json')).map((r) => ({ ...r, mode: 'vispy2', index: 0 }))
  : catalog.figures.filter((r) => r.native && !catalog.scripts[r.script].blocked);
// Only change the decorative screen-space backdrop. Additive light needs a dark field.
if (light) {
  const sources = JSON.parse(read('light-sources.json'));
  steps = steps
    .filter((row) => row.live && sources[row.id] && !row.code.includes('blend="additive"'))
    .map((row) => ({ ...row, code: sources[row.id] }));
  steps.push({ id: 'first', mode: 'matplotlib', code: firstPlot(true), index: 0 });
}
const templates = JSON.parse(read('engine/templates.json'));
const modes = native ? [] : ['vispy2', 'gsp', 'datoviz'];
const checks = steps.concat(modes.map((mode) => ({ id: mode, mode, index: 0 })));
mkdirSync(results, { recursive: true });
const log = resolve(results, 'scan.jsonl');
assert(!existsSync(log), 'Choose a fresh output folder');
const browser = await chromium.launch({
  executablePath: process.env.CHROME,
  headless: false,
  args,
});
try {
  let page;
  const errors = [];
  mkdirSync(resolve(results, 'samples'));
  for (const [i, row] of checks.entries()) {
    if (i % 40 === 0 || page.isClosed()) {
      await page?.close();
      page = await browser.newPage({ viewport: { width: 1100, height: 850 }, deviceScaleFactor: native ? 2 : 1 });
      page.on('pageerror', (err) => errors.push(err.message.slice(-300)));
      await page.goto(url + '#guide');
      await page.evaluate(async () => {
        const { start } = await import('./engine/runtime.js');
        const canvas = document.createElement('canvas');
        document.body.appendChild(canvas);
        let done, status, frame, output;
        const engine = start({
          canvas,
          onStatus: (s) => (status = s),
          onOutput: (t) => (output = (output + t + '\n').slice(-2000)),
          onFrame: (f) => (frame = f),
          onBusy: (b) => {
            if (!b) queueMicrotask(() => done?.());
          },
        });
        window.checkPlot = (source, index, mode) =>
          new Promise((resolve) => {
            frame = null;
            output = '';
            const timeout = setTimeout(() => {
              done = null;
              engine.stop();
              resolve({ status: 'timeout' });
            }, 45000);
            done = async () => {
              done = null;
              clearTimeout(timeout);
              let visible = false,
                thumbnail;
              try {
                if (frame) {
                  // Check the completed GPU target itself. Flat or empty frames need manual triage.
                  const image = await createImageBitmap(await engine.capture());
                  if (mode) {
                    const preview = new OffscreenCanvas(image.width, image.height);
                    preview.getContext('2d', { willReadFrequently: true }).drawImage(image, 0, 0);
                    thumbnail = Array.from(
                      new Uint8Array(
                        await (
                          await preview.convertToBlob({ type: 'image/webp', quality: 0.92 })
                        ).arrayBuffer(),
                      ),
                    );
                  }
                  const ctx = new OffscreenCanvas(160, 120).getContext('2d', { willReadFrequently: true });
                  ctx.drawImage(image, 0, 0, 160, 120);
                  image.close();
                  const a = ctx.getImageData(0, 0, 160, 120).data;
                  for (let i = 4; i < a.length; i += 4)
                    if (
                      Math.abs(a[i] - a[0]) +
                        Math.abs(a[i + 1] - a[1]) +
                        Math.abs(a[i + 2] - a[2]) >
                      30
                    ) {
                      visible = true;
                      break;
                    }
                }
              } catch (error) {
                output += String(error);
              }
              resolve({ frame, status, output, visible, thumbnail });
            };
            engine.run(source, { index, mode: mode || 'matplotlib' });
          });
      });
    }
    const script = row.mode
      ? Buffer.from(row.code ?? templates[row.mode])
      : read('scripts/' + row.script.replace('/', '--') + '.py');
    if (!row.mode)
      assert.equal(
        createHash('sha256').update(script).digest('hex'),
        catalog.scripts[row.script].sha,
      );
    const result = await page.evaluate(
      ([source, index, mode]) => window.checkPlot(source, index, mode),
      [script.toString(), row.index, row.mode],
    );
    if (result.thumbnail && result.visible) {
      writeFileSync(resolve(results, (row.id === 'first' ? '' : 'samples/') + row.id + (light ? '-light.webp' : '.webp')), Buffer.from(result.thumbnail));
    }
    delete result.thumbnail;
    appendFileSync(log, JSON.stringify({ id: row.id, ...result }) + '\n');
  }
  const records = readFileSync(log, 'utf8')
    .trim()
    .split('\n')
    .map((s) => JSON.parse(s));
  assert.deepEqual(
    records.map((r) => r.id),
    checks.map((r) => r.id),
  );
  const live = records.filter((r) => r.frame && r.visible).map((r) => r.id);
  assert.deepEqual(errors, []);
  assert(modes.every((m) => live.includes(m)));
  if (light) {
    assert.equal(live.length, steps.length);
    const sources = new Map(steps.map(({ id, code }) => [id, code]));
    const cards = JSON.parse(read('native.json')).map((r) => ({
      ...r,
      lightPoster: live.includes(r.id),
      lightCode: live.includes(r.id) ? sources.get(r.id) : undefined,
    }));
    writeFileSync(resolve(results, 'native.json'), JSON.stringify(cards));
  } else if (native) {
    const cards = JSON.parse(read('native.json')).map((r) => ({ ...r, live: live.includes(r.id) }));
    writeFileSync(resolve(results, 'native.json'), JSON.stringify(cards));
  }
  writeFileSync(resolve(results, 'live.json'), JSON.stringify(live));
  console.log(live.length - modes.length, 'confirmed targets of', steps.length);
} finally {
  await browser.close();
}
