import { createHash } from 'node:crypto';
import { firstPlot } from './first.mjs';
import { embedGsp } from './gsp-docs.mjs';
import { build } from 'esbuild';
import { mkdir, copyFile, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const atlas = process.env.VISPY_FIRST_ATLAS;
const out = resolve(process.argv[2] || 'dist');
await mkdir(out, { recursive: true });
if (process.argv[3]) await embedGsp(resolve(process.argv[3]), out + '/gsp');
await build({
  define: { FIRST_ATLAS: JSON.stringify(Boolean(atlas)), GSP_DOCS: JSON.stringify(Boolean(process.argv[3])) },
  entryPoints: ['app.js'],
  bundle: true,
  format: 'esm',
  target: 'es2022',
  outfile: out + '/app.js',
  minify: true,
  legalComments: 'eof',
  external: ['./engine/runtime.js', './engine/drp2/*'],
});
for (const name of [
  'index.html', 'style.css', 'editor.css', 'lesson-playgrounds.css', 'extra.css', 'mark.svg', 'favicon.svg',
  'zoom-comparison.js', 'zoom-comparison.css', 'atlas-zoom.mp4', 'atlas-zoom.webp',
])
  await copyFile(name, out + '/' + name);
// Keep the agent handout readable without loading the JavaScript application.
const workflows = await readFile('../docs/plotting-workflows.md', 'utf8');
await writeFile(
  out + '/plotting-workflows.md',
  workflows.replace(
    /\]\(([a-z0-9-]+\.md)\)/g,
    '](https://github.com/vispy/vispy2/blob/main/docs/$1)',
  ),
);
for (const font of ['manrope', 'inter', 'jetbrains-mono']) {
  const variable = font !== 'jetbrains-mono';
  const base = 'node_modules/@fontsource' + (variable ? '-variable' : '') + '/' + font;
  await copyFile(
    base + '/files/' + font + '-latin-' + (variable ? 'wght' : '400') + '-normal.woff2',
    out + '/' + font + '.woff2',
  );
}
const lock = JSON.parse(await readFile('package-lock.json', 'utf8'));
const notices = [];
for (const key of Object.keys(lock.packages).filter((k) => k && !k.includes('esbuild'))) {
  const name = key.slice('node_modules/'.length);
  for (const file of ['LICENSE', 'LICENSE.txt', 'LICENSE.md', 'OFL.txt']) {
    try {
      notices.push(name + '\n' + (await readFile(key + '/' + file, 'utf8')));
      break;
    } catch {}
  }
}
await writeFile(out + '/notices.txt', notices.join('\n\n'));

// Publish plain, complete examples alongside the interactive chapters.
import { recipes, recipeSnippets, companionSnippets } from './recipes.mjs';
const cookbook = ['# VisPy2 cookbook', 'Run each script separately in a Python environment with the coordinated VisPy2 and Datoviz wheels. The browser versions display the figure automatically.'];
for (const [key, [title, first, second, lead, notes, exercise, more]] of Object.entries(recipes)) {
  cookbook.push('## ' + title, lead, notes, '### Try a change', exercise, more);
  for (const id of [first, second]) {
    const source = await readFile('../examples/native/' + (await findDimension(id)) + '/' + id + '.py', 'utf8');
    const excerpts = id === first ? recipeSnippets[key] : companionSnippets[id];
    if (!excerpts?.length || excerpts.some(code => !code.trim() || !source.includes(code)) ||
        new Set(excerpts).size !== excerpts.length) {
      throw new Error('Cookbook excerpts out of sync with ' + id);
    }
    cookbook.push('### ' + id, '```python\n' + source.trim() + '\n```');
  }
}
await writeFile(out + '/cookbook.md', cookbook.join('\n\n') + '\n');
async function findDimension(id) {
  const { access } = await import('node:fs/promises');
  try {
    await access('../examples/native/plane/' + id + '.py');
    return 'plane';
  } catch (e) {
    if (e.code !== 'ENOENT') throw e;
    return 'space';
  }
}

const { rm } = await import('node:fs/promises');
const atlasFiles = ['first-atlas.csv', 'first-atlas-provenance.json'];
let datasetChanged = false;
if (atlas) {
  const metadata = JSON.parse(await readFile(resolve(atlas, atlasFiles[1]), 'utf8'));
  const csv = await readFile(resolve(atlas, atlasFiles[0]));
  const hash = data => createHash('sha256').update(data).digest('hex');
  if (metadata.rows !== 250000 || metadata.classes !== 34 || hash(csv) !== metadata.sha256)
    throw new Error('Regenerate the 250,000-cell sample with first-atlas.py');
  try {
    datasetChanged = hash(await readFile(resolve(out, atlasFiles[0]))) !== metadata.sha256;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    datasetChanged = true;
  }
  for (const name of atlasFiles) await copyFile(resolve(atlas, name), out + '/' + name);
} else {
  for (const name of atlasFiles) await rm(out + '/' + name, { force: true });
}

// A packet or poster can contain private data even when the CSV is gone.
for (const light of [false, true]) {
  const stem = out + (light ? '/first-light' : '/first');
  try {
    const baked = JSON.parse(await readFile(stem + '.json', 'utf8'));
    if (!datasetChanged && baked.source === firstPlot(light)) continue;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  for (const ext of ['webp', 'bin.br', 'bin.gz', 'json'])
    await rm(stem + '.' + ext, { force: true });
}
