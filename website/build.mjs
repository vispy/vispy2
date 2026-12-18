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
for (const name of ['index.html', 'style.css', 'editor.css', 'lesson-playgrounds.css', 'extra.css', 'mark.svg', 'favicon.svg'])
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
import { recipes, recipeSnippets } from './recipes.mjs';
const cookbook = ['# VisPy2 cookbook', 'Run each script separately in a Python environment with the coordinated VisPy2 and Datoviz wheels. The browser versions display the figure automatically.'];
for (const [key, [title, first, second, lead, notes, exercise, more]] of Object.entries(recipes)) {
  cookbook.push('## ' + title, lead, notes, '### Try a change', exercise, more);
  for (const id of [first, second]) {
    const source = await readFile('../examples/native/' + (await findDimension(id)) + '/' + id + '.py', 'utf8');
    if (id === first && (!recipeSnippets[key]?.length || recipeSnippets[key].some(code => !source.includes(code)))) {
      throw new Error('Cookbook excerpts out of sync with ' + first);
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

if (atlas) {
  for (const name of ['first-atlas.csv', 'first-atlas-provenance.json'])
    await copyFile(resolve(atlas, name), out + '/' + name);
} else {
  // Reusing a private output directory must never carry NC inputs into a public build.
  const { rm } = await import('node:fs/promises');
  for (const name of ['first-atlas.csv', 'first-atlas-provenance.json'])
    await rm(out + '/' + name, { force: true });
}

// Baked GPU packets and posters also encode data. Never retain them across modes.
try {
  const baked = JSON.parse(await readFile(out + '/first.json', 'utf8'));
  if (baked.source.includes('first-atlas.csv') !== Boolean(atlas)) {
    const { rm } = await import('node:fs/promises');
    for (const stem of ['first', 'first-light'])
      for (const ext of ['webp', 'bin.br', 'bin.gz', 'json'])
        await rm(`${out}/${stem}.${ext}`, { force: true });
  }
} catch (error) { if (error.code !== 'ENOENT') throw error; }
