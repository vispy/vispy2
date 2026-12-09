'use strict';
// Matplotlib gallery: "Entire gallery" and "Changes report" views. Plain DOM; text
// only ever goes through textContent. app.js owns routing, feedback and autosave;
// this file only reads /api/gallery-inventory and /api/changes-report.
(() => {
  const RENDER = {
    FULL: ['Full', 'Every output figure renders natively and the runner accounted for all of them', '✓'],
    PARTIAL: ['Partial', 'Some figures render natively, or the figure count is not confirmed', '◐'],
    UNSUPPORTED: ['Unsupported', 'The native conversion refused every figure', '✕'],
    FAILED: ['Failed', 'A run or capture failed', '!'],
    NOT_RUN: ['Not run', 'No run evidence for this exact source in the served bundle', '○'],
  };
  const ELIGIBILITY = {
    plotting: ['Plotting', 'Eligible plotting example'],
    mixed: ['Mixed', 'Plotting combined with GUI, events or animation'],
    uncertain: ['Uncertain', 'Eligibility not established'],
    excluded: ['Excluded', 'GUI, backend, widget, event or animation infrastructure'],
  };
  const REVIEW = {approve: 'Approved', issue: 'Issue', reject: 'Rejected', defer: 'Deferred', pending: 'Pending', none: 'Not reviewable'};
  const REVIEW_BADGE = {approve: 'accept', issue: 'issue', reject: 'reject', defer: 'defer', pending: 'pending', none: 'none'};
  const PAGE = 100;
  let inventory = null, inventoryError = null, loading = null, report = null, reportError = null, reportLoading = null;
  let shown = PAGE;

  // Filters live in the hash query so a filtered view can be linked.
  const FILTERS = ['q', 'eligibility', 'rendering', 'review', 'family', 'group'];
  function readFilters() {
    const query = (decodeURIComponent(location.hash.slice(1)).split('?')[1]) || '';
    const params = new URLSearchParams(query);
    const value = {};
    for (const name of FILTERS) value[name] = (params.get(name) || '').slice(0, 200);
    return value;
  }
  function writeFilters(filters) {
    const params = new URLSearchParams();
    for (const name of FILTERS) if (filters[name]) params.set(name, filters[name]);
    const query = params.toString();
    history.replaceState(null, '', `#gallery/all${query ? `?${query}` : ''}`);
  }

  async function load(ctx, force) {
    if (loading) return loading;
    if (inventory && !force) return inventory;
    loading = (async () => {
      try { inventory = await ctx.request('/api/gallery-inventory'); inventoryError = null; }
      catch (error) { inventoryError = error.status === 404 ? 'This server does not provide the gallery inventory (for example a static preview).' : error.message; }
      finally { loading = null; }
      return inventory;
    })();
    return loading;
  }

  const pct = (part, whole) => whole ? `${Math.round((100 * part) / whole)}%` : '—';
  const plural = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`;

  function statusBadge(ctx, status) {
    const [label, help, icon] = RENDER[status] || [status, '', ''];
    const node = ctx.el('span', `badge render-${status.toLowerCase()}`);
    const mark = ctx.el('span', 'status-icon', icon); mark.setAttribute('aria-hidden', 'true');
    node.append(mark, document.createTextNode(label)); node.title = help;
    return node;
  }

  function figureText(r) {
    if (!r.measured_figures) return 'no figures measured';
    const total = r.total_figures == null ? `? (${r.measured_figures} recorded, total unconfirmed)` : r.total_figures;
    return `${r.native_figures} of ${total} figure${r.total_figures === 1 ? '' : 's'} native`;
  }

  function card(ctx, value, label, detail, cls = '') {
    return ctx.add(ctx.el('div', `stat ${cls}`), ctx.el('strong', '', String(value)), ctx.el('span', '', label), detail && ctx.el('small', 'muted', detail));
  }

  function coverageBar(ctx, counts, total, caption) {
    const figure = ctx.el('figure', 'coverage-figure');
    const bar = ctx.el('div', 'coverage-bar');
    const parts = Object.keys(RENDER).map(k => `${RENDER[k][0]} ${counts[k]}`).join(', ');
    bar.setAttribute('role', 'img'); bar.setAttribute('aria-label', `${caption}: ${parts} of ${total}`);
    for (const key of Object.keys(RENDER)) {
      if (!counts[key]) continue;
      const seg = ctx.el('span', `segment render-${key.toLowerCase()}`);
      seg.style.flexGrow = String(counts[key]); seg.title = `${RENDER[key][0]}: ${counts[key]} of ${total}`;
      bar.append(seg);
    }
    if (!total) bar.append(ctx.el('span', 'segment empty', 'No eligible examples yet'));
    const legend = ctx.el('ul', 'coverage-legend');
    for (const key of Object.keys(RENDER)) {
      const item = ctx.el('li'); const swatch = ctx.el('span', `swatch render-${key.toLowerCase()}`); swatch.setAttribute('aria-hidden', 'true');
      ctx.add(item, swatch, ctx.el('span', '', `${RENDER[key][2]} ${RENDER[key][0]}`), ctx.el('strong', '', String(counts[key])), ctx.el('span', 'muted', pct(counts[key], total)));
      item.title = RENDER[key][1]; legend.append(item);
    }
    ctx.add(figure, ctx.el('figcaption', '', caption), bar, legend);
    return figure;
  }

  function pendingSummary(ctx, main, data) {
    const s = data.summary, all = s.rendering_all_rows;
    const section = ctx.panel('Served run evidence', 'No eligibility, families or gallery totals are claimed until the audit is available.');
    section.node.classList.add('inventory-summary');
    section.body.append(coverageBar(ctx, all, s.examples, `Rendering status of the ${plural(s.examples, 'example')} in the served run (100% = ${s.examples} examples, not the gallery)`));
    main.append(section.node);
  }
  function summary(ctx, main, data) {
    if (data.status !== 'available') { pendingSummary(ctx, main, data); return; }
    const s = data.summary, e = s.eligibility, r = s.rendering, f = s.figures;
    const cards = ctx.el('div', 'stats inventory-stats');
    ctx.add(cards,
      card(ctx, s.examples, 'example pages listed', data.audit?.complete_audit ? 'full audit' : 'not a complete audit'),
      card(ctx, e.plotting, 'eligible plotting examples', 'the coverage denominator', 'accept'),
      card(ctx, e.excluded, 'excluded (GUI, events, animation)', 'not counted as unsupported'),
      card(ctx, e.mixed, 'mixed plotting + GUI', 'listed, not in the denominator', 'pending'),
      card(ctx, e.uncertain, 'eligibility uncertain', 'listed, not in the denominator', 'pending'),
    );
    const evidence = ctx.el('div', 'stats inventory-stats');
    ctx.add(evidence,
      card(ctx, s.assessed, `of ${s.eligible} eligible examples run`, 'with evidence for the exact source'),
      card(ctx, r.FULL, 'examples fully native', 'all output figures accounted for', 'accept'),
      card(ctx, r.PARTIAL, 'examples partly native', 'or figure count unconfirmed', 'pending'),
      card(ctx, s.review.approve, 'examples approved', 'every native figure approved', 'accept'),
      card(ctx, `${f.native} / ${f.measured}`, 'output figures native / measured', `${f.approved} approved · ${f.pending} awaiting review`),
    );
    const section = ctx.panel('Coverage', 'Example pages (original scripts) and output figures are counted separately. Static tiers are predictions; only run evidence counts as rendering.');
    section.node.classList.add('inventory-summary');
    ctx.add(section.body, ctx.el('h3', 'sub', 'Inventory: original example pages'), cards, ctx.el('h3', 'sub', 'Actual rendering and review'), evidence,
      coverageBar(ctx, r, s.eligible, `Rendering status of the ${plural(s.eligible, 'eligible plotting example')} (100% = ${s.eligible} examples)`));
    if (s.examples_with_unknown_figure_count) section.body.append(ctx.el('p', 'muted', `${plural(s.examples_with_unknown_figure_count, 'example')} ran without a confirmed total figure count; they are shown as partial, never full.`));
    main.append(section.node);

    const details = ctx.el('div', 'inventory-breakdowns');
    // Families: eligible examples by rendering status.
    const fam = ctx.panel('By plot family', 'Eligible plotting examples per family and their measured rendering status.');
    const table = ctx.el('table', 'inventory-mini'); const head = ctx.el('tr');
    ['Family', 'Eligible', 'Full', 'Partial', 'Unsupported or failed', 'Not run'].forEach(t => head.append(ctx.el('th', '', t)));
    table.append(ctx.add(ctx.el('thead'), head)); const body = ctx.el('tbody');
    for (const [name, c] of Object.entries(s.families)) {
      if (!c.eligible && !c.mixed && !c.uncertain) continue;
      const row = ctx.el('tr'); const link = ctx.el('a', '', name); link.href = '#gallery/all?' + new URLSearchParams({family: name}).toString();
      link.addEventListener('click', (event) => { event.preventDefault(); applyFilter(ctx, {family: name}); });
      const cell = ctx.el('td'); cell.append(link);
      const extra = c.mixed + c.uncertain ? ` (+${c.mixed + c.uncertain} mixed/uncertain)` : '';
      ctx.add(row, cell, ctx.el('td', '', `${c.eligible}${extra}`), ctx.el('td', '', String(c.FULL)), ctx.el('td', '', String(c.PARTIAL)), ctx.el('td', '', String(c.UNSUPPORTED + c.FAILED)), ctx.el('td', '', String(c.NOT_RUN)));
      body.append(row);
    }
    table.append(body); const famWrap = ctx.el('div', 'table-scroll'); famWrap.append(table); fam.body.append(famWrap); details.append(fam.node);
    // Blockers: overlapping populations, never summed.
    const blk = ctx.panel('Most frequent native blockers', 'From actual native refusals of eligible examples.');
    if (s.blockers.length) {
      const list = ctx.el('ol', 'blocker-list'); const max = s.blockers[0].examples;
      for (const b of s.blockers.slice(0, 12)) {
        const item = ctx.el('li'); const meter = ctx.el('span', 'blocker-meter'); meter.setAttribute('aria-hidden', 'true'); meter.style.width = `${Math.max(4, (100 * b.examples) / max)}%`;
        const label = ctx.el('a', '', b.label); label.href = '#gallery/all'; label.addEventListener('click', (event) => { event.preventDefault(); applyFilter(ctx, {q: b.label}); });
        ctx.add(item, ctx.add(ctx.el('span', 'blocker-label'), label), ctx.add(ctx.el('span', 'blocker-count'), meter, ctx.el('strong', '', plural(b.examples, 'example'))));
        list.append(item);
      }
      ctx.add(blk.body, list, ctx.el('p', 'muted co-blocking', `Co-blocking: ${plural(s.co_blocked_examples, 'example')} of ${s.blocked_examples} blocked ${s.co_blocked_examples === 1 ? 'has' : 'have'} more than one blocker, so these counts overlap and must not be added up; fixing one blocker alone may unlock fewer examples.`));
    } else blk.body.append(ctx.el('p', 'muted', 'No native refusals are recorded in the served evidence.'));
    details.append(blk.node);
    const tiers = ctx.panel('Static assessment (prediction)', 'Audit tiers for eligible examples. A tier is an estimate from the source, not native support.');
    tiers.node.classList.add('static-tiers'); const tlist = ctx.el('ul', 'text-list'); const defs = data.audit?.tier_definitions || {}; for (const [tier, n] of Object.entries(s.static_tiers)) { const li = ctx.el('li'); ctx.add(li, ctx.el('strong', '', `${tier}: ${plural(n, 'example')}`), defs[tier] && ctx.el('span', 'muted', ` — ${defs[tier]}`)); tlist.append(li); } tiers.body.append(tlist); details.append(tiers.node);
    main.append(details);
  }

  function rowMatches(row, f) {
    if (f.eligibility && row.eligibility !== f.eligibility) return false;
    if (f.rendering && row.rendering.status !== f.rendering) return false;
    if (f.review && row.review.status !== f.review) return false;
    if (f.family && row.family !== f.family) return false;
    if (f.q) {
      const hay = [row.id, row.title, row.family, row.section, row.eligibility_reason, ...row.tags, ...row.rendering.blockers, ...row.static_missing].join(' ').toLowerCase();
      if (!f.q.toLowerCase().split(/\s+/).filter(Boolean).every(word => hay.includes(word))) return false;
    }
    return true;
  }

  function select(ctx, id, label, options, value) {
    const wrap = ctx.el('div', 'filter'); const text = ctx.el('label', '', label); text.htmlFor = id;
    const node = ctx.el('select'); node.id = id;
    for (const [v, t] of options) { const o = ctx.el('option', '', t); o.value = v; o.selected = v === value; node.append(o); }
    ctx.add(wrap, text, node); return {wrap, node};
  }

  function rowNode(ctx, row) {
    const tr = ctx.el('tr', `inventory-row eligibility-${row.eligibility}`);
    const name = ctx.el('td', 'col-example');
    const title = ctx.el('strong', '', row.title); const id = ctx.el('code', '', row.id);
    ctx.add(name, title, id);
    const links = ctx.el('div', 'row-links');
    const page = ctx.galleryUrl(row.page_url);
    if (page) { const a = ctx.el('a', 'gallery-link small', 'Gallery page ↗'); a.href = page; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.title = `Official Matplotlib gallery page for ${row.id}`; links.append(a); }
    for (const f of row.rendering.figures) {
      if (!ctx.figureExists(f.key)) continue;
      const a = ctx.el('a', 'chip', `Figure ${f.index + 1}${f.outcome === 'native' ? '' : ' · refused'}${f.analysis ? ' · analysis' : ''}`); a.href = ctx.upHash(f.key); links.append(a);
    }
    if (links.childElementCount) name.append(links);
    const family = ctx.el('td', 'col-family'); family.append(ctx.el('span', '', row.family));
    if (row.tags.length) { const tags = ctx.el('span', 'tags'); row.tags.slice(0, 8).forEach(t => tags.append(ctx.el('span', 'tag', t))); if (row.tags.length > 8) tags.append(ctx.el('span', 'tag more', `+${row.tags.length - 8}`)); family.append(tags); }
    const elig = ctx.el('td', 'col-eligibility'); elig.dataset.label = 'Eligibility';
    elig.append(ctx.el('span', `elig elig-${row.eligibility}`, ELIGIBILITY[row.eligibility][0]));
    if (row.eligibility_reason) elig.append(ctx.el('small', 'muted', row.eligibility_reason));
    const stat = ctx.el('td', 'col-static'); stat.dataset.label = 'Static estimate';
    const parts = [row.static_tier && `tier ${row.static_tier}`, row.complexity && `complexity ${row.complexity}`, row.confidence && `confidence ${row.confidence}`, row.estimated_figures != null && `${row.estimated_figures_lower_bound ? '≥' : '~'}${row.estimated_figures} fig. (est.)`].filter(Boolean);
    stat.append(ctx.el('span', 'muted', parts.join(' · ') || 'not assessed'));
    const rend = ctx.el('td', 'col-render'); rend.dataset.label = 'Rendering';
    ctx.add(rend, statusBadge(ctx, row.rendering.status), ctx.el('small', '', figureText(row.rendering)));
    row.rendering.notes.forEach(n => rend.append(ctx.el('small', 'muted note', n)));
    if (row.audit_observed) rend.append(ctx.el('small', 'muted note', `Audit saw in another run: ${row.audit_observed} (not served here, not counted)`));
    const rev = ctx.el('td', 'col-review'); rev.dataset.label = 'Review';
    rev.append(row.review.status === 'none' ? ctx.el('span', 'muted', '—') : ctx.badge(REVIEW_BADGE[row.review.status], REVIEW[row.review.status]));
    const missing = ctx.el('td', 'col-missing'); missing.dataset.label = 'Missing features';
    const observed = row.rendering.blockers, predicted = row.static_missing;
    if (observed.length) { const l = ctx.el('ul', 'compact'); observed.slice(0, 6).forEach(b => l.append(ctx.el('li', '', b))); missing.append(ctx.el('small', 'muted', 'Observed:'), l); }
    if (predicted.length) { const l = ctx.el('ul', 'compact predicted'); predicted.slice(0, 6).forEach(b => l.append(ctx.el('li', '', b))); missing.append(ctx.el('small', 'muted', 'Predicted (static):'), l); }
    if (!observed.length && !predicted.length) missing.append(ctx.el('span', 'muted', '—'));
    ctx.add(tr, name, family, elig, stat, rend, rev, missing);
    return tr;
  }

  function groupKey(row, group) {
    if (group === 'complexity') return row.complexity ? `Complexity ${row.complexity}` : 'Complexity not assessed';
    if (group === 'family') return row.family;
    if (group === 'blocker') return row.rendering.blockers[0] || (row.rendering.status === 'NOT_RUN' ? 'Not run yet' : 'No observed blocker');
    return '';
  }

  function results(ctx, container, data, f) {
    const rows = data.rows.filter(row => rowMatches(row, f));
    container.replaceChildren();
    const status = ctx.el('p', 'muted result-count');
    status.setAttribute('role', 'status');
    status.textContent = `${rows.length} of ${data.rows.length} example pages match${rows.length > shown ? `; showing the first ${shown}` : ''}.`;
    container.append(status);
    if (!rows.length) { container.append(ctx.el('div', 'empty-state', 'No example matches these filters. Clear a filter or the search text.')); return; }
    const table = ctx.el('table', 'inventory-table');
    const head = ctx.el('tr'); ['Example', 'Family and tags', 'Eligibility', 'Static estimate', 'Rendering (measured)', 'Review', 'Missing features'].forEach(t => { const th = ctx.el('th', '', t); th.scope = 'col'; head.append(th); });
    table.append(ctx.add(ctx.el('thead'), head));
    const sorted = f.group ? [...rows].sort((a, b) => groupKey(a, f.group).localeCompare(groupKey(b, f.group))) : rows;
    let body = ctx.el('tbody'), current = null;
    for (const row of sorted.slice(0, shown)) {
      const key = groupKey(row, f.group);
      if (f.group && key !== current) {
        current = key; if (body.childElementCount) table.append(body); body = ctx.el('tbody');
        const count = sorted.filter(r => groupKey(r, f.group) === key).length;
        const tr = ctx.el('tr', 'group-row'); const th = ctx.el('th', '', `${key} · ${plural(count, 'example')}`); th.colSpan = 7; th.scope = 'rowgroup'; tr.append(th); body.append(tr);
      }
      body.append(rowNode(ctx, row));
    }
    table.append(body);
    const scroller = ctx.el('div', 'table-scroll'); scroller.append(table); container.append(scroller);
    if (rows.length > shown) container.append(ctx.button(`Show ${Math.min(PAGE, rows.length - shown)} more`, () => { shown += PAGE; results(ctx, container, data, f); }, 'quiet show-more'));
  }

  let activeCtx = null;
  function applyFilter(ctx, change) {
    const f = {...readFilters(), ...change}; writeFilters(f); shown = PAGE;
    const main = document.querySelector('#main .gallery-view'); if (!main) return; main.replaceChildren(); renderAll(main, ctx);
    document.querySelector('.inventory-filters')?.scrollIntoView({block: 'start'});
  }

  function audited(ctx, main, data) {
    const a = data.audit; const box = ctx.el('section', 'inventory-source');
    box.setAttribute('aria-label', 'Inventory source');
    const parts = [];
    if (a) parts.push(`${a.kind}${a.matplotlib_version ? ` · Matplotlib ${a.matplotlib_version}` : ''}${a.source_revision ? ` · source ${String(a.source_revision).slice(0, 12)}` : ''}${a.sha256 ? ` · file sha256 ${a.sha256.slice(0, 12)}` : ''}`);
    const runs = data.evidence?.runs || [];
    parts.push(runs.length ? `Rendering evidence: ${runs.map(r => r.candidate_id).join(', ')} (served bundle ${String(data.evidence.ready_sha256 || '').slice(0, 12)})` : 'No run evidence is served.');
    ctx.add(box, ctx.el('p', '', parts.join('. ') + '.'), a?.basis_note && ctx.el('p', 'muted', a.basis_note));
    const revisions = [...new Set(runs.map(r => r.matplotlib_source_revision).filter(Boolean))];
    if (a?.source_revision && revisions.some(r => r !== a.source_revision)) box.append(ctx.el('p', 'revision-warning', `Source revision differs: the audit pins ${String(a.source_revision).slice(0, 12)}, the served run used ${revisions.map(r => String(r).slice(0, 12)).join(', ')}. Evidence is joined only where the script bytes (sha256) are identical.`));
    else if (a?.source_revision && revisions.length) box.append(ctx.el('p', 'muted', `Audit and served run use the same Matplotlib source revision ${String(a.source_revision).slice(0, 12)}.`));
    if (data.problems?.length) { const d = ctx.el('details', 'technical'); d.append(ctx.el('summary', '', `Audit reconciliation notes (${data.problems.length})`)); const l = ctx.el('ul', 'text-list'); data.problems.slice(0, 200).forEach(p => l.append(ctx.el('li', '', p))); d.append(l); box.append(d); }
    main.append(box);
  }

  function renderAll(main, ctx) {
    activeCtx = ctx;
    ctx.intro(main, 'MATPLOTLIB GALLERY', 'Entire gallery', 'Every official gallery page with its eligibility, static estimate, actual VisPy2 rendering and your review, kept as separate columns.');
    if (!inventory && !inventoryError) {
      main.append(ctx.el('div', 'loading', 'Loading the gallery inventory…'));
      load(ctx).then(() => { if (activeCtx === ctx && main.isConnected) { main.replaceChildren(); renderAll(main, ctx); } });
      return;
    }
    if (inventoryError && !inventory) {
      const box = ctx.el('div', 'empty-state'); ctx.add(box, ctx.el('strong', '', 'The inventory could not be loaded.'), ctx.el('p', 'muted', inventoryError), ctx.button('Try again', () => { inventoryError = null; main.replaceChildren(); renderAll(main, ctx); }, 'quiet'));
      main.append(box); return;
    }
    const data = inventory;
    if (data.status !== 'available') {
      const box = ctx.el('section', 'empty-state inventory-pending'); box.setAttribute('role', 'status');
      ctx.add(box, ctx.el('strong', '', 'Inventory pending'), ctx.el('p', '', `The whole-gallery audit is not available: ${data.reason || 'not configured'}.`), ctx.el('p', 'muted', 'Until it is, only examples with served run evidence are listed below. Their eligibility is shown as uncertain, and no gallery-wide totals are claimed.'));
      main.append(box);
    }
    audited(ctx, main, data);
    summary(ctx, main, data);
    const f = readFilters();
    const section = ctx.panel('Examples', 'Search by id, title, tag or blocker. Rows are original example pages; figures are listed per row.');
    const bar = ctx.el('form', 'inventory-filters'); bar.setAttribute('role', 'search'); bar.addEventListener('submit', event => event.preventDefault());
    const search = ctx.el('div', 'filter search'); const input = ctx.el('input'); input.type = 'search'; input.id = 'inventory-search'; input.value = f.q; input.placeholder = 'e.g. legend, bar, statistics/'; input.autocomplete = 'off';
    const searchLabel = ctx.el('label', '', 'Search'); searchLabel.htmlFor = 'inventory-search'; ctx.add(search, searchLabel, input);
    const families = [...new Set(data.rows.map(r => r.family))].sort();
    const controls = [
      select(ctx, 'filter-eligibility', 'Eligibility', [['', 'All'], ...Object.entries(ELIGIBILITY).map(([k, v]) => [k, v[0]])], f.eligibility),
      select(ctx, 'filter-rendering', 'Rendering', [['', 'All'], ...Object.entries(RENDER).map(([k, v]) => [k, v[0]])], f.rendering),
      select(ctx, 'filter-review', 'Review', [['', 'All'], ...Object.entries(REVIEW).map(([k, v]) => [k, v])], f.review),
      select(ctx, 'filter-family', 'Family', [['', 'All'], ...families.map(x => [x, x])], f.family),
      select(ctx, 'filter-group', 'Group by', [['', 'None'], ['complexity', 'Complexity'], ['family', 'Family'], ['blocker', 'First blocker']], f.group),
    ];
    bar.append(search); controls.forEach(c => bar.append(c.wrap));
    const clear = ctx.button('Clear filters', () => { applyFilter(ctx, Object.fromEntries(FILTERS.map(k => [k, '']))); document.querySelector('#inventory-search')?.focus(); }, 'quiet'); bar.append(clear);
    const out = ctx.el('div', 'inventory-results');
    const update = () => {
      const next = {q: input.value.trim(), eligibility: controls[0].node.value, rendering: controls[1].node.value, review: controls[2].node.value, family: controls[3].node.value, group: controls[4].node.value};
      writeFilters(next); shown = PAGE; results(ctx, out, data, next);
    };
    let timer; input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(update, 150); });
    controls.forEach(c => c.node.addEventListener('change', update));
    ctx.add(section.body, bar, out); main.append(section.node);
    results(ctx, out, data, f);
  }

  // Changes report ---------------------------------------------------------
  async function loadReport(ctx) {
    if (reportLoading) return reportLoading;
    reportLoading = (async () => {
      try { report = await ctx.request('/api/changes-report'); reportError = null; }
      catch (error) { reportError = error.status === 404 ? 'This server does not provide the changes report (for example a static preview).' : error.message; }
      finally { reportLoading = null; }
    })();
    return reportLoading;
  }
  // Figure identifiers such as "statistics/bxp#fig00" link to their review pages.
  function linkedText(ctx, text) {
    const frag = document.createDocumentFragment(); const pattern = /([A-Za-z0-9_]+\/[A-Za-z0-9_]+#fig\d{2})/g; let last = 0, m;
    while ((m = pattern.exec(text))) {
      frag.append(document.createTextNode(text.slice(last, m.index)));
      const key = `original:${m[1]}`;
      if (ctx.figureExists(key)) { const a = ctx.el('a', '', m[1]); a.href = ctx.upHash(key); frag.append(a); } else frag.append(document.createTextNode(m[1]));
      last = m.index + m[1].length;
    }
    frag.append(document.createTextNode(text.slice(last))); return frag;
  }
  function markdown(ctx, text) {
    // A deliberately small, safe subset: headings, lists, tables and code as text.
    const root = ctx.el('div', 'report-markdown'); const lines = text.split('\n'); let list = null, table = null, code = null;
    const flush = () => { list = null; table = null; };
    for (const line of lines) {
      if (line.startsWith('```')) { if (code) { code = null; } else { code = ctx.el('pre', 'report-code'); root.append(code); flush(); } continue; }
      if (code) { code.textContent += line + '\n'; continue; }
      const heading = /^(#{1,4})\s+(.*)$/.exec(line);
      if (heading) { flush(); const h = ctx.el(`h${Math.min(6, heading[1].length + 2)}`); h.append(linkedText(ctx, heading[2])); root.append(h); continue; }
      if (/^\s*\|/.test(line)) {
        if (/^\s*\|[\s:|-]+\|\s*$/.test(line)) continue;
        if (!table) { table = ctx.el('table', 'inventory-mini report-table'); const wrap = ctx.el('div', 'table-scroll'); wrap.append(table); root.append(wrap); list = null; }
        const tr = ctx.el('tr'); line.trim().replace(/^\||\|$/g, '').split('|').forEach(cell => { const td = ctx.el(table.rows.length ? 'td' : 'th'); td.append(linkedText(ctx, cell.trim())); tr.append(td); }); table.append(tr); continue;
      }
      const item = /^\s*(?:[-*]|\d+\.)\s+(.*)$/.exec(line);
      if (item) { if (!list) { list = ctx.el('ul', 'text-list'); root.append(list); table = null; } const li = ctx.el('li'); li.append(linkedText(ctx, item[1])); list.append(li); continue; }
      flush();
      if (line.trim()) { const p = ctx.el('p'); p.append(linkedText(ctx, line)); root.append(p); }
    }
    return root;
  }
  function renderChanges(main, ctx) {
    activeCtx = ctx;
    ctx.intro(main, 'MATPLOTLIB GALLERY', 'Changes report', 'What changed in GSP, VisPy2 and Datoviz to render original gallery scripts, as reported by the integration owner. Screenshot review does not qualify interaction or other platforms.');
    if (!report && !reportError) {
      main.append(ctx.el('div', 'loading', 'Loading the changes report…'));
      loadReport(ctx).then(() => { if (activeCtx === ctx && main.isConnected) { main.replaceChildren(); renderChanges(main, ctx); } });
      return;
    }
    if (!report) { main.append(ctx.add(ctx.el('div', 'empty-state'), ctx.el('strong', '', 'The report could not be loaded.'), ctx.el('p', 'muted', reportError))); return; }
    if (report.status !== 'available') {
      const box = ctx.el('section', 'empty-state'); box.setAttribute('role', 'status');
      ctx.add(box, ctx.el('strong', '', 'Report pending'), ctx.el('p', 'muted', `No changes report is available yet: ${report.reason}.`)); main.append(box); return;
    }
    const meta = ctx.el('section', 'inventory-source');
    ctx.add(meta, ctx.el('p', '', [report.state && `Status: ${report.state}`, report.updated && `Updated ${report.updated}`, report.sha256 && `sha256 ${report.sha256.slice(0, 12)}`].filter(Boolean).join(' · ') || 'Report metadata not recorded.'));
    main.append(meta);
    if (report.overview) { const p = ctx.panel('Overview'); const para = ctx.el('p'); para.append(linkedText(ctx, report.overview)); p.body.append(para); main.append(p.node); }
    if (report.changes?.length) {
      const p = ctx.panel('Changes', `${report.changes.length} entries.`);
      const columns = [...new Set(report.changes.flatMap(c => Object.keys(c)))].slice(0, 8);
      const table = ctx.el('table', 'inventory-mini report-table'); const head = ctx.el('tr'); columns.forEach(c => head.append(ctx.el('th', '', c.replace(/_/g, ' ')))); table.append(ctx.add(ctx.el('thead'), head));
      const body = ctx.el('tbody'); for (const change of report.changes) { const tr = ctx.el('tr'); columns.forEach(c => { const td = ctx.el('td'); td.append(linkedText(ctx, change[c] ?? '')); tr.append(td); }); body.append(tr); } table.append(body);
      const wrap = ctx.el('div', 'table-scroll'); wrap.append(table); p.body.append(wrap); main.append(p.node);
    }
    if (report.markdown) { const d = ctx.el('details', 'technical'); d.open = !report.changes?.length; d.append(ctx.el('summary', '', 'Full report text')); d.append(markdown(ctx, report.markdown)); main.append(d); }
    else if (report.markdown_truncated) main.append(ctx.el('p', 'muted', 'The Markdown report exceeds the display limit and is not shown.'));
  }

  window.GalleryViews = {
    renderAll, renderChanges,
    // Verdicts change the review column: reload the inventory next time it is shown.
    invalidate() { inventory = null; inventoryError = null; },
  };
})();
