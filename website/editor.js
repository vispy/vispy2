// VisPy2 playground editor: a self-contained CodeMirror 6 Python editor.
//
// Usage:
//   import { createEditor } from "./editor.js";
//   const editor = createEditor(container, { value, onChange, onRun });
//
// The container is sized by the caller; the editor fills it. Styles live in
// editor.css and are scoped to `.vz-editor`. Theme follows
// `html[data-theme="light"|"dark"]` (default: dark) and the CSS variables
// --bg, --surface, --ink, --muted, --line, --accent.

import {
  Decoration,
  EditorView,
  GutterMarker,
  WidgetType,
  crosshairCursor,
  drawSelection,
  dropCursor,
  highlightActiveLine,
  highlightActiveLineGutter,
  highlightSpecialChars,
  keymap,
  lineNumberMarkers,
  lineNumbers,
  rectangularSelection,
} from '@codemirror/view';
import {
  Compartment,
  EditorState,
  Prec,
  RangeSet,
  StateEffect,
  StateField,
} from '@codemirror/state';
import { python } from '@codemirror/lang-python';
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands';
import {
  bracketMatching,
  foldGutter,
  foldKeymap,
  indentOnInput,
  indentUnit,
  syntaxHighlighting,
} from '@codemirror/language';
import { highlightTree, tagHighlighter, tags as t } from '@lezer/highlight';

/**
 * @typedef {object} EditorOptions
 * @property {string} [value] Initial source code.
 * @property {(value: string) => void} [onChange] Called after user edits
 *   (not after setValue).
 * @property {string} [highlightPrefix] Emphasize matching setup lines.
 * @property {(value: string) => void} [onRun] Called on Shift-Enter / Mod-Enter.
 */

/**
 * @typedef {object} PlaygroundEditor
 * @property {() => string} getValue
 * @property {(value: string) => void} setValue Replace the document, reset
 *   undo history and clear any error.
 * @property {(line: number | null | undefined, message: string) => void} setError
 *   Show an inline error below a 1-based line. An invalid or out-of-range line
 *   shows the message at the end of the document without a line highlight.
 * @property {() => void} clearError
 * @property {() => void} focus
 * @property {() => void} destroy
 */

// ---------------------------------------------------------------------------
// Syntax highlighting: emit stable class names, colors are defined in CSS.
// ---------------------------------------------------------------------------

const highlighter = tagHighlighter([
  { tag: t.keyword, class: 'vz-tok-keyword' },
  { tag: [t.controlKeyword, t.moduleKeyword], class: 'vz-tok-control' },
  { tag: t.definitionKeyword, class: 'vz-tok-defkw' },
  { tag: t.operatorKeyword, class: 'vz-tok-opkw' },
  { tag: t.modifier, class: 'vz-tok-modifier' },
  { tag: [t.bool, t.null], class: 'vz-tok-atom' },
  { tag: t.number, class: 'vz-tok-number' },
  { tag: t.string, class: 'vz-tok-string' },
  { tag: t.special(t.string), class: 'vz-tok-fstring' },
  { tag: t.escape, class: 'vz-tok-escape' },
  { tag: t.comment, class: 'vz-tok-comment' },
  { tag: t.variableName, class: 'vz-tok-variable' },
  { tag: t.definition(t.variableName), class: 'vz-tok-defvar' },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], class: 'vz-tok-call' },
  { tag: t.function(t.definition(t.variableName)), class: 'vz-tok-function' },
  { tag: [t.className, t.definition(t.className), t.typeName], class: 'vz-tok-class' },
  { tag: t.propertyName, class: 'vz-tok-property' },
  { tag: [t.meta, t.annotation], class: 'vz-tok-meta' },
  { tag: t.operator, class: 'vz-tok-operator' },
  { tag: [t.punctuation, t.bracket, t.separator], class: 'vz-tok-punct' },
  { tag: t.invalid, class: 'vz-tok-invalid' },
]);

// ---------------------------------------------------------------------------
// Inline error: one error at a time, mapped through edits, dropped when the
// error line itself is edited.
// ---------------------------------------------------------------------------

/** @typedef {{ from: number, message: string }} ErrorInfo from = -1: no line */

/** @type {import("@codemirror/state").StateEffectType<ErrorInfo | null>} */
const setErrorEffect = StateEffect.define();

class ErrorWidget extends WidgetType {
  /** @param {string} message */
  constructor(message) {
    super();
    this.message = message;
  }

  /** @param {ErrorWidget} other */
  eq(other) {
    return other.message === this.message;
  }

  /** @param {EditorView} view */
  toDOM(view) {
    const box = document.createElement('div');
    box.className = 'vz-error';
    box.setAttribute('role', 'alert');

    const text = document.createElement('pre');
    text.className = 'vz-error-text';
    text.textContent = this.message;

    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'vz-error-close';
    close.setAttribute('aria-label', 'Dismiss error');
    close.title = 'Dismiss error';
    close.textContent = '×';
    close.addEventListener('mousedown', (event) => event.preventDefault());
    close.addEventListener('click', () => {
      view.dispatch({ effects: setErrorEffect.of(null) });
      view.focus();
    });

    box.append(text, close);
    return box;
  }

