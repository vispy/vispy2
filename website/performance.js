import { html, icon, resource } from './ui.js';
const workloads = {
  scatter: 'Scatter',
  line: 'Line',
  image: 'Image',
  'scatter-colors': 'Colored scatter',
};
const metrics = {
  throughput: ['Completed updates / s', 'Higher is better', (r) => r.completed_per_second],
  latency: ['Median frame · ms', 'Lower is better', (r) => r.latency_ms.p50],
  tail: ['95th percentile · ms', 'Lower is better', (r) => r.latency_ms.p95],
  startup: ['First frame · ms', 'Lower is better', (r) => r.first_frame_ms],
  memory: ['Peak process memory · MiB', 'Lower is better', (r) => r.peak_rss_mib],
};
const fmt = (n) => n.toLocaleString('en-US', { maximumFractionDigits: 1 });
const series = ['Matplotlib · QtAgg', 'VisPy2 · Pyplot redraw', 'VisPy2 · Retained view'];
export async function performancePage(target, compact = false) {
  if (!compact)
    target.innerHTML =
      '<section class="wrap library"><h1>Performance</h1><p>Loading local results…</p></section>';
  let data;
  try {
    data = await resource('performance.json');
  } catch {
    if (!compact)
      target.innerHTML =
        '<section class="wrap library"><h1>Performance</h1><p>Run the desktop suite to include measurements in this build.</p></section>';
    return;
  }
  if (!target.isConnected || (!compact && document.body.dataset.view !== 'performance')) return;
  const { cases, environment, settings, issues } = data;
  const draft = issues.length > 0;
  const groups = [...new Set(cases.map((c) => c.workload))];
  let current = cases.find((c) => c.workload === 'scatter' && c.size === 1000000) ?? cases[0];
  target.innerHTML = `<section class="${compact ? 'bench-summary' : 'wrap library perf'}">
 <div class="bench-intro"><div class="eyebrow">Desktop benchmark ${draft ? '· Local draft' : ''}</div>
 ${compact ? '<h2>Zoom into a million points.</h2>' : '<h1>Performance</h1>'}
 <p>Matplotlib redraws the plot when its limits change. VisPy2 can also move the view over data already on the GPU. The chart separates those operations from a full VisPy2 redraw.</p>
 ${compact ? `<a class="text-btn" href="#performance">Results and methodology ${icon('ArrowRight')}</a>` : ''}</div>
 <div class="bench-chart">
 <div class="bench-tools"><select aria-label="Workload" id="workload">${groups.map((w) => `<option value="${w}">${workloads[w]}</option>`).join('')}</select>
 <select aria-label="Data size" id="size"></select>
 <select aria-label="Measurement" id="metric">${Object.entries(metrics)
   .map(([v, [label]]) => `<option value="${v}">${label}</option>`)
   .join('')}</select></div>
 <div id="benchBars" aria-live="polite"></div>
 <small>${html(settings.host_label.replace(/^,/, environment.cpu + ','))} · ${settings.pixels.join(' × ')} px</small>
 ${draft ? '<small class="reviewNote">Preliminary · Image pairs flagged for visual review. Layout and antialiasing differ.</small>' : ''}</div>
 ${
   compact
     ? ''
     : `<article class="prose bench-notes">
 <h2>What changed?</h2>
 <p>The first two series use identical Matplotlib plotting calls and update axis limits through pyplot. VisPy2 recompiles the figure on this path and can be slower. To select the native renderer, insert these two lines before importing pyplot.</p>
 <pre>import vispy2
vispy2.use_matplotlib_backend()</pre>
 <p>The third series measures a different operation. A GSP session updates the camera ranges on the existing scene. This isolates retained navigation from Python edits. The harness drives the view directly, so it excludes mouse handling.</p>
 <h2>How to read the chart</h2>
 <p>Each run uses one frame at a time. Throughput counts completed updates per second over the whole measured loop, including checks of the requested view. It is independent of monitor refresh. Frame timings exclude those checks.</p>
 <p>QtAgg waits for drawing and a Qt paint event. Datoviz pumps a Vulkan frame and waits for device completion. The suite checks accepted frame counts. Neither measures when pixels reach the physical screen.</p>
 <p>First frame includes data generation, plot construction and opening the window after imports. The image workload uses a square array rounded down to the nearest whole side length. Memory is process peak RSS including validation. GPU allocations are excluded.</p>
 <h2>Experiment</h2><p>${settings.repeats} fresh processes per case in shuffled order. Each discards ${settings.warmup} warmup frames and measures ${settings.frames} updates following the same zoom path. The chart reports median process throughput, first frame and memory, plus pooled frame-time percentiles.</p>
 <p>Input data hashes are checked. The suite captures three additional views and compares image dimensions, ink and coarse structure. Desktop window layouts can occupy different fractions of the same canvas. Results apply to this machine and these workloads.</p>
 <p>${html(environment.system)} · Python ${html(environment.python)}<br>${Object.entries(
   environment.versions,
 )
   .filter(([, v]) => v)
   .map(([k, v]) => html(k + ' ' + v))
   .join(' · ')}</p>
 <p><a href="performance.json" download>Download summaries and limitations</a> · <a href="benchmarks.zip" download>Download Python suite</a></p></article>`
 }
 </section>`;
  const find = (id) => target.querySelector('#' + id);
  const size = find('size'),
    work = find('workload'),
    measurement = find('metric');
  function paint() {
    const [unit, help, read] = metrics[measurement.value];
    const values = current.rows.map(read);
    find('benchBars').innerHTML =
      `<div class="bench-heading"><strong>${unit}</strong><span>${help}</span></div>` +
      values
        .map(
          (n, i) =>
            `<div class="result-bar"><div>${series[i]}<strong>${fmt(n)}</strong></div><div class="track"><i style="width:${(100 * n) / Math.max(...values)}%"></i></div></div>`,
        )
        .join('');
  }
  work.value = current.workload;
  work.onchange = () => {
    const available = cases.filter((x) => x.workload === work.value);
    current = available.find((x) => x.size === current.size) ?? available.at(-1);
    size.innerHTML = available
      .map(
        (c) =>
          `<option value="${c.size}">${fmt(c.workload === 'image' ? Math.floor(Math.sqrt(c.size)) ** 2 : c.size)} ${c.workload === 'line' ? 'vertices' : c.workload === 'image' ? 'pixels' : 'points'}</option>`,
      )
      .join('');
    size.value = current.size;
    paint();
  };
  size.onchange = () => {
    current = cases.find((c) => c.workload === work.value && c.size === Number(size.value));
    paint();
  };
  measurement.onchange = paint;
  work.onchange();
}
