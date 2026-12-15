// Pure rules of the Medios panel (no DOM, no store): categories, counts, search, sort and waveform bars.
export const FILTERS = [['all', 'Todos'], ['video', 'Video'], ['audio', 'Audio'], ['image', 'Imágenes'], ['generated', 'Generados']];
export const SORTS = [['recent', 'Más recientes'], ['oldest', 'Más antiguos'], ['name', 'Nombre (A-Z)'], ['duration', 'Duración']];
export const SEARCH_MIN = 6;   // the search field shows when the project has more media than this

const CATEGORIES = FILTERS.map(f => f[0]).filter(k => k !== 'all');

// Generated media (voice-over, sound effects) live in their own category, so the categories add up to Todos.
export function categoryOf(a) {
  if (a.source_type === 'tts' || a.source_type === 'sfx' || a.source_type === 'processed') return 'generated';
  return a.kind === 'audio' || a.kind === 'image' ? a.kind : 'video';
}
export function countByCategory(assets) {
  const counts = { all: assets.length };
  for (const k of CATEGORIES) counts[k] = 0;
  for (const a of assets) counts[categoryOf(a)]++;
  return counts;
}
export function visibleCategories(counts) { return FILTERS.map(f => f[0]).filter(k => k === 'all' || counts[k] > 0); }
export function effectiveFilter(filter, counts) { return filter && filter !== 'all' && counts[filter] > 0 ? filter : 'all'; }
export function filterAssets(assets, filter) { return filter === 'all' ? assets.slice() : assets.filter(a => categoryOf(a) === filter); }

export function normalizeText(s) { return String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim(); }
export function searchAssets(assets, query) {
  const q = normalizeText(query);
  return q ? assets.filter(a => normalizeText(a.name).includes(q)) : assets.slice();
}

export function sortAssets(assets, order) {
  const list = assets.slice();
  if (order === 'oldest') return list.sort((a, b) => a.id - b.id);
  if (order === 'name') return list.sort((a, b) => String(a.name).localeCompare(String(b.name), 'es', { sensitivity: 'base' }) || a.id - b.id);
  if (order === 'duration') return list.sort((a, b) => (b.duration_ms || 0) - (a.duration_ms || 0) || b.id - a.id);
  return list.sort((a, b) => b.id - a.id);
}
export function visibleAssets(assets, { filter = 'all', sort = 'recent', query = '' } = {}) {
  return sortAssets(searchAssets(filterAssets(assets, filter), query), sort);
}
export function showSearch(total) { return total > SEARCH_MIN; }

// peaks: 0..99 values from /api/assets/<id>/peaks. Returns n heights in 0..1 (the max of each group; stretched when there are fewer peaks than bars).
export function peakBars(peaks, n) {
  if (!Array.isArray(peaks) || !peaks.length || !(n > 0)) return [];
  const out = [];
  for (let i = 0; i < n; i++) {
    const from = Math.floor(i * peaks.length / n), to = Math.max(from + 1, Math.floor((i + 1) * peaks.length / n));
    let m = 0;
    for (let j = from; j < to && j < peaks.length; j++) m = Math.max(m, peaks[j]);
    out.push(Math.min(1, Math.max(0, m / 99)));
  }
  return out;
}
