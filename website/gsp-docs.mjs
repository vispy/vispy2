// Mirror only the public MkDocs output. Keep the preview's ban on inline scripts.
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { dirname, join, relative } from 'node:path';

export async function embedGsp(source, dest) {
  const files = new Set();
  async function emit(path, content) {
    if (files.has(path)) return;
    await mkdir(dirname(join(dest, path)), { recursive: true });
    await writeFile(join(dest, path), content);
    files.add(path);
  }
  for (const rel of await readdir(source, { recursive: true })) {
    const path = rel.replaceAll('\\', '/');
    if (/^(?:[\w-]+\/)*index\.html$/.test(path)) {
      // Preserve the GitHub link without the theme's external stars/releases requests.
      const html = (await readFile(join(source, rel), 'utf8')).replaceAll(' data-md-component="source"', '');
      const root = relative(dirname(rel), '.').replaceAll('\\', '/') || '.';
      const scripts = [];
      const page = html.replace(/<script>([\s\S]*?)<\/script>/g, (_, code) => {
        const hash = createHash('sha256').update(code).digest('hex').slice(0, 20);
        const file = 'assets/bootstrap-' + hash + '.js';
        scripts.push([file, code]);
        return `<script src="${root}/${file}"></script>`;
      });
      for (const [file, code] of scripts) await emit(file, code);
      await emit(path, page);
    } else if (path === 'sitemap.xml' || /^(?:(?:assets|stylesheets)\/[\w./-]+\.(?:png|css|js|svg|woff2)|assets\/fonts\/[A-Z-]+-LICENSE\.txt|assets\/gsp-whitepaper\.pdf|search\/search_index\.json)$/.test(path)) {
      await emit(path, await readFile(join(source, rel)));
    }
  }
  for (const name of ['index.html', 'specification/index.html', 'search/search_index.json']) {
    if (!files.has(name)) throw new Error('Missing built GSP document: ' + name);
  }
  await emit('manifest.json', JSON.stringify([...files].sort()));
}
