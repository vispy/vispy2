import { plotProgress } from './progress.js';
import { firstPlot, firstRunSource } from './first.mjs';
import { createEditor } from './editor.js';
import { copy, theme } from './ui.js';

export function preview(root) {
  const get = (selector) => root.querySelector(selector);
  const launch = get('#livePlot'),
    exit = get('#exitPlot'),
    message = get('.live-row span'),
    bar = get('progress'),
    output = get('#home-output');
  const setup = 'import vispy2\nvispy2.enable_matplotlib()';
  const example = () => setup + '\n\n' + firstPlot(theme() === 'light').trim();
  let original = example();
  const editor = createEditor(get('#home-editor'), {
    value: original,
    onRun: run,
    highlightPrefix: setup,
    onChange: () => {
      if (session || closed || progress || preparing) return;
      preparing = true;
      import('./engine/runtime.js').then(({ preparePython }) => {
        if (!session && !closed && !progress) preparePython();
      }).catch(() => {});
    },
  });
  function changeTheme() {
    const unchanged = editor.getValue() === original;
    original = example();
    if (unchanged) editor.setValue(original);
  }
  window.addEventListener('vispy-theme', changeTheme);
  get('#resetPlot').onclick = () => editor.setValue(original);
  get('#copyPlot').onclick = () => copy(editor.getValue() + '\n');
  let preparing = false,
    session,
    canvas,
    progress,
    busy = false,
    closed = false;
  function finish(success) {
    progress?.stop(success);
    progress = null;
    bar.hidden = true;
    launch.textContent = success ? 'Run' : 'Go live';
    exit.hidden = !success;
    canvas.hidden = !success;
  }
  function release() {
    const active = session;
    session = null;
    canvas?.remove();
    canvas = null;
    active?.stop();
    busy = false;
  }
  function hide() {
    finish(false);
    output.hidden = true;
    message.textContent = 'Python is ready. Run your code with WebGPU.';
  }
  if (launch) {
    exit.onclick = hide;
    launch.onclick = () => {
      if (!progress) return run();
      hide();
      release();
      message.textContent = 'Run cancelled. Go live to restart Python.';
    };
  }
  async function run() {
    if (closed || !launch || busy || progress) return;
    output.textContent = '';
    output.hidden = true;
    bar.hidden = false;
    bar.value = 0;
    progress = plotProgress(bar);
    launch.textContent = 'Cancel';
    exit.hidden = true;
    message.textContent = session ? 'Running…' : 'Starting Python…';
    // The browser already chose the backend. Preserve traceback line numbers.
    const code = editor.getValue();
    const source = code.startsWith(setup + '\n') ? '\n' + code.slice(setup.length) : code;
    if (!canvas) {
      canvas = document.createElement('canvas');
      canvas.hidden = true;
      canvas.setAttribute(
        'aria-label',
        'Live plot. Drag to pan, scroll to zoom, double click to reset.',
      );
      get('.plot-frame').append(canvas);
    }
    const target = canvas;
    try {
      if (!session) {
        const { start } = await import('./engine/runtime.js');
        if (closed || canvas !== target) return;
        session = start({
          canvas,
          onBusy(value) {
            if (canvas === target) busy = value;
          },
          onOutput(text) {
            if (canvas !== target) return;
            output.textContent = (output.textContent + text + '\n').slice(-16000);
            output.hidden = false;
          },
          onStatus(text) {
            if (canvas !== target) return;
            if (text.startsWith('Failed')) {
              finish(false);
              message.textContent = 'Check the output below and try again.';
            } else if (progress) {
              message.textContent = text;
              progress.status(text);
            }
          },
          onFrame() {
            if (canvas !== target || !progress) return;
            finish(true);
            message.textContent = 'Drag to pan · Scroll or Shift-drag to zoom';
          },
        });
      }
      await session.run(firstRunSource(source));
    } catch (error) {
      if (canvas !== target) return;
      finish(false);
      release();
      message.textContent = 'Could not start the plot.';
      output.textContent = String(error);
      output.hidden = false;
    }
  }
  return () => {
    window.removeEventListener('vispy-theme', changeTheme);
    closed = true;
    progress?.stop();
    release();
    editor.destroy();
  };
}
