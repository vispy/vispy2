'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls) => {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    if (cls) item.className = cls;
    return item;
  };
  const url = path => new URL(path.replace(/^\/+/, ''), document.baseURI).href;
  const percent = (part, total) => total ? (100 * part / total).toFixed(1) : '0.0';
  const figureLink = (figure, text) => {
    const link = node('a', text);
    link.href = `./#gallery/example/${figure.example_id}?figure=${figure.figure_index + 1}`;
    return link;
  };
  const shot = (image, caption, alt) => {
    const figure = node('figure');
    const img = document.createElement('img');
    img.src = url(image); img.alt = alt; img.loading = 'lazy';
    figure.append(img, node('figcaption', caption));
    return figure;
  };

  async function load() {
    $('refresh').disabled = true;
    try {
      const responses = await Promise.all([
        fetch(url('api/review'), {cache: 'no-store'}),
        fetch(url('status-data.json'), {cache: 'no-store'})
      ]);
      if (responses.some(response => !response.ok)) throw new Error('The review server could not supply the status data.');
      const [review, data] = await Promise.all(responses.map(response => response.json()));
      const gallery = review.upstream;
      if (!gallery || !gallery.figures) throw new Error('No gallery batch is configured on this server.');
      const figures = gallery.figures, counts = gallery.counts;
      const total = figures.length, native = figures.filter(f => f.native.status === 'passed').length;
      const verdicts = counts.verdicts || {};
      const candidate = gallery.runs?.[0]?.candidate_id || 'Recorded gallery batch';
      $('freshness').textContent = `Live figures: ${candidate}. Counts read from the served batch when this page loads.`;
      $('freshness').className = 'muted';
      $('metrics').replaceChildren();
      for (const [value, label] of [
        [`${native} / ${total}`, 'Figures with a native capture'],
        [String(verdicts.approve || 0), `Visually approved · ${(verdicts.issue || 0) + (verdicts.reject || 0)} issue/reject · ${counts.awaiting_verdict || 0} awaiting review`],
        [String(total - native), 'Figures without a native capture']
      ]) {
        const card = node('div', undefined, 'metric');
        card.append(node('strong', value), node('span', label)); $('metrics').append(card);
      }
      const track = node('div', undefined, 'track'), fill = node('span');
      fill.style.width = `${percent(native, total)}%`; track.append(fill);
      const progress = node('p', `${percent(native, total)}% of the measured plotting figures render natively.`);
      $('coverage-bar').replaceChildren(track, progress);
      const core = figures.filter(f => data.core_sections.includes(f.example_id.split('/')[0]));
      const coreNative = core.filter(f => f.native.status === 'passed').length;
      $('denominator').textContent = `Measured corpus: ${counts.examples} scripts → ${total} figure outputs. Core plot categories: ${coreNative}/${core.length} figures (${percent(coreNative, core.length)}%). A native capture is recorded separately from visual approval.`;
      $('scope').replaceChildren(
        node('p', `The frozen Matplotlib ${data.matplotlib_version} inventory contains ${data.inventory_pages} gallery pages. The static plotting selection contains ${data.plotting_examples} scripts; ${data.plotting_examples - counts.examples} sources were unavailable. GUI embedding, widgets and other non-plotting pages are outside this selection.`),
        node('p', 'One script can create several figures. That is why roughly 400 plotting examples produce over 700 figure outputs. The percentage above uses those measured figure outputs, not all gallery pages.')
      );
      $('libraries').replaceChildren();
      for (const library of data.libraries) {
        const card = node('article', undefined, 'library'), list = node('ul');
        card.append(node('h3', library.name), node('p', library.role));
        library.missing.forEach(item => list.append(node('li', item)));
        card.append(list); $('libraries').append(card);
      }
      const table = node('table'), head = node('thead'), header = node('tr');
      ['Work area', 'First blocked', 'Main layer', 'Status / examples'].forEach(text => header.append(node('th', text)));
      head.append(header); table.append(head);
      const body = node('tbody');
      const remaining = new Set(figures.filter(f => f.native.status === 'unsupported'));
      const groups = [...data.blockers, {
        name: 'Other unsupported features', pattern: '.*', layer: 'Various',
        explanation: 'The first diagnostic falls outside the groups above.',
        status: 'Needs individual assessment'
      }];
      for (const group of groups) {
        const pattern = new RegExp(group.pattern, 'i');
        const affected = [...remaining].filter(f => pattern.test(f.native.diagnostic || ''));
        affected.forEach(f => remaining.delete(f));
        if (!affected.length) continue;
        const row = node('tr'), topic = node('td');
        topic.append(node('strong', group.name), node('small', group.explanation));
        const amount = node('td', `${affected.length} figures`);
        amount.append(node('small', `${percent(affected.length, total)}% of measured figures`));
        const status = node('td', group.status);
        [...new Set(affected.map(f => f.example_id))].slice(0, 2).forEach(id => {
          status.append(figureLink(affected.find(f => f.example_id === id), id.split('/').pop()));
        });
        row.append(topic, amount, node('td', group.layer), status); body.append(row);
      }
      const runs = figures.filter(f => !['passed', 'unsupported'].includes(f.native.status));
      if (runs.length) {
        const row = node('tr');
        row.append(node('td', 'Failed or skipped runs'), node('td', `${runs.length} figures`),
          node('td', 'Qualification'), node('td', 'Check the run before attributing a missing feature.'));
        body.append(row);
      }
      table.append(body); $('blockers').replaceChildren(table);
      $('work-asof').textContent = `Work summary updated ${new Date(data.updated_at).toLocaleString()}. The gallery counts above are read live.`;
      $('jobs').replaceChildren();
      for (const job of data.work) {
        const card = node('article', undefined, 'job');
        card.append(node('h3', job.name), node('p', job.status), node('p', `ETA / next gate: ${job.eta}`, 'eta'));
        $('jobs').append(card);
      }
      $('failure-examples').replaceChildren();
      for (const example of data.examples) {
        const figure = figures.find(f => f.id === example.id);
        if (!figure || (figure.native.status === 'passed' && !example.nativeIssue)) continue;
        const card = node('article', undefined, 'example');
        const image = figure.native.image_url || figure.reference.image_url;
        if (image) card.append(shot(image, figure.native.image_url ? 'Current native capture · correction pending' : 'Matplotlib target · native rendering unavailable', example.title));
        const copy = node('div', undefined, 'copy');
        copy.append(node('h3', example.title), node('p', example.explanation), figureLink(figure, 'Open figure, source and notes →'));
        if (figure.native.image_url && figure.reference.image_url) {
          const details = node('details'); details.append(node('summary', 'Compare the Matplotlib target'), shot(figure.reference.image_url, 'Matplotlib target', example.title)); copy.append(details);
        }
        if (figure.native.diagnostic) {
          const details = node('details'); details.append(node('summary', 'Current refusal'), node('p', figure.native.diagnostic)); copy.append(details);
        }
        card.append(copy); $('failure-examples').append(card);
      }
    } catch (error) {
      $('freshness').textContent = `${error.message} Use Refresh status to retry.`;
      $('freshness').className = 'error';
    } finally { $('refresh').disabled = false; }
  }
  $('refresh').addEventListener('click', load);
  load();
})();
