'use strict';
// Outreach storyboard review. All plan and feedback text is rendered with textContent;
// external links must be https and open without an opener. Nothing on this page plays
// media, simulates measurements or starts any job: it saves private planning feedback.
(() => {
  const $ = (selector) => document.querySelector(selector);
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text !== undefined && text !== null) node.textContent = String(text); return node; };
  const add = (parent, ...children) => { children.flat().filter(Boolean).forEach(child => parent.append(child)); return parent; };
  const SVG = 'http://www.w3.org/2000/svg';
  const svg = (tag, attrs = {}) => { const node = document.createElementNS(SVG, tag); Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, String(v))); return node; };
  const COMBINE = 'combine';
  const SHOT_LABELS = {keep: 'Keep', change: 'Change', cut: 'Cut'};
  let view = null, token = '', draft = null, baseRevision = 0, dirty = false, saving = false;
  const ui = {story: null, shot: {}, framing: 'desktop', text: 'captions', diffLarge: false};

  function externalLink(label, value) {
    try {
      const url = new URL(value);
      if (url.protocol !== 'https:' || url.username || url.password) throw new Error('unsafe');
      const link = el('a', 'or-ext', label); link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
      return link;
    } catch { return el('span', 'or-muted', `${label} (link withheld: not a safe https URL)`); }
  }
  function setConnection(text, error = false) { const node = $('#or-connection'); node.textContent = text; node.classList.toggle('error', error); }

  async function request(path, data) {
    let response;
    try {
      response = await fetch(new URL(path, document.baseURI), {cache: 'no-store', ...(data ? {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Review-Token': token}, body: JSON.stringify(data)} : {})});
    } catch {
      const error = new Error('the review server could not be reached'); error.code = 'unreachable'; throw error;
    }
    let result = {};
    try { result = await response.json(); } catch { result = {}; }
    if (!response.ok) {
      const error = new Error(result.error || `request failed (HTTP ${response.status})`);
      error.code = result.code || null; error.status = response.status; throw error;
    }
    return result;
  }

  const emptyDraft = () => ({story: null, combine: '', shots: {}, choices: Object.fromEntries(view.plan.choices.map(c => [c.id, null])), change_one: '', decision: null});
  function draftFromSaved() {
    const saved = view.saved?.current?.feedback;
    const base = emptyDraft();
    if (!saved) return base;
    return {...base, ...JSON.parse(JSON.stringify(saved)), choices: {...base.choices, ...(saved.choices || {})}};
  }
  function markDirty() {
    dirty = true;
    const status = $('#or-save-status');
    updateCounts();
    if (status && !saving) { status.className = 'or-save-status pending'; status.textContent = 'Unsaved changes on this page.'; }
  }
  window.addEventListener('beforeunload', (event) => { if (dirty) { event.preventDefault(); event.returnValue = ''; } });

  // --- sketches: conceptual drawings, never data ---------------------------------
  function sketch(kind) {
    const figure = el('figure', 'or-sketch');
    const art = svg('svg', {viewBox: '0 0 160 90', role: 'img', 'aria-label': 'Conceptual sketch, not data'});
    art.append(svg('rect', {x: 0, y: 0, width: 160, height: 90, rx: 4, class: 'or-sketch-bg'}));
    if (kind === 'rim') {
      for (let i = 0; i <= 36; i += 1) {
        const t = Math.PI * (0.15 + 1.25 * i / 36);
        art.append(svg('circle', {cx: (80 + 52 * Math.cos(t)).toFixed(1), cy: (45 - 32 * Math.sin(t) + 3 * Math.sin(i * 1.7)).toFixed(1), r: 1.8, class: 'or-sketch-dot'}));
      }
    } else if (kind === 'section') {
      art.append(svg('line', {x1: 14, y1: 12, x2: 150, y2: 12, class: 'or-sketch-axis'}));
      for (let i = 0; i < 26; i += 1) {
        const x = 24 + i * 4.8;
        art.append(svg('circle', {cx: x.toFixed(1), cy: (16 + (x - 24) * 0.48 + 4 * Math.sin(i * 2.3)).toFixed(1), r: 1.8, class: 'or-sketch-dot'}));
      }
      for (let i = 0; i < 10; i += 1) art.append(svg('circle', {cx: 20 + i * 12, cy: 17 + 2 * Math.sin(i), r: 1.6, class: 'or-sketch-dot faint'}));
    } else {
      const points = [];
      for (let i = 0; i <= 300; i += 1) {
        const t = i / 300, merge = 0.82;
        const amp = t < merge ? 6 + 26 * Math.pow(t / merge, 3) : 32 * Math.exp(-(t - merge) * 40);
        const phase = t < merge ? 40 / Math.pow(1.02 - t / merge * 0.98, 0.6) : 120 + t * 200;
        points.push(`${(8 + 144 * t).toFixed(1)},${(45 - amp * Math.sin(phase)).toFixed(1)}`);
      }
      art.append(svg('polyline', {points: points.join(' '), class: 'or-sketch-line'}));
    }
    const caption = el('figcaption', 'or-sketch-label', 'Sketch · illustration, not data');
    return add(figure, art, caption);
  }

  function dial(proof) {
    const box = el('div', 'or-dial');
    const art = svg('svg', {viewBox: '0 0 120 70', role: 'img', 'aria-label': `${proof.dial_label}. ${proof.dial_status}. No reading shown.`});
    art.append(svg('path', {d: 'M 12 62 A 48 48 0 0 1 108 62', class: 'or-dial-arc'}));
    for (let i = 0; i <= 10; i += 1) {
      const a = Math.PI * (1 - i / 10), c = Math.cos(a), s = Math.sin(a);
      art.append(svg('line', {x1: (60 + 42 * c).toFixed(1), y1: (62 - 42 * s).toFixed(1), x2: (60 + 48 * c).toFixed(1), y2: (62 - 48 * s).toFixed(1), class: 'or-dial-tick'}));
    }
    return add(box, art, el('strong', 'or-dial-label', proof.dial_label), el('span', 'or-dial-status', proof.dial_status), el('p', 'or-small', proof.dial_definition));
  }

  // --- rendering -------------------------------------------------------------------
  function renderUnavailable(reason) {
    const main = $('#or-main');
    const panel = el('section', 'or-panel or-unavailable');
    add(panel, el('p', 'or-eyebrow', 'Outreach'), el('h1', '', 'Outreach review unavailable'),
      el('p', '', reason || 'No outreach plan is configured on this review server.'),
      el('p', 'or-muted', 'Nothing is shown here until root starts the review server with an outreach plan. No storyboard, measurement or saved choice is implied.'));
    const back = el('a', 'or-button-link', '← Back to figures'); back.href = './#gallery';
    panel.append(back);
    main.replaceChildren(panel);
  }

  function disclosure(title, ...children) {
    return add(el('details', 'or-fold'), el('summary', '', title), ...children);
  }

  function render() {
    const {campaign, stories} = view.plan;
    ui.story = (stories.find(s => s.id === draft.story) || stories.find(s => s.suggested_first_view) || stories[0]).id;
    const hero = add(el('header', 'or-hero'), el('p', 'or-eyebrow', campaign.title + ' · Concept review'),
      el('h1', '', 'Which plot should open the video?'));
    const choices = el('section', 'or-choices'); choices.id = 'or-choices';
    const reference = disclosure('Sources, audio research & measurement protocol',
      el('p', 'or-muted', [campaign.title, 'Revision ' + campaign.revision, campaign.date, campaign.label].join(' · ')),
      el('p', '', campaign.question), renderEvidence());
    $('#or-main').replaceChildren(hero, choices, reference);
    renderForm();
  }

  function preview() {
    const story = view.plan.stories.find(s => s.id === draft.story) ||
      view.plan.stories.find(s => s.suggested_first_view) || view.plan.stories[0];
    const box = el('div', 'or-preview');
    const pilot = view.plan.sources.some(src => src.links.some(l => l.url.endsWith('/outreach-usgs-2024/index.html')));
    const captures = {
      'pacific-map': ['pacific', '21,184 Pacific earthquakes'],
      'depth-section': ['japan', '353 earthquakes near Japan']
    };
    const capture = pilot && Object.hasOwn(captures, story.id) && captures[story.id];
    if (capture) {
      const [name, description] = capture;
      const link = el('a'); link.href = './media/outreach-usgs-2024/index.html';
      link.target = '_blank'; link.rel = 'noopener noreferrer';
      const image = el('img'); image.alt = description + ' · VisPy2 native capture';
      image.src = './media/outreach-usgs-2024/' + name + '-native.png';
      image.addEventListener('error', () => link.replaceWith(el('p', 'or-muted', 'Pilot preview unavailable')));
      add(link, image, el('span', '', 'Compare Matplotlib & VisPy2 captures ↗'));
      add(box, add(el('figure'), link, el('figcaption', '', description + ' · USGS 2024')));
    } else {
      add(box, sketch(story.sketch), el('p', 'or-muted', story.dataset));
    }
    return box;
  }

  function segmented(label, options, current, onPick) {
    const group = el('div', 'or-segmented'); group.setAttribute('role', 'group'); group.setAttribute('aria-label', label);
    group.append(el('span', 'or-seg-label', label));
    options.forEach(([value, text]) => {
      const b = el('button', value === current ? 'active' : '', text); b.type = 'button'; b.setAttribute('aria-pressed', String(value === current));
      b.addEventListener('click', () => onPick(value)); group.append(b);
    });
    return group;
  }

  function renderWorkspace() {
    const plan = view.plan, story = plan.stories.find(s => s.id === ui.story);
    const index = Math.min(ui.shot[story.id] || 0, story.shots.length - 1);
    const shot = story.shots[index];
    const wrap = el('section', 'or-workspace'); wrap.id = 'or-story';
    const board = el('div', 'or-board');
    const title = el('h2', '', `${story.letter} · ${story.title} — storyboard`); title.id = 'or-story-title'; title.tabIndex = -1;
    const jump = el('a', 'or-jump', 'Back to choices ↑'); jump.href = '#or-choices';
    board.append(segmented('View storyboard', plan.stories.map(s => [s.id, s.title]), story.id, id => {
      ui.story = id; rerenderWorkspace(); $('#or-story-title').focus();
    }));
    add(board, el('strong', '', story.hook), el('p', '', story.tradeoff), el('p', 'or-muted', story.dataset));
    add(board, add(el('div', 'or-board-head'), title, jump), el('p', '', story.summary),
      el('p', 'or-label small', 'Static storyboard frames only · no footage, no playback, no measured speeds'));
    const controls = el('div', 'or-controls');
    add(controls,
      segmented('Framing', [['desktop', 'Desktop 16:9'], ['phone', 'Phone 9:16']], ui.framing, v => { ui.framing = v; rerenderWorkspace(); }),
      segmented('Text', [['captions', 'Captions on'], ['transcript', 'Text transcript']], ui.text, v => { ui.text = v; rerenderWorkspace(); }));
    board.append(controls);

    const frame = el('figure', `or-frame ${ui.framing}`);
    frame.setAttribute('aria-label', `Static frame for ${shot.start}–${shot.end} s, ${ui.framing === 'phone' ? 'phone 9:16' : 'desktop 16:9'} framing`);
    const inner = el('div', 'or-frame-inner');
    add(inner, el('span', 'or-frame-tag', `Storyboard frame · ${shot.start}–${shot.end} s · no footage`),
      add(el('div', 'or-frame-body'), el('strong', '', shot.title), el('p', '', shot.shot)),
      ui.text === 'captions' ? el('p', 'or-caption', shot.narration) : null);
    frame.append(inner);
    const step = el('div', 'or-step');
    const prev = el('button', '', '← Previous shot'); prev.type = 'button'; prev.disabled = index === 0;
    prev.addEventListener('click', () => pickShot(story, index - 1));
    const next = el('button', '', 'Next shot →'); next.type = 'button'; next.disabled = index === story.shots.length - 1;
    next.addEventListener('click', () => pickShot(story, index + 1));
    add(step, prev, el('span', 'or-muted', `Shot ${index + 1} of ${story.shots.length}`), next);
    board.append(frame, step);

    const strip = el('ol', 'or-strip'); strip.setAttribute('aria-label', 'Shot strip');
    story.shots.forEach((item, i) => {
      const li = el('li'); li.style.flexGrow = String(item.end - item.start);
      const b = el('button', i === index ? 'active' : ''); b.type = 'button';
      if (i === index) b.setAttribute('aria-current', 'step');
      add(b, el('span', 'or-strip-time', `${item.start}–${item.end} s`), el('span', 'or-strip-title', item.title));
      const mark = draft.shots[story.id]?.[item.id]?.decision; if (mark) b.append(el('span', `or-strip-mark ${mark}`, SHOT_LABELS[mark]));
      b.addEventListener('click', () => pickShot(story, i));
      add(strip, add(li, b));
    });
    board.append(strip);
    if (ui.text === 'transcript') {
      const transcript = el('ol', 'or-transcript'); transcript.setAttribute('aria-label', 'Narration transcript');
      story.shots.forEach(item => add(transcript, add(el('li'), el('span', 'or-time', `${item.start}–${item.end} s`), el('span', '', item.narration))));
      add(board, el('h3', '', 'Transcript'), transcript);
    }
    board.append(disclosure('Two-line rerun & FPS display', renderSharedCut()));
    add(board, el('h3', '', 'Every shot'), el('p', 'or-muted', 'Leave a shot blank, or mark it Keep, Change or Cut with a short comment. Notes are kept per story.'), renderShotList(story));
    return add(wrap, board);
  }

  function rerenderWorkspace() {
    const scroll = window.scrollY, active = document.activeElement?.dataset?.focusKey;
    const fresh = renderWorkspace(); $('#or-story').replaceWith(fresh);
    window.scrollTo(0, scroll);
    if (active) document.querySelector(`[data-focus-key="${CSS.escape(active)}"]`)?.focus();
  }
  function pickShot(story, i) { ui.shot[story.id] = i; rerenderWorkspace(); document.querySelector('.or-strip button.active')?.focus(); }

  function shotNote(storyId, shotId) { return draft.shots[storyId]?.[shotId] || {decision: null, comment: ''}; }
  function setShotNote(storyId, shotId, patch) {
    const current = {...shotNote(storyId, shotId), ...patch};
    draft.shots[storyId] = draft.shots[storyId] || {};
    if (!current.decision && !current.comment) delete draft.shots[storyId][shotId]; else draft.shots[storyId][shotId] = current;
    if (!Object.keys(draft.shots[storyId]).length) delete draft.shots[storyId];
    markDirty();
  }

  function renderShotList(story) {
    const list = el('ol', 'or-shots');
    story.shots.forEach((shot, i) => {
      const note = shotNote(story.id, shot.id);
      const item = el('li', 'or-shot' + (i === (ui.shot[story.id] || 0) ? ' current' : ''));
      const head = el('div', 'or-shot-head');
      add(head, el('span', 'or-time', `${shot.start}–${shot.end} s`), el('h4', '', shot.title));
      const facts = el('dl', 'or-facts');
      add(facts, el('dt', '', 'Shot'), el('dd', '', shot.shot));
      if (shot.sound) add(facts, el('dt', '', 'Sound'), el('dd', '', shot.sound));
      add(facts, el('dt', '', 'Narration / subtitle'), el('dd', 'or-quote', `“${shot.narration}”`));
      const fieldset = el('fieldset', 'or-radios inline');
      fieldset.append(el('legend', 'or-sr', `Decision for ${story.letter} ${shot.start}–${shot.end} s`));
      const name = `shot-${story.id}-${shot.id}`;
      Object.entries(SHOT_LABELS).forEach(([value, label]) => fieldset.append(radio(name, value, label, note.decision === value, () => { setShotNote(story.id, shot.id, {decision: value}); updateStripMarks(story); })));
      const clear = el('button', 'quiet small', 'Clear'); clear.type = 'button'; clear.dataset.focusKey = `${name}-clear`;
      clear.addEventListener('click', () => { fieldset.querySelectorAll('input').forEach(input => { input.checked = false; }); setShotNote(story.id, shot.id, {decision: null}); updateStripMarks(story); });
      fieldset.append(clear);
      const label = el('label', 'or-field');
      const comment = el('input'); comment.type = 'text'; comment.maxLength = 1000; comment.value = note.comment || ''; comment.dataset.focusKey = `${name}-comment`;
      comment.placeholder = 'Short comment (optional)';
      comment.addEventListener('input', () => setShotNote(story.id, shot.id, {comment: comment.value}));
      add(label, el('span', 'or-sr', `Comment for ${story.letter} ${shot.start}–${shot.end} s`), comment);
      add(list, add(item, head, facts, fieldset, label));
    });
    return list;
  }
  function updateStripMarks(story) {
    document.querySelectorAll('.or-strip li').forEach((li, i) => {
      const button = li.querySelector('button'); button.querySelector('.or-strip-mark')?.remove();
      const mark = draft.shots[story.id]?.[story.shots[i].id]?.decision; if (mark) button.append(el('span', `or-strip-mark ${mark}`, SHOT_LABELS[mark]));
    });
  }

  function renderSharedCut() {
    const {shared_cut: cut, proof} = view.plan;
    const section = el('section', 'or-cut' + (ui.diffLarge ? ' large' : ''));
    const head = el('div', 'or-board-head');
    const toggle = el('button', 'quiet', ui.diffLarge ? 'Smaller diff' : 'Enlarge diff'); toggle.type = 'button';
    toggle.setAttribute('aria-expanded', String(ui.diffLarge)); toggle.dataset.focusKey = 'diff-toggle';
    toggle.addEventListener('click', () => { ui.diffLarge = !ui.diffLarge; rerenderWorkspace(); });
    add(head, el('h3', '', 'The cut at the reveal (every story)'), toggle);
    const code = el('pre', 'or-diff'); code.setAttribute('aria-label', 'Two added lines before the existing pyplot import');
    cut.added.forEach(line => add(code, el('span', 'or-diff-add', `+ ${line}`)));
    cut.context.forEach(line => add(code, el('span', 'or-diff-ctx', `  ${line}`)));
    const term = add(el('div', 'or-term'), el('code', '', `$ ${cut.command}`), el('span', 'or-rerun', cut.rerun_label));
    const ratio = el('div', 'or-ratio');
    add(ratio, el('strong', '', proof.ratio_card.title), add(el('dl', ''), proof.ratio_card.rows.flatMap(row => [el('dt', '', row.label), el('dd', '', row.value)])),
      el('p', 'or-small', 'Separate from the dial. Pending until isolated runs are measured.'));
    const grid = add(el('div', 'or-cut-grid'), add(el('div', 'or-code'), code, term, el('p', 'or-small', cut.note)), dial(proof), ratio);
    const rules = el('ul', 'or-rules'); proof.fixed_rules.forEach(rule => rules.append(el('li', '', rule)));
    return add(section, head, grid, el('h4', '', 'These rules survive every edit'), rules);
  }

  let radioCount = 0;
  function radio(name, value, label, checked, onChange) {
    const wrap = el('label', 'or-radio'); const input = el('input'); input.type = 'radio'; input.name = name; input.value = value; input.checked = checked;
    input.id = `or-r${radioCount += 1}`; input.dataset.focusKey = `${name}=${value}`;
    input.addEventListener('change', () => { if (input.checked) onChange(); });
    return add(wrap, input, el('span', '', label));
  }
  function choiceGroup(title, name, options, current, onPick, note) {
    const fieldset = el('fieldset', 'or-radios');
    fieldset.append(el('legend', '', title));
    if (note) fieldset.append(el('p', 'or-small', note));
    options.forEach(([value, label]) => fieldset.append(radio(name, value, label, current === value, () => onPick(value))));
    const clear = el('button', 'quiet small or-clear', 'Clear'); clear.type = 'button'; clear.dataset.focusKey = `${name}-clear`;
    clear.setAttribute('aria-label', `Clear ${title}`);
    clear.addEventListener('click', () => { fieldset.querySelectorAll('input').forEach(input => { input.checked = false; }); onPick(null); });
    return add(el('div', 'or-group'), fieldset, clear);
  }

  function updateCounts() {
    const count = Object.values(draft.shots).reduce((n, entries) => n + Object.keys(entries).length, 0);
    const settings = [...Object.values(draft.choices), draft.decision].filter(Boolean).length;
    $('#or-settings').textContent = 'Reveal, sound & planning decision' + (settings ? ' · ' + settings + ' selected' : '');
    $('#or-notes').textContent = 'Storyboards & shot comments' + (count ? ' · ' + count + ' marked' : '');
    $('#or-note').textContent = draft.change_one ? 'Your note' : 'Add a note';
  }

  function renderForm() {
    const aside = $('#or-choices'); if (!aside) return;
    const plan = view.plan;
    const form = el('form', 'or-form'); form.noValidate = true;
    form.addEventListener('submit', (event) => { event.preventDefault(); save(); });
    const pick = value => {
      draft.story = value;
      $('.or-preview').replaceWith(preview());
      if (value && value !== COMBINE) {
        ui.story = value;
        $('#or-story').replaceWith(renderWorkspace());
      }
      markDirty();
    };
    const picker = choiceGroup('Your pick', 'story', plan.stories.map(s => [s.id, s.title]), draft.story, pick);
    picker.classList.add('or-picker');
    picker.querySelectorAll('label').forEach((label, index) => {
      const story = plan.stories[index];
      if (story.suggested_first_view) label.append(el('span', 'or-tag', 'Recommended'));
      if (story.id === 'chirp') label.append(el('span', 'or-small', 'Sketch only'));
    });
    const mix = disclosure('Combine stories', radio('story', COMBINE, 'Combine', draft.story === COMBINE, () => pick(COMBINE)));
    mix.open = draft.story === COMBINE || Boolean(draft.combine);
    picker.querySelector('fieldset').append(mix);
    const panel = add(el('div', 'or-pick'), picker);
    if (!view.persistence.available) panel.append(el('p', 'or-alert', 'Saving unavailable. Copy your review summary below. ' + (view.persistence.reason || '')));
    const combine = el('label', 'or-field');
    const combineInput = el('textarea'); combineInput.rows = 2; combineInput.maxLength = 2000; combineInput.value = draft.combine || ''; combineInput.dataset.focusKey = 'combine';
    combineInput.addEventListener('input', () => { draft.combine = combineInput.value; markDirty(); });
    add(combine, el('span', '', 'If combining: which shots from which stories?'), combineInput);
    mix.append(combine);
    const options = el('div', 'or-options');
    plan.choices.forEach(choice => options.append(choiceGroup(choice.label, `choice-${choice.id}`, choice.options.map(o => [o.id, o.label]), draft.choices[choice.id], v => { draft.choices[choice.id] = v; markDirty(); }, choice.note)));
    const change = el('label', 'or-field');
    const changeInput = el('textarea'); changeInput.rows = 2; changeInput.maxLength = 4000; changeInput.value = draft.change_one || ''; changeInput.dataset.focusKey = 'change_one';
    changeInput.addEventListener('input', () => { draft.change_one = changeInput.value; markDirty(); });
    add(change, el('span', '', 'One thing to change (optional)'), changeInput);
    const note = disclosure('', change);
    note.open = Boolean(draft.change_one);
    panel.append(note);
    options.append(choiceGroup('Decision', 'decision', plan.decisions.map(d => [d.id, d.label]), draft.decision, v => { draft.decision = v; markDirty(); },
      '“Ready for production planning” asks root for a production plan. It authorizes nothing by itself.'));
    const actions = el('div', 'or-actions');
    const saveButton = el('button', 'primary', 'Save private feedback'); saveButton.type = 'submit'; saveButton.disabled = !view.persistence.available || saving; saveButton.id = 'or-save';
    const copy = el('button', '', 'Copy review summary'); copy.type = 'button'; copy.addEventListener('click', copySummary);
    const reload = el('button', 'quiet', 'Reload saved state'); reload.type = 'button'; reload.addEventListener('click', () => reloadSaved(true));
    add(actions, copy, reload);
    const status = el('p', 'or-save-status'); status.id = 'or-save-status'; status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
    if (dirty) { status.classList.add('pending'); status.textContent = 'Unsaved changes on this page.'; }
    const copyBox = el('div', 'or-copybox'); copyBox.id = 'or-copybox'; copyBox.hidden = true;
    const pitch = add(el('div', 'or-pitch'), preview(),
      el('p', '', 'Demo idea · slow Matplotlib pan → add two lines → rerun for a smooth native pan. FPS still to measure.'),
      el('p', 'or-small', 'Planned audio · AI narration, subtitles and music.'));
    add(panel, saveButton, status);
    const settings = disclosure('', options);
    const board = disclosure('', renderWorkspace());
    const saved = disclosure('Saved feedback, copy & reload' + (baseRevision ? ' · revision ' + baseRevision : ''), actions, copyBox, renderSaved());
    if (view.saved?.earlier_plan) panel.prepend(el('p', 'or-alert', 'Saved feedback is from an earlier plan. Review it before saving.'));
    add(form, add(el('div', 'or-lead'), pitch, panel), settings, board, saved);
    form.addEventListener('keydown', event => {
      if (event.key === 'Enter' && event.target.matches('input')) event.preventDefault();
    });
    settings.firstChild.id = 'or-settings';
    board.firstChild.id = 'or-notes';
    note.firstChild.id = 'or-note';
    aside.replaceChildren(form);
    updateCounts();
  }

  function renderSaved() {
    const box = el('section', 'or-saved'); box.setAttribute('aria-label', 'Saved feedback');
    const saved = view.saved;
    if (!saved || !saved.current) { add(box, el('h3', '', 'Saved feedback'), el('p', 'or-small', saved ? 'Nothing saved yet (revision 0).' : 'Saved feedback cannot be shown.')); return box; }
    add(box, el('h3', '', `Saved revision ${saved.current.revision}`), el('p', 'or-small', `Saved ${saved.current.saved_at}${saved.earlier_plan ? ' · recorded against an earlier version of this plan' : ''}`));
    const list = el('ul', 'or-summary'); saved.summary.forEach(line => list.append(el('li', '', line)));
    box.append(list);
    if (saved.history.length) {
      const details = el('details', 'or-history'); details.append(el('summary', '', `Earlier revisions (${saved.history.length})`));
      const ol = el('ol', ''); saved.history.forEach(item => ol.append(el('li', '', `Revision ${item.revision} · ${item.saved_at} · story ${storyLabel(item.story)} · decision ${decisionLabel(item.decision)}`)));
      box.append(add(details, ol));
    }
    return box;
  }
  const storyLabel = (id) => id === COMBINE ? 'Combine' : (view.plan.stories.find(s => s.id === id)?.letter || 'not chosen');
  const decisionLabel = (id) => view.plan.decisions.find(d => d.id === id)?.label || 'not chosen';

  function draftSummary() {
    const plan = view.plan, lines = [];
    lines.push(`${plan.campaign.title} · storyboard revision ${plan.campaign.revision} · ${dirty ? 'UNSAVED draft from this page' : `saved revision ${baseRevision}`}`);
    if (draft.combine && draft.story !== COMBINE) lines.push('Combination notes: ' + draft.combine);
    lines.push(`Story: ${draft.story === COMBINE ? 'Combine' + (draft.combine ? ` — ${draft.combine}` : '') : draft.story ? `${storyLabel(draft.story)} · ${plan.stories.find(s => s.id === draft.story).title}` : 'not chosen'}`);
    plan.choices.forEach(c => lines.push(`${c.label}: ${c.options.find(o => o.id === draft.choices[c.id])?.label || 'not chosen'}`));
    Object.entries(draft.shots).forEach(([sid, entries]) => {
      const story = plan.stories.find(s => s.id === sid);
      Object.entries(entries).forEach(([shotId, note]) => { const shot = story.shots.find(x => x.id === shotId); lines.push(`Shot ${story.letter} ${shot.start}–${shot.end} s (${shot.title}): ${SHOT_LABELS[note.decision] || 'No decision'}${note.comment ? ` — ${note.comment}` : ''}`); });
    });
    if (draft.change_one) lines.push(`One thing to change: ${draft.change_one}`);
    lines.push(`Decision: ${decisionLabel(draft.decision)}`);
    lines.push('Planning feedback only: authorizes no production, audio purchase or publication.');
    return lines.join('\n');
  }
  async function copySummary() {
    const text = draftSummary(), box = $('#or-copybox');
    try {
      await navigator.clipboard.writeText(text);
      box.hidden = false; box.replaceChildren(el('p', 'or-small', 'Copied to the clipboard.'));
    } catch {
      const area = el('textarea', 'or-copytext'); area.readOnly = true; area.rows = 8; area.value = text;
      box.hidden = false; box.replaceChildren(el('p', 'or-small', 'Clipboard unavailable here. Select the text below and copy it.'), area);
      area.focus(); area.select();
    }
  }

  function status(text, kind) { const node = $('#or-save-status'); if (node) { node.className = `or-save-status ${kind}`; node.replaceChildren(text instanceof Node ? text : document.createTextNode(text)); } }

  function requireSamePlan(fresh) {
    if (fresh.plan_sha256 !== view.plan_sha256) {
      const error = new Error('The storyboard changed. Copy your review summary, then reload to review the new plan.');
      error.code = 'plan_changed';
      throw error;
    }
  }

  async function save() {
    if (saving) return;
    saving = true; $('#or-choices').inert = true; const button = $('#or-save'); if (button) button.disabled = true;
    status('Saving…', 'pending');
    const payload = () => ({base_revision: baseRevision, feedback: draft});
    try {
      let result;
      try { result = await request('./api/outreach-feedback', payload()); }
      catch (error) {
        if (!['session_expired', 'session_missing'].includes(error.code)) throw error;
        // Refused before any write; renew the session token once and retry.
        const fresh = await request('./api/outreach'); requireSamePlan(fresh); token = fresh.csrf_token;
        result = await request('./api/outreach-feedback', payload());
      }
      view = result; token = result.csrf_token || token;
      baseRevision = view.saved.revision; draft = draftFromSaved(); dirty = false; saving = false;
      setConnection('Connected');
      render();
      status(`Saved revision ${view.saved.current.revision} at ${view.saved.current.saved_at}. Changes are saved privately.`, 'ok');
    } catch (error) {
      saving = false;
      if (error.code === 'revision_conflict') {
        const box = el('span', '');
        const keep = el('button', 'small', 'Keep my edits and save over the newer revision'); keep.type = 'button';
        keep.addEventListener('click', async () => { try { const fresh = await request('./api/outreach'); requireSamePlan(fresh); baseRevision = fresh.saved?.revision ?? baseRevision; view = fresh; token = fresh.csrf_token; renderForm(); status(`Now editing on top of revision ${baseRevision}. Check your choices, then save again.`, 'pending'); } catch (e) { status(`Not saved: ${e.message}`, 'error'); } });
        const load = el('button', 'small quiet', 'Discard my edits and load it'); load.type = 'button'; load.addEventListener('click', () => reloadSaved(false));
        add(box, document.createTextNode(`Not saved: ${error.message}. `), keep, load);
        status(box, 'error');
      } else {
        status(`Not saved: ${error.message}. Your edits are still on this page; use “Copy review summary” to keep them.`, 'error');
        if (error.code === 'unreachable') setConnection('Server unreachable', true);
      }
      const again = $('#or-save'); if (again) again.disabled = !view.persistence.available;
    } finally {
      $('#or-choices').inert = false;
      $('#or-save-status').scrollIntoView({block: 'nearest'});
    }
  }

  async function reloadSaved(confirmDiscard) {
    if (confirmDiscard && dirty && !window.confirm('Discard unsaved changes on this page and load the saved state?')) return;
    const choices = $('#or-choices');
    choices.inert = true;
    try {
      const fresh = await request('./api/outreach');
      if (fresh.status !== 'available') throw new Error(fresh.reason || 'Plan unavailable');
      requireSamePlan(fresh);
      view = fresh; token = fresh.csrf_token; baseRevision = view.saved?.revision ?? 0; draft = draftFromSaved(); dirty = false;
      render(); status(view.saved?.current ? `Loaded saved revision ${view.saved.current.revision}.` : 'Loaded: nothing saved yet.', 'ok');
    } catch (error) { status(`Could not reload: ${error.message}`, 'error'); }
    finally { choices.inert = false; $('#or-save-status').scrollIntoView({block: 'nearest'}); }
  }

  function renderEvidence() {
    const plan = view.plan, wrap = el('div', 'or-evidence');
    const facts = el('section', 'or-panel'); add(facts, el('h2', '', 'Current release facts (not headlines)'));
    const factList = el('ul', 'or-list'); plan.release_facts.forEach(f => factList.append(el('li', '', f))); facts.append(factList);

    const sources = el('section', 'or-panel'); add(sources, el('h2', '', 'Source credits'), el('p', 'or-small', 'Each source lists the data used and any work still pending.'));
    plan.sources.forEach(src => { const links = el('p', 'or-links'); src.links.forEach(l => links.append(externalLink(l.label, l.url))); add(sources, el('h3', '', src.name), el('p', 'or-small', src.used_for), el('p', '', src.credit), links); });

    const check = el('details', 'or-panel or-details'); check.append(el('summary', '', 'How we’ll check it'));
    const rules = el('dl', 'or-rulelist'); plan.proof.rules.forEach(r => add(rules, el('dt', '', r.title), el('dd', '', r.text)));
    add(check, el('p', '', plan.proof.dial_definition), rules);
    if (plan.documents.length) {
      const docs = el('p', 'or-links'); docs.append(el('span', 'or-small', 'Private documents: '));
      plan.documents.forEach(d => { const a = el('a', '', d.label); a.href = `./outreach-doc/${encodeURIComponent(d.id)}`; a.target = '_blank'; a.rel = 'noopener noreferrer'; docs.append(a); });
      check.append(docs);
    }

    const voice = el('section', 'or-panel'); add(voice, add(el('div', 'or-board-head'), el('h2', '', 'Voice audition'), el('span', 'or-tag warn', plan.voice.status)));
    add(voice, el('p', 'or-small', 'Sample script'), el('blockquote', 'or-sample', plan.voice.sample),
      el('p', 'or-muted', 'Later: three blind clips with equal loudness, played only when you choose. Nothing plays on this page.'));
    const candidates = el('ul', 'or-candidates');
    plan.voice.candidates.forEach(c => { const links = el('p', 'or-links'); c.links.forEach(l => links.append(externalLink(l.label, l.url))); candidates.append(add(el('li'), add(el('div', 'or-card-head'), el('strong', '', c.name), el('span', 'or-tag', 'Unlistened option')), el('p', '', c.direction), el('p', 'or-small', c.caveat), links)); });
    add(voice, el('h3', '', 'Research candidates, not proven best'), candidates, el('p', 'or-small', plan.voice.process), el('p', 'or-small', plan.voice.disclosure));

    const music = el('section', 'or-panel'); add(music, el('h2', '', 'Music research'), el('p', '', plan.music.summary));
    const notes = el('ul', 'or-list'); plan.music.notes.forEach(n => notes.append(el('li', '', n)));
    const musicLinks = el('p', 'or-links'); plan.music.links.forEach(l => musicLinks.append(externalLink(l.label, l.url)));
    add(music, notes, musicLinks);

    const steps = el('details', 'or-panel or-details'); steps.append(el('summary', '', 'Step-by-step plan'));
    const ol = el('ol', 'or-steps'); plan.steps.forEach(s => ol.append(add(el('li'), el('strong', '', s.title), el('p', '', s.text), el('p', 'or-small', `Pass when: ${s.pass_when}`))));
    steps.append(ol);
    return add(wrap, disclosure('Release facts & source credits', facts, sources),
      disclosure('Voice & music options', voice, music), check, steps);
  }

  async function start() {
    try {
      const result = await request('./api/outreach');
      token = result.csrf_token || '';
      setConnection('Connected');
      if (result.status !== 'available') { renderUnavailable(result.reason); return; }
      view = result; baseRevision = view.saved?.revision ?? 0; draft = draftFromSaved();
      render();
    } catch (error) {
      setConnection('Connection issue', true);
      renderUnavailable(`The outreach plan could not be loaded: ${error.message}.`);
    }
  }
  start();
})();
