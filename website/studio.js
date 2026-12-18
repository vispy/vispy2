import { lessonExamples } from './lessons.js';
import { plotProgress } from './progress.js';
import { nativeCard } from './native.js';
import {
  $,
  $$,
  icon,
  poster,
  theme,
  html,
  get,
  save,
  button,
  badge,
  route,
  modes,
  wait,
  resource,
  previewOnly,
  filename,
  notice,
  copy,
  download,
  toast,
} from './ui.js';
import { card, category, heart } from './gallery.js';
import { createEditor, pythonCode } from './editor.js';

import { firstPlot, firstRunSource } from './first.mjs';
const signal = `import numpy as np
import matplotlib.pyplot as plt

# Change the two frequencies, then press Shift+Enter.
x = np.linspace(0, 12, 10_000)
fig, ax = plt.subplots(figsize=(8, 5))
for f, color in [(2.1, "#7656eb"), (2.5, "#00a69e")]:
    ax.plot(x, np.sin(f * x) * np.exp(-x / 8),
            color=color, linewidth=2)
ax.set_title("Damped oscillations")
ax.set_xlabel("Time (s)")
ax.set_ylabel("Amplitude")
plt.show()
`;
const cloud = `import numpy as np
import matplotlib.pyplot as plt

rng = np.random.default_rng(42)
n = 100_000
t = rng.uniform(0, 8 * np.pi, n)
r = t + rng.normal(0, 1, n)
plt.scatter(r * np.cos(t), r * np.sin(t),
            s=1, color="#7355d7")
plt.title(f"{n:,} samples")
plt.show()
`;
const multiple = `import numpy as np
import matplotlib.pyplot as plt

x = np.linspace(0, 10, 1_000)
for title, func in [("Sine", np.sin), ("Cosine", np.cos)]:
    plt.figure()
    plt.plot(x, func(x))
    plt.title(title)
    plt.show()
`;
const examples = {
  signal: 'Damped oscillations',
  first: 'First plot',
  cloud: '100k points',
  multiple: 'Two figures',
  vispy2: 'VisPy2 · Lines and markers',
  gsp: 'GSP · Color and position',
  datoviz: 'Datoviz · Point cloud',
};
const canvas = document.createElement('canvas');
canvas.setAttribute('aria-label', 'Live WebGPU plot');
let engine, current;
const pic = (row, kind) =>
  `<img class="plot-img" ${poster((row.collection ? 'samples/' : 'plots/') + row[kind], row.lightPoster === true)} alt="${row.collection ? 'WebGPU' : kind === 'reference' ? 'Matplotlib' : 'VisPy2'} · ${html(row.title)}">`;
export function closeStudio() {
  if (!current) return;
  if (current.busy || current.input) engine?.stop();
  current.progress?.stop();
  engine?.play(false);
  current.editor?.destroy();
  current = null;
  canvas.remove();
}
export function studioKey(e) {
  if (!current || e.target.closest('button,a,[role=separator]')) return;
  const key = e.key.toLowerCase();
  const selector = {
    arrowleft: '#prev',
    arrowright: '#next',
    c: '[data-tab=compare]',
    s: '[data-tab=pair]',
    v: '[data-tab=native]',
    m: '[data-tab=reference]',
    l: '[data-tab=live]',
    e: '[data-tab=edit]',
  }[key];
  if (selector && $(selector)) {
    e.preventDefault();
    $(selector).click();
  }
}
function divider(el, container, horizontal = false) {
  const variable = horizontal ? '--splitY' : '--splitX';
  const change = (v) => {
    v = Math.max(22, Math.min(78, v));
    container.style.setProperty(variable, v + '%');
    el.setAttribute('aria-valuenow', String(Math.round(v)));
  };
  el.onpointerdown = (e) => el.setPointerCapture(e.pointerId);
  el.onpointermove = (e) => {
    if (!el.hasPointerCapture(e.pointerId)) return;
    const box = container.getBoundingClientRect();
    change(
      100 * (horizontal ? (e.clientY - box.top) / box.height : (e.clientX - box.left) / box.width),
    );
  };
  el.onkeydown = (e) => {
    if (!['ArrowLeft', 'ArrowUp', 'ArrowDown', 'ArrowRight'].includes(e.key)) return;
    e.preventDefault();
    change(
      Number(el.getAttribute('aria-valuenow')) +
        (['ArrowLeft', 'ArrowUp'].includes(e.key) ? -3 : 3),
    );
  };
  el.ondblclick = () => change(horizontal ? 73 : 44);
}
function wiped(row) {
  return `<div class="wipe">${pic(row, 'reference')}${pic(row, 'native')}
 <span class="wipe-name left">Matplotlib</span><span class="wipe-name right">VisPy2</span>
 <div class="rail">${icon('ChevronsLeftRight', 23)}</div>
 <input aria-label="Comparison divider" type="range" min="0" max="100" value="50"></div>`;
}
const narrowComparison = matchMedia('(max-width: 740px)');
function arrangeComparison() {
  const panel = document.querySelector('#screen .pair, #screen .wipe');
  if (!panel) return;
  const image = panel.querySelector('img');
  const stacked = narrowComparison.matches || (image.naturalWidth > 0 &&
    image.naturalWidth >= 2 * image.naturalHeight);
  panel.classList.toggle('stacked', stacked);
  panel.querySelector('input')?.setAttribute('aria-orientation', stacked ? 'vertical' : 'horizontal');
}
narrowComparison.addEventListener('change', arrangeComparison);

