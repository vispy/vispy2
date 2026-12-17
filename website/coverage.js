import { html, categories, route, image } from './ui.js';
const states = ['live', 'desktop', 'ref', 'missing'];
const labels = ['Live WebGPU', 'Desktop only', 'Reference only', 'Unavailable'];
const kind = (r) => (r.live ? 0 : r.native ? 1 : r.reference ? 2 : 3);
const pct = (n, total) => ((100 * n) / total).toFixed(1) + '%';
const counts = (group) => states.map((_, i) => group.filter((r) => kind(r) === i).length);
export function coverage(rows) {
  const groups = Array.from(new Set(rows.map((r) => r.category))).map((key) => ({
    key,
    rows: rows.filter((r) => r.category === key),
  }));
  const tally = counts(rows);
  const metrics = [
    ['Desktop Vulkan', tally[0] + tally[1]],
    ['Browser WebGPU', tally[0]],
  ];
  const calls = [
    'plot',
    'scatter',
    'bar',
    'errorbar',
    'hist',
    'imshow',
    'fill_between',
    'contour',
    'pcolormesh',
    'plot_surface',
    'quiver',
    'legend',
  ];
  function table(items, link) {
    return items
      .map(({ key, rows: group }) => {
        const [live, desktop] = counts(group);
        return `<a class="cov-row" href="#gallery?${link}=${key}"><span>${html(link === 'q' ? key + '()' : categories[key] || key.replaceAll('_', ' '))}</span><span class="meter">${counts(
          group,
        )
          .map((n, i) => `<i class="c${i}" style="width:${pct(n, group.length)}"></i>`)
          .join('')}</span><small>${live} / ${live + desktop} / ${group.length}</small></a>`;
      })
      .join('');
  }
  return `<p>Every square represents one figure in the Matplotlib 3.11.2 plotting gallery. A script can generate several figures. Native VisPy2 scenes have a <a href="#native">separate gallery</a>.</p>
 <div class="cov-summary">${metrics.map(([label, n], i) => `<div><b>${label}</b><strong>${pct(n, rows.length)}</strong><span class="meter"><i class="c${1 - i}" style="width:${pct(n, rows.length)}"></i></span>${n} of ${rows.length} figures</div>`).join('')}</div>
 <div class="legend">${labels.map((l, i) => `<a href="#gallery?show=${states[i]}"><i class="c${i}"></i>${l} · ${tally[i]}</a>`).join('')}</div>
 <div class="mosaic">${groups
   .flatMap((g) => g.rows)
   .map(
     (r) =>
       `<a href="${route(r)}" class="c${kind(r)}" data-id="${r.id}" aria-label="${html(r.title)} · ${r.index + 1} · ${labels[kind(r)]}"></a>`,
   )
   .join('')}</div>
 <div id="covHint" hidden></div>
 <p>Open any square to inspect the figure. Live means that a Linux browser produced a nonblank WebGPU frame. Desktop counts include all verified desktop screenshot pairs. Visual fidelity and interaction can vary. Unavailable entries lack a verified reference.</p>
 <h2>By category</h2><p>Counts show live / desktop / total. Choose a row to explore.</p>${table(
   groups.sort((a, b) => b.rows.length - a.rows.length),
   'category',
 )}
 <h2>By plotting call</h2><p>These groups overlap. Each includes all figures from scripts containing the named call. They measure example coverage, not support for every argument or combination.</p>${table(
   calls
     .map((key) => ({ key, rows: rows.filter((r) => r.calls.includes(key)) }))
     .filter((g) => g.rows.length),
   'call',
 )}`;
}
export function setupCoverage(rows) {
  const el = document.querySelector('.mosaic');
  if (!el) return;
  const hint = document.querySelector('#covHint');
  function show(e) {
    const r = rows.find((x) => x.id === e.target.dataset.id);
    if (!r) return;
    hint.innerHTML =
      image(r) +
      '<b>' +
      html(r.title) +
      '</b><small>' +
      labels[kind(r)] +
      ' · Figure ' +
      (r.index + 1) +
      '</small>';
    const box = e.target.getBoundingClientRect();
    hint.hidden = false;
    hint.style.left = Math.max(8, Math.min(innerWidth - 222, box.left - 100)) + 'px';
    hint.style.top = (box.top > 255 ? box.top - 235 : box.bottom + 8) + 'px';
  }
  el.onpointerover = el.onfocusin = show;
  el.onpointerleave = el.onfocusout = () => {
    hint.hidden = true;
  };
}