  ignoreEvent() {
    return true;
  }
}

const errorLineDeco = Decoration.line({ class: 'vz-error-line' });

const errorGutterMarker = new (class extends GutterMarker {
  elementClass = 'vz-error-gutter';
})();

/** @type {StateField<ErrorInfo | null>} */
const errorField = StateField.define({
  create: () => null,
  update(value, tr) {
    for (const effect of tr.effects) {
      if (effect.is(setErrorEffect)) value = effect.value;
    }
    if (value && value.from >= 0 && tr.docChanged) {
      const line = tr.startState.doc.lineAt(value.from);
      if (tr.changes.touchesRange(line.from, line.to)) return null;
      value = { from: tr.changes.mapPos(value.from, -1), message: value.message };
    }
    return value;
  },
  provide: (field) => [
    EditorView.decorations.compute([field], (state) => {
      const error = state.field(field);
      if (!error) return Decoration.none;
      const widget = Decoration.widget({
        widget: new ErrorWidget(error.message),
        block: true,
        side: 1,
      });
      if (error.from < 0) return Decoration.set([widget.range(state.doc.length)]);
      const line = state.doc.lineAt(error.from);
      return Decoration.set([errorLineDeco.range(line.from), widget.range(line.to)], true);
    }),
    lineNumberMarkers.compute([field], (state) => {
      const error = state.field(field);
      if (!error || error.from < 0) return RangeSet.empty;
      return RangeSet.of([errorGutterMarker.range(state.doc.lineAt(error.from).from)]);
    }),
  ],
});

// ---------------------------------------------------------------------------
// Editor chrome. Colors come from --vz-ed-* variables defined in editor.css.
// ---------------------------------------------------------------------------

/** @param {string} color @param {number} pct */
const mix = (color, pct) => `color-mix(in srgb, ${color} ${pct}%, transparent)`;

const editorTheme = EditorView.theme({
  '&': {
    height: '100%',
    color: 'var(--vz-ed-ink)',
    backgroundColor: 'var(--vz-ed-bg)',
    fontSize: 'var(--vz-ed-font-size)',
  },
  '&.cm-focused': { outline: 'none' },
  '.cm-scroller': {
    fontFamily: 'var(--vz-ed-font)',
    lineHeight: '1.6',
    overflow: 'auto',
  },
  '.cm-content': {
    padding: '10px 0',
    caretColor: 'var(--vz-ed-accent)',
  },
  '.cm-line': { padding: '0 16px 0 6px' },
  '&.cm-focused .cm-cursor, & .cm-dropCursor': {
    borderLeftColor: 'var(--vz-ed-accent)',
    borderLeftWidth: '2px',
  },
  '& .cm-selectionBackground': {
    backgroundColor: mix('var(--vz-ed-ink)', 12),
  },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, & .cm-content ::selection':
    { backgroundColor: mix('var(--vz-ed-accent)', 22) },
  '.cm-activeLine': { backgroundColor: mix('var(--vz-ed-ink)', 4) },
  '.cm-gutters': {
    backgroundColor: 'var(--vz-ed-bg)',
    color: 'var(--vz-ed-muted)',
    border: 'none',
    borderRight: '1px solid var(--vz-ed-line)',
  },
  '.cm-lineNumbers .cm-gutterElement': {
    padding: '0 10px 0 14px',
    minWidth: '3ch',
    fontVariantNumeric: 'tabular-nums',
  },
  '.cm-activeLineGutter': {
    backgroundColor: 'transparent',
    color: 'var(--vz-ed-ink)',
  },
  '.cm-foldGutter .cm-gutterElement': {
    padding: '0 4px',
    cursor: 'pointer',
    opacity: '0',
    transition: 'opacity 120ms ease',
  },
  '.cm-gutters:hover .cm-foldGutter .cm-gutterElement': { opacity: '1' },
  '.cm-foldPlaceholder': {
    backgroundColor: mix('var(--vz-ed-accent)', 14),
    border: '1px solid ' + mix('var(--vz-ed-accent)', 40),
    color: 'var(--vz-ed-accent)',
    borderRadius: '4px',
    padding: '0 5px',
    margin: '0 2px',
  },
  '&.cm-focused .cm-matchingBracket': {
    backgroundColor: mix('var(--vz-ed-accent)', 18),
    outline: '1px solid ' + mix('var(--vz-ed-accent)', 45),
    borderRadius: '2px',
  },
  '&.cm-focused .cm-nonmatchingBracket': {
    backgroundColor: mix('var(--vz-ed-error)', 20),
  },
  '.cm-specialChar': { color: 'var(--vz-ed-error)' },
});

