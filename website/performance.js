// Snapshot of qualification/alpha-20261218/native-study/summary.json; method in REPORT.md.
import study from './native-study.json';
import { html, icon, resource } from './ui.js';
const workloads = {
  scatter: 'Scatter',
  line: 'Line',
  image: 'Image',
  'scatter-colors': 'Colored scatter',
};
const metrics = {
  throughput: ['Redraw · FPS', 'Higher is better', (r) => r.completed_per_second],
  latency: ['Median frame · ms', 'Lower is better', (r) => r.latency_ms.p50],
  tail: ['95th percentile · ms', 'Lower is better', (r) => r.latency_ms.p95],
  startup: ['First frame · ms', 'Lower is better', (r) => r.first_frame_ms],
  memory: ['Peak process memory · MiB', 'Lower is better', (r) => r.peak_rss_mib],
};
const fmt = (n) => n.toLocaleString('en-US', { maximumFractionDigits: 1 });
const series = ['Matplotlib · QtAgg', 'VisPy2 · Python limits', 'VisPy2 · Navigation'];
function frameCards(fps) {
  if (!fps) return '';
  const spec = [
    ['navigation', 'Retained zoom', '1,000,000 fixed points'],
    ['positions', 'Data update', '100,000 colored points'],
    ['million', 'Data update', '1,000,000 points'],
  ];
  const rate = (n) => n.toFixed(1);
  return `<div class="framecards">${spec
    .map(([key, title, label]) => {
      const r = fps.results[key];
      return `<article><h3>${title}</h3><small>${label}</small><div class="factor"><strong>${rate(r.native.median / r.qtagg.median)}×</strong> the frame rate with VisPy2</div>
 ${[
   ['qtagg', 'Matplotlib'],
   ['native', 'VisPy2'],
 ]
   .map(
     ([id, name]) =>
       `<div class="rate"><span>${name}${key === 'navigation' ? (id === 'native' ? ' · GPU camera' : ' · axis limits') : ''}</span><b>${rate(r[id].median)} <small>FPS</small></b></div><progress aria-label="${name} frames per second" max="${Math.max(r.native.median, r.qtagg.median)}" value="${r[id].median}"></progress><small>Range ${rate(r[id].low)}–${rate(r[id].high)} FPS</small>`,
   )
   .join('')}</article>`;
    })
    .join('')}</div>`;
}
function diagnostics({ authored, offscreen, fps }) {
  const limits = (name) => authored.summary.find((row) => row.backend === name);
  const versions = fps.environment.versions;
  const rows = [
    ['Matplotlib Agg', offscreen.agg],
    ['VisPy2 · converted Matplotlib scene', offscreen.mpl],
    ['Native points · GSP', offscreen.native],
    ['Direct Datoviz points', offscreen.direct],
  ];
  return `<h2>What if my script changes the limits?</h2>
  <p>Calling <code>set_xlim</code> and <code>set_ylim</code> on both sides gives
  ${fmt(limits('qtagg').completed_per_second)} FPS in QtAgg and
  ${fmt(limits('native').completed_per_second)} FPS in VisPy2. This redraw recompiles the Matplotlib scene.
  We checked the limits over five runs of 60 frames after six warmups. Browser GPU tests overlapped part of this run. Image pairs still need review.</p>
  <h2>Offscreen rendering</h2>
  <p>One million points at 900 × 600, without the window or timed pixel readback. Each frame waits for completion.
  These are separate workloads. The points-only controls omit figure work. Output can differ. These timings cannot isolate the cost of presentation.</p>
  <div class="bench-chart">${rows.map(([name, row]) =>
    `<div class="result-bar"><div>${name}<strong>${fmt(row.fps.median)} FPS</strong></div>
    <small>Range ${fmt(row.fps.low)}–${fmt(row.fps.high)}</small></div>`).join('')}</div>
  <p>Median of three processes, each with five warmups and 96 measured updates.
  VisPy2 ${html(versions.vispy2)} · Datoviz ${html(versions.datoviz)} · Matplotlib ${html(versions.matplotlib)}.
  See the <a href="performance.json">run records and build hashes</a>.</p>`;
}

