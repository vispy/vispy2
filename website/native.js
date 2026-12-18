import { $, $$, icon, html, route, badge, image } from './ui.js';
import { heart, search, saved, toggleSaved } from './gallery.js';

export function collection(items) {
  const priority = [
    'show_spiral_galaxy',
    'show_folded_terrain',
    'show_neural_traces',
    'show_seashell',
    'show_cell_microscopy',
  ];
  const rank = (r) => (priority.includes(r.id) ? priority.indexOf(r.id) : 99);
  const byDimension = (d) =>
    items.filter((r) => r.dimension === d).sort((a, b) => rank(a) - rank(b));
  const flat = byDimension('2D'),
    space = byDimension('3D');
  const out = Array.from({ length: Math.max(flat.length, space.length) }, (_, i) => [
    flat[i],
    space[i],
  ])
    .flat()
    .filter(Boolean);
  return out
    .sort((a, b) => Number(b.showcase) - Number(a.showcase))
    .map((r) => ({
      ...r,
      script: r.id,
      collection: true,
      category: r.dimension,
      mode: 'vispy2',
      count: 1,
      index: 0,
      features: [],
      reference: r.live ? r.id + '.webp' : null,
    }));
}
export const nativeCard = (
  r,
) => `<article class="card scene-card" data-dim="${r.dimension}" data-scene="${r.id}"><a href="${route(r)}"><div class="paper">${image(r)}</div>
<div class="meta"><div class="line"><small>${r.dimension} · ${r.showcase ? 'Showcase' : 'Learn'}</small>${badge(r)}</div>
<h3>${html(r.title)}</h3><span>${r.calls
  .filter((m) => !m.startsWith('set_') && !m.startsWith('fit_'))
  .slice(0, 3)
  .map((m) => html(m) + '()')
  .join(' · ')}</span></div></a>${heart(r)}</article>`;
export function nativeGallery(main, items, q) {
  main.innerHTML = `<section class="wrap library native"><div class="librarytop"><div><div class="eyebrow">VisPy2 · Native API</div><h1>Native gallery</h1>
 <p>From a million points to a single line. Explore 2D and 3D scenes built directly with NumPy and VisPy2.</p></div>
 <a class="text-btn" href="#gallery">Matplotlib gallery ${icon('ArrowRight')}</a></div>
 <div class="native-tools"><div class="states">${['All', 'Showcase', 'Learn', '2D', '3D', 'Saved'].map((label) => `<button data-filter="${label}">${label}</button>`).join('')}</div>
 <label class="search">${icon('Search')}<input type="search" id="query" aria-label="Search native gallery" value="${html(q.get('q') || '')}" placeholder="Search examples or methods…"><kbd>/</kbd></label></div>
 <div id="nativeGrid"></div></section>`;
  const grid = $('#nativeGrid');
  function update() {
    const selected = q.get('filter') || 'All';
    $$('[data-filter]').forEach((b) =>
      b.setAttribute('aria-pressed', String(b.dataset.filter === selected)),
    );
    const results = search(items, q.get('q') || '').filter(
      (r) =>
        selected === 'All' ||
        r.dimension === selected ||
        selected === (r.showcase ? 'Showcase' : 'Learn') ||
        (selected === 'Saved' && saved(r.id)),
    );
    grid.innerHTML =
      [true, false]
        .map((group) => {
          const rows = results.filter((r) => r.showcase === group);
          if (!rows.length) return '';
          return `<div class="sectionhead"><h2>${group ? 'Showcase' : 'Learn by example'}</h2><span>${rows.length} scenes</span></div><div class="grid ${group ? 'showroom' : ''}">${rows.map(nativeCard).join('')}</div>`;
        })
        .join('') || '<p>No matching scenes.</p>';
    history.replaceState(null, '', '#native' + (q.size ? '?' + q : ''));
  }
  $('.states').onclick = (e) => {
    const f = e.target.closest('button')?.dataset.filter;
    if (f) {
      q.set('filter', f);
      update();
    }
  };
  $('#query').oninput = (e) => {
    q.set('q', e.target.value);
    update();
  };
  grid.onclick = (e) => {
    const btn = e.target.closest('[data-save]');
    if (!btn) return;
    e.stopPropagation();
    toggleSaved(btn);
    if (q.get('filter') === 'Saved') update();
  };
  update();
}