const foldMarkers = foldGutter({
  markerDOM(open) {
    const el = document.createElement('span');
    el.className = 'vz-fold-marker';
    el.dataset.open = String(open);
    el.setAttribute('aria-hidden', 'true');
    return el;
  },
});

const currentDark = () => document.documentElement.dataset.theme !== 'light';

// ---------------------------------------------------------------------------
// Public factory
// ---------------------------------------------------------------------------

/**
 * Create a Python playground editor inside `parent`.
 * @param {HTMLElement} parent
 * @param {EditorOptions} [options]
 * @returns {PlaygroundEditor}
 */
export function createEditor(parent, { value = '', onChange, onRun, highlightPrefix } = {}) {
  const root = document.createElement('div');
  root.className = 'vz-editor';
  parent.appendChild(root);

  const darkMode = new Compartment();

  /** @param {EditorView} view */
  const run = (view) => {
    onRun?.(view.state.doc.toString());
    return true;
  };

  const extensions = [
    Prec.highest(
      keymap.of([
        { key: 'Shift-Enter', run, preventDefault: true },
        { key: 'Mod-Enter', run, preventDefault: true },
        { key: 'Escape', run: (view) => clearErrorIn(view) },
      ]),
    ),
    lineNumbers(),
    foldMarkers,
    highlightActiveLineGutter(),
    highlightSpecialChars(),
    history(),
    drawSelection(),
    dropCursor(),
    EditorState.allowMultipleSelections.of(true),
    EditorState.tabSize.of(4),
    indentUnit.of('    '),
    indentOnInput(),
    bracketMatching(),
    rectangularSelection(),
    crosshairCursor(),
    highlightActiveLine(),
    python(),
    syntaxHighlighting(highlighter),
    errorField,
    keymap.of([...defaultKeymap, ...historyKeymap, ...foldKeymap, indentWithTab]),
    editorTheme,
    EditorView.contentAttributes.of({
      'aria-label': 'Python code editor. Shift+Enter runs. Press Escape then Tab to leave.',
      spellcheck: 'false',
      autocorrect: 'off',
      autocapitalize: 'off',
      translate: 'no',
    }),
    EditorView.updateListener.of((update) => {
      if (update.docChanged && onChange) onChange(update.state.doc.toString());
    }),
  ];

  if (highlightPrefix) {
    const highlight = Decoration.line({ class: 'setup-line' });
    const lines = highlightPrefix.split('\n');
    extensions.push(
      EditorView.decorations.compute(['doc'], ({ doc }) => {
        if (doc.lines < lines.length || lines.some((line, i) => doc.line(i + 1).text !== line))
          return Decoration.none;
        return Decoration.set(lines.map((_, i) => highlight.range(doc.line(i + 1).from)));
      }),
    );
  }

  /** @param {string} doc */
  const makeState = (doc) =>
    EditorState.create({
      doc,
      extensions: [extensions, darkMode.of(EditorView.darkTheme.of(currentDark()))],
    });

  const view = new EditorView({ state: makeState(value), parent: root });

  // Follow html[data-theme] so CodeMirror's base theme picks matching defaults.
  const observer = new MutationObserver(() => {
    const dark = currentDark();
    if (view.state.facet(EditorView.darkTheme) !== dark) {
      view.dispatch({ effects: darkMode.reconfigure(EditorView.darkTheme.of(dark)) });
    }
  });
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme'],
  });

  return {
    getValue: () => view.state.doc.toString(),

    setValue(next) {
      if (next === view.state.doc.toString()) {
        clearErrorIn(view);
        return;
      }
      view.setState(makeState(next));
    },

    setError(line, message) {
      const doc = view.state.doc;
      const target =
        typeof line === 'number' && Number.isInteger(line) && line >= 1 && line <= doc.lines
          ? doc.line(line)
          : null;
      view.dispatch({
        effects: [
          setErrorEffect.of({ from: target ? target.from : -1, message: String(message) }),
          EditorView.scrollIntoView(target ? target.to : doc.length, { y: 'center' }),
        ],
      });
    },

    clearError: () => void clearErrorIn(view),

    focus: () => view.focus(),

    destroy() {
      observer.disconnect();
      view.destroy();
      root.remove();
    },
  };
}

/** @param {EditorView} view @returns {boolean} true if an error was cleared */
function clearErrorIn(view) {
  if (!view.state.field(errorField, false)) return false;
  view.dispatch({ effects: setErrorEffect.of(null) });
  return true;
}

export function pythonCode(source) {
  const pre = document.createElement('span');
  let offset = 0;
  highlightTree(python().language.parser.parse(source), highlighter, (from, to, classes) => {
    pre.append(source.slice(offset, from));
    const token = document.createElement('span');
    token.className = classes;
    token.textContent = source.slice(from, to);
    pre.append(token);
    offset = to;
  });
  pre.append(source.slice(offset));
  return pre.innerHTML;
}
