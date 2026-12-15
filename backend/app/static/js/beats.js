// Beat marks of a clip ("Ritmo"): the server detects the beats of an asset once (seconds in the source media);
// here they are mapped onto the timeline through the clip's in point and speed. Mapping is pure; loading is lazy.

const cache = new Map();      // asset id -> { bpm, beats: [source seconds], error? }
const pending = new Set();

export const beatsFor = assetId => cache.get(assetId) || null;
export const setBeats = (assetId, data) => cache.set(assetId, data);
export const clearBeats = () => { cache.clear(); pending.clear(); };

// Timeline times (seconds) of the source beats that fall inside the clip's visible range, through its speed.
export function clipBeatTimes(beats, clip) {
  if (!Array.isArray(beats) || !clip) return [];
  const speed = Math.min(8, Math.max(0.1, +clip.speed || 1)), from = +clip.in || 0, span = (+clip.dur || 0) * speed, out = [];
  for (const b of beats) {
    if (typeof b !== 'number' || !Number.isFinite(b)) continue;
    const rel = b - from;
    if (rel < -1e-6 || rel > span + 1e-6) continue;
    out.push(clip.start + rel / speed);
  }
  return out;
}
// Snap points of every clip whose "Ritmo" toggle is on (the clip being dragged is skipped: its beats move with it).
export function beatSnapTargets(clips, excludeId, lookup = beatsFor) {
  const out = [];
  for (const c of clips || []) {
    if (c.id === excludeId || c.beats !== true) continue;
    const data = lookup(c.asset);
    if (data) out.push(...clipBeatTimes(data.beats, c));
  }
  return out;
}
// Drop marks closer than `minGap` seconds to the previous one, so a zoomed-out timeline stays readable.
export function thinMarks(times, minGap) {
  const out = [];
  for (const t of times) if (!out.length || t - out[out.length - 1] >= minGap) out.push(t);
  return out;
}

// Fetch the beats of an asset once (the server also caches them on disk); `done` runs when they are available.
export async function loadBeats(assetId, done) {
  if (cache.has(assetId) || pending.has(assetId)) return;
  pending.add(assetId);
  try {
    const { runJob } = await import('./api.js');
    const res = await runJob('Buscando los pulsos', `/api/assets/${assetId}/beats`, {}, { silent: false });
    cache.set(assetId, { bpm: res.bpm ?? null, beats: Array.isArray(res.beats) ? res.beats : [] });
  } catch (e) {
    cache.set(assetId, { bpm: null, beats: [], error: e.message || 'No se pudieron encontrar los pulsos.' });
  } finally {
    pending.delete(assetId);
    done && done();
  }
}
export const beatsPending = assetId => pending.has(assetId);
