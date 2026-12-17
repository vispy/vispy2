// Run with the preview server, the same browser and GPU flags as check.mjs.
// Use a fresh temporary profile per trial. Never run or read a user's draft.
import { chromium } from 'playwright-core';
import assert from 'node:assert/strict';
import { performance } from 'node:perf_hooks';

const url = 'http://127.0.0.1:' + (process.env.PORT || 18320) + '/';
const trials = Number(process.env.TRIALS || 3);
assert(Number.isInteger(trials) && trials > 0);
const samples = [];
for (let trial = 1; trial <= trials; trial++) {
  for (const scene of ['first', 'learn_line_plot']) {
    const browser = await chromium.launchPersistentContext('', {
      executablePath: process.env.CHROME,
      headless: false,
      args: process.argv.slice(2),
      viewport: { width: 1440, height: 940 },
    });
    try {
      let page;
      for (const phase of ['cold', 'rerun', 'cached-tab']) {
        if (phase !== 'rerun') {
          page = await browser.newPage();
          const route = scene === 'first' ? 'playground?example=first' : 'scene/' + scene;
          await page.goto(url + '#' + route);
          if (scene !== 'first') await page.locator('[data-tab=edit]').click();
          await page.waitForSelector('#run:enabled');
        }
        const t = performance.now();
        await page.click('#run');
        await page.waitForFunction(
          () => document.querySelector('#status')?.innerText.startsWith('WebGPU') &&
            !document.querySelector('#run').disabled,
          undefined,
          { timeout: 60000 },
        );
        const ms = Math.round(performance.now() - t);
        const workers = page.workers();
        assert.equal(workers.length, 1);
        const resources = await workers[0].evaluate(() => {
          const entries = performance.getEntriesByType('resource');
          const bytes = entries.reduce((sum, r) => sum + r.transferSize, 0);
          const matplotlib = entries.some((r) => r.name.includes('/matplotlib-'));
          performance.clearResourceTimings();
          return { bytes, matplotlib };
        });
        const sample = { scene, trial, phase, ms, ...resources };
        samples.push(sample);
        console.log(JSON.stringify(sample));
      }
    } finally {
      await browser.close();
    }
  }
}
for (const key of new Set(samples.map((s) => s.scene + '/' + s.phase))) {
  const values = samples.filter((s) => s.scene + '/' + s.phase === key)
    .map((s) => s.ms).sort((a, b) => a - b);
  const median = (values[Math.floor(trials / 2)] + values[Math.floor((trials - 1) / 2)]) / 2;
  console.error(key, median, 'ms median', values);
}
