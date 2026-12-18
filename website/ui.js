import {
  ArrowRight,
  ArrowUpRight,
  ArrowLeft,
  BookOpen,
  Box,
  Braces,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronsLeftRight,
  CodeXml,
  Columns2,
  Copy,
  Download,
  Expand,
  ExternalLink,
  Eye,
  FlaskConical,
  Grid2x2,
  Heart,
  Keyboard,
  Layers,
  LoaderCircle,
  Maximize2,
  Menu,
  Minus,
  Moon,
  MousePointer2,
  PanelLeft,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Square,
  Sun,
  Terminal,
  TriangleAlert,
  X,
  Zap,
} from 'lucide';

const icons = {
  ArrowRight,
  ArrowUpRight,
  ArrowLeft,
  BookOpen,
  Box,
  Braces,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronsLeftRight,
  CodeXml,
  Columns2,
  Copy,
  Download,
  Expand,
  ExternalLink,
  Eye,
  FlaskConical,
  Grid2x2,
  Heart,
  Keyboard,
  Layers,
  LoaderCircle,
  Maximize2,
  Menu,
  Minus,
  Moon,
  MousePointer2,
  PanelLeft,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Square,
  Sun,
  Terminal,
  TriangleAlert,
  X,
  Zap,
};
export const $ = (selector, parent = document) => parent.querySelector(selector);
export const $$ = (selector, parent = document) => [...parent.querySelectorAll(selector)];
export const html = (s) =>
  String(s ?? '').replace(
    /[<>"'&]/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export function icon(name, size = 17) {
  const body = icons[name]
    .map(
      ([tag, props]) =>
        '<' +
        tag +
        ' ' +
        Object.entries(props)
          .map(([k, v]) => k + '="' + v + '"')
          .join(' ') +
        '/>',
    )
    .join('');
  return (
    '<svg aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
    body +
    '</svg>'
  );
}
export const button = (id, label, symbol, cls = 'icon-btn') =>
  `<button class="${cls}" id="${id}" title="${html(label)}" aria-label="${html(label)}">${icon(symbol)}</button>`;
export function get(key, def = '') {
  try {
    return localStorage.getItem('vp:' + key) ?? def;
  } catch {
    return def;
  }
}
export function save(key, value) {
  try {
    localStorage.setItem('vp:' + key, value);
    return true;
  } catch {
    return false;
  }
}
let timer;
export function toast(text) {
  const el = $('#toast');
  el.textContent = text;
  el.classList.add('visible');
  clearTimeout(timer);
  timer = setTimeout(() => el.classList.remove('visible'), 2700);
}
export function download(blob, name) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
export async function copy(value) {
  try {
    await navigator.clipboard.writeText(value);
    toast('Copied to clipboard');
  } catch {
    toast('Clipboard unavailable');
  }
}
export const theme = () => document.documentElement.dataset.theme;
export const brand =
  '<a class="brand" href="#home" aria-label="VisPy2 home"><img src="mark.svg" alt="" width="34">VisPy<span>2</span></a>';
export const nativeTypes = { vispy2: 'VisPy2', gsp: 'GSP', datoviz: 'Datoviz' };
export const modes = { matplotlib: 'Matplotlib', ...nativeTypes };
export const categories = {
  lines_bars_and_markers: 'Lines, bars & markers',
  statistics: 'Statistics',
  mplot3d: '3D plots',
  images_contours_and_fields: 'Images, contours & fields',
  pie_and_polar_charts: 'Pie & polar charts',
  subplots_axes_and_figures: 'Subplots & figures',
  shapes_and_collections: 'Shapes & collections',
  text_labels_and_annotations: 'Text & annotations',
  color: 'Color',
  scales: 'Scales',
  ticks: 'Ticks',
  style_sheets: 'Styles',
  specialty_plots: 'Specialty plots',
  axes_grid1: 'Axes grids',
  axisartist: 'Axis artist',
  misc: 'Miscellaneous',
  pyplots: 'Pyplot',
  spines: 'Spines',
  showcase: 'Showcase',
  units: 'Units',
};
export function status(row) {
  return row.live
    ? (previewOnly ? 'WebGPU ready' : 'Live WebGPU')
    : row.native
      ? 'Desktop only'
      : row.reference
        ? 'Reference only'
        : 'Unavailable';
}
export const filename = (r) => 'scripts/' + r.script.replace('/', '--') + '.py';
export const route = (r) =>
  r.collection
    ? '#scene/' + r.id
    : r.mode
      ? '#playground?example=' + r.mode
      : '#figure/' + r.script + '/' + r.index;
export const thumb = (r) =>
  r.collection
    ? r.live
      ? 'samples/' + r.id + '.webp'
      : null
    : r.mode
      ? 'samples/' + r.mode + '.webp'
      : r.reference
        ? 'thumbs/' + r.reference + '.webp'
        : null;
export function poster(src, themed = true) {
  if (!themed) return `src="${src}"`;
  const light = src.replace(/\.webp$/, '-light.webp');
  return `src="${theme() === 'light' ? light : src}" data-light="${light}" data-dark="${src}"`;
}
export function image(r) {
  if (r.collection && r.live && r.thumbnails) {
    const file = r.id + '.webp';
    const src = 'native-thumbs/480/' + file;
    const set = (name) => [480, 960].map(w => `native-thumbs/${w}/${name} ${w}w`).join(', ');
    const dark = set(file);
    const light = r.lightPoster ? set(r.id + '-light.webp') : dark;
    return `<img loading="lazy" decoding="async" sizes="auto, (max-width:560px) 94vw, (max-width:940px) 46vw, 400px" srcset="${theme() === 'light' ? light : dark}" data-dark-set="${dark}" data-light-set="${light}" ${poster(src, r.lightPoster)} alt="${html(r.title)}">`;
  }
  return thumb(r)
    ? `<img loading="lazy" ${poster(thumb(r), r.lightPoster === true)} alt="${html(r.title)}">`
    : `<div class="missing">${icon('Eye', 24)}<span>No verified preview</span></div>`;
}
export function badge(r) {
  return `<span class="badge ${r.live ? 'live' : r.native ? 'desk' : 'static'}"><i></i>${status(r)}</span>`;
}
export const wait = () => '<span class="spin">' + icon('LoaderCircle') + '</span>';
export function notice(title, text) {
  return `<div class="missing">${icon('TriangleAlert', 24)}<strong>${html(title)}</strong><span>${html(text)}</span></div>`;
}
export let previewOnly = false;
export async function resource(url, kind = 'json') {
  const r = await fetch(url);
  if (!r.ok) throw Error('Could not load ' + url + ' (' + r.status + ')');
  if (r.headers.get('X-VisPy2-Mode') === 'preview') previewOnly = true;
  return r[kind]();
}
