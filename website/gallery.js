import { $, $$, icon, html, get, save, toast, categories, badge, route, image, previewOnly } from './ui.js';

const labels = ['Introductory', 'Intermediate', 'Advanced'];
const likes = new Set(JSON.parse(get('saved', '[]')));
export const saved = (id) => likes.has(id);
const featured = [
  'mplot3d/surface3d_radial',
  'statistics/hexbin_demo',
  'lines_bars_and_markers/multicolored_line',
  'images_contours_and_fields/tripcolor_demo',
  'style_sheets/dark_background',
  'lines_bars_and_markers/scatter_hist',
  'mplot3d/voxels_rgb',
  'images_contours_and_fields/trigradient_demo',
  'lines_bars_and_markers/horizontal_barchart_distribution',
  'shapes_and_collections/ellipse_demo',
  'style_sheets/bmh',
  'mplot3d/custom_shaded_3d_surface',
  'pie_and_polar_charts/nested_pie',
  'scales/power_norm',
  'statistics/histogram_bihistogram',
  'lines_bars_and_markers/fill_between_demo',
];
export const category = (r) =>
  r.collection
    ? 'Native · ' + r.dimension
    : r.mode
      ? 'Native examples'
      : categories[r.category] || r.category.replaceAll('_', ' ');
export function prepare(rows) {
  const rank = (r) => {
    const i = featured.indexOf(r.script);
    return i < 0 ? 100 : i + 100 * r.index;
  };
  return [...rows].sort(
    (a, b) =>
      rank(a) - rank(b) ||
      Number(b.live) - Number(a.live) ||
      Number(!!b.native) - Number(!!a.native) ||
      a.id.localeCompare(b.id),
  );
}
export function heart(r) {
  const saved = likes.has(r.id);
  const text = saved ? 'Remove from saved' : 'Save example';
  return `<button class="heart icon-btn" data-save="${html(r.id)}" aria-label="${text}" title="${text}" aria-pressed="${saved}">${icon('Heart')}</button>`;
}
export function toggleSaved(btn) {
  const id = btn.dataset.save;
  if (likes.has(id)) likes.delete(id);
  else likes.add(id);
  if (!save('saved', JSON.stringify([...likes]))) toast('Could not save in this browser');
  const parent = btn.parentNode;
  btn.outerHTML = heart({ id });
  $('.heart', parent).focus({ preventScroll: true });
}
export function card(r) {
  const n = r.count > 1 ? `<span class="sheetindex">${r.index + 1} / ${r.count}</span>` : '';
  return `<article class="card"><a href="${route(r)}"><div class="paper">${image(r)}${n}</div>
 <div class="meta"><div class="line"><small>${html(category(r))}</small>${badge(r)}</div>
 <h3 title="${html(r.title)}">${html(r.title)}</h3></div></a>${heart(r)}</article>`;
}
export function search(rows, q) {
  const words = q.toLowerCase().trim().split(/\s+/).filter(Boolean);
  return rows.filter((r) => words.every((w) => r.search.includes(w)));
}
const options = (items, key, params) =>
  Object.entries(items)
    .map(
      ([v, label]) =>
        `<option value="${html(v)}"${params.get(key) === v ? ' selected' : ''}>${html(label)}</option>`,
    )
    .join('');
const select = (key, label, items, q) =>
  `<label class="select"><select aria-label="${label}" data-key="${key}"><option value="">${label}</option>${options(items, key, q)}</select>${icon('ChevronDown', 14)}</label>`;
