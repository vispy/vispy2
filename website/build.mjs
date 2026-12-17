import { build } from 'esbuild';
import { mkdir, copyFile, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const out = resolve(process.argv[2] || 'dist');
await mkdir(out, { recursive: true });
await build({
  entryPoints: ['app.js'],
  bundle: true,
  format: 'esm',
  target: 'es2022',
  outfile: out + '/app.js',
  minify: true,
  legalComments: 'eof',
  external: ['./engine/runtime.js', './engine/drp2/*'],
});
for (const name of ['index.html', 'style.css', 'editor.css', 'extra.css', 'mark.svg', 'favicon.svg'])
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
