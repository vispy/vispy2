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
  dispose,
  previousGallery = '#gallery',
  savedY = 0;
document.documentElement.dataset.theme = get('theme', 'dark') === 'light' ? 'light' : 'dark';
const links = { gallery: 'Gallery', playground: 'Playground', guide: 'Docs' };
function header() {
  const active = view === 'figure' ? 'gallery' : view;
  $('#head').innerHTML = `<div class="wrap bar">${brand}<span class="preview">Preview</span>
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
  if (view === 'gallery') {
    $('#query').focus();
    $('#query').select();
    return;
  }
  dialog.innerHTML = `<label class="search">${icon('Search')}<input type="search" aria-label="Search" placeholder="Find an example or function…" autocomplete="off"><kbd>Esc</kbd></label><div class="matches"></div>`;
  const input = $('input', dialog);
  let active = 0;
  function list() {
    const out = search(rows, input.value);
    $('.matches', dialog).innerHTML =
      out
        .slice(0, 7)
        .map(
          (r) =>
            `<a href="${route(r)}">${image(r)}<div><strong>${html(r.title)}</strong><small>${html(category(r))}</small></div>${badge(r)}</a>`,
        )
        .join('') +
      `<a href="#gallery?q=${encodeURIComponent(input.value)}">See all ${out.length} results ${icon('ArrowRight')}</a>`;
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
  const featured = rows.filter((r) => r.live && !r.mode).slice(0, 4);
  main.innerHTML = `<section class="intro"><div class="wrap mast">
 <div class="copy">
 <a class="eyebrow release" href="#guide/coverage"><i class="dot"></i> VisPy2 developer preview ${icon('ChevronRight', 14)}</a>
 <h1>Python plots.<br><em>GPU speed.</em></h1>
 <p>Bring your Matplotlib figures to life with VisPy2. Explore, edit and run Python plots on your GPU, right in the browser.</p>
 <div class="actions"><a class="btn primary" href="#gallery">Explore gallery ${icon('ArrowRight', 18)}</a><a class="btn" href="#playground">${icon('CodeXml', 19)} Open playground</a></div>
 </div>
 <div class="art"><div class="orbit-grid"></div><canvas aria-label="Rotating trefoil knot drawn with a hundred thousand particles. Drag to turn it."></canvas>
 <div class="plotkey"><i></i>Trefoil <span>100k particles</span></div>
 <div class="arttools"><span>Drag to rotate</span><button class="icon-btn" id="motion" aria-label="Pause animation"><span class="pause">${icon('Pause', 15)}</span><span class="play" hidden>${icon('Play', 15)}</span></button></div></div>
 </div></section>
 <section class="wrap highlights"><div class="sectionhead"><div><div class="eyebrow">From the gallery</div><h2>Featured plots</h2></div><a class="text-btn" href="#gallery?show=live">All live examples ${icon('ArrowRight')}</a></div>
 <div class="grid">${featured.map(card).join('')}</div></section>
 <section class="wrap quickstart"><div><div class="eyebrow">Get started</div><h2>Start with a line.</h2><p>Keep the pyplot calls you know. VisPy2 translates the figure into a GPU scene. Drag to pan and scroll to zoom without running the script again.</p><a class="text-btn" href="#guide">Read the guide ${icon('ArrowRight')}</a></div>
 <div class="snippet"><div class="toolbar">${icon('CodeXml')} first_plot.py <a class="btn small primary" href="#playground?example=first">${icon('Play', 14)} Try it</a></div>
 <pre><b>import</b> matplotlib.pyplot <b>as</b> plt
<b>import</b> numpy <b>as</b> np

x = np.linspace(<i>0</i>, <i>4</i> * np.pi, <i>10_000</i>)
plt.plot(x, np.sin(x))
plt.show()</pre></div></section>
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
  dispose = orbit($('.art canvas'), $('#motion'));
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
  else if (view === 'guide') guide(main, rows, rest[0]);
  else if (view === 'playground' || view === 'figure') {
    const target = rows.find((r) => !r.mode && r.script + '/' + r.index === rest.join('/'));
    if (!target && view === 'figure') {
      main.innerHTML = notice('Figure unavailable', 'Choose another example in the gallery.');
      return;
    }
    const group = results(rows, new URLSearchParams(previousGallery.split('?')[1]));
    studio(main, { row: target, rows, group, params, previousGallery });
  } else main.innerHTML = notice('Page not found', 'Use the navigation to return to the gallery.');
  const restore = view === 'gallery' && location.hash === previousGallery ? savedY : 0;
  scrollTo(0, restore);
}
history.scrollRestoration = 'manual';
document.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-save]');
  if (btn) toggleSaved(btn);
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
  } else if (view === 'figure' || view === 'playground') studioKey(e);
});
async function start() {
  const [db, live] = await Promise.all([resource('catalog.json'), resource('live.json')]);
  const ok = new Set(live.live);
  rows = db.figures.map((f) => ({
    ...db.scripts[f.script],
    ...f,
    category: f.script.split('/')[0],
    reason: live.reasons[f.id],
    live: ok.has(f.id),
  }));
  const names = {
    vispy2: 'A sampled sine wave',
    gsp: 'Color and position',
    datoviz: 'Point cloud',
  };
  for (const mode of Object.keys(names))
    rows.push({
      id: mode,
      mode,
      script: mode,
      category: 'native',
      title: names[mode],
      live: ok.has(mode),
      features: [],
      calls: [],
      level: mode === 'vispy2' ? 1 : 3,
    });
  for (const r of rows)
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
