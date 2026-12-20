import { recipes } from './recipes.mjs';
import { workshop, relatedExample } from './workshop.js';
import { poster, html, previewOnly } from './ui.js';
import { api, setupApi } from './api.js';
import { coverage, setupCoverage } from './coverage.js';
import { lessons } from './lessons.js';

const credits = `<p>VisPy2, GSP and Datoviz were developed by Cyrille Rossant with help from Nicolas Rougier and Jérôme Étienne.</p><p>We thank the International Brain Laboratory (IBL), IBL Core 2.0, Wellcome, the Simons Foundation and the Chan Zuckerberg Initiative (CZI) for their support. OpenAI, Anthropic and Google generously provided model access for open-source development.</p>
<h2>Open source</h2><p>VisPy2 builds on the work of the VisPy, NumPy and Matplotlib communities.</p><p>VisPy2 uses GSP and the <a href="https://datoviz.org/">Datoviz</a> rendering engine. Python runs in WebAssembly through <a href="https://pyodide.org/">Pyodide</a>. The editor uses CodeMirror.</p><h2>Matplotlib gallery</h2><p>Examples and reference figures are from the <a href="https://matplotlib.org/stable/gallery/">Matplotlib gallery</a>, © Matplotlib Development Team and contributors. Sources are pinned to <a href="https://github.com/matplotlib/matplotlib/tree/d3ca9172e392048ec242b90e8423e88d1a3000b2/galleries/examples">Matplotlib 3.11.2</a>.</p><p>Scripts retain their original source. This site extracts metadata, creates thumbnails and presents alternative GPU renderings. Matplotlib and VisPy2 can differ in tick density, typography, spacing and rendering. The animated cover is a separate WebGL illustration.</p>
  <p><a href="LICENSE-matplotlib.txt">Matplotlib license</a> · <a href="notices.txt">Fonts, icons and editor licenses</a></p>`;

const tutorialSteps = [
  ['learnlines', 'vispy2', 'Lines and points', 'lesson-lines'],
  ['learnerrors', 'vispy2', 'Error bars', 'lesson-errors'],
  ['learnimage', 'vispy2', 'Images and color', 'lesson-image'],
  ['learnpanels', 'vispy2', 'Several panels', 'lesson-panels'],
  ['learnscene', 'native3d', 'Build a scene with VisPy2', 'lesson-scene3d'],
  ['learncamera', 'native3d', 'Control the camera', 'lesson-camera'],
];
const tutorialPages = Object.fromEntries(tutorialSteps.map(([key, chapter, title]) => {
  const body = lessons[chapter][1].split(`<h2>${title}</h2>`)[1]?.split('<h2>')[0];
  if (!body) throw new Error(`Missing tutorial: ${title}`);
  return [key, [title, body]];
}));

