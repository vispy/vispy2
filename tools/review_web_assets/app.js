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
  let rememberedBatch = null;
  const batches = () => state.batches || [];
  function currentBatch() {
    const id = selectedId();
    const all = batches();
    if (id.startsWith('batch=')) { const chosen = all.find(b => b.id === id.slice(6)); if (chosen) { rememberedBatch = chosen.id; return chosen; } }
    const remembered = all.find(b => b.id === rememberedBatch);
    if (remembered && (!all.some(b => b.cases.includes(id)) || remembered.cases.includes(id))) return remembered;
    const owner = all.find(b => b.cases.includes(id));
    if (owner) { rememberedBatch = owner.id; return owner; }
    return all.find(b => b.id === state.focus?.default) || state.focus;
  }
  const isDefaultBatch = (batch) => !batch || !state.focus?.default || batch.id === state.focus.default;
  const focusIds = () => currentBatch()?.cases || [];
  const inFocus = (item) => focusIds().includes(item.id);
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
  function renderNavigation() {
    const nav = $('#navigation'); nav.replaceChildren();
    const overview = el('a', selectedId() === 'overview' || !selectedId() || selectedId().startsWith('batch=') ? 'active' : '', 'Overview'); overview.href = '#overview'; add(overview, el('span', 'nav-count', `${state.cases.length}`)); nav.append(overview);
    renderUpstreamNavigation(nav);
    const caseLink = (item) => { const link = el('a', selectedId() === item.id ? 'active' : ''); link.href = `#${encodeURIComponent(item.id)}`; add(link, el('span', `nav-status ${item.feedback?.verdict || 'pending'}`), el('span', '', item.title)); return link; };
    const focused = state.cases.filter(inFocus);
    if (batches().length > 1) {
      nav.append(el('div', 'group-label', 'Review increments'));
      const chosen = currentBatch();
      for (const batch of batches()) { const link = el('a', `nav-batch${batch.id === chosen?.id ? ' active' : ''}`); link.href = `#batch=${encodeURIComponent(batch.id)}`; if (batch.id === chosen?.id) link.setAttribute('aria-current','true'); add(link, el('span', `nav-status ${batch.unreviewed ? 'pending' : 'accept'}`), el('span', '', `${batch.item ? batch.item + ' · ' : ''}${batch.title.replace(/^Gallery increment: /, '')}`), el('span', 'nav-count', `${batch.unreviewed}`)); nav.append(link); }
    }
    if (focused.length) { nav.append(el('div', 'group-label', isDefaultBatch(currentBatch()) ? 'Current focus' : 'Selected increment')); focused.forEach(item => nav.append(caseLink(item))); }
    const others = state.cases.filter(item => !inFocus(item));
    const target = focused.length ? el('details', 'nav-history') : nav;
    if (focused.length) { target.append(el('summary', '', `History and all examples (${others.length})`)); target.open = others.some(item => item.id === selectedId()) || selectedId() === 'requests'; nav.append(target); }
    const groups = new Map();
    for (const item of others) { const group = item.group || 'Review cases'; if (!groups.has(group)) groups.set(group, []); groups.get(group).push(item); }
    for (const [name, items] of groups) { target.append(el('div', 'group-label', name)); items.forEach(item => target.append(caseLink(item))); }
    if (state.requests?.length) { const link = el('a', selectedId() === 'requests' ? 'active' : '', 'RC4 requests'); link.href = '#requests'; target.append(el('div', 'group-label', 'Release decisions'), link); }
  }
  function render() {
    if (!state) return;
    const openSource = !!$('.source[open]');
    const focused = document.activeElement?.id;
    const selection = focused === 'review-note' ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
    renderNavigation();
    const main = $('#main'); main.replaceChildren();
    const id = selectedId(); const item = state.cases.find(c => c.id === id);
    const figure = id.startsWith('upstream:') ? upFigure(id.slice(9)) : null;
    if (figure) renderUpstreamFigure(main, figure); else if (id === 'upstream') renderUpstreamOverview(main); else if (item) renderCase(main, item); else if (id === 'requests') renderRequests(main, true); else { renderOverview(main); if (id === 'history') $('#history')?.scrollIntoView(); else if (id.startsWith('batch=')) window.scrollTo(0, 0); }
    if (openSource && $('.source')) $('.source').open = true;
    if (focused && document.getElementById(focused)) { document.getElementById(focused).focus({preventScroll:true}); if (selection) document.getElementById(focused).setSelectionRange(...selection); }
  }
  function intro(main, eyebrow, title, description, status) {
    const heading = el('div'); add(heading, el('div', 'eyebrow', eyebrow), el('h1', '', title), description && el('p', '', description)); add(main, add(el('div', 'intro'), heading, status));
  }
  function panel(title, subtitle) {
    const node = el('section', 'panel'); const heading = el('div'); add(heading, el('h2', '', title), subtitle && el('p', '', subtitle)); add(node, add(el('div', 'panel-heading'), heading)); const body = el('div', 'panel-body'); node.append(body); return {node, body};
  }
  function renderIncrements(main) {
    const all = batches(); if (all.length < 2) return;
    const chosen = currentBatch();
    const section = panel('Review increments', 'Small batches in completion order. Each keeps its own cases; selecting one does not change saved judgments.');
    const list = el('ol','increment-list');
    for (const batch of all) {
      const row = el('li', batch.id === chosen?.id ? 'selected' : ''); const link = el('a','',batch.title); link.href = `#batch=${encodeURIComponent(batch.id)}`; if (batch.id === chosen?.id) link.setAttribute('aria-current','true');
      add(row, batch.item ? el('span','increment-item',batch.item) : null, link, badge(batch.unreviewed ? 'pending' : 'accept', batch.unreviewed ? `${batch.unreviewed} of ${batch.cases.length} unreviewed` : 'All judged'), batch.id === state.focus?.default ? el('span','muted','latest') : null);
      list.append(row);
    }
    section.body.append(list); main.append(section.node);
  }
  function renderFocus(main) {
    const focus = currentBatch();
    const latest = isDefaultBatch(focus);
    intro(main, latest ? 'CURRENT REVIEW FOCUS' : `REVIEW INCREMENT${focus.item ? ' · ' + focus.item : ''}`, focus.title, latest ? 'Only this increment needs review now. Other unreviewed increments are listed below; earlier examples, decisions and feedback are kept under History.' : 'An earlier unreviewed increment. Use the list below to switch increments; earlier examples, decisions and feedback are kept under History.');
    renderUpstreamTeaser(main);
    renderIncrements(main);
    const changed = panel('What changed'); const changes = el('ul','text-list'); (focus.changes || []).forEach(text => changes.append(el('li','',text))); changed.body.append(changes); main.append(changed.node);
    const inspect = panel('What to inspect'); const steps = el('ol','text-list'); (focus.inspect || []).forEach(text => steps.append(el('li','',text))); inspect.body.append(steps); main.append(inspect.node);
    const review = panel('Cases to review', 'Open a case to compare both backends, switch Initial/Pan/Update, and record your assessment.'); const list = el('div','focus-cases');
    for (const item of state.cases.filter(inFocus)) { const card = el('a','focus-case'); card.href = `#${encodeURIComponent(item.id)}`; add(card, el('strong','',item.title), add(el('span','focus-badges'), badge(item.automated?.status || 'pending', item.automated?.status === 'passed' ? 'Machine check passed' : 'Machine check pending'), badge(item.feedback?.verdict || 'pending'))); list.append(card); }
    review.body.append(list); main.append(review.node);
    const history = el('details','history-all'); history.id = 'history'; history.open = selectedId() === 'history';
    const others = state.cases.filter(item => !inFocus(item));
    history.append(el('summary','',`History and all examples (${others.length}) · earlier judgments keep their original identities`));
    history.append(el('p','muted','Earlier verdicts are not passes for this candidate. Cases without a saved judgment are marked Unreviewed.'));
    const table = el('table','case-table history-table'); const tr = el('tr'); ['Case','Recorded judgment','Machine check (this candidate)'].forEach(t => tr.append(el('th','',t))); table.append(add(el('thead'),tr)); const tbody = el('tbody');
    others.forEach(item => { const row = el('tr'); const title = el('td'); const link = el('a','',item.title); link.href = `#${encodeURIComponent(item.id)}`; add(title,link,el('small','',item.group)); const judgment = el('td'); judgment.append(item.feedback?.recorded ? badge(item.feedback.recorded.verdict) : badge('pending','Unreviewed')); judgment.append(el('small','recorded-identity',item.feedback?.recorded ? recordedLabel(item) : 'No saved judgment')); add(row,title,judgment,add(el('td'),badge(item.automated?.status || 'pending'))); tbody.append(row); });
    table.append(tbody); history.append(add(el('div','table-scroll'),table));
    if (state.requests?.length) { const decisions = el('div'); renderRequests(decisions, false); history.append(decisions); }
    main.append(history);
    const technical = el('details','technical'); technical.append(el('summary','','Technical evidence: candidate, installed runtime and reports'));
    const holder = el('div'); renderCandidate(holder); renderEvidence(holder); technical.append(holder); main.append(technical);
  }
  function renderCandidate(main) {
    const candidate = panel('Candidate under review', 'Decisions apply to this candidate fingerprint.'); const fields = el('div','candidate');
    const matches = state.candidate?.checkout_matches_installed || {};
    const match = (name) => matches[name] === true ? 'installed wheel matches checkout' : matches[name] === false ? 'installed wheel differs from checkout' : 'not compared';
    for (const [label, value] of [['GSP checkout',`${state.candidate?.gsp_revision || ''} · gsp-core ${match('gsp-core')}, gsp-datoviz ${match('gsp-datoviz')}`],['VisPy2 checkout',`${state.candidate?.vispy2_revision || ''} · ${match('vispy2')}`],['Installed packages',Object.entries(state.candidate?.installed || {}).map(([k,v]) => `${k} ${v}`).join(', ')],['Native library sha256',state.candidate?.native_sha256],['Runtime fingerprint',state.candidate?.runtime_fingerprint],['Platform',state.candidate?.platform],['Candidate fingerprint',state.candidate?.fingerprint]]) add(fields, add(el('div'),el('span','field-label',label),el('code','', value || 'Not recorded')));
    candidate.body.append(fields); main.append(candidate.node);
  }
  function renderOverview(main) {
    if (focusIds().length) { renderFocus(main); return; }
    intro(main, 'VISUAL VALIDATION', 'Release review', 'Compare both backends, inspect the source, and record a decision for each case. Automated checks provide supporting evidence.');
    renderUpstreamTeaser(main);
    const counts = {accept:0,issue:0,defer:0,pending:0}; state.cases.forEach(c => counts[c.feedback?.verdict || 'pending']++);
    const stats = el('div', 'stats');
    for (const [value, label, cls] of [[state.cases.length,'Review cases',''],[counts.accept,'Accepted','accept'],[counts.issue,'Issues found','issue'],[counts.pending,'Awaiting review','pending']]) add(stats, add(el('div', `stat ${cls}`), el('strong','',value), el('span','',label)));
    main.append(stats);
    const candidate = panel('Candidate under review', 'Decisions apply to this candidate fingerprint.'); const fields = el('div','candidate');
    for (const [label, value] of [['GSP revision',state.candidate?.gsp_revision],['VisPy2 revision',state.candidate?.vispy2_revision],['Runtime',state.candidate?.runtime_version],['Platform',state.candidate?.platform],['Fingerprint',state.candidate?.fingerprint]]) add(fields, add(el('div'),el('span','field-label',label),el('code','', value || 'Not recorded')));
    candidate.body.append(fields); main.append(candidate.node);
    renderEvidence(main);
    const review = panel('Review cases', 'Open a case to compare media and record your assessment.');
    if (!state.read_only) { const exportLink = el('a','export-link','Export assessments'); exportLink.href = safeUrl('/api/export'); exportLink.download = 'vispy2-review-assessments.json'; exportLink.setAttribute('aria-label','Download saved assessments as JSON'); review.node.querySelector('.panel-heading').append(exportLink); }
    const decided = counts.accept + counts.issue + counts.defer;
    const track = el('div','progress-track'); const fill = el('div'); fill.style.width = `${state.cases.length ? decided / state.cases.length * 100 : 0}%`; track.append(fill); track.setAttribute('role','progressbar'); track.setAttribute('aria-label','Cases reviewed'); track.setAttribute('aria-valuenow',decided); track.setAttribute('aria-valuemin','0'); track.setAttribute('aria-valuemax',state.cases.length);
    add(review.body,track,add(el('div','progress-caption'),el('span','',`${decided} of ${state.cases.length} reviewed`),el('span','',`${counts.defer} deferred`)));
    const table = el('table','case-table'); const tr = el('tr'); ['Case','Machine check','Human verdict'].forEach(t => tr.append(el('th','',t))); table.append(add(el('thead'),tr)); const tbody = el('tbody');
    state.cases.forEach(item => { const row = el('tr'); const title = el('td'); const link = el('a','',item.title); link.href = `#${encodeURIComponent(item.id)}`; add(title,link,el('small','',item.group)); add(row,title,add(el('td'),badge(item.automated?.status || 'pending')),add(el('td'),badge(item.feedback?.verdict || 'pending'))); tbody.append(row); }); table.append(tbody); review.node.append(add(el('div','table-scroll'),table)); main.append(review.node);
    if (state.requests?.length) renderRequests(main, false);
  }
  function renderEvidence(main) {
    const evidence = panel('Evidence and limitations', 'Local reports provide context for the visual review.');
    const columns = el('div','two-columns'); const reports = add(el('div'),el('h3','','Reports and logs'));
    const list = el('ul','text-list');
    for (const item of state.evidence || []) {
      const row = el('li'); const url = safeUrl(item.url);
      const title = el(url ? 'a' : 'span','',item.title || 'Evidence report'); if (url) title.href = url;
      row.append(title); if (item.summary) row.append(el('p','',item.summary)); list.append(row);
    }
    reports.append(list.childElementCount ? list : el('p','muted','No evidence reports recorded.'));
    const limitations = add(el('div'),el('h3','','Review limitations')); const limits = el('ul','text-list');
    for (const text of state.limitations || []) limits.append(el('li','',text));
    limitations.append(limits.childElementCount ? limits : el('p','muted','No review limitations recorded.'));
    add(columns,reports,limitations); evidence.body.append(columns); main.append(evidence.node);
  }
  function renderRequests(main, standalone) {
    if (standalone) intro(main,'NEXT CANDIDATE','RC4 requests','Items recorded for the next release candidate.');
    const section = panel('RC4 requests', 'Follow-up work for the next candidate.'); const list = el('div','request-list');
    for (const request of state.requests || []) add(list,add(el('article','request'),el('h3','',request.title),el('p','',request.description)));
    if (!list.childElementCount) list.append(el('p','','No requests recorded.')); section.body.append(list); main.append(section.node);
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
  function renderCaseNavigation(main, item) {
    const sequence = inFocus(item) ? state.cases.filter(inFocus) : state.cases.filter(c => !inFocus(c));
    const index = sequence.findIndex(c => c.id === item.id);
    const navigation = el('nav','case-navigation'); navigation.setAttribute('aria-label','Case navigation');
    const actions = el('div','actions');
    for (const [offset,label,name] of [[-1,'← Previous','Previous case'],[1,'Next →','Next case']]) {
      const target = sequence[index + offset];
      const step = button(label,() => { if (target) location.hash = target.id; },'quiet');
      step.setAttribute('aria-label',name);
      if (target) step.title = target.title;
      else { step.disabled = true; step.dataset.permanentlyDisabled = 'true'; }
      actions.append(step);
    }
    add(navigation,actions,el('span','muted',`${index + 1} of ${sequence.length}${inFocus(item) ? (isDefaultBatch(currentBatch()) ? ' in current focus' : ' in this increment') : ' in history'}`)); main.append(navigation);
  }
  function renderCase(main, item) {
    intro(main,inFocus(item) ? (isDefaultBatch(currentBatch()) ? 'CURRENT REVIEW FOCUS' : `REVIEW INCREMENT${currentBatch().item ? ' · ' + currentBatch().item : ''}`) : `HISTORY · ${item.group || 'REVIEW CASE'}`,item.title,item.description,badge(item.feedback?.verdict || 'pending'));
    if (!inFocus(item) && focusIds().length) main.append(el('p','history-note',`Not part of the current focus. Recorded judgment: ${recordedLabel(item)}.`));
    renderCaseNavigation(main,item);
    const reading = item.kind === 'reading';
    if (!reading && !state.read_only) renderRuns(main,item);
    renderFeedback(main,item);
    const backends = ['matplotlib','datoviz'].filter(backend => !reading || ['image','video','before'].some(key => safeUrl(item.media?.[backend]?.[key])));
    const states = Object.keys(stateLabels).filter(name => backends.some(backend => safeUrl(item.media?.[backend]?.states?.[name])));
    if (states.length > 1) {
      const toggles = el('div','media-toggles state-toggles'); toggles.setAttribute('role','group'); toggles.setAttribute('aria-label','Captured state for both backends');
      if (!states.includes(mediaState)) mediaState = 'initial';
      for (const name of states) { const toggle = button(stateLabels[name],() => { mediaState = name; render(); }); toggle.dataset.state = name; toggle.id = `state-${name}`; toggle.setAttribute('aria-pressed',String(name === mediaState)); toggles.append(toggle); }
      main.append(add(el('div','state-bar'),el('span','muted','Same captured state on both backends:'),toggles));
    }
    if (backends.length) add(main,add(el('div','media-grid'),...backends.map(backend => media(item,backend))));
    if (reading && item.code) renderDocument(main,item.code);
    const technical = el('details','technical'); technical.append(el('summary','','Technical evidence: user scripts, machine checks and capture details'));
    const technicalBody = el('div'); technical.append(technicalBody);
    if (!reading && item.code) renderCodeComparison(technicalBody,item);
    const expectations = panel('What to inspect'); const columns = el('div','two-columns');
    for (const [title,values,fallback] of [['Expected behavior',item.expected,'No specific expectations recorded.'],['Known limitations',item.limitations,'No limitations recorded.']]) { const column = add(el('div'),el('h3','',title)); if (values?.length) { const list = el('ul','text-list'); values.forEach(text => list.append(el('li','',text))); column.append(list); } else column.append(el('p','muted',fallback)); columns.append(column); }
    expectations.body.append(columns); main.append(expectations.node);
    const automated = panel('Automated evidence'); const description = add(el('div'),el('h3','','Machine check'),el('p','',item.automated?.summary || 'No automated result recorded.')); add(automated.body,add(el('div','automation'),badge(item.automated?.status || 'pending'),description));
    const checks = backends.map(backend => [backend,item.media?.[backend]?.state_checks]).filter(([,value]) => value && Object.keys(value).length);
    if (checks.length) { const list = el('ul','text-list'); checks.forEach(([backend,value]) => list.append(el('li','',`${backend}: ${Object.entries(value).map(([k,v]) => `${k.replaceAll('_',' ')} ${Array.isArray(v) ? v.join('/') : v}`).join('; ')}`))); add(automated.body,el('h3','','State capture checks'),list); }
    technicalBody.append(automated.node); main.append(technical);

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
  function renderDocument(main, source) {
    const section = panel('Local document', source.path || 'Review document'); const documentBody = el('article','review-document');
    let paragraph = [], list = null, fence = null, code = [];
    function flushParagraph() { if (paragraph.length) documentBody.append(el('p','',paragraph.join(' '))); paragraph = []; }
    function flushCode() { documentBody.append(add(el('pre'),el('code','',code.join('\n')))); code = []; }
    for (const line of String(source.content || '').split(/\r?\n/)) {
      const fenceMatch = line.match(/^\s*(`{3,}|~{3,})/);
      if (fence) {
        if (fenceMatch && fenceMatch[1][0] === fence[0] && fenceMatch[1].length >= fence.length) { flushCode(); fence = null; } else code.push(line);
        continue;
      }
      if (fenceMatch) { flushParagraph(); list = null; fence = fenceMatch[1]; continue; }
      if (!line.trim()) { flushParagraph(); list = null; continue; }
      const heading = line.match(/^(#{1,6})\s+(.+)$/);
      if (heading) { flushParagraph(); list = null; documentBody.append(el(`h${Math.min(6,heading[1].length + 1)}`,'',heading[2].replace(/\s+#+\s*$/, ''))); continue; }
      const bullet = line.match(/^\s*([-*+]|\d+[.)])\s+(.+)$/);
      if (bullet) {
        flushParagraph(); const type = /^\d/.test(bullet[1]) ? 'OL' : 'UL';
        if (!list || list.tagName !== type) { list = el(type.toLowerCase()); documentBody.append(list); }
        list.append(el('li','',bullet[2])); continue;
      }
      list = null; paragraph.push(line.trim());
    }
    flushParagraph(); if (fence) flushCode();
    if (!documentBody.childElementCount) documentBody.append(el('p','muted','No document content recorded.'));
    section.body.append(documentBody); main.append(section.node);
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
  const upAutoBadge = (f) => badge(f.automated.status === 'passed' ? 'passed' : f.automated.status === 'invalid' || f.automated.status === 'failed' ? 'failed' : 'unsupported', f.automated.label);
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
  function renderUpstreamNavigation(nav) {
    if (!upstream()) return;
    const group = el('div','nav-upstream'); group.append(el('div','group-label','Upstream gallery'));
    const id = selectedId();
    const link = el('a', id === 'upstream' ? 'active' : ''); link.href = '#upstream'; add(link, el('span','',`Original figures`), el('span','nav-count',`${upstream().unreviewed_originals}`)); group.append(link);
    for (const f of upBatch()) { const item = el('a', id === 'upstream:' + f.key ? 'active' : ''); item.href = upHash(f.key); add(item, el('span',`nav-status ${upVerdictBadge[f.feedback.verdict] || 'pending'}`), el('span','',upTitle(f))); group.append(item); }
    nav.append(group);
  }
  function renderUpstreamTeaser(main) {
    if (!upstream()) return;
    const u = upstream(); const originals = upFigures().filter(f => f.section === 'original');
    const section = panel('Upstream Matplotlib gallery', `${u.unreviewed_originals} of ${originals.length} original output figures await a verdict. Simplest first, ${u.batch_size} at a time.`);
    const open = el('a','primary-link','Review upstream figures →'); open.href = '#upstream'; section.body.append(open); main.append(section.node);
  }
  function upStats(main) {
    const originals = upFigures().filter(f => f.section === 'original');
    const count = (pred) => originals.filter(pred).length;
    const stats = el('div','stats');
    for (const [value,label,cls] of [[originals.length,'Original figures',''],[count(f => f.automated.status === 'passed'),'Native captured','accept'],[count(f => f.automated.status !== 'passed'),'Unsupported or failed','issue'],[count(f => f.feedback.verdict === 'pending'),'Awaiting verdict','pending']]) add(stats, add(el('div',`stat ${cls}`), el('strong','',value), el('span','',label)));
    main.append(stats);
  }
  function upCard(f) {
    const card = el('a','focus-case upstream-card'); card.href = upHash(f.key);
    const thumbs = el('div','thumb-pair');
    for (const [side,label] of [['reference','Reference'],['native','Native']]) {
      const url = safeUrl(f[side].image_url); const cell = el('div','thumb');
      if (url) { const img = el('img'); img.src = url; img.alt = `${upTitle(f)} · ${label}`; img.loading = 'lazy'; cell.append(img); } else cell.append(el('span','thumb-missing',side === 'native' ? `No native output · ${f.native.status.replace('_',' ')}` : 'No reference'));
      cell.append(el('small','',label)); thumbs.append(cell);
    }
    add(card, el('strong','',upTitle(f)), el('small','muted',`Tier ${f.example.complexity_tier ?? '?'} · ${f.example.category} · ${(f.example.required_features || []).join(', ') || 'no tags'}`), thumbs, add(el('span','focus-badges'), upAutoBadge(f), upVerdict(f)));
    return card;
  }
  function upTree(main) {
    const section = panel('All figures', 'Every output figure, grouped by coverage kind, complexity tier and upstream category. Open a group or jump directly.');
    const select = el('select','figure-select'); select.setAttribute('aria-label','Jump to an upstream figure'); select.append(el('option','', 'Jump to a figure…'));
    const groups = new Map();
    for (const f of upFigures()) { const name = `${f.section_label} · tier ${f.example.complexity_tier ?? '?'} · ${f.example.category}`; if (!groups.has(name)) groups.set(name, []); groups.get(name).push(f); }
    for (const [name, items] of groups) { const optgroup = el('optgroup'); optgroup.label = name; items.forEach(f => { const option = el('option','',`${upTitle(f)} — ${f.automated.label} · ${upVerdictLabels[f.feedback.verdict]}`); option.value = f.key; optgroup.append(option); }); select.append(optgroup); }
    select.addEventListener('change',() => { if (select.value && upFigure(select.value)) location.hash = upHash(select.value); });
    section.body.append(select);
    const sections = new Map();
    for (const f of upFigures()) { if (!sections.has(f.section_label)) sections.set(f.section_label, new Map()); const examples = sections.get(f.section_label); const group = `Tier ${f.example.complexity_tier ?? '?'} · ${f.example.category}`; if (!examples.has(group)) examples.set(group, new Map()); const byExample = examples.get(group); if (!byExample.has(f.example_id)) byExample.set(f.example_id, []); byExample.get(f.example_id).push(f); }
    for (const [label, groupsInSection] of sections) {
      const details = el('details','figure-tree'); const total = [...groupsInSection.values()].reduce((n,m) => n + [...m.values()].flat().length, 0);
      details.append(el('summary','',`${label} (${total})`));
      for (const [group, examples] of groupsInSection) {
        details.append(el('div','group-label',group)); const list = el('ul','example-list');
        for (const [exampleId, figures] of examples) { const row = el('li'); row.append(el('span','example-id',exampleId)); const chips = el('span','chips'); figures.forEach(f => { const chip = el('a','chip'); chip.href = upHash(f.key); chip.title = `${f.automated.label} · ${upVerdictLabels[f.feedback.verdict]}`; add(chip, el('span',`nav-status ${upVerdictBadge[f.feedback.verdict] || 'pending'}`), el('span','',`Fig ${f.figure_index + 1}`), el('span',`chip-auto ${f.automated.status === 'passed' ? 'ok' : 'no'}`, f.automated.status === 'passed' ? 'native' : f.native.status.replace('_',' '))); chips.append(chip); }); row.append(chips); list.append(row); }
        details.append(list);
      }
      section.body.append(details);
    }
    main.append(section.node);
  }
  function upCriteria(main, f) {
    const criteria = panel('Functional criteria', 'Functional equivalence, not pixel identity.'); const columns = el('div','two-columns');
    const left = add(el('div'), el('h3','','Check')); const list = el('ol','text-list'); (upstream().criteria || []).forEach(t => list.append(el('li','',t))); left.append(list);
    const right = add(el('div'), el('h3','','Verdicts')); const help = el('ul','text-list'); for (const [k,v] of Object.entries(upstream().verdict_help || {})) help.append(add(el('li'), el('strong','',`${upVerdictLabels[k]}: `), document.createTextNode(v))); right.append(help);
    if (f) { const known = add(el('div'), el('h3','','Known differences')); const diffs = el('ul','text-list'); [...(f.expected_differences || []), ...(f.semantic_differences || []).map(String)].forEach(t => diffs.append(el('li','',t))); known.append(diffs.childElementCount ? diffs : el('p','muted','None recorded for this figure.')); right.append(known); if (f.classification_notes?.length) { const notes = el('ul','text-list'); f.classification_notes.forEach(t => notes.append(el('li','',t))); right.append(el('h3','','Classification notes'), notes); } }
    add(columns,left,right); criteria.body.append(columns); main.append(criteria.node);
  }
  function renderUpstreamOverview(main) {
    const u = upstream();
    if (!u) { intro(main,'UPSTREAM GALLERY','No upstream gallery configured','Start the server with --upstream-ready to review upstream Matplotlib figures.'); return; }
    intro(main,'UPSTREAM MATPLOTLIB GALLERY','Original gallery scripts','Each card is one output figure of an unchanged upstream script, rendered by Matplotlib (Agg reference) and natively by Datoviz. Automated capture status is separate from your verdict.');
    upStats(main);
    const batch = panel('Current batch', u.batch.length ? `The ${u.batch.length} simplest original figures without a verdict for this candidate.` : 'Every original figure has a verdict for this candidate.');
    const list = el('div','focus-cases upstream-cards'); upBatch().forEach(f => list.append(upCard(f))); batch.body.append(list.childElementCount ? list : el('p','muted','Nothing pending. Use All figures to revisit earlier verdicts.')); main.append(batch.node);
    upTree(main);
    const criteria = el('details','technical'); criteria.append(el('summary','','Functional criteria and verdict meanings')); const holder = el('div'); upCriteria(holder, null); criteria.append(holder); main.append(criteria);
    const technical = el('details','technical'); technical.append(el('summary','','Technical evidence: frozen runs and provenance'));
    const runs = el('div'); for (const run of u.runs || []) { const p = panel(`Run ${run.index} · ${run.kind}`, `Candidate ${run.candidate_id}`); const fields = el('div','candidate'); for (const [label,value] of [['Run manifest sha256',run.run_sha256],['Corpus digest',run.corpus_digest],['VisPy2 revision',run.provenance?.vispy2_revision],['GSP revision',run.provenance?.gsp_revision],['Matplotlib source revision',run.provenance?.matplotlib_source_revision],['Harness sha256',run.provenance?.harness_sha256],['Native library sha256',run.provenance?.native_library_sha256],['Packages',Object.entries(run.provenance?.packages || {}).map(([k,v]) => `${k} ${v}`).join(', ')],['Reference',run.provenance?.reference_backend],['Native capture',run.provenance?.native_capture]]) add(fields, add(el('div'),el('span','field-label',label),el('code','',value || 'Not recorded'))); p.body.append(fields); runs.append(p.node); }
    runs.append(el('p','muted',`pilot-ready sha256 ${u.ready_sha256}. ${u.launch_available ? 'Interactive launches use the runner’s allowlisted registry.' : 'Interactive launches unavailable: ' + u.launch_reason}`));
    technical.append(runs); main.append(technical);
  }
  function upMedia(f, side) {
    const record = f[side]; const label = side === 'reference' ? 'Matplotlib reference' : 'Datoviz native';
    const card = el('section','media-card'); add(card, add(el('div','media-heading'), el('h3','',label), el('span','',side === 'reference' ? 'Agg capture of the unchanged script' : record.status === 'passed' ? 'Adapter-native capture' : `Status: ${record.status.replace('_',' ')}`)));
    const url = safeUrl(record.image_url);
    if (url) {
      const image = el('img'); image.src = url; image.alt = `${upTitle(f)} · ${label}`;
      const zoom = button('',() => { $('#full-image').src = url; $('#full-image').alt = image.alt; $('#image-caption').textContent = image.alt; $('#image-dialog').showModal(); },'media-image'); zoom.setAttribute('aria-label',`Enlarge ${label} image`); zoom.append(image); card.append(zoom);
      const full = el('a','full-size','Open full size'); full.href = url; full.target = '_blank'; full.rel = 'noopener'; card.append(full);
    } else {
      const box = el('div','media-diagnostic'); box.setAttribute('role','note');
      add(box, el('strong','',side === 'native' ? (record.status === 'passed' ? 'Native capture missing or changed' : `No native output: ${record.status.replace('_',' ')}`) : 'No reference capture'), el('p','',record.diagnostic || (record.problems || []).join('; ') || 'No diagnostic recorded.'), el('small','muted','Shown as a diagnostic. Nothing is substituted for the missing image.'));
      card.append(box);
    }
    const logUrl = safeUrl(record.log_url); if (logUrl) { const log = el('a','full-size','Child log'); log.href = logUrl; log.target = '_blank'; log.rel = 'noopener'; card.append(log); }
    return card;
  }
  function upRuns(main, f) {
    if (!launchVisible()) return;
    const runs = panel('Run locally','Opens the unchanged script in windows on the review server’s desktop. All of the script’s figures open.'); runs.node.classList.add('run-panel');
    const actions = el('div','actions run-actions');
    for (const [mode,label,cls] of [['both','▶ Run both','primary'],['reference','Run Matplotlib reference','quiet'],['native','Run Datoviz native','quiet']]) {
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
  function upFeedback(main, f) {
    if (state.read_only) return;
    const draft = upDraft(f); const review = panel('Your assessment','Saved automatically for this exact figure and candidate'); review.node.classList.add('assessment-panel');
    if (f.feedback.stale) review.body.append(el('div','stale',`An earlier verdict is kept (${upVerdictLabels[f.feedback.recorded?.verdict] || f.feedback.recorded?.verdict} · ${f.feedback.recorded?.timestamp} · candidate ${f.feedback.recorded?.candidate_id}). It does not apply to this output; inspect it before choosing a verdict.`));
    const verdicts = el('div','verdicts'); verdicts.setAttribute('role','group'); verdicts.setAttribute('aria-label','Human verdict');
    for (const [value,label] of [['approve','Approve'],['issue','Issue'],['reject','Reject'],['defer','Defer'],['pending','Pending']]) {
      const btn = button(label,() => { draft.verdict = value; draft.dirty = true; verdicts.querySelectorAll('button').forEach(node => node.setAttribute('aria-pressed',String(node.dataset.value === value))); upSave(f,true); });
      btn.dataset.verdict = value === 'approve' ? 'accept' : value; btn.dataset.value = value; btn.setAttribute('aria-pressed',String(draft.verdict === value));
      if (value === 'approve' && !f.approvable) { btn.disabled = true; btn.dataset.permanentlyDisabled = 'true'; btn.title = 'Approval needs a completed native render with matching captures.'; }
      verdicts.append(btn);
    }
    verdicts.querySelectorAll('button').forEach(node => node.setAttribute('aria-pressed',String(node.dataset.value === draft.verdict)));
    const label = el('label','','Review notes'); label.htmlFor = 'review-note'; const textarea = el('textarea'); textarea.id = 'review-note'; textarea.rows = 2; textarea.value = draft.note; textarea.placeholder = 'Describe missing elements, wrong data or layout defects.';
    textarea.addEventListener('input',() => { draft.note = textarea.value; draft.dirty = true; upSave(f,false); });
    const status = el('span','save-status','Saved assessment'); status.id = 'save-status'; status.setAttribute('aria-live','polite');
    const form = el('div'); add(form, verdicts, f.approvable ? null : el('p','muted','Approve is unavailable: there is no completed native render to approve. Record Issue, Reject or Defer.'), label, textarea, add(el('div','save-row'),status)); review.body.append(form); setTimeout(() => setStatus(draft));
    const history = el('details','history'); const entries = f.feedback.history || []; history.append(el('summary','',`Assessment history (${entries.length})`)); const list = el('ol');
    entries.slice().reverse().forEach(entry => { const line = el('li'); add(line, el('strong','',`${upVerdictLabels[entry.verdict] || entry.verdict} · ${entry.timestamp || ''}${entry.figure_fingerprint !== f.fingerprint ? ' · other inputs' : ''}`)); if (entry.note) line.append(el('p','',entry.note)); line.append(el('code','',`${entry.candidate_id || ''} ${String(entry.figure_fingerprint || '').slice(0,12)}`)); list.append(line); });
    history.append(entries.length ? list : el('p','muted','No earlier assessments recorded.')); review.body.append(history); main.append(review.node);
  }
  function renderUpstreamFigure(main, f) {
    const batch = upstream().batch.includes(f.key);
    intro(main, `UPSTREAM GALLERY · ${f.section_label.toUpperCase()} · TIER ${f.example.complexity_tier ?? '?'} · ${String(f.example.category).toUpperCase()}`, upTitle(f), `Features: ${(f.example.required_features || []).join(', ') || 'not tagged'}${f.example.code_lines ? ` · ${f.example.code_lines} code lines` : ''}.`, add(el('span','focus-badges'), upAutoBadge(f), upVerdict(f)));
    const sequence = batch ? upBatch() : upFigures().filter(x => x.section === f.section);
    const index = sequence.findIndex(x => x.key === f.key);
    const navigation = el('nav','case-navigation'); navigation.setAttribute('aria-label','Figure navigation'); const actions = el('div','actions');
    for (const [offset,label,name] of [[-1,'← Previous','Previous figure'],[1,'Next →','Next figure']]) { const target = sequence[index + offset]; const step = button(label,() => { if (target) location.hash = upHash(target.key); },'quiet'); step.setAttribute('aria-label',name); if (target) step.title = upTitle(target); else { step.disabled = true; step.dataset.permanentlyDisabled = 'true'; } actions.append(step); }
    const back = el('a','quiet-link','All upstream figures'); back.href = '#upstream';
    add(navigation, actions, el('span','muted',`${index + 1} of ${sequence.length} ${batch ? 'in the current batch' : 'in ' + f.section_label.toLowerCase()}`), back); main.append(navigation);
    const siblings = upFigures().filter(x => x.example_id === f.example_id && x.run === f.run).sort((a,b) => a.figure_index - b.figure_index);
    if (siblings.length > 1) { const tabs = el('div','media-toggles figure-tabs'); tabs.setAttribute('role','group'); tabs.setAttribute('aria-label','Figures of this example'); siblings.forEach(s => { const tab = button(`Figure ${s.figure_index + 1}`,() => { location.hash = upHash(s.key); }); tab.setAttribute('aria-pressed',String(s.key === f.key)); tabs.append(tab); }); main.append(add(el('div','state-bar'), el('span','muted','This script produced several figures; each has its own verdict:'), tabs)); }
    upRuns(main, f);
    upFeedback(main, f);
    add(main, add(el('div','media-grid'), upMedia(f,'reference'), upMedia(f,'native')));
    main.append(add(el('p','muted automated-line'), el('strong','',`Automated: ${f.automated.label}. `), document.createTextNode(f.automated.summary)));
    upCriteria(main, f);
    const technical = el('details','technical'); technical.append(el('summary','','Provenance: source, hashes and native diagnostics'));
    const body = el('div'); const fields = el('div','candidate'); const run = upstream().runs[f.run] || {};
    for (const [label,value] of [['Figure identity',f.key],['Figure fingerprint',f.fingerprint],['Candidate',run.candidate_id],['Run manifest sha256',run.run_sha256],['Source sha256',f.example.source_sha256],['Reference sha256',f.reference.image_sha256],['Native sha256',f.native.image_sha256],['Native capture',f.native.capture_method],['Comparison (informational)',f.comparison ? Object.entries(f.comparison).map(([k,v]) => `${k} ${v}`).join(', ') : '']]) add(fields, add(el('div'),el('span','field-label',label),el('code','',value || 'Not recorded')));
    body.append(fields);
    const links = el('ul','text-list'); for (const [label,url] of [['Upstream gallery page',f.example.page_url],['Upstream source at the pinned revision',f.example.source_url]]) { if (!url || !/^https:\/\//.test(url)) continue; const a = el('a','',label); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; links.append(add(el('li'),a)); } body.append(links);
    if (f.native.native_diagnostics?.length) { const list = el('ul','text-list'); f.native.native_diagnostics.forEach(t => list.append(el('li','',t))); body.append(el('h3','','Native import diagnostics'), list); }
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
