// Pure helpers for the downloadable overlay effects shown in the Effects tab. No DOM, no store.
import { groupByCategory } from './effects.js';
import { formatSize, packState } from './stickers.js';

export const OVERLAY_TRACK_NAME = 'Superposición';
export const OVERLAY_DEFAULT_DUR = 5;
export const OVERLAY_CATEGORIES = [['Clima', 'Clima'], ['Luz', 'Luz'], ['Retro', 'Retro'], ['Partículas', 'Partículas'], ['Falla', 'Falla'], ['Otros', 'Otros']];
const KNOWN = new Set(OVERLAY_CATEGORIES.map(c => c[0]));

// 'installed' applies on tap, 'downloadable' shows the download badge, 'unavailable' is listed but not published yet.
export const overlayTileState = pack => packState(pack);

// Packs grouped by category (catalog order), filtered by the search text; unknown categories fall under "Otros".
export function groupOverlays(packs, query = '') {
  const items = (packs || []).map(p => ({ ...p, cat: KNOWN.has(p.category) ? p.category : 'Otros' }));
  return groupByCategory(items, OVERLAY_CATEGORIES, query);
}

// Where the overlay goes: over the selected visual clip, else a few seconds at the playhead.
export function overlayTarget(sel, t) {
  if (sel && (sel.type === 'video' || sel.type === 'image')) return { start: sel.start, dur: sel.dur, aboveTrack: sel.track };
  return { start: Math.max(0, t || 0), dur: OVERLAY_DEFAULT_DUR, aboveTrack: null };
}

// The video track to reuse for the overlay: the nearest one above `aboveTrack` (the topmost video track when there is no
// selection) that is free over [start, start+dur). tracks[0] is the top of the timeline. null means "create a new track".
export function overlayTrackFor(tracks, clips, aboveTrack, start, dur) {
  const list = tracks || [];
  const limit = aboveTrack == null ? list.length : list.findIndex(t => t.id === aboveTrack);
  if (limit < 0) return null;
  const free = id => (clips || []).every(c => c.track !== id || c.start + c.dur <= start + 1e-4 || c.start >= start + dur - 1e-4);
  const above = list.slice(0, limit).filter(t => t.kind === 'video');
  const candidates = aboveTrack == null ? above.slice(0, 1) : above.reverse();   // nearest first
  const hit = candidates.find(t => free(t.id));
  return hit ? hit.id : null;
}

export function overlayVideoItem(pack) {
  const it = pack && pack.installed && Array.isArray(pack.items) ? pack.items.find(i => /\.mp4$/i.test(i.name)) : null;
  return it ? it.name : null;
}

export const overlaySizeText = pack => formatSize(pack && pack.size_bytes);
