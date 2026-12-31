// Built-in sound effect library (synthesized by the server with FFmpeg) and which one suits a clip.
import { normalizeText } from './mediapanel.js';

export const SFX_GROUPS = {
  'Efectos': { whoosh: 'Whoosh', pop: 'Pop', click: 'Clic', swoosh: 'Swoosh', ding: 'Ding',
    impact: 'Golpe grave', laser: 'Láser', static: 'Interferencia' },
  'Reacciones de meme': { boing: 'Resorte', fail: 'Fracaso', panic: 'Pánico', crickets: 'Grillos' },
};
export const SFX_LABELS = Object.assign({}, ...Object.values(SFX_GROUPS));
export const SFX_NAMES = Object.keys(SFX_LABELS);

const DEFAULT_CATEGORY = Object.keys(SFX_GROUPS)[0] || 'Efectos';

function groupLookup(groups) {
  const map = new Map();
  for (const [category, sounds] of Object.entries(groups || {})) {
    for (const [name, label] of Object.entries(sounds || {})) {
      map.set(name, { category, label });
    }
  }
  return map;
}

function durationFromValue(item) {
  if (!item) return null;
  if (typeof item.duration_ms === 'number' && Number.isFinite(item.duration_ms) && item.duration_ms > 0) {
    return item.duration_ms / 1000;
  }
  if (typeof item.duration === 'number' && Number.isFinite(item.duration) && item.duration > 0) {
    return item.duration;
  }
  return null;
}

// Builds the ordered sound catalog from /api/sfx items (when available), SFX_GROUPS, and generated assets.
export function buildSfxCatalog(apiItems = [], groups = SFX_GROUPS, assets = []) {
  const known = groupLookup(groups);
  const assetDurations = new Map();
  for (const a of Array.isArray(assets) ? assets : []) {
    if (a && a.source_type === 'sfx' && typeof a.source_url === 'string' && a.source_url.startsWith('sfx:')) {
      const dur = durationFromValue(a);
      if (dur != null) assetDurations.set(a.source_url.slice(4), dur);
    }
  }

  const seen = new Set();
  const out = [];
  const pushItem = (raw) => {
    const name = raw && typeof raw.name === 'string' ? raw.name.trim() : '';
    if (!name || seen.has(name)) return;
    seen.add(name);
    const meta = known.get(name);
    const category = (typeof raw.category === 'string' && raw.category.trim())
      || (meta && meta.category)
      || DEFAULT_CATEGORY;
    const label = (typeof raw.label === 'string' && raw.label.trim())
      || (meta && meta.label)
      || name;
    const durationSec = durationFromValue(raw) ?? assetDurations.get(name) ?? null;
    out.push({ name, label, category, durationSec });
  };

  if (Array.isArray(apiItems) && apiItems.length) {
    for (const item of apiItems) pushItem(item);
  }
  for (const [name, meta] of known.entries()) {
    pushItem({ name, label: meta.label, category: meta.category });
  }
  return out;
}

// Returns filter chip descriptors: Todos + real categories in order with item counts.
export function sfxCategories(catalog = []) {
  const counts = new Map();
  for (const item of Array.isArray(catalog) ? catalog : []) {
    const cat = item.category || DEFAULT_CATEGORY;
    counts.set(cat, (counts.get(cat) || 0) + 1);
  }
  const chips = [{ id: 'all', label: 'Todos', count: Array.isArray(catalog) ? catalog.length : 0 }];
  for (const [label, count] of counts.entries()) {
    chips.push({ id: label, label, count });
  }
  return chips;
}

// Filters catalog items by category and accent-insensitive search on label, category, or internal id.
export function filterSfx(catalog = [], { category = 'all', query = '' } = {}) {
  const list = Array.isArray(catalog) ? catalog : [];
  const q = normalizeText(query);
  return list.filter(item => {
    if (category && category !== 'all' && item.category !== category) return false;
    if (!q) return true;
    return normalizeText(item.label).includes(q)
      || normalizeText(item.category).includes(q)
      || normalizeText(item.name).includes(q);
  });
}

// Compact duration formatter for short SFX metadata (e.g. "0.6 s", "1.2 s", "1:05").
export function formatSfxDuration(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds <= 0) return '';
  if (seconds >= 60) {
    const total = Math.floor(seconds);
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
  }
  const rounded = seconds < 10 ? seconds.toFixed(1) : String(Math.round(seconds));
  return `${rounded.replace(/\.0$/, '')} s`;
}

// Clamped 0..1 playback ratio for integrated progress bars.
export function sfxProgressRatio(currentTime, duration) {
  if (typeof currentTime !== 'number' || typeof duration !== 'number') return 0;
  if (!Number.isFinite(currentTime) || !Number.isFinite(duration) || duration <= 0) return 0;
  return Math.min(1, Math.max(0, currentTime / duration));
}

// Suggested effect for a clip's entrance, or null when the clip has no animation or transition.
export function sfxFor(clip) {
  if (!clip) return null;
  if (clip.type === 'text') {
    const anim = clip.text?.anim;
    if (!anim || anim === 'none') return null;
    return anim === 'typewriter' ? 'click' : 'pop';
  }
  if ((clip.type === 'video' || clip.type === 'image') && clip.transIn?.type) return 'whoosh';
  return null;
}
