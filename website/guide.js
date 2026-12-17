import { workshop } from './workshop.js';
import { poster } from './ui.js';
import { api, setupApi } from './api.js';
import { coverage, setupCoverage } from './coverage.js';
import { lessons } from './lessons.js';

const credits = `<p>VisPy2, GSP and Datoviz were developed by Cyrille Rossant with help from Nicolas Rougier and Jérôme Étienne.</p><p>We thank the International Brain Laboratory (IBL), IBL Core 2.0, Wellcome, the Simons Foundation and the Chan Zuckerberg Initiative (CZI) for their support. OpenAI, Anthropic and Google generously provided model access for open-source development.</p>
<h2>Open source</h2><p>VisPy2 builds on the work of the VisPy, NumPy and Matplotlib communities.</p><p>VisPy2 uses GSP and the <a href="https://datoviz.org/">Datoviz</a> rendering engine. Python runs in WebAssembly through <a href="https://pyodide.org/">Pyodide</a>. The editor uses CodeMirror.</p><h2>Matplotlib gallery</h2><p>Examples and reference figures are from the <a href="https://matplotlib.org/stable/gallery/">Matplotlib gallery</a>, © Matplotlib Development Team and contributors. Sources are pinned to <a href="https://github.com/matplotlib/matplotlib/tree/d3ca9172e392048ec242b90e8423e88d1a3000b2/galleries/examples">Matplotlib 3.11.2</a>.</p><p>Scripts retain their original source. This site extracts metadata, creates thumbnails and presents alternative GPU renderings. Matplotlib and VisPy2 can differ in tick density, typography, spacing and rendering. The animated cover is a separate WebGL illustration.</p>
  <p><a href="LICENSE-matplotlib.txt">Matplotlib license</a> · <a href="notices.txt">Fonts, icons and editor licenses</a></p>`;

export function guide(main, rows, page, scenes) {
  const mpl = rows.filter((r) => !r.mode);
  const sections = {
    ...lessons,
    ...workshop(scenes, page),
    api: ['API reference', api()],
    coverage: ['Gallery coverage', page === 'coverage' ? coverage(mpl) : ''],
    credits: ['Credits & licenses', credits],
  };
  const groups = [
    ['Start here', ['start', 'installation', 'migration', 'playground', 'agents']],
    ['Plotting', ['matplotlib', 'vispy2', 'native3d', 'scale', 'interaction']],
    ['2D cookbook', ['curves', 'uncertainty', 'distributions', 'encoding', 'rasters', 'panels', 'fields', 'events']],
    ['3D cookbook', ['perspective', 'topology', 'lighting', 'frames', 'surfaces', 'particles', 'flow']],
    ['Sharing', ['notebooks', 'outputs', 'export', 'accuracy']],
    ['Reference', ['api', 'architecture', 'coverage', 'limitations', 'troubleshooting', 'credits']],
  ];
  for (const group of groups) group[1] = group[1].filter(key => sections[key]);
  const ids = groups.flatMap(([, keys]) => keys);
  const id = ids.includes(page) ? page : 'start';
  const [name, body] = sections[id];
  const previous = ids[ids.indexOf(id) - 1];
  const next = ids[ids.indexOf(id) + 1];
  const links = groups.map(([title, keys]) =>
    `<div class="guide-group"><strong>${title}</strong>${keys.map(key =>
      `<a href="#guide/${key}" ${key === id ? 'aria-current="page"' : ''}>${sections[key][0]}</a>`
    ).join('')}</div>`
  );
  const cards = [
    ['first.webp', 'Matplotlib', 'matplotlib'],
    ['samples/learn_scatter_colors.webp', 'Native plots', 'vispy2'],
    ['samples/show_harmonic_sculpture.webp', '3D scenes', 'native3d'],
  ];
  const examples = id === 'start' ? `<div class="guide-examples">${cards.map(([src, title, key]) =>
    `<a href="#guide/${key}"><img ${poster(src)} alt="">${title} ↗</a>`
  ).join('')}</div>` : '';
  const markdown = sections[id] && id === "agents" ? '<p><a href="cookbook.md">Read the cookbook as Markdown</a></p>' : "";
  const more = `<nav class="lab-nav">${previous ? `<a href="#guide/${previous}">← ${sections[previous][0]}</a>` : ''}${next ? `<a href="#guide/${next}">${sections[next][0]} →</a>` : ''}</nav>`;
  main.innerHTML = `<section class="wrap docs"><aside><input type="search" id="guideSearch" aria-label="Find a chapter" placeholder="Find a chapter">${links.join('')}</aside><details class="guide-menu"><summary>Browse documentation</summary>${links.join('')}</details><article class="prose"><h1>${name}</h1>${examples}${markdown}${body}${more}</article></section>`;
  const aside = main.querySelector('.docs aside');
  const current = aside.querySelector('[aria-current]');
  if (current) aside.scrollTop = Math.max(0, current.offsetTop - aside.clientHeight / 2);
  aside.querySelector('input').oninput = (e) => {
    const q = e.target.value.trim().toLowerCase();
    for (const group of aside.querySelectorAll('.guide-group')) {
      for (const a of group.querySelectorAll('a'))
        a.hidden = !a.textContent.toLowerCase().includes(q);
      group.hidden = !group.querySelector('a:not([hidden])');
    }
  };
  if (id === 'api') setupApi(scenes);
  if (id === 'coverage') setupCoverage(mpl);
}
