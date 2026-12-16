import { start } from './runtime.js';

const EXAMPLES = {
  sine: {
    label: 'Sine · 10k',
    source: `import matplotlib.pyplot as plt
import numpy as np

x = np.linspace(0, 4 * np.pi, 10_000)

plt.plot(x, np.sin(x))
plt.title("Hello from WebGPU")
plt.show()
`,
  },
  scatter: {
    label: 'Scatter',
    source: `import matplotlib.pyplot as plt
import numpy as np

rng = np.random.default_rng(7)
x = rng.normal(size=500)
y = 0.6 * x + rng.normal(scale=0.5, size=500)

fig, ax = plt.subplots()
ax.scatter(x, y, s=20, color="tab:blue")
ax.set_xlabel("x")
ax.set_ylabel("y")
ax.set_title("Correlated samples")

print(f"correlation: {np.corrcoef(x, y)[0, 1]:.3f}")
plt.show()
`,
  },
  bar_colors: {
    label: 'Bar colors',
    source: `import matplotlib.pyplot as plt

fruits = ["apple", "blueberry", "cherry", "orange"]
counts = [40, 100, 30, 55]
bar_labels = ["red", "blue", "_red", "orange"]
bar_colors = ["tab:red", "tab:blue", "tab:red", "tab:orange"]

fig, ax = plt.subplots()
ax.bar(fruits, counts, label=bar_labels, color=bar_colors)
ax.set_ylabel("fruit supply")
ax.set_title("Fruit supply by kind and color")
ax.legend(title="Fruit color")

plt.show()
`,
  },
};

const byId = (id) => document.getElementById(id);
const source = byId('source');
const lineNumbers = byId('line-numbers');
const example = byId('example');
const output = byId('output');
const status = byId('status');
const runButton = byId('run');
const resetViewButton = byId('reset-view');

// Edits are kept per example, so switching examples never discards them.
const drafts = new Map();
let current = 'sine';
let busy = false;
let hasRun = false;
let app = null;

function updateLineNumbers() {
  const count = source.value.split('\n').length;
  lineNumbers.textContent = Array.from({ length: count }, (_, i) => i + 1).join('\n');
  syncScroll();
}

function syncScroll() {
  lineNumbers.style.transform = `translateY(${-source.scrollTop}px)`;
}

function setSource(text) {
  source.value = text;
  source.setSelectionRange(0, 0);
  source.scrollTo(0, 0);
  updateLineNumbers();
}

function showOutput(text, isError = false) {
  const entry = document.createElement('div');
  entry.className = isError ? 'entry error' : 'entry';
  // Each entry is its own block, so one trailing newline would add an empty line.
  entry.textContent = String(text).replace(/\n$/, '') || ' ';
  output.append(entry);
  output.scrollTop = output.scrollHeight;
}

function updateControls() {
  document.body.classList.toggle('busy', busy);
  runButton.disabled = !app || busy;
  byId('stop').disabled = !busy;
  resetViewButton.disabled = !app || busy || !hasRun;
}

async function run() {
  if (!app || busy) return;
  output.replaceChildren();
  byId('placeholder').hidden = true;
  hasRun = false;
  updateControls();
  try {
    await app.run(source.value);
  } catch (error) {
    showOutput(error, true);
  }
}

for (const [key, { label }] of Object.entries(EXAMPLES)) {
  example.add(new Option(label, key));
}
example.value = current;
setSource(EXAMPLES[current].source);

source.addEventListener('input', updateLineNumbers);
source.addEventListener('scroll', syncScroll);
example.addEventListener('change', () => {
  drafts.set(current, source.value);
  current = example.value;
  setSource(drafts.get(current) ?? EXAMPLES[current].source);
});
byId('reset-example').addEventListener('click', () => setSource(EXAMPLES[current].source));
byId('stop').addEventListener('click', () => app.stop());
runButton.addEventListener('click', run);
resetViewButton.addEventListener('click', () => app.resetView());
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Enter' || !event.shiftKey || event.isComposing) return;
  event.preventDefault();
  if (!event.repeat) run();
});
// A page kept in the back/forward cache must come back with a live runtime.
window.addEventListener('pagehide', (event) => {
  if (!event.persisted) app?.stop();
});

try {
  app = start({
    canvas: byId('canvas'),
    onStatus(message) {
      status.textContent = message;
      hasRun = message.startsWith('WebGPU ·');
      updateControls();
    },
    onOutput: showOutput,
    onBusy(value) {
      busy = value;
      updateControls();
    },
  });
} catch (error) {
  status.textContent = 'Runtime failed to start';
  showOutput(error, true);
}
updateControls();