const states = {
  all: 'All figures',
  get live() { return previewOnly ? 'WebGPU ready' : 'Live WebGPU'; },
  desktop: 'Desktop only',
  ref: 'Reference only',
  missing: 'Unavailable',
  saved: 'Saved',
};
export function results(rows, q) {
  const matches = search(rows, q.get('q') || '').filter((r) => {
    const type = r.live ? 'live' : r.native ? 'desktop' : r.reference ? 'ref' : 'missing';
    const state = q.get('show');
    return (
      (!state || state === 'all' || (state === 'saved' ? likes.has(r.id) : state === type)) &&
      (!q.get('call') || r.calls.includes(q.get('call'))) &&
      (!q.get('category') || q.get('category') === r.category) &&
      (!q.get('source') || q.get('source') === (r.mode || 'matplotlib')) &&
      (!q.get('feature') || r.features.includes(q.get('feature'))) &&
      (!q.get('level') || Number(q.get('level')) === r.level) &&
      (!q.get('dim') || q.get('dim') === (r.category === 'mplot3d' ? '3' : '2'))
    );
  });
  if (q.get('order') === 'az') matches.sort((a, b) => a.title.localeCompare(b.title));
  if (q.get('order') === 'group') matches.sort((a, b) => category(a).localeCompare(category(b)));
  return matches;
}
export function gallery(main, rows, q) {
  const all = rows.filter((r) => !r.mode);
  const features = Object.fromEntries(
    [...new Set(rows.flatMap((r) => r.features))].sort().map((f) => [f, f.replaceAll('_', ' ')]),
  );
  const choices = () =>
    Object.fromEntries(
      Object.entries(categories)
        .filter(([id]) => all.some((r) => r.category === id))
        .map(([id, name]) => [id, name + ' (' + all.filter((r) => r.category === id).length + ')']),
    );
  const advanced = ['feature', 'level', 'dim'].some((k) => q.get(k));
  main.innerHTML = `<section class="wrap library">
 <div class="librarytop"><div><div class="eyebrow">Matplotlib 3.11.2</div><h1>Matplotlib gallery</h1>
 <p>${all.length} figures · ${previewOnly ? 'Compare renders and inspect the source.' : 'Compare renders or try a live plot.'} <a class="text-btn" href="#native">Visit the native gallery →</a></p></div>
 <a href="#guide/coverage" class="coverage"><strong>${all.filter((r) => r.live).length} <span>/ ${all.length}</span></strong><div><i class="dot"></i> ${states.live} ${icon('ArrowUpRight', 15)}</div></a></div>
 <div class="filters"><label class="search">${icon('Search', 19)}<input id="query" type="search" placeholder="Search examples, functions or tags…" value="${html(q.get('q'))}" aria-label="Search gallery"><kbd>/</kbd></label>
 ${select('category', 'All categories', choices(), q)}
 <button id="filters" class="btn" aria-expanded="${advanced}">${icon('SlidersHorizontal')} Filters</button></div>
 <div class="filters more" ${advanced ? '' : 'hidden'}>
 ${select('feature', 'All features', features, q)}${select('level', 'Any difficulty', Object.fromEntries(labels.map((label, i) => [i + 1, label])), q)}
 ${select('dim', '2D & 3D', { 2: '2D', 3: '3D' }, q)}

 </div>
 <div class="states">${Object.entries(states)
   .map(
     ([key, title]) =>
       `<button data-state="${key}">${key === 'saved' ? icon('Heart', 14) : key === 'live' ? '<i class="dot"></i>' : ''}${title}</button>`,
   )
   .join('')}</div>
 <div class="resultshead"><b aria-live="polite" id="found"></b><button class="text-btn" id="clear">Clear filters ${icon('X', 13)}</button>
 ${select('order', 'Featured', { az: 'Title A–Z', group: 'Category' }, q)}</div>
 <div id="grid" class="grid"></div><div class="pagination"></div></section>`;
  const grid = $('#grid');
  function apply() {
    const out = results(rows, q),
      size = 36,
      pages = Math.ceil(out.length / size),
      page = Math.max(1, Math.min(pages, parseInt(q.get('page')) || 1));
    $('#found').textContent =
      out.length +
      ' result' +
      (out.length === 1 ? '' : 's') +
      (q.get('call') ? ' · ' + q.get('call') + '()' : '');
    $('#clear').hidden = ![...q.keys()].some((k) => k !== 'page');
    $$('[data-state]').forEach((b) =>
      b.setAttribute('aria-pressed', String((q.get('show') || 'all') === b.dataset.state)),
    );
    grid.innerHTML =
      out
        .slice((page - 1) * size, page * size)
        .map(card)
        .join('') ||
      '<div class="missing"><h2>No matches</h2><p>Try a different search or clear the filters.</p></div>';
    $('.pagination').innerHTML =
      pages <= 1
        ? ''
        : `<button data-page="${page - 1}" class="btn" ${page === 1 ? 'disabled' : ''}>${icon('ChevronLeft')} Previous</button>Page ${page} of ${pages}<button data-page="${page + 1}" class="btn" ${page === pages ? 'disabled' : ''}>Next ${icon('ChevronRight')}</button>`;
    const hash = '#gallery' + (q.size ? '?' + q : '');
    history.replaceState({ gallery: hash }, '', hash);
  }
  function change(key, v) {
    if (key !== 'page') q.delete('page');
    if (v) q.set(key, v);
    else q.delete(key);
    apply();
  }
  $('#query').oninput = (e) => change('q', e.target.value);
  $$('[data-key]').forEach((el) => (el.onchange = () => change(el.dataset.key, el.value)));
  $('#filters').onclick = (e) => {
    const more = $('.more');
    more.hidden = !more.hidden;
    e.currentTarget.setAttribute('aria-expanded', String(!more.hidden));
  };
  $('#clear').onclick = () => {
    q = new URLSearchParams();
    $('#query').value = '';
    $$('[data-key]').forEach((el) => (el.value = ''));
    apply();
  };
  $('.states').onclick = (e) => {
    const b = e.target.closest('button');
    if (b) change('show', b.dataset.state === 'all' ? '' : b.dataset.state);
  };
  $('.pagination').onclick = (e) => {
    const b = e.target.closest('button');
    if (b) {
      change('page', b.dataset.page);
      $('.filters').scrollIntoView({ block: 'start' });
    }
  };
  grid.onclick = (e) => {
    const btn = e.target.closest('[data-save]');
    if (!btn) return;
    e.stopPropagation();
    toggleSaved(btn);
    if (q.get('show') === 'saved') apply();
  };
  apply();
}
