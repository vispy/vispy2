import { pythonCode } from './editor.js';
import { first } from './first.mjs';
import { preview } from './preview.js';
import { collection, nativeCard, nativeGallery } from './native.js';
import { performancePage } from './performance.js';
import { copy } from './ui.js';
import {
  $,
  $$,
  icon,
  html,
  get,
  save,
  theme,
  brand,
  button,
  modes,
  route,
  resource,
  previewOnly,
  notice,
  badge,
  image,
} from './ui.js';
import { orbit } from './hero.js';
import { card, gallery, prepare, search, category, toggleSaved, results } from './gallery.js';
import { guide } from './guide.js';
import { studio, closeStudio, studioKey } from './studio.js';

const main = $('#content'),
  dialog = $('#searchBox');
let view,
  params,
  rows,
  scenes,
  dispose,
  previousGallery = '#gallery',
  previousNative = '#native',
  savedY = 0;
document.documentElement.dataset.theme = get('theme', 'dark') === 'light' ? 'light' : 'dark';
const links = {
  native: 'Native gallery',
  gallery: 'Matplotlib',
  playground: 'Playground',
  performance: 'Performance',
  guide: 'Docs',
};
function header() {
  const active = view === 'figure' ? 'gallery' : view === 'scene' ? 'native' : view;
  $('#head').innerHTML = `<div class="wrap bar">${brand}
 <nav aria-label="Primary">${Object.entries(links)
   .map(([k, v]) => `<a href="#${k}" ${k === active ? 'aria-current="page"' : ''}>${v}</a>`)
   .join('')}</nav>
 <div class="tools"><button id="quick" aria-label="Search examples">${icon('Search')}<span>Search</span><kbd>/</kbd></button>
 ${button('theme', 'Switch theme', theme() === 'dark' ? 'Sun' : 'Moon')}
 <a class="icon-btn github" href="https://github.com/vispy/vispy2" title="VisPy2 repository" aria-label="VisPy2 on GitHub"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 22v-3c0-1 .3-1.6.7-2C6 16.5 3 15.1 3 10.1 3 8.5 3.5 7 4.7 6c-.5-1.3-.4-2.7.1-4 1.7 0 3.8 1.2 4.3 1.6a15 15 0 0 1 5.8 0C15.6 3.2 17.4 2 19.2 2c.5 1.3.6 2.7.1 4 1.2 1 1.7 2.5 1.7 4.1 0 5-3 6.4-6.7 6.9.4.4.7 1 .7 2v3M9 20c-4 1-4.3-2.8-6-3"/></svg></a>
 ${button('menu', 'Toggle navigation', 'Menu')}</div></div>`;
  $('#theme').onclick = () => {
    const t = theme() === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = t;
    save('theme', t);
    $('#theme').innerHTML = icon(t === 'light' ? 'Moon' : 'Sun');
  };
  $('#quick').onclick = quick;
  $('#menu').onclick = () => $('#head nav').classList.toggle('open');
  $('#footer').innerHTML =
    `<div class="wrap foot">${brand}<span>GPU plotting for Python</span><a href="#guide/coverage">Coverage</a><a href="#guide/credits">Credits & licenses</a><a href="https://datoviz.org/">Datoviz ${icon('ArrowUpRight', 14)}</a></div>`;
}
function quick() {
  if (view === 'gallery' || view === 'native') {
    $('#query').focus();
    $('#query').select();
    return;
  }
  dialog.innerHTML = `<label class="search">${icon('Search')}<input type="search" aria-label="Search" placeholder="Find an example or function…" autocomplete="off"><kbd>Esc</kbd></label><div class="matches"></div>`;
  const input = $('input', dialog);
  let active = 0;
  function list() {
    const out = search([...scenes, ...rows], input.value);
    $('.matches', dialog).innerHTML =
      out
        .slice(0, 7)
        .map(
          (r) =>
            `<a href="${route(r)}">${image(r)}<div><strong>${html(r.title)}</strong><small>${html(category(r))}</small></div>${badge(r)}</a>`,
        )
        .join('') +
      `<a href="#gallery?q=${encodeURIComponent(input.value)}">Search Matplotlib ${icon('ArrowRight')}</a><a href="#native?q=${encodeURIComponent(input.value)}">Search native gallery ${icon('ArrowRight')}</a>`;
    active = 0;
    highlight();
  }
  function highlight() {
    $$('.matches a', dialog).forEach((a, i) => a.classList.toggle('focus', i === active));
  }
  input.oninput = list;
  input.onkeydown = (e) => {
    const items = $$('.matches a', dialog);
    if (e.key === 'Enter') {
      items[active]?.click();
      e.preventDefault();
    }
    if (['ArrowDown', 'ArrowUp'].includes(e.key)) {
      active = (active + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      highlight();
      items[active].scrollIntoView({ block: 'nearest' });
      e.preventDefault();
    }
  };
  dialog.onclick = (e) => {
    if (e.target === dialog || e.target.closest('a')) dialog.close();
  };
  list();
  dialog.showModal();
  input.focus();
}
function home() {
  const plots = rows.filter((r) => !r.mode);
  const scripts = new Set(plots.map((r) => r.script)).size,
    total = plots.length;
  const desktop = plots.filter((r) => r.native).length,
    browser = plots.filter((r) => r.live).length;
  const featured = rows.filter((r) => r.live && !r.mode).slice(0, 4);
  main.innerHTML = `<section class="intro"><div class="wrap mast">
 <div class="copy">
 <a class="eyebrow release" href="#guide/coverage"><i class="dot"></i> ${previewOnly ? 'Gallery preview · Python disabled' : 'Scientific visualization in Python'} ${icon('ChevronRight', 14)}</a>
 <h1>Python plots.<br><em>GPU speed.</em></h1>
 <p>Bring your Matplotlib plots to the GPU. Or build interactive 2D and 3D scenes directly in Python.<br><strong>Vulkan on desktop. WebGPU in your browser.</strong></p>
 <div class="actions"><a class="btn primary" href="#native">Explore gallery ${icon('ArrowRight', 18)}</a><a class="btn" href="#playground">${icon('CodeXml', 19)} ${previewOnly ? 'View Python' : 'Open playground'}</a></div>
 </div>
 <div class="art"><div class="orbit-grid"></div><canvas aria-label="Rotating trefoil knot drawn with a hundred thousand particles. Drag to rotate, scroll to zoom, double-click to reset."></canvas>
 <a class="plotkey" href="#scene/show_trefoil" title="Explore the native Python version of this WebGL illustration"><i></i>Custom WebGL art <span>VisPy2 demo ↗</span></a>
 <div class="arttools"><span>Drag to rotate · Scroll to zoom</span><button class="icon-btn" id="motion" aria-label="Pause animation"><span class="pause">${icon('Pause', 15)}</span><span class="play" hidden>${icon('Play', 15)}</span></button></div></div>
 </div></section>
 <section class="wrap highlights"><div class="sectionhead"><div><div class="eyebrow">Native VisPy2</div><h2>From data to scenes</h2></div><a class="text-btn" href="#native">Native gallery ${icon('ArrowRight')}</a></div>
 <div class="grid featured-scenes">${scenes
   .filter((r) => r.live && r.showcase)
   .slice(0, 4)
   .map(nativeCard)
   .join('')}</div></section>
 <section class="wrap quickstart">
 <div class="quick-title"><div class="eyebrow">Matplotlib on the GPU</div><h2>Add two lines.</h2><p><a class="installation" href="#guide/installation">Install VisPy2</a>, then add the highlighted lines before importing pyplot. Your existing plotting code opens a GPU window on your desktop using Vulkan.</p></div>
 <div class="snippet"><div class="toolbar">${icon('CodeXml')} first_plot.py ${button('copyPlot', 'Copy desktop script', 'Copy')}<a class="btn small primary" href="#playground?example=first">${icon('Play', 14)} Edit in browser</a></div>
 <pre id="starter" class="vz-editor"><mark>${pythonCode('import vispy2\nvispy2.use_matplotlib_backend()')}</mark>

${pythonCode(first.trim())}</pre><small>In the playground, VisPy2 is already set up. Start with your usual Matplotlib imports.</small></div>
 <div class="plot-demo"><div class="plot-frame"><img src="first.webp" loading="lazy" alt="30,000 points forming a spiral, colored from purple to gold"><canvas hidden aria-label="WebGPU scatter plot of the Python example"></canvas></div>
 <div class="zoom-row"><small>30,000 points</small><span>−</span><input type="range" min="0" max="12" value="0" disabled aria-label="Zoom into the spiral"><span>+</span></div>
 ${previewOnly ? '' : '<div class="live-row"><span role="status">Pan and zoom with Python</span><button class="btn small" id="livePlot">Go live</button></div>'}</div></section>
 <section id="speed" class="wrap"></section>
 <section class="wrap mechanism"><div><div class="eyebrow">Under the hood</div><h2>How it works</h2><p>VisPy2 turns your Python plot into a scene described by GSP, the Graphics Server Protocol.</p><p>Datoviz renders interactive plots on the desktop with Vulkan and in the browser with WebAssembly and WebGPU. For publication, the Matplotlib renderer can save supported scenes as SVG, PDF or PNG.</p><a class="text-btn" href="#guide/vispy2">Explore the native API ${icon('ArrowRight')}</a></div>
 <div class="pipeline"><div><a href="#gallery">Matplotlib</a><a href="#native">Native Python</a></div><span>↓</span><a href="#guide/api"><b>VisPy2</b> Python plotting</a><span>↓</span><a href="https://github.com/vispy/gsp/blob/main/SPEC_INDEX.md"><b>GSP</b> Read the specification</a><span>↙　　↘</span><div><a href="https://datoviz.org/"><b>Datoviz</b>Vulkan · WebGPU</a><a href="#guide/installation"><b>Matplotlib</b>SVG · PDF · PNG</a></div></div></section>
 <section class="wrap highlights"><div class="sectionhead"><div><div class="eyebrow">Matplotlib gallery</div><h2>Familiar plots on the GPU</h2></div><a class="text-btn" href="#gallery?show=live">All live examples ${icon('ArrowRight')}</a></div>
 <div class="gallery-progress"><p>We tested ${scripts} plotting examples from the Matplotlib 3.11.2 gallery. They produce ${total} figures. We count each figure separately and will keep working toward 100% coverage over the coming months.</p>
 <a href="#guide/coverage">${[
   ['Desktop · Vulkan', desktop],
   ['Browser · WebGPU', browser],
 ]
   .map(
     ([label, n]) =>
       `<div><span>${label}</span><b>${n} / ${total} · ${((100 * n) / total).toFixed(1)}%</b></div><progress aria-label="${label}" max="${total}" value="${n}"></progress>`,
   )
   .join('')}</a></div>
 <div class="grid">${featured.map(card).join('')}</div></section>
 <section class="wrap"><div class="sectionhead"><h2>Explore by topic</h2><a href="#gallery" class="text-btn">All categories ${icon('ArrowRight')}</a></div>
 <div class="topics">${[
   'lines_bars_and_markers',
   'mplot3d',
   'statistics',
   'images_contours_and_fields',
   'pie_and_polar_charts',
   'subplots_axes_and_figures',
 ]
   .map((c) => {
     const group = rows.filter((r) => r.category === c);
     return `<a href="#gallery?category=${c}">${image(group[0])}<div><strong>${category(group[0])}</strong><small>${group.length} figures</small></div>${icon('ArrowUpRight')}</a>`;
   })
   .join('')}</div></section>`;
  $('#copyPlot').onclick = () => copy($('#starter').textContent);
  performancePage($('#speed'), true);
  const stopOrbit = orbit($('.art canvas'), $('#motion'));
  const stopPlot = preview($('.plot-demo'));
  dispose = () => {
    stopPlot();
    stopOrbit();
  };
}
function show() {
  const [path, query] = location.hash.slice(1).split('?');
  const [next, ...rest] = path.split('/');
  if (next === 'content') {
    main.focus();
    return;
  }
  dispose?.();
  dispose = null;
  closeStudio();
  dialog.close();
  if (view === 'native' && next === 'scene') savedY = scrollY;
  if (view === 'gallery' && next === 'figure') {
    savedY = scrollY;
    previousGallery = history.state?.gallery || previousGallery;
  }
  view = next || 'home';
  params = new URLSearchParams(query);
  header();
  document.body.dataset.view = view;
  document.title = (links[view] || 'GPU plotting for Python') + ' · VisPy2';
  main.focus({ preventScroll: true });
  if (view === 'home') home();
  else if (view === 'gallery') gallery(main, rows, params);
  else if (view === 'performance') performancePage(main);
  else if (view === 'native') nativeGallery(main, scenes, params);
  else if (view === 'scene') {
    const target = scenes.find((r) => r.id === rest[0]);
    if (!target) {
      main.innerHTML = notice('Scene unavailable', 'Choose a native example.');
      return;
    }
    studio(main, {
      row: target,
      rows: scenes,
      group: scenes,
      params,
      previousGallery: previousNative,
    });
  } else if (view === 'guide') {
    guide(main, rows, rest[0]);
  } else if (view === 'playground' || view === 'figure') {
    const target = rows.find((r) => !r.mode && r.script + '/' + r.index === rest.join('/'));
    if (!target && view === 'figure') {
      main.innerHTML = notice('Figure unavailable', 'Choose another example in the gallery.');
      return;
    }
    const group = results(rows, new URLSearchParams(previousGallery.split('?')[1]));
    studio(main, { row: target, rows, group, params, previousGallery });
  } else main.innerHTML = notice('Page not found', 'Use the navigation to return to the gallery.');
  const restore =
    (view === 'native' && location.hash === previousNative) ||
    (view === 'gallery' && location.hash === previousGallery)
      ? savedY
      : 0;
  scrollTo(0, restore);
}
history.scrollRestoration = 'manual';
document.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-save]');
  if (btn) toggleSaved(btn);
  if (view === 'native' && e.target.closest('a')) previousNative = location.hash;
  if (view === 'gallery' && e.target.closest('a')) previousGallery = location.hash;
  if (e.target.closest('.skip')) {
    e.preventDefault();
    main.focus();
  }
});
document.addEventListener('keydown', (e) => {
  if (
    dialog.open ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey ||
    e.isComposing ||
    e.target.closest('input,textarea,select,[contenteditable]')
  )
    return;
  if (e.key === '/') {
    e.preventDefault();
    quick();
  } else if (view === 'figure' || view === 'scene' || view === 'playground') studioKey(e);
});
async function start() {
  const [db, live, native] = await Promise.all([
    resource('catalog.json'),
    resource('live.json'),
    resource('native.json'),
  ]);
  const ok = new Set(live.live);
  rows = db.figures.map((f) => ({
    ...db.scripts[f.script],
    ...f,
    category: f.script.split('/')[0],
    reason: live.reasons[f.id],
    live: ok.has(f.id),
  }));
  scenes = collection(native);
  for (const r of [...rows, ...scenes])
    r.search =
      [r.title, r.script, category(r), modes[r.mode || 'matplotlib'], ...r.features, ...r.calls]
        .join(' ')
        .toLowerCase()
        .replaceAll('_', '_ ') +
      ' ' +
      [r.script, ...r.features, ...r.calls].join(' ').toLowerCase();
  rows = prepare(rows);
  window.addEventListener('hashchange', show);
  show();
}
start().catch((e) => {
  console.error(e);
  main.innerHTML = notice('Could not open VisPy2', e.message);
});
