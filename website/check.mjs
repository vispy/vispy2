import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';

const url = 'http://127.0.0.1:18320/';
const browser = await chromium.launch({
  executablePath: process.env.CHROME,
  headless: false,
  args: process.argv.slice(2),
});
const page = await browser.newPage({ viewport: { width: 1440, height: 940 } });
const errors = [];
page.on('pageerror', (err) => errors.push(err.message));
page.on('response', (r) => {
  if (r.status() >= 400) errors.push(r.url());
});
const click = (s) => page.locator(s).first().click();
const text = (s) => page.locator(s).innerText();
const go = (hash) => page.goto(url + '#' + hash);
async function rendered() {
  await page.waitForSelector('#run:enabled', { timeout: 50000 });
  assert.match(await text('#status'), /^WebGPU/, await text('#log'));
  await page.waitForSelector('#screen canvas');
  console.log(await text('h1'), await text('#stats'));
}
async function edit(source) {
  await click('.cm-content');
  await page.keyboard.press('ControlOrMeta+a');
  await page.keyboard.insertText(source);
  await page.keyboard.press('Shift+Enter');
}
try {
  await go('gallery');
  await page.fill('#query', 'hexbin');
  await click('.card .heart');
  await click('[data-state=saved]');
  assert.equal(await page.locator('.card').count(), 1);
  await click('.card .heart');
  await page.waitForSelector('.card', { state: 'detached' });
  await go('figure/mplot3d/surface3d_radial/0');
  await click('[data-tab=compare]');
  await page.locator('.wipe input').press('ArrowRight');
  await click('[data-tab=live]');
  await rendered();
  const canvas = page.locator('#screen canvas');
  const start = await canvas.screenshot();
  const box = await canvas.boundingBox();
  const x = box.x + box.width / 2,
    y = box.y + box.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 90, y + 40, { steps: 10 });
  await page.mouse.up();
  await page.waitForTimeout(500);
  await rendered();
  assert(!start.equals(await canvas.screenshot()), '3D drag did not change the surface');
  await page.mouse.wheel(0, -100);
  await page.waitForTimeout(350);
  await click('#resetView');
  await rendered();
  const download = page.waitForEvent('download');
  await click('#png');
  assert.match((await download).suggestedFilename(), /\.png$/);
  await click('#full');
  await page.waitForFunction(() => !!document.fullscreenElement);
  await click('#full');
  await page.waitForFunction(() => !document.fullscreenElement);
  await go('playground');
  await page.waitForSelector('#sample');
  for (const key of ['signal', 'cloud', 'multiple', 'vispy2', 'gsp', 'datoviz']) {
    if (key !== 'signal') {
      const old = await page.locator('#run').elementHandle();
      await page.selectOption('#sample', key);
      await old.waitForElementState('hidden');
    }
    await click('#run');
    await rendered();
    if (key === 'multiple') {
      for (const i of [1, 0]) {
        await click('[data-index="' + i + '"]');
        await rendered();
        assert.equal(await page.getAttribute('[data-index="' + i + '"]', 'aria-pressed'), 'true');
      }
    }
  }
  await go('playground?example=first');
  await page.waitForSelector('#sample option[value=first]:checked', { state: 'attached' });
  await page.waitForSelector('.cm-content');
  await edit('raise ValueError("deliberate test")');
  await page.waitForFunction(() =>
    document.querySelector('#log').innerText.includes('deliberate test'),
  );
  await edit('import matplotlib.pyplot as plt\nprint("recovered")\nplt.plot([1,4,2])\nplt.show()');
  await rendered();
  assert.match(await text('#log'), /recovered/);
  await edit('while True: pass');
  await click('#stop');
  await page.waitForSelector('#run:enabled');
  assert.match(await text('#status'), /Stopped/);
  page.once('dialog', (d) => d.accept());
  await click('#resetCode');
  await click('#run');
  await rendered();
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of ['home', 'gallery', 'playground', 'guide/coverage']) {
    await go(route);
    await page.waitForTimeout(400);
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth), route);
  }
  assert.deepEqual(errors, []);
} catch (e) {
  console.error(page.url(), errors);
  throw e;
} finally {
  await browser.close();
}
