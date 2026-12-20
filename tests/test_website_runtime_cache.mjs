import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createServer } from 'node:http';
import { test } from 'node:test';
import { loadAsset } from '../website/cache-runtime.mjs';

const integrity = text => 'sha256-' + createHash('sha256').update(text).digest('base64');

test('isolated engine cache verifies hits, repairs corrupt entries and tolerates storage failures', async t => {
  let payload = 'version one';
  const requests = [];
  const server = createServer((req, res) => {
    requests.push(req.url);
    res.end(payload);
  }).listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => server.close());
  const url = `http://127.0.0.1:${server.address().port}/engine/packages.zip`;
  const load = async (version = payload) =>
    Buffer.from(await loadAsset(new URL(url), integrity(version))).toString();

  const entries = new Map();
  const bucket = {
    match: key => entries.get(key.href)?.clone(),
    put: (key, response) => entries.set(key.href, response),
    keys: key => [...entries.keys()].filter(k => k.startsWith(key.origin + key.pathname + '?'))
      .map(url => ({ url })),
    delete: key => entries.delete(key.url),
  };
  globalThis.caches = { open: () => bucket };
  t.after(() => { delete globalThis.caches; });
  assert.equal(await load(), payload);
  assert.equal(await load(), payload);
  assert.equal(requests.length, 1);
  const old = [...entries.keys()][0];
  assert.equal(new URL(old).searchParams.get('integrity'), integrity(payload));

  entries.set(old, new Response('corrupt'));
  assert.equal(await load(), payload);
  assert.equal(requests.length, 2);
  assert.equal(await entries.get(old).clone().text(), payload);
  entries.set('https://example.invalid/another-engine/packages.zip', new Response('unrelated'));
  payload = 'version two';
  assert.equal(await load(), payload);
  assert.equal(entries.has(old), false);
  assert.equal(entries.size, 2);
  assert.equal(requests.length, 3);

  entries.clear();
  await assert.rejects(load('different payload'), /fetch failed/);
  assert.equal(entries.size, 0);
  bucket.put = () => { throw Error('quota exceeded'); };
  assert.equal(await load(), payload);
  bucket.match = () => { throw Error('storage evicted'); };
  assert.equal(await load(), payload);
  delete globalThis.caches;
  assert.equal(await load(), payload);
  await assert.rejects(load('different payload'), /fetch failed/);
});
