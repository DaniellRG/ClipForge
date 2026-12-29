// Auto zoom: strong moments (source seconds, from /strong-moments) become scale keyframes of the clip.
// Each moment punches in fast, holds for a beat and eases back out, like the zooms of viral Shorts.

export const ZOOM_LEVELS = { suave: 1.12, medio: 1.22, fuerte: 1.35 };
export const ZOOM_LABELS = { suave: 'Suave', medio: 'Medio', fuerte: 'Fuerte' };
const IN_S = 0.15, HOLD_S = 0.45, OUT_S = 0.6;

// Clip-local scale keys ([t, value, ease], see keyframes.js) for `moments` on `clip`.
export function zoomKeys(moments, clip, level = 'medio') {
  const base = clip.scale ?? 1, z = base * (ZOOM_LEVELS[level] || ZOOM_LEVELS.medio);
  const speed = clip.speed || 1, dur = clip.dur;
  const keys = [];
  for (const src of [...moments].sort((a, b) => a - b)) {
    const t = (src - clip.in) / speed;
    if (t < IN_S || t > dur) continue;
    const last = keys.length ? keys[keys.length - 1][0] : -1;
    if (t - IN_S <= last) continue;                       // too close to the previous zoom: skip it
    keys.push([t - IN_S, base, 'out'], [t, z, 'linear']);
    const hold = Math.min(dur, t + HOLD_S), back = Math.min(dur, hold + OUT_S);
    if (hold > t) keys.push([hold, z, 'smooth']);
    if (back > hold) keys.push([back, base, 'linear']);
  }
  return keys.map(([t, v, e]) => [+t.toFixed(3), +v.toFixed(4), e]);
}