function compareMode(row, mode) {
  const stage = $('#screen');
  stage.replaceChildren();
  if (mode === 'code') {
    stage.innerHTML =
      '<div class="source-view"><div class="toolbar">Original Python · Read only' +
      button('copyOriginal', 'Copy source', 'Copy') +
      '</div><pre class="vz-editor" tabindex="0">' +
      pythonCode(current.source) +
      '</pre></div>';
    $('#copyOriginal').onclick = () => copy(current.source);
  } else if (mode === 'pair') {
    stage.innerHTML =
      '<div class="pair">' +
      ['reference', 'native']
        .map(
          (kind) =>
            `<figure>${pic(row, kind)}<figcaption>${kind === 'reference' ? 'Matplotlib' : 'VisPy2'}</figcaption></figure>`,
        )
        .join('') +
      '</div>';
  } else if (mode === 'compare') {
    stage.innerHTML = wiped(row);
    $('.wipe input').oninput = (e) => $('.wipe').style.setProperty('--pos', e.target.value + '%');
  } else if (row[mode]) stage.innerHTML = pic(row, mode);
  else
    stage.innerHTML = notice(
      'No verified image',
      row.blocked
        ? 'This script requires functionality outside the browser gallery.'
        : 'A reference image was unavailable for this figure.',
    );
  const comparison = stage.querySelector('.pair, .wipe');
  if (comparison) {
    const reference = comparison.querySelector('img');
    arrangeComparison();
    if (!reference.complete) reference.addEventListener('load', arrangeComparison, { once: true });
  }
}
function nativeSource(row) {
  return theme() === 'light' && row.lightCode ? row.lightCode : row.code;
}