export function guide(main, rows, page, scenes, previews = []) {
  const mpl = rows.filter((r) => !r.mode);
  const sections = {
    ...lessons,
    ...workshop([...scenes, ...previews], page),
    ...tutorialPages,
    api: ['API reference', api()],
    coverage: ['Gallery coverage', page === 'coverage' ? coverage(mpl) : ''],
    credits: ['Credits & licenses', credits],
  };
  const groups = [
    ['Getting started', ['start', 'installation', 'playground']],
    ['Tutorials', tutorialSteps.map(([key]) => key)],
    ['User guide', ['matplotlib', 'vispy2', 'native3d', 'migration', 'interaction', 'scale', 'agents']],
    ['Cookbook', ['cookbook']],
    ['2D recipes', ['curves', 'uncertainty', 'distributions', 'encoding', 'rasters', 'panels', 'fields', 'events']],
    ['3D recipes', ['perspective', 'topology', 'lighting', 'frames', 'surfaces', 'particles', 'flow']],
    ['Notebooks and export', ['notebooks', 'outputs', 'export', 'accuracy']],
    ['API reference', ['api', 'coverage', 'limitations', 'troubleshooting']],
    ['Development', ['architecture', 'credits']],
  ];
  for (const group of groups) group[1] = group[1].filter(key => sections[key]);
  if (page === 'cookbook') {
    sections.cookbook = [...sections.cookbook];
    for (const [title, keys] of groups) {
      if (!title.endsWith(' recipes') || !keys.length) continue;
      sections.cookbook[1] += `<h2>${title}</h2><div class="guide-examples cookbook-grid">${keys.map(key => {
        const [label, first] = recipes[key];
        const example = scenes.find(row => row.id === first);
        return `<a href="#guide/${key}"><img loading="lazy" ${poster('samples/' + example.reference, example.lightPoster)} alt=""><span>${html(label)} ↗</span></a>`;
      }).join('')}</div>`;
    }
    sections.cookbook[1] += '<p><a href="cookbook.md">Read the cookbook as Markdown</a></p>';
  }
  const ids = groups.flatMap(([, keys]) => keys);
  const id = ids.includes(page) ? page : 'start';
  const [name, chapter] = sections[id];
  const body = chapter + relatedExample(id, mpl, scenes);
  const previous = ids[ids.indexOf(id) - 1];
  const next = ids[ids.indexOf(id) + 1];
  const developmentLinks = '<a href="https://github.com/vispy/vispy2">Source repository ↗</a><a href="https://github.com/vispy/vispy2/blob/main/docs/installation.md">Build from source ↗</a>';
  const links = groups.map(([title, keys]) =>
    `<div class="guide-group"><strong>${title}</strong>${keys.map(key =>
      `<a href="#guide/${key}" ${key === id ? 'aria-current="page"' : ''}>${sections[key][0]}</a>`
    ).join('')}${title === 'Development' ? developmentLinks : ''}</div>`
  );
  const cards = [
    ['first.webp', 'Matplotlib', 'matplotlib'],
    ['samples/learn_scatter_colors.webp', 'Native plots', 'vispy2'],
    ['samples/show_harmonic_sculpture.webp', '3D scenes', 'native3d'],
  ];
  const tutorialKeys = tutorialSteps.map(([key]) => key);
  const tutorialPath = tutorialKeys.includes(id) ? `<nav class="tutorial-path" aria-label="Tutorials">${tutorialKeys.map((key, index) => `<a href="#guide/${key}" ${key === id ? 'aria-current="page"' : ''}><span>${index + 1}</span>${html(sections[key][0])}</a>`).join('')}</nav>` : '';
  const examples = id === 'start' ? `<div class="guide-examples">${cards.map(([src, title, key]) =>
    `<a href="#guide/${key}"><img ${poster(src)} alt="">${title} ↗</a>`
  ).join('')}</div>` : '';
  const tutorialCards = id === 'start' ? `<nav class="tutorial-cards" aria-label="Tutorials">${tutorialSteps.map(([key, , title, image], index) => `<a href="#guide/${key}"><img src="lessons/${image}.png" alt="${html(title)}" width="800" height="600" loading="lazy"><span>${index + 1}. ${html(title)}</span></a>`).join('')}</nav>` : '';
  const markdown = sections[id] && id === "agents" ? '<p><a href="cookbook.md">Read the cookbook as Markdown</a></p>' : "";
  const more = `<nav class="lab-nav">${previous ? `<a href="#guide/${previous}">← ${sections[previous][0]}</a>` : ''}${next ? `<a href="#guide/${next}">${sections[next][0]} →</a>` : ''}</nav>`;
  main.innerHTML = `<section class="wrap docs"><aside aria-label="Documentation"><input type="search" id="guideSearch" aria-label="Find a chapter" placeholder="Find a chapter">${links.join('')}</aside><details class="guide-menu"><summary>Browse documentation</summary><input type="search" id="guideSearchMobile" style="width:100%;margin:12px 0;padding:10px 12px;border:1px solid var(--line);border-radius:8px;color:var(--ink);background:var(--surface)" aria-label="Find a chapter" placeholder="Find a chapter">${links.join('')}</details><article class="prose"><h1>${name}</h1>${tutorialPath}${examples}${markdown}${body}${tutorialCards}${more}</article></section>`;
  if (previewOnly) {
    const liveSections = main.querySelectorAll('[data-live-guide]');
    liveSections.forEach((section, index) => {
      if (index || id === 'installation') section.remove();
      else section.innerHTML = '<p>Python is disabled in this preview. You can read the code here or <a href="#guide/installation">install VisPy2 on your desktop</a> to run it.</p>';
    });
  }
  const aside = main.querySelector('.docs aside');
  const current = aside.querySelector('[aria-current]');
  if (current) aside.scrollTop = Math.max(0, current.offsetTop - aside.clientHeight / 2);
  for (const navigation of [aside, main.querySelector('.guide-menu')]) {
    navigation.querySelector('input').oninput = (e) => {
      const q = e.target.value.trim().toLowerCase();
      for (const group of navigation.querySelectorAll('.guide-group')) {
        const headingMatches = group.querySelector('strong').textContent.toLowerCase().includes(q);
        for (const a of group.querySelectorAll('a'))
          a.hidden = !headingMatches && !a.textContent.toLowerCase().includes(q);
        group.hidden = !group.querySelector('a:not([hidden])');
      }
    };
  }
  if (id === 'api') setupApi(scenes);
  if (id === 'coverage') setupCoverage(mpl);
}
