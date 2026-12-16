// Run next to a playwright-core installation, against the locally built lab.
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({
  executablePath: process.env.CHROME,
  headless: false,
  args: process.argv.slice(3),
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(process.argv[2]);
  const status = page.locator('#status');
  const output = page.locator('#output');
  const canvas = page.locator('#canvas');
  const source = page.locator('#source');
  const wait = () => page.waitForSelector('#run:enabled', { timeout: 60000 });
  async function render(code) {
    if (code !== undefined) await source.fill(code);
    await page.click('#run');
    await wait();
    assert.match(await status.innerText(), /^WebGPU/, await output.innerText());
  }
  async function snapshot(name) {
    await wait();
    await page.waitForTimeout(250); // Allow the compositor to present the submitted texture.
    return canvas.screenshot({ path: name + '.png' });
  }
  await render();
  const first = await snapshot('sine');
  await page.screenshot({ path: 'desktop.png' });
  // Inspect visible composited pixels, including the line and the white background.
  const [blue, white] = await page.evaluate(async url => {
    const bitmap = await createImageBitmap(await (await fetch(url)).blob());
    const ctx = new OffscreenCanvas(bitmap.width, bitmap.height).getContext('2d');
    ctx.drawImage(bitmap, 0, 0);
    const pixels = ctx.getImageData(0, 0, bitmap.width, bitmap.height).data;
    let blue = 0, white = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      if (pixels[i + 2] - pixels[i] > 80) blue++;
      if (Math.min(pixels[i], pixels[i + 1], pixels[i + 2]) > 245) white++;
    }
    return [blue, white];
  }, 'data:image/png;base64,' + first.toString('base64'));
  assert(blue > 200 && white > 20000, 'Missing visible WebGPU plot');
  async function drag(fraction) {
    const { x, y, width, height } = await canvas.boundingBox();
    await page.mouse.move(x + fraction * width, y + height / 2);
    await page.mouse.down();
    await page.mouse.move(x + fraction * width + 60, y + height / 2 + 25, { steps: 6 });
    await page.mouse.up();
    await wait();
  }
  await drag(0.5);
  const pan = await snapshot('pan');
  assert(!pan.equals(first));
  await page.mouse.wheel(0, -180);
  await page.waitForTimeout(250);
  assert(!pan.equals(await snapshot('zoom')));
  await page.click('#reset-view');
  assert(first.equals(await snapshot('reset')));
  for (const key of ['scatter', 'bar_colors']) {
    await page.selectOption('#example', key);
    await render();
    if (key === 'scatter') assert.match(await output.innerText(), /correlation/);
    await snapshot(key);
  }
  await render(`import matplotlib.pyplot as plt
fig, axes = plt.subplots(1, 2)
for ax in axes:
    ax.plot([0, 2, 1])
    ax.set_title("Two\\nlines")
    ax.text(0.5, 0.6, "hello")
plt.show()`);
  const panels = await snapshot('panels');
  await drag(0.25);
  await drag(0.75);
  assert(!panels.equals(await snapshot('moved')));
  await page.click('#reset-view');
  assert(panels.equals(await snapshot('restored')));
  await source.fill('print("from stdout")\nraise ValueError("editor test")');
  await source.press('Shift+Enter');
  await wait();
  assert.match(await output.innerText(), /from stdout[\s\S]*ValueError: editor test/);
  await render('import matplotlib.pyplot as plt\nplt.plot([2, 0, 1])');
  await source.fill('while True: pass');
  await page.click('#run');
  await page.click('#stop');
  await wait();
  assert.equal(await status.innerText(), 'Stopped');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.selectOption('#example', 'sine');
  await render();
  await snapshot('narrow-plot');
  await page.screenshot({ path: 'narrow.png', fullPage: true });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  console.log('Passed browser checks', { blue, white });
} finally {
  await browser.close();
}
