import { pythonCode } from './editor.js';
import { html, resource } from './ui.js';
export function api() {
  return `<p>Signatures from this build of VisPy2. Expand a function for the full type annotations and Python documentation.</p><input class="api-search" type="search" aria-label="Filter the API" placeholder="Find a function or method"><div id="apiList">Loading API…</div>`;
}
export async function setupApi() {
  const target = document.querySelector('#apiList');
  if (!target) return;
  const input = document.querySelector('.api-search');
  try {
    const items = await resource('api.json');
    const signatures = new Map(items.map(r => [r, pythonCode(r.group + "." + r.name + r.signature)]));
    function update() {
      const list = items.filter((r) =>
        (r.group + '.' + r.name + ' ' + r.doc).toLowerCase().includes(input.value.toLowerCase()),
      );
      target.innerHTML =
        ['vispy2', 'Figure', 'Axes', 'Axes3D']
          .map((group) => {
            const rows = list.filter((r) => r.group === group);
            return rows.length
              ? `<h2>${group}</h2>` +
                  rows
                    .map(
                      (r) =>
                        `<details id="api-${group}-${r.name}"><summary>${html(r.name)}<span>${html(r.doc.split('\n')[0])}</span></summary><pre class="vz-editor">${signatures.get(r)}</pre><div>${html(r.doc)}</div></details>`,
                    )
                    .join('')
              : '';
          })
          .join('') || '<p>No matching API entries.</p>';
    }
    input.oninput = update;
    update();
    const method = new URLSearchParams(location.hash.split('?')[1]).get('method');
    if (method) {
      const entry = document.getElementById('api-' + method);
      if (entry) {
        entry.open = true;
        entry.scrollIntoView();
      }
    }
  } catch {
    target.textContent = 'Unable to load the API index.';
  }
}
