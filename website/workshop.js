import { recipes, recipeSnippets, companionSnippets } from './recipes.mjs';
import { html, poster, route } from './ui.js';
import { pythonCode } from './editor.js';

export function workshop(scenes, active) {
  const section = {};
  for (const [id, [title, first, second, lead, notes, exercise, more]] of Object.entries(recipes)) {
    const find = (key) => scenes.find((row) => row.id === key);
    const a = find(first), b = find(second);
    if (!a || !b) continue;
    const figure = (row) => `<figure>
      <a href="${route(row)}"><img ${poster('samples/' + row.reference, row.lightPoster)} alt="${html(row.title)}"></a>
      <figcaption>${html(row.title)}</figcaption></figure>
      <div class="lab-actions"><a class="btn primary" href="${route(row)}?view=live">Run in browser</a>
      <a class="btn" href="${route(row)}?view=edit">Edit Python</a></div>`;
    const example = (row, excerpts) => `<div class="cookbook-snippets">${excerpts
        .filter(code => row.code.includes(code))
        .map(code => `<pre class="vz-editor">${pythonCode(code)}</pre>`).join('')}</div>
      <details class="lab-source"><summary>Complete desktop Python · ${row.code.split('\n').length} lines</summary>
      <pre class="vz-editor">${pythonCode(row.code + 'plot.show()')}</pre></details>`;
    section[id] = [title, active === id ? `
      <p>${html(lead)}</p>${figure(a)}
      <h2>Read the plot</h2><p>${html(notes)}</p>
      ${example(a, recipeSnippets[id])}
      <h2>Try a change</h2><p>${html(exercise)}</p>
      <h2>${html(b.title)}</h2><p>${html(more)}</p>${figure(b)}
      ${example(b, companionSnippets[second])}
      <h2>API reference</h2><p>${a.calls.map(name => `<a href="#guide/api?method=${a.dimension==='3D'?'Axes3D':'Axes'}-${name}">${name}()</a>`).join(' · ')}</p>` : ''];
  }
  return section;
}
