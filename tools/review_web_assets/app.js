'use strict';
(() => {
  const $ = (selector) => document.querySelector(selector);
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text !== undefined) node.textContent = text; return node; };
  const add = (parent, ...children) => { children.filter(Boolean).forEach(child => parent.append(child)); return parent; };
  const drafts = new Map();
  const feedbackTimers = new Map();
  const verdictLabels = {pending: 'Pending', accept: 'Accepted', issue: 'Issue found', defer: 'Deferred'};
  let state, busy = false, logId = null, logText = '', pollTimer, mediaState = 'initial';
  const stateLabels = {initial: 'Initial', pan: 'Pan first panel', update: 'Retained update'};
  const shortHash = (value) => value ? String(value).slice(0, 12) : 'not recorded';
  function recordedLabel(item) {
    const recorded = item.feedback?.recorded;
    if (!recorded) return 'Unreviewed';
    const current = recorded.case_fingerprint === item.fingerprint;
    return `${verdictLabels[recorded.verdict] || recorded.verdict} · ${recorded.timestamp || 'time not recorded'} · ${current ? 'this candidate' : 'earlier candidate'} · case ${shortHash(recorded.case_fingerprint)}`;
  }
  const verdictIcons = {accept:'✓', passed:'✓', issue:'!', failed:'!', defer:'↷', pending:'○'};
  const badge = (value, label) => { const node = el('span', `badge ${value}`); if (verdictIcons[value]) { const icon = el('span','status-icon',verdictIcons[value]); icon.setAttribute('aria-hidden','true'); node.append(icon); } node.append(document.createTextNode(label || verdictLabels[value] || value)); return node; };
  const button = (label, action, cls = '') => { const node = el('button', cls, label); node.type = 'button'; node.addEventListener('click', action); return node; };
  const selectedId = () => { try { return decodeURIComponent(location.hash.slice(1)); } catch { return ''; } };
  const showError = (message) => { $('#notice').textContent = message; $('#notice').hidden = false; $('#connection').textContent = 'Connection issue'; $('#connection').classList.add('error'); };
  const safeUrl = (value) => { if (!value) return null; try { const url = new URL(value.replace(/^\//, ''), document.baseURI); return url.origin === location.origin && ['http:', 'https:'].includes(url.protocol) ? url.href : null; } catch { return null; } };
  const draftPrefix = 'vispy2.review.draft.';
  const draftKey = (id) => `${draftPrefix}${encodeURIComponent(state.candidate?.fingerprint || 'unknown')}.${encodeURIComponent(id)}`;
  function readStoredDraft(key) {
    try {
      const draft = JSON.parse(localStorage.getItem(key));
      return draft && typeof draft.note === 'string' && Object.hasOwn(verdictLabels, draft.verdict) ? draft : null;
    } catch { return null; }
  }
  function getDraft(item) {
    const key = draftKey(item.id);
    if (!drafts.has(key)) {
      const stored = readStoredDraft(key);
      drafts.set(key, stored ? {...stored, dirty: true} : {verdict: item.feedback?.verdict || 'pending', note: item.feedback?.note || '', dirty: false});
    }
    return drafts.get(key);
  }
  function persistDraft(item, draft) {
    try {
      localStorage.setItem(draftKey(item.id), JSON.stringify({case_id: item.id, fingerprint: state.candidate?.fingerprint, note: draft.note, verdict: draft.verdict, updated_at: Date.now()}));
      return true;
    } catch { return false; }
  }
  function earlierDraft(item) {
    try {
      const candidates = [];
      for (let index = 0; index < localStorage.length; index++) {
        const key = localStorage.key(index);
        if (!key?.startsWith(draftPrefix) || key === draftKey(item.id)) continue;
        const stored = readStoredDraft(key);
        if (stored?.case_id === item.id) candidates.push(stored);
      }
      return candidates.sort((a,b) => (b.updated_at || 0) - (a.updated_at || 0))[0];
    } catch { return null; }
  }
  async function request(path, data) {
    const response = await fetch(new URL(path.replace(/^\//, ''), document.baseURI), {cache: 'no-store', ...(data ? {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Review-Token': state.csrf_token}, body: JSON.stringify(data)} : {})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
    return result;
  }
  function acceptState(next) {
    state = next;
    upAcceptState();
    for (const item of state.cases || []) { const draft = drafts.get(draftKey(item.id)); if (draft && !draft.dirty) { draft.note = item.feedback?.note || ''; draft.verdict = item.feedback?.verdict || 'pending'; } }
    document.title = `${state.title || 'VisPy2 release review'}`;
    $('#candidate-label').textContent = state.title || 'VisPy2 release candidate';
    $('#connection').textContent = state.read_only ? 'View-only preview' : 'Connected locally'; $('#connection').classList.remove('error');
    $('#notice').hidden = true;
    if (state.read_only) $('.sidebar-footer').textContent = 'View-only preview · desktop actions and saved assessments are disabled.';
    render(); schedulePoll();
  }
  async function refresh() {
    if (busy) return;
    try { acceptState(await request('/api/review')); } catch (error) { showError(`${error.message} Your unsaved notes are kept in this tab. Use Refresh to try again.`); if (!state) $('#main').replaceChildren(el('div', 'loading', 'The review workspace could not be loaded. Check that the local review server is running, then refresh.')); }
  }
  function schedulePoll() {
    clearTimeout(pollTimer);
    if (state.processes?.some(p => p.status === 'running')) pollTimer = setTimeout(async () => {
      if (busy) { schedulePoll(); return; }
      try {
        const next = await request('/api/review');
        const changed = JSON.stringify(next.processes) !== JSON.stringify(state.processes) || JSON.stringify(next.cases.map(c => c.media)) !== JSON.stringify(state.cases.map(c => c.media));
        if (changed) acceptState(next); else { state = next; schedulePoll(); }
        if (logId) await fetchLogs(logId);
      } catch (error) { showError(`${error.message} Process status could not be refreshed. Your notes are kept in this tab.`); }
    }, 2500);
  }
  async function mutate(path, payload, onSuccess) {
    if (busy) return;
    busy = true;
    document.querySelectorAll('button').forEach(node => { if (!['close-image','refresh'].includes(node.id)) node.disabled = true; });
    try { const next = await request(path, payload); if (onSuccess) onSuccess(); acceptState(next); }
    catch (error) { showError(`${error.message} Your unsaved notes are kept in this tab.`); }
    finally { busy = false; document.querySelectorAll('button').forEach(node => node.disabled = node.dataset.permanentlyDisabled === 'true'); schedulePoll(); }
  }
  function updateFeedbackStatus(item, draft) {
    if (selectedId() !== item.id) return;
    const status = $('#save-status');
    if (status) status.textContent = draft.saving ? 'Saving…' : draft.saveError ? 'Not saved' : draft.dirty ? 'Saving… · draft kept in this browser' : 'Saved assessment';
    const retry = $('#retry-feedback');
    if (retry) retry.hidden = !draft.saveError;
  }
  function queueFeedback(item, immediate = false, observed = {observed_candidate: state.candidate.fingerprint, observed_case: item.fingerprint}) {
    const key = draftKey(item.id), draft = getDraft(item);
    clearTimeout(feedbackTimers.get(key));
    draft.saveError = false;
    persistDraft(item, draft);
    updateFeedbackStatus(item, draft);
    const save = async () => {
      if (!draft.dirty) { feedbackTimers.delete(key); return; }
      if (busy) { feedbackTimers.set(key, setTimeout(save, 100)); return; }
      feedbackTimers.delete(key);
      draft.saving = true;
      updateFeedbackStatus(item, draft);
      const submitted = {case_id:item.id, verdict:draft.verdict, note:draft.note, ...observed};
      let saved = false;
      await mutate('/api/feedback', submitted, () => {
        saved = true;
        draft.dirty = draft.note !== submitted.note || draft.verdict !== submitted.verdict;
        if (!draft.dirty) {
          try { localStorage.removeItem(key); } catch { /* The server has saved the assessment. */ }
        } else persistDraft(item, draft);
      });
      draft.saving = false;
      draft.saveError = !saved;
      updateFeedbackStatus(item, draft);
      if (saved && draft.dirty && !feedbackTimers.has(key)) queueFeedback(item, false, observed);
    };
    if (immediate) void save(); else feedbackTimers.set(key, setTimeout(save, 600));
  }
  // Two public categories: the original Matplotlib gallery (default) and a few GSP / VisPy2 API examples.
  const GALLERY = 'gallery', API = 'api';
  const categoryName = (id) => state.categories?.[id] || (id === API ? 'GSP / VisPy2 examples' : 'Matplotlib gallery');
  function route() {
    const id = selectedId();
    if (!id || id === GALLERY || id === 'overview' || id === 'upstream') return {page: GALLERY};
    if (id === API) return {page: API};
    if (id.startsWith('upstream:')) { const figure = upFigure(id.slice(9)); return figure ? {page: 'figure', figure} : {page: 'retired', id}; }
    const item = state.cases.find(c => c.id === id);
    if (item) return {page: 'example', item};
    return {page: 'retired', id, known: (state.retired_case_ids || []).includes(id) || id.startsWith('batch=') || ['history', 'requests'].includes(id)};
  }
  function renderNavigation() {
    const nav = $('#navigation'); nav.replaceChildren();
    const current = route();
    const inGallery = [GALLERY, 'figure'].includes(current.page), inApi = [API, 'example'].includes(current.page);
    const category = (id, count, active) => { const link = el('a', `nav-category${active ? ' active' : ''}`); link.href = `#${id}`; if (active) link.setAttribute('aria-current', 'page'); add(link, el('span', '', categoryName(id)), el('span', 'nav-count', `${count}`)); return link; };
    nav.append(category(GALLERY, upstream()?.counts?.awaiting_verdict ?? 0, inGallery));
    const queue = upBatch();
    if (queue.length) { const group = el('div','nav-upstream'); group.append(el('div','group-label','Ready to review')); for (const f of queue) { const link = el('a', current.figure?.key === f.key ? 'active' : ''); link.href = upHash(f.key); add(link, el('span','nav-status pending'), el('span','',upTitle(f))); group.append(link); } nav.append(group); }
    nav.append(category(API, state.cases.filter(c => (c.feedback?.verdict || 'pending') === 'pending').length, inApi));
    const examples = el('div','nav-upstream');
    for (const item of state.cases) { const link = el('a', current.item?.id === item.id ? 'active' : ''); link.href = `#${encodeURIComponent(item.id)}`; add(link, el('span', `nav-status ${item.feedback?.verdict || 'pending'}`), el('span', '', item.title)); examples.append(link); }
    nav.append(examples);
  }
  function render() {
    if (!state) return;
    const focused = document.activeElement?.id;
    const selection = focused === 'review-note' ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
    renderNavigation();
    const main = $('#main'); main.replaceChildren();
    const current = route();
    main.classList.toggle('figure-page', current.page === 'figure');
    if (current.page === 'figure') renderUpstreamFigure(main, current.figure);
    else if (current.page === 'example') renderApiExample(main, current.item);
    else if (current.page === API) renderApiOverview(main);
    else if (current.page === 'retired') renderRetired(main, current);
    else renderGallery(main);
    if (focused && document.getElementById(focused)) { document.getElementById(focused).focus({preventScroll:true}); if (selection) document.getElementById(focused).setSelectionRange(...selection); }
  }
  function categoryLinks() {
    const links = el('div','actions');
    for (const id of [GALLERY, API]) { const link = el('a','primary-link category-link',`${categoryName(id)} →`); link.href = `#${id}`; links.append(link); }
    return links;
  }
  function renderRetired(main, current) {
    intro(main, current.known ? 'RETIRED REVIEW ITEM' : 'NOT FOUND', current.known ? 'This review item was retired' : 'This link does not match a review item', current.known ? 'The review now covers only two categories: original Matplotlib gallery scripts and a few GSP / VisPy2 API examples. Earlier items are no longer offered for review; their saved verdicts are kept on the server.' : 'Choose one of the two review categories.');
    main.append(categoryLinks());
  }
  function intro(main, eyebrow, title, description, status) {
    const heading = el('div'); add(heading, el('div', 'eyebrow', eyebrow), el('h1', '', title), description && el('p', '', description)); add(main, add(el('div', 'intro'), heading, status));
  }
  function panel(title, subtitle) {
    const node = el('section', 'panel'); const heading = el('div'); add(heading, el('h2', '', title), subtitle && el('p', '', subtitle)); add(node, add(el('div', 'panel-heading'), heading)); const body = el('div', 'panel-body'); node.append(body); return {node, body};
  }
  function media(item, backend) {
    const asset = item.media?.[backend] || {}; const stateUrl = safeUrl(asset.states?.[mediaState]); const imageUrl = stateUrl || safeUrl(asset.image); const videoUrl = safeUrl(asset.video); const beforeUrl = safeUrl(asset.before);
    const card = el('section','media-card'); add(card,add(el('div','media-heading'),el('h3','',backend === 'matplotlib' ? 'Matplotlib' : 'Datoviz'),el('span','',imageUrl || videoUrl ? 'Captured output' : 'No capture')));
    if (imageUrl) {
      let displayedUrl = imageUrl; let displayedLabel = beforeUrl ? 'After' : '';
      const image = el('img'); image.src = displayedUrl; image.alt = `${item.title} rendered with ${backend}`; image.loading = 'lazy';
      const zoom = button('',() => { $('#full-image').src = displayedUrl; $('#full-image').alt = image.alt; $('#image-caption').textContent = `${item.title} · ${backend}${displayedLabel ? ` · ${displayedLabel}` : ''}`; $('#image-dialog').showModal(); },'media-image'); zoom.setAttribute('aria-label',`Enlarge ${backend} image`); zoom.append(image);
      if (beforeUrl) {
        const toggles = el('div','media-toggles'); toggles.setAttribute('role','group'); toggles.setAttribute('aria-label',`${backend} comparison image`);
        for (const [label,url] of [['Before',beforeUrl],['After',imageUrl]]) {
          const toggle = button(label,() => { displayedUrl = url; displayedLabel = label; image.src = url; image.alt = `${item.title} rendered with ${backend} · ${label.toLowerCase()}`; toggles.querySelectorAll('button').forEach(node => node.setAttribute('aria-pressed',String(node.textContent === label))); });
          toggle.setAttribute('aria-pressed',String(label === displayedLabel)); toggles.append(toggle);
        }
        image.alt += ' · after'; card.append(toggles);
      }
      card.append(zoom);
      if (stateUrl) { image.alt += ` · ${stateLabels[mediaState].toLowerCase()}`; displayedLabel = stateLabels[mediaState]; }
      const full = el('a','full-size','Open full size'); full.href = imageUrl; full.target = '_blank'; full.rel = 'noopener'; full.setAttribute('aria-label',`Open full-size ${backend} image${stateUrl ? ` · ${stateLabels[mediaState]}` : ''}`); card.append(full);
      image.addEventListener('error', () => { zoom.replaceWith(el('div','media-empty','This capture could not be loaded. Refresh after generating new media.')); });
      card.append(el('div','media-caption','Select the image to inspect it at full size.'));
    } else if (!videoUrl) card.append(el('div','media-empty','No media recorded for this backend. Use the run controls below to inspect it locally.'));
    if (videoUrl) { const wrap = el('div','video-wrap'); const video = el('video'); video.controls = true; video.preload = 'metadata'; video.src = videoUrl; video.setAttribute('aria-label',`${item.title} ${backend} recording`); add(wrap,video,el('div','media-caption',item.video_label || 'Scripted demonstration; not physical mouse input')); card.append(wrap); }
    return card;
  }
  function renderApiOverview(main) {
    intro(main, 'GSP / VISPY2 EXAMPLES', 'Examples written with the VisPy2 API', 'Small programs written directly against VisPy2, not through Matplotlib. Each one is drawn by both GSP backends, Matplotlib and Datoviz, so you can compare them and check that the API does what it says.');
    const list = el('div','focus-cases api-cards');
    for (const item of state.cases) {
      const card = el('a','focus-case'); card.href = `#${encodeURIComponent(item.id)}`;
      add(card, el('strong','',item.title), el('span','muted',item.api_description), add(el('span','focus-badges'), badge(item.automated?.status === 'passed' ? 'passed' : 'pending', item.automated?.status === 'passed' ? 'Rendered by both backends' : 'Captures not current'), badge(item.feedback?.verdict || 'pending')));
      list.append(card);
    }
    const section = panel('Examples', `${state.cases.length} examples. Open one to compare both backends and record a verdict.`); section.body.append(list); main.append(section.node);
  }
  function renderApiExample(main, item) {
    const reading = false;
    intro(main, 'GSP / VISPY2 EXAMPLE', item.title, item.description, badge(item.feedback?.verdict || 'pending'));
    const index = state.cases.findIndex(c => c.id === item.id);
    const navigation = el('nav','case-navigation'); navigation.setAttribute('aria-label','Example navigation'); const actions = el('div','actions');
    for (const [offset,label,name] of [[-1,'← Previous','Previous example'],[1,'Next →','Next example']]) { const target = state.cases[index + offset]; const step = button(label,() => { if (target) location.hash = target.id; },'quiet'); step.setAttribute('aria-label',name); if (target) step.title = target.title; else { step.disabled = true; step.dataset.permanentlyDisabled = 'true'; } actions.append(step); }
    const back = el('a','quiet-link',`All ${categoryName(API)}`); back.href = `#${API}`;
    add(navigation, actions, el('span','muted',`${index + 1} of ${state.cases.length}`), back); main.append(navigation);
    const shows = panel('What this example shows'); shows.body.append(el('p','api-description',item.api_description)); main.append(shows.node);
    if (!reading && !state.read_only) renderRuns(main,item);
    renderFeedback(main,item);
    const backends = ['matplotlib','datoviz'];
    const states = Object.keys(stateLabels).filter(name => backends.some(backend => safeUrl(item.media?.[backend]?.states?.[name])));
    if (states.length > 1) {
      const toggles = el('div','media-toggles state-toggles'); toggles.setAttribute('role','group'); toggles.setAttribute('aria-label','Captured state for both backends');
      if (!states.includes(mediaState)) mediaState = 'initial';
      for (const name of states) { const toggle = button(stateLabels[name],() => { mediaState = name; render(); }); toggle.dataset.state = name; toggle.id = `state-${name}`; toggle.setAttribute('aria-pressed',String(name === mediaState)); toggles.append(toggle); }
      main.append(add(el('div','state-bar'),el('span','muted','Same captured state on both backends:'),toggles));
    }
    add(main,add(el('div','media-grid'),...backends.map(backend => media(item,backend))));
    if (item.code?.content) { const source = panel('Source', item.code.path); const pre = el('pre','comparison-code api-source'); pre.textContent = item.code.content; source.body.append(pre); main.append(source.node); }
    const technical = el('details','technical'); technical.append(el('summary','','Technical details: per-backend scripts, expectations and machine checks'));
    const body = el('div'); technical.append(body);
    renderCodeComparison(body,item);
    const expectations = panel('Expected behaviour'); const columns = el('div','two-columns');
    for (const [title,values,fallback] of [['Expected',item.expected,'No specific expectations recorded.'],['Known limitations',item.limitations,'No limitations recorded.']]) { const column = add(el('div'),el('h3','',title)); if (values?.length) { const list = el('ul','text-list'); values.forEach(text => list.append(el('li','',text))); column.append(list); } else column.append(el('p','muted',fallback)); columns.append(column); }
    expectations.body.append(columns); body.append(expectations.node);
    const automated = panel('Machine check'); add(automated.body,add(el('div','automation'),badge(item.automated?.status || 'pending'),el('p','',item.automated?.summary || 'No automated result recorded.'))); body.append(automated.node);
    const candidate = panel('Candidate'); const fields = el('div','candidate');
    for (const [label, value] of [['VisPy2 revision',state.candidate?.vispy2_revision],['GSP revision',state.candidate?.gsp_revision],['Installed packages',Object.entries(state.candidate?.installed || {}).map(([k,v]) => `${k} ${v}`).join(', ')],['Candidate fingerprint',state.candidate?.fingerprint]]) add(fields, add(el('div'),el('span','field-label',label),el('code','', value || 'Not recorded')));
    candidate.body.append(fields); body.append(candidate.node);
    main.append(technical);
  }
  function alignCode(left, right) {
    const a = left.split('\n'), b = right.split('\n');
    const lengths = Array.from({length:a.length + 1},() => new Uint32Array(b.length + 1));
    for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--)
      lengths[i][j] = a[i] === b[j] ? 1 + lengths[i + 1][j + 1] : Math.max(lengths[i + 1][j],lengths[i][j + 1]);
    const first = [], second = []; let i = 0, j = 0;
    while (i < a.length || j < b.length) {
      if (i < a.length && j < b.length && a[i] === b[j]) { first.push(i++); second.push(j++); }
      else if (i < a.length && (j === b.length || lengths[i + 1][j] >= lengths[i][j + 1])) { first.push(i++); second.push(null); }
      else { first.push(null); second.push(j++); }
    }
    return [first,second];
  }
  function codeBlock(text, peer, side, title, tokens, indices, peerIndices) {
    const pre = el('pre','comparison-code'); pre.setAttribute('aria-label',title);
    const lines = String(text).split('\n'), other = peer == null ? null : String(peer).split('\n');
    (indices || lines.map((_,index) => index)).forEach((index,slot) => {
      const line = index == null ? '' : lines[index];
      const peerIndex = peerIndices ? peerIndices[slot] : index;
      const changed = index != null && other && line !== other[peerIndex];
      const row = el('span',`code-line${changed ? ` code-changed ${side}` : ''}`);
      const number = el('span','line-number',index == null ? '' : String(index + 1)); number.setAttribute('aria-hidden','true'); row.append(number);
      const content = el('span','line-content');
      if (tokens?.[index]) {
        for (const token of tokens[index]) content.append(el('span',token.kind ? `syntax-${token.kind}` : '',token.text));
      } else content.textContent = line || ' ';
      row.append(content); pre.append(row);
    });
    return pre;
  }
  function copyCode(text, label) {
    const copy = button(label,async () => { try { await navigator.clipboard.writeText(text); copy.textContent = 'Copied'; } catch { copy.textContent = 'Copy unavailable'; } });
    return copy;
  }
  function renderCodeComparison(main,item) {
    const section = panel('Code comparison','Simple user-style scripts. Colored lines show differences between backends.');
    const scripts = item.user_scripts;
    if (!scripts) { section.body.append(el('p','muted','User-style scripts will be available after the review server reloads.')); main.append(section.node); return; }
    const grid = el('div','code-comparison'); const sharedBlocks = [];
    const alignment = alignCode(scripts.matplotlib,scripts.datoviz);
    for (const [backend,label,side] of [['matplotlib','Matplotlib','removed'],['datoviz','Datoviz','added']]) {
      const card = el('section','code-card'); card.setAttribute('aria-label',`${label} code`);
      const header = el('div','code-toolbar'); add(header,el('h3','',label),copyCode(scripts[backend],'Copy script')); card.append(header);
      const block = codeBlock(scripts[backend],scripts[backend === 'matplotlib' ? 'datoviz' : 'matplotlib'],side,`${label} user script`,item.script_tokens?.[backend],alignment[side === 'removed' ? 0 : 1],alignment[side === 'removed' ? 1 : 0]);
      sharedBlocks.push(block); card.append(block); grid.append(card);
    }
    let syncing = false;
    sharedBlocks.forEach((block,index) => block.addEventListener('scroll',() => {
      if (syncing) return; syncing = true; sharedBlocks[1 - index].scrollTop = block.scrollTop; syncing = false;
    }));
    section.body.append(grid); main.append(section.node);
  }
  function renderRuns(main,item) {
    const runs = panel('Run locally'); runs.node.classList.add('run-panel');
    const actions = el('div','actions run-actions');
    if (item.runnable) {
      const backends = item.backends || ['matplotlib','datoviz'];
      if (backends.includes('matplotlib') && backends.includes('datoviz')) actions.append(button('▶ Run both',() => mutate('/api/launch',{case_id:item.id,backend:'both'}),'primary'));
      backends.filter(b => ['matplotlib','datoviz'].includes(b)).forEach(backend => actions.append(button(`Run ${backend === 'matplotlib' ? 'Matplotlib' : 'Datoviz'}`,() => mutate('/api/launch',{case_id:item.id,backend}),'quiet')));
      actions.querySelector('.primary')?.setAttribute('aria-label','Run both');
    } else runs.body.append(el('p','run-description','This case has no runnable local example. Review the recorded evidence above.'));
    const active = (state.processes || []).filter(p => p.status === 'running' && p.case_id === item.id);
    if (active.length > 1) {
      actions.append(button('Stop both',async () => {
        for (const process of active) await mutate('/api/stop',{process_id:process.id});
      },'stop-both'));
    }
    if (actions.childElementCount) runs.body.append(actions);
    const history = el('details','process-history'); const previous = (state.processes || []).filter(p => p.case_id === item.id && p.status !== 'running');
    history.open = previous.some(p => p.id === logId);
    history.append(el('summary','',`Previous runs (${previous.length})`));
    for (const process of (state.processes || []).filter(p => p.case_id === item.id)) {
      const target = process.status === 'running' ? runs.body : history;
      const row = el('div','process'); add(row,el('span','',`${process.backend} · ${process.status}${process.returncode != null ? ` · exit ${process.returncode}` : ''}`));
      row.append(button('View logs',async () => { logId = process.id; logText = ''; render(); await fetchLogs(logId); }));
      if (process.status === 'running') row.append(button('Stop',() => mutate('/api/stop',{process_id:process.id}))); target.append(row);
      if (logId === process.id) { const logs = el('pre','logs',logText || 'Loading logs…'); logs.id = 'process-logs'; logs.setAttribute('aria-label',`${process.backend} process log`); target.append(logs); }
    }
    if (previous.length) runs.body.append(history);
    main.append(runs.node);
  }
  async function fetchLogs(id) {
    try { const result = await request(`/api/logs?id=${encodeURIComponent(id)}`); if (logId !== id) return; logText = result.text || 'No log output yet.'; if (!$('#process-logs')) render(); else $('#process-logs').textContent = logText; }
    catch (error) { showError(`Could not load process logs: ${error.message}`); }
  }
  function renderFeedback(main,item) {
    if (state.read_only) { const note = panel('View-only preview', 'Inspect the visuals, videos and code here. Desktop actions and saved assessments remain in the local dashboard.'); main.append(note.node); return; }
    const feedback = item.feedback || {}; const draft = getDraft(item); const review = panel('Your assessment','Saved automatically'); review.node.classList.add('assessment-panel');
    const stale = feedback.stale || feedback.candidate_fingerprint && feedback.candidate_fingerprint !== state.candidate?.fingerprint;
    if (stale) review.body.append(el('div','stale',`An earlier judgment is kept (${recordedLabel(item)}). It does not apply to this candidate; inspect the current output before choosing a verdict.`));
    const oldDraft = earlierDraft(item);
    if (oldDraft) {
      const warning = el('div','stale'); add(warning,el('p','','An unsaved draft exists for an earlier candidate. Inspect the current output before using its notes.'),button('Use earlier notes',() => { draft.note = oldDraft.note; draft.verdict = 'pending'; draft.dirty = true; persistDraft(item,draft); render(); }));
      review.body.append(warning);
    }
    const layout = el('div','feedback-layout'); const form = el('div'); const verdicts = el('div','verdicts'); verdicts.setAttribute('role','group'); verdicts.setAttribute('aria-label','Human verdict');
    for (const [value,label] of [['accept','Approve'],['issue','Issue'],['defer','Defer'],['pending','Pending']]) { const btn = button(label,() => { draft.verdict = value; draft.dirty = true; verdicts.querySelectorAll('button').forEach(node => node.setAttribute('aria-pressed',String(node.dataset.verdict === value))); queueFeedback(item,true); }); const icon = el('span','status-icon',verdictIcons[value]); icon.setAttribute('aria-hidden','true'); btn.prepend(icon); btn.dataset.verdict = value; btn.setAttribute('aria-pressed',String(draft.verdict === value)); verdicts.append(btn); }
    form.append(verdicts); const label = el('label','','Review notes'); label.htmlFor = 'review-note'; const textarea = el('textarea'); textarea.id = 'review-note'; textarea.rows = 2; textarea.value = draft.note; textarea.placeholder = 'Describe visual differences, interaction issues, or why this case is deferred.';
    textarea.addEventListener('input',() => { draft.note = textarea.value; draft.dirty = true; queueFeedback(item); });
    const status = el('span','save-status',draft.dirty ? 'Unsaved draft' : 'Saved assessment'); status.id = 'save-status'; status.setAttribute('aria-live','polite');
    const retry = button('Retry saving',() => queueFeedback(item,true)); retry.id = 'retry-feedback'; retry.hidden = !draft.saveError;
    if (draft.saving || draft.dirty) status.textContent = draft.saving ? 'Saving…' : 'Unsaved draft';
    add(form,label,textarea,add(el('div','save-row'),status,retry));
    layout.append(form); review.body.append(layout);
    const history = el('details','history'); const entries = feedback.history || []; history.append(el('summary','',`Assessment history (${entries.length})`)); const list = el('ol');
    entries.slice().reverse().forEach(entry => { const line = el('li'); const timestamp = entry.timestamp || entry.saved_at || entry.at || ''; const fingerprint = entry.candidate_fingerprint || entry.fingerprint; const old = fingerprint && fingerprint !== state.candidate?.fingerprint; add(line,el('strong','',`${verdictLabels[entry.verdict] || entry.verdict || 'Assessment'}${timestamp ? ` · ${timestamp}` : ''}${old ? ' · earlier candidate' : ''}`)); if (entry.note) line.append(el('p','',entry.note)); if (fingerprint) line.append(el('code','',fingerprint)); list.append(line); });
    if (!entries.length) history.append(el('p','muted','No earlier assessments recorded.')); else history.append(list); review.body.append(history); main.append(review.node);
  }
  // Upstream Matplotlib gallery: one review item per output figure.
  const upVerdictLabels = {pending:'Pending', approve:'Approved', issue:'Issue found', reject:'Rejected', defer:'Deferred'};
  const upVerdictBadge = {pending:'pending', approve:'accept', issue:'issue', reject:'reject', defer:'defer'};
  const upDrafts = new Map(); const upTimers = new Map();
  const upstream = () => state?.upstream || null;
  const upFigures = () => upstream()?.figures || [];
  const upFigure = (key) => upFigures().find(f => f.key === key);
  const upHash = (key) => `#${encodeURIComponent('upstream:' + key)}`;
  const upBatch = () => (upstream()?.batch || []).map(upFigure).filter(Boolean);
  const upTitle = (f) => `${f.example_id}${f.figure_count > 1 ? ` · figure ${f.figure_index + 1} of ${f.figure_count}` : ''}`;
  const upAutoBadge = (f) => f.automated.status === 'passed' ? badge('passed','Renders with VisPy2') : ['invalid','failed'].includes(f.automated.status) || f.automated.status.startsWith('reference_') ? badge('failed','Capture problem') : badge('unsupported','Not supported yet');
  const upVerdict = (f) => badge(upVerdictBadge[f.feedback.verdict] || 'pending', f.feedback.stale ? 'Pending · earlier verdict kept' : upVerdictLabels[f.feedback.verdict]);
  const launchVisible = () => !state.read_only && (!state.remote_review || state.remote_desktop_launch);
  function upDraft(f) {
    const key = `${f.fingerprint}|${f.key}`;
    if (!upDrafts.has(key)) {
      let stored = null; try { stored = JSON.parse(localStorage.getItem('vispy2.upstream.draft.' + key)); } catch { stored = null; }
      upDrafts.set(key, stored && typeof stored.note === 'string' && upVerdictLabels[stored.verdict] ? {...stored, dirty: true} : {verdict: f.feedback.verdict, note: f.feedback.note, dirty: false});
    }
    return upDrafts.get(key);
  }
  function upSave(f, immediate) {
    const key = `${f.fingerprint}|${f.key}`, draft = upDraft(f);
    try { localStorage.setItem('vispy2.upstream.draft.' + key, JSON.stringify({verdict: draft.verdict, note: draft.note})); } catch { /* Kept in this tab. */ }
    clearTimeout(upTimers.get(key)); setStatus(draft);
    const save = async () => {
      upTimers.delete(key);
      if (!draft.dirty) return;
      if (busy) { upTimers.set(key, setTimeout(save, 100)); return; }
      const submitted = {figure_key: f.key, verdict: draft.verdict, note: draft.note, observed_figure: f.fingerprint};
      draft.saving = true; setStatus(draft); let saved = false;
      await mutate('/api/feedback', submitted, () => { saved = true; draft.dirty = draft.note !== submitted.note || draft.verdict !== submitted.verdict; if (!draft.dirty) { try { localStorage.removeItem('vispy2.upstream.draft.' + key); } catch { /* Saved on the server. */ } } });
      draft.saving = false; draft.saveError = !saved; setStatus(draft);
      if (saved && draft.dirty) upSave(f, false);
    };
    if (immediate) void save(); else upTimers.set(key, setTimeout(save, 600));
  }
  function setStatus(draft) { const node = $('#save-status'); if (node) node.textContent = draft.saving ? 'Saving…' : draft.saveError ? 'Not saved · draft kept in this browser' : draft.dirty ? 'Saving… · draft kept in this browser' : 'Saved assessment'; }
  function upAcceptState() { for (const f of upFigures()) { const draft = upDrafts.get(`${f.fingerprint}|${f.key}`); if (draft && !draft.dirty) { draft.verdict = f.feedback.verdict; draft.note = f.feedback.note; } } }
  function renderGallery(main) {
    const u = upstream();
    intro(main,'MATPLOTLIB GALLERY','Original Matplotlib gallery scripts','Each script is taken unchanged from the official Matplotlib gallery. The VisPy2 run adds one line that selects the VisPy2 backend before the script runs. Compare it with the original Matplotlib output and record whether it works.');
    if (!u) { main.append(el('p','muted','No gallery run is loaded on this server.')); return; }
    const c = u.counts;
    const stats = el('div','stats');
    for (const [value,label,cls] of [[`${c.examples}`,`examples (${c.figures} figures)`,''],[c.native,'figures render with VisPy2','accept'],[c.not_native,'figures not supported yet','issue'],[c.awaiting_verdict,'awaiting your verdict','pending']]) add(stats, add(el('div',`stat ${cls}`), el('strong','',value), el('span','',label)));
    main.append(stats);
    main.append(el('p','muted coverage-note',`This is a first pilot of ${c.examples} simple examples, not the whole gallery. Saved verdicts: ${c.verdicts.approve} approved, ${c.verdicts.issue} with issues, ${c.verdicts.reject} rejected, ${c.verdicts.defer} deferred.`));
    const batch = panel('Ready to review', u.batch.length ? `${u.queue.length} figure${u.queue.length === 1 ? '' : 's'} rendered by VisPy2 still need${u.queue.length === 1 ? 's' : ''} your verdict. Simplest first.` : 'Every figure that VisPy2 renders has a verdict. New examples will appear here.');
    if (u.batch.length) { const start = el('a','primary-button','Start reviewing →'); start.href = upHash(u.batch[0]); batch.body.append(start); }
    const list = el('div','focus-cases upstream-cards'); upBatch().forEach(f => list.append(upCard(f))); if (list.childElementCount) batch.body.append(list); main.append(batch.node);
    upCoverage(main);
    const criteria = el('details','technical'); criteria.append(el('summary','','How to judge a figure')); const holder = el('div'); upCriteria(holder, null); criteria.append(holder); main.append(criteria);
    const technical = el('details','technical'); technical.append(el('summary','','Technical details: run identity'));
    const runs = el('div'); for (const run of u.runs || []) { const fields = el('div','candidate'); for (const [label,value] of [['Candidate',run.candidate_id],['Run manifest sha256',run.run_sha256],['Corpus digest',run.corpus_digest],['VisPy2 revision',run.provenance?.vispy2_revision],['GSP revision',run.provenance?.gsp_revision],['Matplotlib source revision',run.provenance?.matplotlib_source_revision],['Harness sha256',run.provenance?.harness_sha256],['Native library sha256',run.provenance?.native_library_sha256],['Packages',Object.entries(run.provenance?.packages || {}).map(([k,v]) => `${k} ${v}`).join(', ')]]) add(fields, add(el('div'),el('span','field-label',label),el('code','',value || 'Not recorded'))); runs.append(fields); }
    runs.append(el('p','muted',`Run manifest sha256 ${u.ready_sha256}. ${u.launch_available ? 'Run buttons use the frozen allowlist.' : 'Run buttons unavailable: ' + u.launch_reason}`));
    technical.append(runs); main.append(technical);
  }
  function upCard(f) {
    const card = el('a','focus-case upstream-card'); card.href = upHash(f.key);
    const thumbs = el('div','thumb-pair');
    for (const [side,label] of [['reference','Matplotlib'],['native','VisPy2']]) {
      const url = safeUrl(f[side].image_url); const cell = el('div','thumb');
      if (url) { const img = el('img'); img.src = url; img.alt = `${upTitle(f)} · ${label}`; img.loading = 'lazy'; cell.append(img); } else cell.append(el('span','thumb-missing',side === 'native' ? 'Not supported yet' : 'No image'));
      cell.append(el('small','',label)); thumbs.append(cell);
    }
    add(card, el('strong','',upTitle(f)), thumbs, add(el('span','focus-badges'), upAutoBadge(f), upVerdict(f)));
    return card;
  }
  function upCoverage(main) {
    const u = upstream();
    const section = panel('All examples in this pilot', `${u.counts.examples} examples, ${u.counts.figures} figures. Figures that VisPy2 cannot draw yet stay listed here; they are not in the review queue.`);
    const byExample = new Map(); for (const f of upFigures()) { if (!byExample.has(f.example_id)) byExample.set(f.example_id, []); byExample.get(f.example_id).push(f); }
    const list = el('ul','example-list');
    for (const [exampleId, figures] of byExample) {
      const row = el('li'); row.append(el('span','example-id',exampleId)); const chips = el('span','chips');
      figures.forEach(f => { const chip = el('a','chip'); chip.href = upHash(f.key); chip.title = `${f.automated.status === 'passed' ? 'Rendered by VisPy2' : 'Not supported by VisPy2 yet'} · ${upVerdictLabels[f.feedback.verdict]}`; add(chip, el('span',`nav-status ${upVerdictBadge[f.feedback.verdict] || 'pending'}`), el('span','',figures.length > 1 ? `Figure ${f.figure_index + 1}` : 'Figure'), el('span',`chip-auto ${f.automated.status === 'passed' ? 'ok' : 'no'}`, f.automated.status === 'passed' ? 'VisPy2' : 'not supported yet')); chips.append(chip); });
      row.append(chips); const page = galleryLink(figures[0],'gallery-link small','Gallery page ↗'); if (page) row.append(page); list.append(row);
    }
    section.body.append(list); main.append(section.node);
  }
  function upCriteria(main, f) {
    const criteria = panel('What to check', 'Does it work the same way? Pixel-identical output is not required.'); const columns = el('div','two-columns');
    const left = add(el('div'), el('h3','','Check')); const list = el('ol','text-list'); (upstream().criteria || []).forEach(t => list.append(el('li','',t))); left.append(list);
    const right = add(el('div'), el('h3','','Verdicts')); const help = el('ul','text-list'); for (const [k,v] of Object.entries(upstream().verdict_help || {})) help.append(add(el('li'), el('strong','',`${upVerdictLabels[k]}: `), document.createTextNode(v))); right.append(help);
    add(columns,left,right); criteria.body.append(columns); main.append(criteria.node);
  }
  function upMedia(f, side) {
    const record = f[side]; const label = side === 'reference' ? 'Original Matplotlib' : 'With the VisPy2 backend';
    const card = el('section','media-card'); add(card, add(el('div','media-heading'), el('h3','',label), el('span','',side === 'reference' ? 'Unchanged script, Matplotlib' : record.status === 'passed' ? 'Same script, VisPy2 (Datoviz)' : 'Not drawn')));
    const url = safeUrl(record.image_url);
    if (url) {
      const image = el('img'); image.src = url; image.alt = `${upTitle(f)} · ${label}`;
      const zoom = button('',() => { $('#full-image').src = url; $('#full-image').alt = image.alt; $('#image-caption').textContent = image.alt; $('#image-dialog').showModal(); },'media-image'); zoom.setAttribute('aria-label',`Enlarge ${label} image`); zoom.append(image); card.append(zoom);
      const full = el('a','full-size','Open full size'); full.href = url; full.target = '_blank'; full.rel = 'noopener'; card.append(full);
    } else {
      const box = el('div','media-diagnostic'); box.setAttribute('role','note');
      add(box, el('strong','',side === 'native' ? (record.status === 'passed' ? 'The VisPy2 image is missing or changed' : record.status === 'unsupported' ? 'VisPy2 cannot draw this figure yet' : `No VisPy2 image (${record.status.replace('_',' ')})`) : 'No Matplotlib image'), el('p','',record.diagnostic || (record.problems || []).join('; ') || 'No diagnostic recorded.'), el('small','muted','The message above comes from the VisPy2 conversion. No image is substituted.'));
      card.append(box);
    }
    const logUrl = safeUrl(record.log_url); if (logUrl) { const log = el('a','full-size','Child log'); log.href = logUrl; log.target = '_blank'; log.rel = 'noopener'; card.append(log); }
    return card;
  }
  function upRuns(main, f) {
    if (!launchVisible()) return;
    const runs = panel('Run locally','Optional interactive check. Opens the unchanged script in windows on the review server’s desktop, with Matplotlib, with the VisPy2 backend, or both. The screenshot verdict above does not need this, and it does not record interactive acceptance.'); runs.node.classList.add('run-panel','secondary-panel');
    const actions = el('div','actions run-actions');
    for (const [mode,label,cls] of [['both','▶ Run both','primary'],['reference','Run original (Matplotlib)','quiet'],['native','Run with VisPy2','quiet']]) {
      const state_ = f.launch?.[mode] || {allowed:false, reason:'unavailable'};
      const btn = button(label,() => mutate('/api/launch',{figure_key:f.key, mode}),cls); btn.setAttribute('aria-label',mode === 'both' ? 'Run both' : label);
      if (!state_.allowed) { btn.disabled = true; btn.dataset.permanentlyDisabled = 'true'; btn.title = state_.reason; }
      actions.append(btn);
    }
    runs.body.append(actions);
    const reasons = [...new Set(['reference','native'].map(m => f.launch?.[m]).filter(s => s && !s.allowed).map(s => s.reason))];
    if (reasons.length) runs.body.append(el('p','run-description',`Unavailable: ${reasons.join('; ')}.`));
    const mine = (state.processes || []).filter(p => p.figure_key === f.key);
    const active = mine.filter(p => p.status === 'running');
    if (active.length > 1) actions.append(button('Stop both',async () => { for (const process of active) await mutate('/api/stop',{process_id:process.id}); },'stop-both'));
    for (const process of mine) {
      const row = el('div','process'); add(row, el('span','',`${process.backend} · ${process.status}${process.returncode != null ? ` · exit ${process.returncode}` : ''}`));
      row.append(button('View logs',async () => { logId = process.id; logText = ''; render(); await fetchLogs(logId); }));
      if (process.status === 'running') row.append(button('Stop',() => mutate('/api/stop',{process_id:process.id})));
      runs.body.append(row);
      if (logId === process.id) { const logs = el('pre','logs',logText || 'Loading logs…'); logs.id = 'process-logs'; runs.body.append(logs); }
    }
    main.append(runs.node);
  }
  // Official gallery pages only: https on matplotlib.org, opened in a new tab.
  const galleryUrl = (value) => { if (!value) return null; try { const url = new URL(value); return url.protocol === 'https:' && url.hostname === 'matplotlib.org' && !url.username && !url.password ? url.href : null; } catch { return null; } };
  function galleryLink(f, cls, text) {
    const url = galleryUrl(f.example?.page_url); if (!url) return null;
    const a = el('a', cls, text); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.title = `Official Matplotlib gallery page for ${f.example_id} (opens in a new tab)`; return a;
  }
  function upReviewBar(main, f, next) {
    if (state.read_only) return;
    const draft = upDraft(f);
    const bar = el('section','review-bar'); bar.setAttribute('aria-label','Screenshot review');
    const row = el('div','review-bar-row');
    const verdicts = el('div','verdicts'); verdicts.setAttribute('role','group'); verdicts.setAttribute('aria-label','Human verdict');
    const notes = el('div','review-note-row'); notes.id = 'review-note-row';
    const toggle = button('Add note',() => { draft.noteOpen = notes.hidden; showNotes(draft.noteOpen); if (draft.noteOpen) textarea.focus(); },'quiet note-toggle'); toggle.setAttribute('aria-controls','review-note-row');
    const showNotes = (open) => { notes.hidden = !open; toggle.textContent = open ? 'Hide note' : (draft.note ? 'Edit note' : 'Add note'); toggle.setAttribute('aria-expanded',String(open)); };
    for (const [value,label] of [['approve','Approve'],['issue','Issue'],['reject','Reject'],['defer','Defer'],['pending','Pending']]) {
      const btn = button(label,() => {
        draft.verdict = value; draft.dirty = true;
        verdicts.querySelectorAll('button').forEach(node => node.setAttribute('aria-pressed',String(node.dataset.value === value)));
        if ((value === 'issue' || value === 'reject') && notes.hidden) { draft.noteOpen = true; showNotes(true); }
        upSave(f,true);
      });
      btn.dataset.verdict = value === 'approve' ? 'accept' : value; btn.dataset.value = value; btn.setAttribute('aria-pressed',String(draft.verdict === value));
      if (value === 'pending') btn.classList.add('verdict-reset');
      if (value === 'approve' && !f.approvable) { btn.disabled = true; btn.dataset.permanentlyDisabled = 'true'; btn.title = 'Approval needs a completed VisPy2 screenshot with matching captures.'; }
      verdicts.append(btn);
    }
    const status = el('span','save-status','Saved assessment'); status.id = 'save-status'; status.setAttribute('aria-live','polite');
    const nextLink = next ? el('a','primary-button next-figure','Next figure →') : el('a','quiet-link next-figure','Back to the gallery');
    nextLink.href = next ? upHash(next.key) : `#${GALLERY}`; if (next) nextLink.title = upTitle(next);
    add(row, add(el('div','review-bar-label'), el('strong','','Screenshot review'), el('span','muted','judges the two screenshots only')), verdicts, toggle, status, nextLink);
    const label = el('label','','Note'); label.htmlFor = 'review-note'; const textarea = el('textarea'); textarea.id = 'review-note'; textarea.rows = 2; textarea.value = draft.note; textarea.placeholder = 'Describe missing elements, wrong data or layout defects.';
    textarea.addEventListener('input',() => { draft.note = textarea.value; draft.dirty = true; upSave(f,false); });
    add(notes, label, textarea);
    bar.append(row);
    if (f.feedback.carried) bar.append(el('p','carried',`Verdict kept: same source and byte-identical screenshots as reviewed under candidate ${f.feedback.recorded?.candidate_id} (${f.feedback.recorded?.timestamp}). Screenshot review only.`));
    if (f.feedback.stale) bar.append(el('p','stale',`An earlier verdict is kept (${upVerdictLabels[f.feedback.recorded?.verdict] || f.feedback.recorded?.verdict} · ${f.feedback.recorded?.timestamp} · candidate ${f.feedback.recorded?.candidate_id}). It does not apply to these screenshots.`));
    if (!f.approvable) bar.append(el('p','muted review-bar-hint','Approve is unavailable: VisPy2 drew nothing. You can still record an issue, a rejection or a deferral.'));
    bar.append(notes);
    showNotes(Boolean(draft.noteOpen || draft.note || ['issue','reject'].includes(draft.verdict)));
    main.append(bar); setTimeout(() => setStatus(draft));
  }
  function upHistory(main, f) {
    if (state.read_only) return;
    const history = el('details','technical history'); const entries = f.feedback.history || []; history.append(el('summary','',`Assessment history (${entries.length})`)); const list = el('ol');
    entries.slice().reverse().forEach(entry => { const line = el('li'); add(line, el('strong','',`${upVerdictLabels[entry.verdict] || entry.verdict} · ${entry.timestamp || ''}${entry.figure_fingerprint !== f.fingerprint ? ' · other inputs' : ''}`)); if (entry.note) line.append(el('p','',entry.note)); line.append(el('code','',`${entry.candidate_id || ''} ${String(entry.figure_fingerprint || '').slice(0,12)}`)); list.append(line); });
    history.append(entries.length ? list : el('p','muted','No earlier assessments recorded.')); main.append(history);
  }
  const queueOrder = () => upFigures().filter(f => f.approvable);
  function nextToReview(f) {
    const order = queueOrder(); const index = order.findIndex(x => x.key === f.key);
    const pending = (x) => x.key !== f.key && x.feedback.verdict === 'pending';
    return order.slice(index + 1).find(pending) || order.find(pending) || null;
  }
  function renderUpstreamFigure(main, f) {
    const sequence = f.approvable ? queueOrder() : upFigures();
    const index = sequence.findIndex(x => x.key === f.key);
    const previous = sequence[index - 1]; const next = f.approvable ? nextToReview(f) : sequence[index + 1];
    // Compact header: title, official gallery page, status, previous/back.
    const header = el('div','figure-header');
    const title = el('div','figure-title'); add(title, el('h1','',upTitle(f)), galleryLink(f,'gallery-link','Matplotlib gallery page ↗'));
    const meta = el('div','figure-meta'); add(meta, add(el('span','focus-badges'), upAutoBadge(f), upVerdict(f)));
    if (previous) { const back = el('a','quiet-link','← Previous'); back.href = upHash(previous.key); back.title = upTitle(previous); meta.append(back); }
    const gallery = el('a','quiet-link','All figures'); gallery.href = `#${GALLERY}`; meta.append(gallery);
    add(header, title, meta); main.append(header);
    const siblings = upFigures().filter(x => x.example_id === f.example_id && x.run === f.run).sort((a,b) => a.figure_index - b.figure_index);
    if (siblings.length > 1) { const tabs = el('div','media-toggles figure-tabs'); tabs.setAttribute('role','group'); tabs.setAttribute('aria-label','Figures of this example'); siblings.forEach(s => { const tab = button(`Figure ${s.figure_index + 1}`,() => { location.hash = upHash(s.key); }); tab.setAttribute('aria-pressed',String(s.key === f.key)); tabs.append(tab); }); main.append(add(el('div','state-bar compact-tabs'), el('span','muted','Each figure of this script has its own verdict:'), tabs)); }
    // Screenshot review first: one verdict toolbar, then the two screenshots.
    upReviewBar(main, f, next);
    add(main, add(el('div','media-grid screenshot-grid'), upMedia(f,'reference'), upMedia(f,'native')));
    // Secondary: optional interactive check on the server desktop.
    upRuns(main, f);
    upHistory(main, f);
    const criteria = el('details','technical'); criteria.append(el('summary','','What to check')); const holder = el('div'); upCriteria(holder, f); criteria.append(holder); main.append(criteria);
    const technical = el('details','technical'); technical.append(el('summary','','Technical details: known differences, source and hashes'));
    const body = el('div');
    const known = panel('Known differences', 'Reported by the native conversion; acceptable unless they change what the plot shows.'); const diffs = el('ul','text-list'); [...(f.expected_differences || []), ...(f.semantic_differences || []).map(String)].forEach(t => diffs.append(el('li','',t))); known.body.append(diffs.childElementCount ? diffs : el('p','muted','None recorded.')); body.append(known.node);
    const fields = el('div','candidate'); const run = upstream().runs[f.run] || {};
    for (const [label,value] of [['Automated status',`${f.automated.label}: ${f.automated.summary}`],['Figure identity',f.key],['Figure fingerprint',f.fingerprint],['Candidate',run.candidate_id],['Source sha256',f.example.source_sha256],['Matplotlib image sha256',f.reference.image_sha256],['VisPy2 image sha256',f.native.image_sha256],['Native capture',f.native.capture_method]]) add(fields, add(el('div'),el('span','field-label',label),el('code','',value || 'Not recorded')));
    body.append(fields);
    const links = el('ul','text-list'); for (const [label,url] of [['Matplotlib gallery page',galleryUrl(f.example.page_url)],['Upstream source at the pinned revision',f.example.source_url]]) { if (!url || !/^https:\/\//.test(url)) continue; const a = el('a','',label); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; links.append(add(el('li'),a)); } body.append(links);
    if (f.classification_notes?.length) { const notes = el('ul','text-list'); f.classification_notes.forEach(t => notes.append(el('li','',t))); body.append(el('h3','','Classification notes'), notes); }
    const sourceUrl = safeUrl(f.source);
    if (sourceUrl) { const source = el('details','source upstream-source'); source.append(el('summary','','Unchanged upstream script')); const pre = el('pre','comparison-code','Loading…'); source.append(pre); source.addEventListener('toggle',async () => { if (!source.open || pre.dataset.loaded) return; try { const response = await fetch(sourceUrl,{cache:'no-store'}); if (!response.ok) throw new Error(`HTTP ${response.status}`); pre.textContent = await response.text(); pre.dataset.loaded = '1'; } catch (error) { pre.textContent = `Source unavailable: ${error.message}`; } }); body.append(source); }
    technical.append(body); main.append(technical);
  }
  $('#refresh').addEventListener('click',refresh);
  $('#close-image').addEventListener('click',() => $('#image-dialog').close());
  $('#image-dialog').addEventListener('click',event => { if (event.target === $('#image-dialog')) { const rect = event.target.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) event.target.close(); } });
  window.addEventListener('hashchange',() => { logId = null; logText = ''; render(); window.scrollTo({top:0}); });
  window.addEventListener('beforeunload',event => { if ([...drafts.values(), ...upDrafts.values()].some(d => d.dirty)) { event.preventDefault(); event.returnValue = ''; } });
  refresh();
})();