async function sourceFor(row, key) {
  if (row?.collection) return nativeSource(row);
  if (!row && Object.hasOwn(lessonExamples, key)) return lessonExamples[key].code;
  if (row) return resource(filename(row), 'text');
  const templates = {
    signal,
    first: firstPlot(document.documentElement.dataset.theme === 'light'),
    cloud,
    multiple,
    ...(await resource('engine/templates.json')),
  };
  return templates[key];
}
function stageMessage(title, subtitle, run = false) {
  $('#screen').innerHTML =
    `<div class="missing">${icon('Box', 35)}<h3>${html(title)}</h3><span>${html(subtitle)}</span>
 ${run ? '<button class="btn primary" id="startLive">' + icon('Play') + ' Run Python</button>' : ''}</div>`;
  if (run) $('#startLive').onclick = () => execute();
}
function updateButtons() {
  const s = current;
  if (!s) return;
  $('#run').disabled = s.busy || !s.editor;
  $('#stop').hidden = !s.busy || s.input;
  $('#resetView').disabled = !s.rendered || s.busy;
  $('#png').disabled = s.busy || (!s.rendered && (s.row?.collection || !s.row?.[s.tab]));
  $$('.figure-tabs button').forEach((b) => (b.disabled = s.busy));
  $('#sample')?.toggleAttribute('disabled', s.busy);
}
function output(text, error = false) {
  const s = current;
  if (!s) return;
  const item = document.createElement('div');
  item.textContent = String(text).replace(/[\u001b\u241b]\[[0-9;]*m/g, '');
  if (error) item.className = 'error';
  const out = $('#log');
  out.append(item);
  out.scrollTop = out.scrollHeight;
  if (error) {
    const lines = [...String(text).matchAll(/File "<editor>", line (\d+)/g)];
    if (lines.length)
      s.editor?.setError(Number(lines.at(-1)[1]), String(text).trim().split('\n').at(-1));
  }
}
const handlers = {
  canvas,
  onOutput: output,
  onBusy(value) {
    const s = current;
    if (!s) return;
    // A navigation frame is not a Python run. Preserve all control states.
    if (value && s.rendered) {
      s.input = true;
      return;
    }
    const pending = s.pending;
    s.pending = null;
    s.input = false;
    s.busy = value;
    updateButtons();
    if (!value && pending)
      queueMicrotask(() => {
        if (current === s && s.rendered) pending();
      });
  },
  onStatus(message) {
    const s = current;
    if (!s) return;
    if (!s.input || !message.startsWith('WebGPU')) $('#status').textContent = message;
    if (message.startsWith('Failed') || message === 'Stopped') {
      s.progress?.stop();
      s.progress = null;
      s.rendered = false;
      stageMessage(
        message === 'Stopped' ? 'Execution stopped' : 'Could not render this figure',
        message === 'Stopped'
          ? 'Run to start a new Python worker.'
          : 'Check the console for details. You can edit the script and try again.',
      );
      $('.viewer').classList.add('show-log');
      updateButtons();
    } else if (
      s.busy &&
      !s.input &&
      !s.rendered &&
      !message.startsWith('WebGPU') &&
      !message.startsWith('Ready')
    ) {
      if (!s.progress) {
        $('#screen').innerHTML =
          '<div class="missing"><strong></strong><progress class="boot" aria-label="Estimated plot progress" value="0" max="100"></progress></div>';
        s.progress = plotProgress($('#screen .boot'));
      }
      $('#screen .missing strong').textContent = message;
      s.progress.status(message);
    }
  },
  onFrame(info) {
    const s = current;
    if (!s) return;
    s.progress?.stop(true);
    s.progress = null;
    s.rendered = true;
    s.index = info.index;
    const motion = $('#motion');
    motion.hidden = !info.animated;
    if (info.animated) {
      s.playing = info.playing;
      motion.textContent = s.playing ? 'Pause' : 'Play';
    }
    if (canvas.parentElement !== $('#screen')) $('#screen').replaceChildren(canvas);
    $('#stats').textContent = `${info.width} × ${info.height}  ·  ${Math.round(info.total)} ms`;
    $('#stats').title =
      `Python ${info.python.toFixed(1)} ms · DRP2 ${info.encode.toFixed(1)} ms · WebGPU ${info.gpu.toFixed(1)} ms · ${Math.round(info.bytes / 1024)} KiB transferred`;
    if (info.kind !== 'input') {
      $('.figure-tabs').innerHTML =
        info.count > 1
          ? Array.from(
              { length: info.count },
              (_, i) =>
                `<button data-index="${i}" aria-pressed="${i === info.index}">Figure ${i + 1}</button>`,
            ).join('')
          : '';
      if (info.kind === 'run') s.lastSource = s.runningSource;
    }
  },
};
async function execute(original = false, index) {
  const s = current;
  if (previewOnly || !s || s.busy || !s.editor) return;
  if (s.input) {
    s.pending = () => execute(original, index);
    return;
  }
  s.busy = true;
  s.input = false;
  s.rendered = false;
  $('#stats').textContent = '';
  $('#log').replaceChildren();
  $('.figure-tabs').replaceChildren();
  s.editor.clearError();
  updateButtons();
  s.progress?.stop();
  s.progress = null;
  s.runningSource = original ? s.source : s.editor.getValue();
  const ticket = ++s.ticket;
  try {
    if (!navigator.gpu)
      throw Error(
        'WebGPU is unavailable. Try a current browser with GPU acceleration on a secure origin.',
      );
    const { start } = await import('./engine/runtime.js');
    if (current !== s || ticket !== s.ticket) return;
    engine ??= start(handlers);
    await engine.run(firstRunSource(s.runningSource), {
      mode: s.mode,
      // Only bundled native scenes have been checked without Matplotlib.
      nativeOnly: s.mode === 'vispy2' && !!s.row?.collection && s.runningSource === s.source,
      index: index ?? (s.runningSource === s.source ? (s.row?.index ?? 0) : 0),
    });
  } catch (error) {
    if (current !== s || ticket !== s.ticket) return;
    output(error.message, true);
    handlers.onStatus('Failed');
    handlers.onBusy(false);
  }
}
function switchTab(tab) {
  const s = current;
  if (!s || s.tab === tab) return;
  if (s.busy || s.input) {
    s.pending = null;
    s.ticket++;
    engine?.stop();
    s.busy = s.input = false;
  }
  if (tab !== 'edit' && tab !== 'live') engine?.play(false);
  s.tab = tab;
  $('.work').classList.toggle('editing', tab === 'edit');
  $('.viewer').classList.toggle('show-log', tab === 'edit');
  $$('.tabs button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tab === tab)));
  const live = !previewOnly && ['edit', 'live'].includes(tab);
  $('#live-tools').hidden = !live;
  $('.figure-tabs').hidden = !live;
  $('#run').hidden = !live;
  if (previewOnly && tab === 'edit') {
    stageMessage(
      'Source preview',
      'Python execution is disabled on this host. Copy or download the script to run it locally.',
    );
  } else if (!live) {
    s.rendered = false;
    compareMode(s.row, tab);
  } else if (tab === 'live') {
    if (!s.rendered || s.lastSource !== s.source) execute(true);
  } else if (!s.rendered) {
    stageMessage(
      'Ready to plot',
      'Run trusted Python in this browser. No installation needed.',
      true,
    );
  }
  if (tab === 'edit') s.editor?.focus();
  updateButtons();
}
window.addEventListener('vispy-theme', () => {
  const s = current;
  if (!s?.editor || !s.row?.lightCode) return;
  const pristine = s.editor.getValue() === s.source;
  s.source = nativeSource(s.row);
  $('#desktopSource').href = 'data:text/plain;charset=utf-8,' + encodeURIComponent(s.source + '\nplot.show()\n');
  if (pristine) s.editor.setValue(s.source);
  if (s.tab === 'code') compareMode(s.row, s.tab);
  // Never run an edited draft in response to a theme change.
  if (s.tab === 'live' || (s.tab === 'edit' && pristine && s.rendered)) {
    if (s.busy) s.pending = () => execute(true);
    else execute(true);
  }
});

export async function studio(main, { row, rows, group, params, previousGallery }) {
  const choices = { ...examples, ...Object.fromEntries(Object.keys(lessonExamples).map(key => [key, lessonExamples[key].label])) };
  const key = Object.hasOwn(choices, params.get('example')) ? params.get('example') : 'signal';
  const mode = row ? row.mode || 'matplotlib' : lessonExamples[key]?.mode || (Object.hasOwn(modes, key) ? key : 'matplotlib');
  const draft = 'code:' + (row?.script || key);
  const s = (current = {
    row,
    mode,
    key,
    ticket: 0,
    tab: '',
    busy: false,
    input: false,
    rendered: false,
  });
  const title = row?.title || 'Playground';
  document.title = title + ' · VisPy2';
  if (row && !group.includes(row)) group = rows;
  group = group.filter((r) => r.collection || !r.mode);
  const at = group.indexOf(row);
  const pager = (i, code, label, mark) =>
    group[i]
      ? `<a id="${code}" class="icon-btn" title="${label} · ${html(group[i].title)}" aria-label="${label}" href="${route(group[i])}">${icon(mark)}</a>`
      : '';
  const segment = (name, actions) => {
    const buttons = actions.filter(Boolean);
    if (!buttons.length) return '';
    return `<div class="segment" role="group" aria-label="${name}">
      ${buttons.map(([id, label, mark, description]) => `<button data-tab="${id}" disabled title="${description}" aria-label="${description}">${mark ? icon(mark, 15) : ''}${label}</button>`).join('')}
    </div>`;
  };
  const tabs = row
    ? [
        row.live && !previewOnly
          ? segment('Interactive', [['live', 'Live · WebGPU', 'Zap', 'Live · WebGPU']])
          : '',
        segment('Screenshots', [
          row.native && ['native', 'VisPy2', 'Box', 'VisPy2 screenshot'],
          [
            'reference',
            row.collection ? 'Screenshot' : 'Matplotlib',
            row.native ? 'ChartNoAxesCombined' : 'Eye',
            row.collection ? 'Screenshot' : 'Matplotlib screenshot',
          ],
        ]),
        row.native
          ? segment('Compare screenshots', [
              ['pair', 'Side by side', 'Columns2', 'Side by side'],
              ['compare', 'Wipe', 'ChevronsLeftRight', 'Wipe'],
            ])
          : '',
        segment('Code', [
          ['code', 'See code', 'CodeXml', 'See code (read only)'],
          !row.blocked && ['edit', 'Edit', null, 'Edit code'],
        ]),
      ].join('')
    : '';
  const siblings = row
    ? rows.filter((r) => r.script === row.script).sort((a, b) => a.index - b.index)
    : [];
  const related = row
    ? rows.filter((r) => r.script !== row.script && r.category === row.category).slice(0, 4)
    : [];
  main.innerHTML = `<section class="wrap studio ${row ? '' : 'sandbox'}">
 ${
   row
     ? `<div class="crumb"><a href="${html(previousGallery)}">Gallery</a>${icon('ChevronRight', 13)}<a href="${row.collection ? '#native?filter=' + row.dimension : '#gallery?category=' + row.category}">${html(category(row))}</a>
 <div class="pager">${pager(at - 1, 'prev', 'Previous', 'ChevronLeft')}${pager(at + 1, 'next', 'Next', 'ChevronRight')}</div></div>
 <div class="titlebar"><h1>${html(title)}</h1>${heart(row)}${badge(row)}</div>
 ${siblings.length > 1 ? `<div class="sibling">${siblings.map((r) => `<a class="${r === row ? 'current' : ''}" href="${route(r)}">Fig. ${r.index + 1}</a>`).join('')}</div>` : ''}`
     : `<div class="titlebar"><h1>Playground</h1><label class="select"><select id="sample" aria-label="Example template">${Object.entries(
         choices,
       )
         .map(([v, l]) => `<option value="${v}" ${key === v ? 'selected' : ''}>${l}</option>`)
         .join(
           '',
         )}</select>${icon('ChevronDown')}</label><a href="#guide/playground" class="text-btn">${icon('BookOpen')} Guide</a></div>`
 }
 <div class="studio-actions"><div class="tabs">${tabs}</div>
 <div id="actions"><button id="stop" class="btn small" hidden>${icon('Square', 13)} Stop</button>
 <button id="run" class="btn primary" disabled>${icon('Play', 15)} Run <kbd>⇧ ↵</kbd></button></div></div>
 <div class="work"><div class="codepane"><div class="toolbar">${icon('CodeXml')} <b>${modes[mode]}</b><span id="sync"></span>
 ${button('resetCode', 'Restore example', 'RotateCcw')}${button('copyCode', 'Copy code', 'Copy')}${button('py', 'Download Python', 'Download')}</div>
 <div id="editor"></div></div>
 <div class="splitter" tabindex="0" role="separator" aria-label="Adjust editor width" aria-orientation="vertical" aria-valuenow="44"></div>
 <div class="viewer">
 <div class="plotpane"><div class="toolbar"><div id="live-tools"><i class="dot"></i><span id="stats">WebGPU</span>${button('resetView', 'Reset view', 'RotateCcw')}<button id="motion" hidden>Play</button></div>
 ${button('png', 'Download PNG', 'Download')}${button('full', 'Fullscreen', 'Expand')}</div>
 <div id="screen">${wait()}</div><div class="figure-tabs"></div></div>
 <div class="splitter y" tabindex="0" role="separator" aria-label="Adjust console height" aria-valuenow="73"></div>
 <div class="output"><div class="toolbar">${icon('Terminal', 15)} Console <span id="status" role="status">Ready</span>${button('copyLog', 'Copy console output', 'Copy')}${button('clearLog', 'Clear console', 'X')}</div><div id="log" tabindex="0" role="log"></div></div>
 </div></div>
 <div class="below"><span>${row?.collection ? 'VisPy2 · ' + row.dimension : row ? 'Matplotlib 3.11.2 · Figure ' + (row.index + 1) + ' of ' + row.count : 'Python 3.14 · Pyodide · WebGPU'}</span>
 ${row?.collection ? `<a id="desktopSource" download="${row.id}.py" href="data:text/plain;charset=utf-8,${encodeURIComponent(nativeSource(row) + '\nplot.show()\n')}">Desktop Python ${icon('Download', 14)}</a>` : row ? `<a href="${html(row.source)}" target="_blank" rel="noopener">Source ${icon('ArrowUpRight', 14)}</a><a href="${html(row.url)}" target="_blank" rel="noopener">Original example ${icon('ArrowUpRight', 14)}</a>` : '<span>Only run code you trust.</span>'}</div>
 ${row && !row.live ? `<p class="limitation">${icon('BookOpen', 16)}<span>${html(row.reason || (row.blocked ? 'This source was excluded from browser execution.' : 'This figure has no verified live render yet.'))} <a href="#guide/coverage">See coverage</a></span></p>` : ''}
 ${row?.collection ? `<div class="scene-note"><p>${html(row.description)}</p><span>${row.calls.map((m) => `<a href="#guide/api?method=${row.dimension === '3D' ? 'Axes3D' : 'Axes'}-${m}">${html(m)}()</a>`).join(' ')}</span><p>The browser displays <code>plot</code> automatically. Use the desktop download for a script with <code>plot.show()</code>.</p></div>` : ''}
 ${related.length ? `<div class="sectionhead"><h2>More in ${html(category(row))}</h2></div><div class="grid">${related.map(row.collection ? nativeCard : card).join('')}</div>` : ''}
 </section>`;
  if (!row) $('#sample').onchange = (e) => (location.hash = 'playground?example=' + e.target.value);
  $('#full').onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await $('.plotpane').requestFullscreen();
    } catch {
      toast('Fullscreen unavailable');
    }
  };
  $('#resetView').onclick = () => engine?.resetView();
  $('#stop').onclick = () => {
    s.ticket++;
    if (engine) engine.stop();
    else {
      handlers.onStatus('Stopped');
      handlers.onBusy(false);
    }
  };
  $('#motion').onclick = () => {
    s.playing = !s.playing;
    engine.play(s.playing);
    $('#motion').textContent = s.playing ? 'Pause' : 'Play';
  };
  $('#run').onclick = () => execute(s.tab === 'live');
  $('#copyLog').onclick = () => copy($('#log').innerText);
  $('#clearLog').onclick = () => $('#log').replaceChildren();
  $('.figure-tabs').onclick = (e) => {
    const b = e.target.closest('button');
    if (!b || s.busy || !engine || (s.rendered && Number(b.dataset.index) === s.index)) return;
    if (s.input) {
      s.pending = () => b.click();
      return;
    }
    s.rendered = false;
    s.input = false;
    engine.select(Number(b.dataset.index));
  };
  $('#png').onclick = async () => {
    if (s.input) {
      s.pending = () => $('#png').click();
      return;
    }
    try {
      const blob = s.rendered
        ? await engine.capture()
        : await resource('plots/' + row[s.tab], 'blob');
      download(blob, (row?.script.split('/').pop() || key) + '.png');
    } catch (e) {
      toast(e.message);
    }
  };
  divider($('.work > .splitter'), $('.work'));
  divider($('.viewer > .splitter'), $('.viewer'), true);
  try {
    s.source = await sourceFor(row, key);
    if (current !== s) return;
    const sync = (value) => {
      $('#sync').textContent = value === s.source ? '' : 'Edited';
    };
    const saved = get(draft, s.source);
    const value = row?.lightCode && (saved === row.code || saved === row.lightCode) ? s.source : saved;
    sync(value);
    if (!row?.blocked) {
      s.editor = createEditor($('#editor'), {
        value,
        onChange: (v) => {
          sync(v);
          save(draft, v);
          if (!previewOnly && !engine && !s.preparing && !s.busy && s.tab === 'edit') {
            s.preparing = true;
            import('./engine/runtime.js').then(({ preparePython }) => {
              if (current === s && !engine && !s.busy) preparePython();
            }).catch(() => {});
          }
        },
        onRun: () => execute(),
      });
      $('#copyCode').onclick = () => copy(s.editor.getValue());
      $('#py').onclick = () =>
        download(
          new Blob([s.editor.getValue()], { type: 'text/plain' }),
          (row?.script.split('/').pop() || key) + '.py',
        );
      $('#resetCode').onclick = () => {
        if (
          s.editor.getValue() !== s.source &&
          !confirm('Discard edits and restore the original script?')
        )
          return;
        s.editor.setValue(s.source);
        save(draft, s.source);
        sync(s.source);
      };
    }
    $$('[data-tab]').forEach((b) => {
      b.disabled = false;
      b.onclick = () => switchTab(b.dataset.tab);
    });
    // A live link can only start a bundled example. Never run a saved draft on navigation.
    const liveLink = !Object.hasOwn(lessonExamples, key) && params.get('view') === 'live' && !previewOnly && (row ? row.live : true);
    if (liveLink && value === s.source && !row?.blocked) switchTab('live');
    else if (liveLink || (params.get('view') === 'edit' && row?.collection && !row.blocked)) switchTab('edit');
    else switchTab(row ? (row.native ? 'native' : 'reference') : 'edit');
  } catch (e) {
    if (current === s) $('#screen').innerHTML = notice('Unable to load source', e.message);
  }
}
