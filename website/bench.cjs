// Run with Playwright Core on an isolated local preview. Times are in milliseconds.
const { chromium } = require('playwright-core');
const isMac = process.platform === 'darwin';
const origin = 'http://127.0.0.1:18320/';
const header = 'import matplotlib.pyplot as plt\nimport numpy as np\n';
const line = (n) => header + `x=np.linspace(0,20,${n})\nplt.plot(x,np.sin(x))`;
const scatter = (n) =>
  header + `x,y=np.random.default_rng(42).random((2,${n}))\nplt.scatter(x,y,s=2,color="teal")`;
const image = (n) =>
  header +
  `plt.imshow(np.random.default_rng(42).random((${n},${n}),dtype=np.float32),interpolation="nearest")`;
async function main() {
  const b = await chromium.launch(
    isMac
      ? { channel: 'chrome', headless: true }
      : { executablePath: process.env.CHROME, headless: false, args: process.argv.slice(2) },
  );
  try {
    const p = await b.newPage({ viewport: { width: 1200, height: 840 } });
    p.on('pageerror', (err) => console.error(err.message));
    await p.goto(origin + '#guide');
    console.log(
      JSON.stringify(
        await p.evaluate(async () => {
          const a = await navigator.gpu?.requestAdapter();
          if (!a || a.info.isFallbackAdapter) throw Error('Hardware WebGPU adapter required');
          const { start } = await import('./engine/runtime.js');
          const canvas = document.createElement('canvas');
          canvas.style.cssText = 'position:fixed;top:0;left:0';
          document.body.appendChild(canvas);
          let resolve, status, error, frame;
          const run = start({
            canvas,
            onStatus: (s) => (status = s),
            onOutput: (t) => (error = (error + '\n' + t).slice(-600)),
            onFrame: (f) => (frame = f),
            onBusy: (busy) => {
              if (!busy && resolve) {
                const done = resolve;
                resolve = null;
                queueMicrotask(() => done({ status, error, frame }));
              }
            },
          });
          window.measure = (action) =>
            new Promise((done) => {
              const timer = setTimeout(() => {
                resolve = null;
                run.stop();
                done({ status: 'timeout' });
              }, 60000);
              resolve = (result) => {
                clearTimeout(timer);
                done(result);
              };
              frame = null;
              error = '';
              if (action === 'wheel')
                canvas.dispatchEvent(
                  new WheelEvent('wheel', {
                    clientX: canvas.width / 2,
                    clientY: canvas.height / 2,
                    deltaY: -20,
                  }),
                );
              else if (action === 'reset') run.resetView();
              else run.run(action);
            });
          return { vendor: a.info.vendor, arch: a.info.architecture, dpr: devicePixelRatio };
        }),
      ),
    );
    const surface = await p.evaluate(
      async () => await (await fetch('scripts/mplot3d--surface3d_radial.py')).text(),
    );
    const cases = [
      ['cold', line(10000)],
      ['line10k', line(10000)],
      ['scatter10k', scatter(10000)],
      ['line100k', line(100000)],
      ['scatter100k', scatter(100000)],
      ['surface', surface],
      ['image1024', image(1024)],
      ['line1M', line(1000000)],
      ['scatter1M', scatter(1000000)],
      ['image2048', image(2048)],
    ];
    for (const [name, source] of cases) {
      const first = await p.evaluate((s) => window.measure(s), source);
      const events = [];
      if (first.frame) {
        for (let i = 0; i < 10; i++) {
          const result = await p.evaluate(() => window.measure('wheel'));
          if (!result.frame) break;
          events.push(result.frame);
        }
        if (events.length === 10) await p.evaluate(() => window.measure('reset'));
      }
      console.log(JSON.stringify({ name, ...first, events }));
    }
    // Use Emscripten's linear-memory capacity if the runtime exposes it.
    for (let i = 0; i < 16; i++) {
      const code =
        line(10000) +
        '\nimport ctypes\nf=ctypes.CDLL(None)\ntry: print(f.emscripten_get_heap_size() % 2**32)\nexcept AttributeError: print("unavailable")';
      const result = await p.evaluate((s) => window.measure(s), code);
      console.log(JSON.stringify({ name: 'repeat', i, ...result }));
    }
  } finally {
    await b.close();
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
