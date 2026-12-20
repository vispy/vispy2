import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';

const url = 'http://127.0.0.1:' + (process.env.PORT || 18320) + '/';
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
  // Start without Matplotlib, then request its serif font in the same tab.
  const transition = await browser.newPage();
  try {
    for (const route of [
      'scene/learn_linked_panels',
      'figure/text_labels_and_annotations/label_subplots/0',
    ]) {
      await transition.evaluate(() => document.querySelector('#status')?.setAttribute('data-old', ''));
      await transition.goto(url + '#' + route + '?view=live');
      await transition.waitForFunction(
        () => /^(WebGPU|Failed)/.test(document.querySelector('#status:not([data-old])')?.textContent),
        null,
        { timeout: 50000 },
      );
      assert.match(await transition.locator('#status').innerText(), /^WebGPU/, await transition.locator('#log').innerText());
      await transition.waitForSelector('#screen canvas');
    }
  } finally {
    await transition.close();
  }
  await go('home');
  await page.waitForSelector('.featured-scenes a');
  assert.match(await text('.intro'), /open.source/i);
  assert.match(await text('.native-feature'), /ax.mesh/);
  assert(
    await page.locator('.native-feature img').evaluate(async (img) => {
      img.loading = 'eager';
      await img.decode();
      return img.naturalWidth > 0;
    }),
  );
  await page.locator('.quickstart').scrollIntoViewIfNeeded();
  assert.equal(await page.locator('.zoom-row').count(), 0);
  await page.waitForSelector('#home-editor [contenteditable=true]');
  assert.equal(await page.locator('#home-editor .setup-line').count(), 2);
  assert.match(await text('#home-editor .cm-lineNumbers'), /^1\s+2\s+3\s+4/);
  const columns = await page
    .locator('#home-editor .cm-line')
    .evaluateAll((lines) => lines.map((line) => line.getBoundingClientRect().x));
  assert.equal(new Set(columns).size, 1);
  await page.waitForSelector('.plot-frame img');
  assert(
    !(await page.evaluate(() =>
      performance
        .getEntriesByType('resource')
        .some((r) => /pyodide|worker\.js|packages\.zip/.test(r.name)),
    )),
  );
  const workers = [];
  page.on('worker', (worker) => workers.push(worker));
  await click('#livePlot');
  await page.waitForSelector('#exitPlot', { timeout: 50000 });
  const firstWorkers = workers.length;
  assert(firstWorkers > 0);
  await click('#exitPlot');
  await edit('import matplotlib.pyplot as plt\nprint("home edit")\nplt.plot([2,4,1])\nplt.show()');
  await page.waitForSelector('#exitPlot', { timeout: 15000 });
  assert.match(await text('#home-output'), /home edit/);
  assert.equal(workers.length, firstWorkers);
  if (process.env.CHECK_FPS === '1') {
    await page.waitForSelector('.framecards article');
    assert.equal(await page.locator('.framecards article').count(), 2);
    assert.deepEqual(await page.locator('.framecards h3').allTextContents(), [
      'Interactive navigation',
      'Dynamic data updates',
    ]);
    const cards = page.locator('.compact-comparison');
    assert.doesNotMatch(await cards.innerText(), /QtAgg/);
    assert.deepEqual(await cards.locator('.factor strong').allTextContents(), ['330×', '91×']);
    const widths = await cards.locator('.track i').evaluateAll(nodes => nodes.map(n => parseFloat(n.style.width)));
    assert.equal(widths.length, 4);
    assert.equal(Math.round(widths[1] / widths[0]), 330);
    assert.equal(Math.round(widths[3] / widths[2]), 91);
    await go('performance');
    await page.waitForSelector('#studyBars .result-bar');
    assert.equal(await page.locator('#studyBars .result-bar').count(), 3);
    assert.deepEqual(await page.locator('.study-cards .factor strong').allTextContents(), ['330×', '91×']);
    await page.selectOption('#studyOperation', 'update');
    await page.selectOption('#studyMetric', 'ratio');
    assert.match(await text('#studyBars'), /91/);
    await click('.earlier-benchmarks > summary');
    assert.equal(await page.locator('.earlier-benchmarks .framecards article').count(), 3);
    assert.equal(await page.locator('.earlier-benchmarks .framecards .rate').count(), 6);
  }
  await go('gallery');
  await page.fill('#query', 'hexbin');
  await click('.card .heart');
  await click('[data-state=saved]');
  assert.equal(await page.locator('.card').count(), 1);
  await click('.card .heart');
  await page.waitForSelector('.card', { state: 'detached' });
  await go('figure/axisartist/simple_axis_pad/0');
  await click('[data-tab=pair]');
  await page.waitForSelector('.pair.stacked');
  await click('[data-tab=compare]');
  const vertical = page.locator('.wipe.stacked input');
  await vertical.waitFor();
  assert.equal(await vertical.getAttribute('aria-orientation'), 'vertical');
  const divider = await vertical.boundingBox();
  await page.mouse.click(divider.x + divider.width / 2, divider.y + divider.height / 4);
  assert(Math.abs(Number(await vertical.inputValue()) - 25) < 5);
  await go('figure/mplot3d/surface3d_radial/0');
  await click('[data-tab=code]');
  await page.waitForSelector('.source-view pre');
  assert.equal(await page.locator('.source-view [contenteditable=true]').count(), 0);
  assert.match(await text('.source-view pre'), /import/);
  await click('[data-tab=pair]');
  const pair = page.locator('.pair img');
  assert.equal(await pair.count(), 2);
  assert((await pair.first().boundingBox()).x < (await pair.last().boundingBox()).x);
  await click('[data-tab=compare]');
  await page.locator('.wipe input').press('ArrowRight');
  await click('[data-tab=live]');
  await page.waitForSelector('progress.boot');
  assert((await page.locator('progress.boot').evaluate((p) => p.max)) > 1);
  await rendered();
  const canvas = page.locator('#screen canvas');
  const start = await canvas.screenshot();
  const box = await canvas.boundingBox();
  const x = box.x + box.width / 2,
    y = box.y + box.height / 2;
  await page.mouse.move(x, y);
  await page.evaluate(() => {
    window.runToggles = 0;
    new MutationObserver((records) => (window.runToggles += records.length)).observe(
      document.querySelector('#run'),
      { attributeFilter: ['disabled', 'hidden'] },
    );
  });
  await page.mouse.down();
  await page.mouse.move(x + 90, y + 40, { steps: 10 });
  await page.mouse.up();
  await page.waitForTimeout(500);
  await rendered();
  assert(!start.equals(await canvas.screenshot()), '3D drag did not change the surface');
  assert(
    await canvas.evaluate(
      (c) => !c.dispatchEvent(new MouseEvent('contextmenu', { cancelable: true })),
    ),
  );
  assert(
    await page.evaluate(() =>
      document.body.dispatchEvent(new MouseEvent('contextmenu', { cancelable: true })),
    ),
  );
  for (const button of ['right', 'left']) {
    await page.mouse.move(x, y);
    const before = await canvas.screenshot();
    if (button === 'left') await page.keyboard.down('Shift');
    await page.mouse.down({ button });
    await page.mouse.move(x, y - 48, { steps: 5 });
    await page.mouse.up({ button });
    if (button === 'left') await page.keyboard.up('Shift');
    await page.waitForTimeout(500);
    await rendered();
    assert(!before.equals(await canvas.screenshot()), button + ' drag failed to pan in 3D');
  }
  await page.mouse.wheel(0, -100);
  await page.waitForTimeout(350);
  assert.equal(
    await page.evaluate(() => window.runToggles),
    0,
    'navigation changed the Run button',
  );
  for (let i = 0; i < 16; i++) await page.mouse.wheel(0, 200);
  await page.waitForTimeout(800);
  await rendered();
  const limit = await canvas.screenshot();
  await page.mouse.wheel(0, 200);
  await page.waitForTimeout(400);
  assert(limit.equals(await canvas.screenshot()), '3D zoom-out must stop');
  await page.mouse.wheel(0, -100);
  await page.waitForTimeout(400);
  assert(!limit.equals(await canvas.screenshot()), 'Zoom-in must work at the limit');
  await canvas.dblclick();
  await page.waitForTimeout(500);
  await rendered();
  assert(start.equals(await canvas.screenshot()), 'Double-click must restore the starting view');
  await click('#resetView');
  await rendered();
  const download = page.waitForEvent('download');
  await click('#png');
  assert.match((await download).suggestedFilename(), /\.png$/);
  await click('#full');
  await page.waitForFunction(() => !!document.fullscreenElement);
  await click('#full');
  await page.waitForFunction(() => !document.fullscreenElement);
  await go('native');
  await click('[data-filter="3D"]');
  assert.equal(await page.locator('#nativeGrid [data-dim="2D"]').count(), 0);
  await click('[data-scene=show_trefoil] a');
  await click('[data-tab=live]');
  await rendered();
  await click('[data-tab=edit]');
  assert.match(await page.innerText('.cm-content'), /trefoil/i);
  for (const [chapter, target] of [
    ['matplotlib', '#figure/subplots_axes_and_figures/subplots_demo/1'],
    ['accuracy', '#figure/statistics/errorbar/0'],
    ['migration', '#scene/show_trefoil'],
    ['scale', '#scene/show_spiral_galaxy'],
  ]) {
    await go('guide/' + chapter);
    const image = page.locator(`.docs figure a[href="${target}"] img`);
    await image.scrollIntoViewIfNeeded();
    await image.evaluate(img => img.decode());
    const actions = page.locator('.docs .lab-actions');
    assert.equal(await actions.locator(`a[href="${target}?view=live"]`).count(), 1);
    await actions.locator(`a[href="${target}?view=edit"]`).click();
    await page.waitForSelector('.work.editing .cm-content');
  }
  await go('guide/coverage');
  await page.waitForSelector('.mosaic a');
  assert.equal(await page.locator('.mosaic a').count(), 714);
  await click('a[href="#gallery?call=scatter"]');
  await page.waitForSelector('#query');
  assert.match(await text('#found'), /scatter/);
  await go('guide/api');
  await page.fill('.api-search', 'axes3d.mesh');
  await page.waitForSelector('#api-Axes3D-mesh');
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
  for (const route of [
    'home',
    'gallery',
    'native',
    'playground',
    'guide/coverage',
    'guide/api',
    'guide/installation',
    'guide/agents',
    'guide/outputs',
    'figure/mplot3d/surface3d_radial/0',
  ]) {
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