const studyNames = { QtAgg: 'Matplotlib · QtAgg', VisPy2: 'Matplotlib + VisPy2', Native: 'Native VisPy2' };
function studyCards() {
  return `<div class="framecards study-cards">${[
    ['window', 'VisPy2', 'Navigation · zoom', 'Matplotlib + VisPy2'],
    ['update', 'Native', 'Data update · move every point', 'Native VisPy2'],
  ].map(([operation, renderer, title, name]) => {
    const result = study[operation][renderer];
    return `<article><h3>${title}</h3><small>1,000,000 points · per-point color and size</small>
    <div class="factor"><strong>${Math.round(result.multiple)}×</strong><span>the QtAgg rate</span></div>
    <p>${name}</p><div class="rate"><span>${fmt(result.median)} ${operation === 'window' ? 'FPS' : 'updates/s'}</span><small>QtAgg: ${study[operation].QtAgg.median.toFixed(3)}/s</small></div></article>`;
  }).join('')}</div>`;
}
function compactCards() {
  const rate = (n) => (n >= 10 ? fmt(n) : n.toFixed(3));
  return `<div class="framecards study-cards compact-comparison">${[
    ['window', 'VisPy2', 'Interactive navigation', 'Matplotlib + VisPy2', 'FPS'],
    ['update', 'Native', 'Dynamic data updates', 'Native VisPy2', 'updates/s'],
  ].map(([operation, renderer, title, name, unit]) => {
    const result = study[operation][renderer];
    const base = study[operation].QtAgg.median;
    const factor = Math.round(result.multiple);
    const bars = [['Matplotlib', base], [name, result.median]];
    return `<article><h3>${title}</h3>
    <div class="factor"><strong>${factor}×</strong><span>faster than Matplotlib</span></div>
    <div role="img" aria-label="${title}: ${name} ${rate(result.median)} ${unit}, Matplotlib ${rate(base)} ${unit}, ${factor} times faster">${bars.map(([label, value]) => `<div class="result-bar" aria-hidden="true"><div>${label}<strong>${rate(value)} ${unit}</strong></div><div class="track"><i style="width:${(100 * value) / result.median}%"></i></div></div>`).join('')}</div></article>`;
  }).join('')}</div>`;
}
function studySection(compact) {
  return `<section class="${compact ? 'frame-summary' : 'native-study'}">
  ${compact ? `<h2>A million points. Measured.</h2>
  ${compactCards()}` : `<h1>Performance</h1><h2>One million points, three Python workflows</h2>
  <p>Keep a Matplotlib scene on the GPU for retained zoom, or update every point with native VisPy2. These desktop measurements compare each workflow with Matplotlib QtAgg.</p>
  ${studyCards()}
  <div class="runmeta"><small>18 December 2026 · i9-14900K · RTX 5090 · Linux Xvfb · 900 × 600</small></div>
  <p class="study-scope">Median scripted visible window changes per second. The Clifford scatter has no axes or marker outlines. These results exclude mouse latency and monitor refresh and do not measure browser performance.</p>`}
  ${compact ? `<a class="text-btn" href="#performance">Compare workflows and methods ${icon('ArrowRight')}</a>` : `
  <div class="bench-chart study-comparison"><div class="bench-tools">
  <label>Operation <select id="studyOperation"><option value="window">Retained zoom</option><option value="update">Move all positions</option></select></label>
  <label>Measurement <select id="studyMetric"><option value="rate">Updates per second</option><option value="ratio">Relative to QtAgg</option></select></label></div>
  <div id="studyBars" aria-live="polite"></div></div>
  <details class="study-method"><summary>Workload, method and limits</summary>
  <p>All three paths use the same seeded million-point Clifford scatter, with per-point RGBA and diameter. GPU inputs match after converting Matplotlib marker area to pixel diameter at 100 dpi. Matplotlib 3.11.2, local VisPy2/GSP candidate wheels, Datoviz 0.4.0rc4.</p>
  <p><b>Zoom:</b> the two GPU paths use the public GSP retained view operation after plot creation. QtAgg changes x/y limits and redraws. Five processes, five warmups and 48 measured views each. QtAgg uses the existing flagship runs with the same unchanged workload and environment; GPU paths were rerun with the current wheels. These are different view operations, not identical setter calls.</p>
  <p><b>Position updates:</b> NumPy translates every XY position each frame; coordinate generation and event processing are included. Colors and sizes stay fixed. Both Matplotlib paths use <code>set_offsets()</code> and <code>draw_idle()</code>. Native VisPy2 uses <code>Figure.update_point</code>, replacing the point visual with a fresh coordinate array. Three fresh processes per path, five warmups and 16 measured changes each.</p>
  <p>Each step waits for a changed 700 × 140 window patch. All corresponding GPU patch checksums matched; decoded first and last JPEGs matched in the first pair for each operation. QtAgg and Vulkan rasterization differ. One aborted QtAgg update run was repeated; its first completed run overlapped a short native diagnostic. QtAgg update rates differed by less than 0.05%.</p>
  <p>The bridge recompiles the figure during position updates. Separate protocol traces show native position, color and size writes on each step; these are not measured PCIe traffic. Results apply to this fixed-count points workload, not images, paths or every native visual. Ranges below are process minima and maxima, not confidence intervals.</p>
  </details>`}</section>`;
}
function bindStudy(target) {
  const operation = target.querySelector('#studyOperation');
  if (!operation) return;
  const metric = target.querySelector('#studyMetric');
  function paint() {
    const rows = study[operation.value];
    const key = metric.value === 'ratio' ? 'multiple' : 'median';
    const maximum = Math.max(...Object.values(rows).map(r => r[key]));
    target.querySelector('#studyBars').innerHTML = `<div class="bench-heading"><strong>${key === 'median' ? 'Visible window changes per second' : 'Update rate relative to QtAgg'}</strong><span>Higher is better</span></div>` + Object.entries(rows).map(([name, row]) =>
      `<div class="result-bar"><div>${studyNames[name]}<strong>${key === 'median' ? row.median.toFixed(3) + (operation.value === 'window' ? ' FPS' : '/s') : fmt(row.multiple) + '×'}</strong></div><div class="track"><i style="width:${100 * row[key] / maximum}%"></i></div><small>Observed range ${Math.min(...row.fps).toFixed(3)}–${Math.max(...row.fps).toFixed(3)} updates/s · ${row.fps.length} runs</small></div>`).join('');
  }
  operation.onchange = metric.onchange = paint;
  paint();
}

