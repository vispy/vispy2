import { api, setupApi } from './api.js';
import { coverage, setupCoverage } from './coverage.js';
import { lessons } from './lessons.js';

const credits = `<p>VisPy2, GSP and Datoviz were developed by Cyrille Rossant with help from Nicolas Rougier and Jérôme Etienne.</p><p>We thank the International Brain Laboratory (IBL), Wellcome, the Simons Foundation and the Chan Zuckerberg Initiative (CZI) for their support. OpenAI, Anthropic and Google generously provided model access for open-source development.</p>
<h2>Open source</h2><p>VisPy2 builds on the work of the VisPy, NumPy and Matplotlib communities.</p><p>VisPy2 uses GSP and the <a href="https://datoviz.org/">Datoviz</a> rendering engine. Python runs in WebAssembly through <a href="https://pyodide.org/">Pyodide</a>. The editor uses CodeMirror.</p><h2>Matplotlib gallery</h2><p>Examples and reference figures are from the <a href="https://matplotlib.org/stable/gallery/">Matplotlib gallery</a>, © Matplotlib Development Team and contributors. Sources are pinned to <a href="https://github.com/matplotlib/matplotlib/tree/d3ca9172e392048ec242b90e8423e88d1a3000b2/galleries/examples">Matplotlib 3.11.2</a>.</p><p>Scripts retain their original source. This site extracts metadata, creates thumbnails and presents alternative GPU renderings. Matplotlib and VisPy2 can differ in tick density, typography, spacing and rendering. The animated cover is a separate WebGL illustration.</p>
  <p><a href="LICENSE-matplotlib.txt">Matplotlib license</a> · <a href="notices.txt">Fonts, icons and editor licenses</a></p>`;

export function guide(main, rows, page) {
  const mpl = rows.filter((r) => !r.mode);
  const sections = {
    ...lessons,
    api: ['API reference', api()],
    coverage: ['Gallery coverage', page === 'coverage' ? coverage(mpl) : ''],
    credits: ['Credits & licenses', credits],
  };
  const ids = Object.keys(sections);
  const id = ids.includes(page) ? page : 'start';
  const [name, body] = sections[id];
  const next = ids[ids.indexOf(id) + 1];
  const links = ids.map(
    (key) =>
      `<a href="#guide/${key}" ${key === id ? 'aria-current="page"' : ''}>${sections[key][0]}</a>`,
  );
  const more = next ? `<p>Continue to <a href="#guide/${next}">${sections[next][0]}</a></p>` : '';
  main.innerHTML = `<section class="wrap docs"><aside><div class="eyebrow">Documentation</div>${links.join('')}</aside><article class="prose"><h1>${name}</h1>${body}${more}</article></section>`;
  if (id === 'api') setupApi();
  if (id === 'coverage') setupCoverage(mpl);
}