export async function performancePage(target, compact = false) {
  target.innerHTML = compact ? studySection(true) : `<section class="wrap library perf">${studySection(false)}<div id="archive">Loading earlier benchmarks…</div></section>`;
  bindStudy(target);
  if (compact) return;
  const archive = target.querySelector('#archive');
  let data;
  try {
    data = await resource('performance.json');
  } catch {
    archive.textContent = 'Earlier benchmark data is unavailable in this build.';
    return;
  }
  if (!archive.isConnected) return;
  // Keep the older multi-workload matrix separate from the current wheel run.
  const { cases, environment, settings, issues } = data.archive ?? data;
  const run = data.authored;
  const summary = run?.settings ?? settings;
  const draft = issues.length > 0;
  const groups = [...new Set(cases.map((c) => c.workload))];
  let current = cases.find((c) => c.workload === 'scatter' && c.size === 1000000) ?? cases[0];
  const host = html(summary.host_label.replace(/^,/, environment.cpu + ','));
  const detail = `<h2>Earlier desktop measurements</h2>
  ${draft ? '<small>Local draft</small>' : ''}
  <p>During zoom, VisPy2 reuses the scene on the GPU. For data updates, both libraries move every point from Python. These are early results. We regularly profile rendering, optimize the slowest steps and rerun the benchmarks.</p>
  ${frameCards(data.fps)}
  <div class="runmeta"><small>${host} · ${summary.pixels.join(' × ')} px · Median window FPS${run ? ' · ' + html(data.date) : ''}</small>
  <small>We count changes in a sampled window patch on a virtual display. Mouse input and monitor refresh are excluded.</small>
  </div>`;
  archive.innerHTML = ` <details class="earlier-benchmarks"><summary>Earlier desktop benchmarks</summary>
 <div class="bench-intro">${detail}
 ${
   data.fps
     ? `<h2>What does FPS measure?</h2>
 <p><b>Data update.</b> Both backends move every point on each frame using Matplotlib’s <code>set_offsets()</code>. The first plot has a different color for each point. The million-point plot has one shared color.</p>
 <p><b>Navigation.</b> The same zoom path runs through axis limits in QtAgg and through the existing GPU scene in VisPy2. This tests view changes with fixed data. It excludes mouse handling.</p>
 <p>Each test runs in ${data.fps.repeats} fresh processes. After ${data.fps.warmup} warmup frames we count ${data.fps.frames} changed window frames over elapsed time. Each frame waits for a new pixel sample on an isolated Linux virtual display. This includes the cost of checking the window and does not measure monitor refresh.</p>`
     : ''
 }
 ${run ? diagnostics(data) : ''}
 <h2>${run ? 'Earlier build · ' : ''}Redraw FPS, startup and memory</h2>
 ${run ? `<p>This separate matrix uses Datoviz ${html(environment.versions.datoviz)}. It predates the RC4 wheel results above.</p>` : ''}
 <p>Compare how many frames each renderer completes per second as the view changes. This suite checks axis limits instead of sampling window pixels.${run ? " The build and environment also differ, so the numbers cannot isolate the effect of any one change." : ""}</p></div>
 <div class="bench-chart">
 <div class="bench-tools"><select aria-label="Workload" id="workload">${groups.map((w) => `<option value="${w}">${workloads[w]}</option>`).join('')}</select>
 <select aria-label="Data size" id="size"></select>
 <select aria-label="Measurement" id="metric">${Object.entries(metrics)
   .map(([v, [label]]) => `<option value="${v}">${label}</option>`)
   .join('')}</select></div>
 <div id="benchBars" aria-live="polite"></div>
 <small>${html(settings.host_label.replace(/^,/, environment.cpu + ','))} · ${settings.pixels.join(' × ')} px</small>
 ${draft ? '<small class="reviewNote">Preliminary · Image pairs flagged for visual review. Layout and antialiasing differ.</small>' : ''}</div>
 <article class="prose bench-notes">
 <h2>What changed?</h2>
 <p>The first two series use identical Matplotlib plotting calls and update axis limits through pyplot. VisPy2 recompiles the figure on this path and can be slower. To select the native renderer, insert these two lines before importing pyplot.</p>
 <pre>import vispy2
vispy2.enable_matplotlib()</pre>
 <p>The third series measures a different operation. A GSP session updates the camera ranges on the existing scene. This isolates retained navigation from Python edits. The harness drives the view directly, so it excludes mouse handling.</p>
 <h2>How to read the chart</h2>
 <p>Each run uses one frame at a time. Redraw FPS counts completed frames per second over the whole measured loop, including checks of the requested view. It is independent of monitor refresh. Frame timings exclude those checks.</p>
 <p>QtAgg waits for drawing and a Qt paint event. Datoviz pumps a Vulkan frame and waits for device completion. The suite checks accepted frame counts. Neither measures when pixels reach the physical screen.</p>
 <p>First frame includes data generation, plot construction and opening the window after imports. The image workload uses a square array rounded down to the nearest whole side length. Peak RSS covers host memory through the last timed update, including mapped libraries and driver pages. It excludes the later export checks. Dedicated GPU memory is measured separately only when explicitly stated.</p>
 <h2>Experiment</h2><p>${settings.repeats} fresh processes per case in shuffled order. Each discards ${settings.warmup} warmup frames and measures ${settings.frames} updates following the same zoom path. The chart reports median process throughput, first frame and memory, plus pooled frame-time percentiles.</p>
 <p>Input data hashes are checked. The suite captures three additional views and compares image dimensions, ink and coarse structure. Desktop window layouts can occupy different fractions of the same canvas. Results apply to this machine and these workloads.</p>
 <p>${html(environment.system)} · Python ${html(environment.python)}<br>${Object.entries(
   environment.versions,
 )
   .filter(([, v]) => v)
   .map(([k, v]) => html(k + ' ' + v))
   .join(' · ')}</p>
 <p><a href="performance.json" download>Download summaries and limitations</a> · <a href="benchmarks.zip" download>Download Python suite</a></p></article>
 </details>`;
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
