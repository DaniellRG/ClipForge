// Pure keyframe math (no DOM, no store). A key list is [[t, value, ease], ...] sorted by t, t in clip-local timeline seconds.
// `ease` shapes the segment that STARTS at that key. The export (timeline_render.py: ease/value_at) mirrors this file;
// both are pinned by backend/tests/snapshots/keyframe_vectors.json.

export const PROPS = ['x', 'y', 'scale', 'rot', 'opacity'];
export const EASES = ['linear', 'smooth', 'in', 'out'];
export const EASE_LABELS = { linear: 'Lineal', smooth: 'Suave', in: 'Entrada', out: 'Salida' };
export const TOL = .03;           // seconds: a key this close to the playhead counts as "on" the playhead
const CURVE_STEPS = 6;            // a cut through an eased segment is rebuilt from this many linear pieces

const clamp01 = p => Math.min(1, Math.max(0, p));
const EASING = {
  linear: p => p,
  smooth: p => p * p * (3 - 2 * p),
  in: p => p * p,
  out: p => p * (2 - p),
};

export function ease(kind, p) {
  p = clamp01(p);
  return (EASING[kind] || EASING.linear)(p);
}

export function valueAt(keys, t, fallback = 0) {
  if (!Array.isArray(keys) || !keys.length) return fallback;
  if (t <= keys[0][0]) return keys[0][1];
  const last = keys[keys.length - 1];
  if (t >= last[0]) return last[1];
  let i = 1;
  while (keys[i][0] < t) i++;
  const [ta, va, kind] = keys[i - 1], [tb, vb] = keys[i];
  return va + (vb - va) * ease(kind, (t - ta) / (tb - ta));
}

export const hasKeys = keys => Array.isArray(keys) && keys.length > 0;
export const hasKf = c => !!c && !!c.kf && PROPS.some(p => hasKeys(c.kf[p]));

// Index of the key within `tol` of time `t`, or -1.
export function findKey(keys, t, tol = TOL) {
  if (!hasKeys(keys)) return -1;
  let best = -1;
  keys.forEach((k, i) => { if (Math.abs(k[0] - t) <= tol && (best < 0 || Math.abs(k[0] - t) < Math.abs(keys[best][0] - t))) best = i; });
  return best;
}

// New list with a key at `t` (an existing key within `tol` is updated in place: same time and, unless `kind` is given, same ease).
export function setKey(keys, t, value, kind, tol = TOL) {
  const list = (keys || []).map(k => [...k]), i = findKey(list, t, tol);
  if (i >= 0) list[i] = [list[i][0], value, kind || list[i][2] || 'linear'];
  else list.push([t, value, kind || 'linear']);
  return list.sort((a, b) => a[0] - b[0]);
}

export function removeKey(keys, t, tol = TOL) {
  const i = findKey(keys, t, tol);
  return (keys || []).filter((_, j) => j !== i).map(k => [...k]);
}

export function setEase(keys, t, kind, tol = TOL) {
  const i = findKey(keys, t, tol);
  return (keys || []).map((k, j) => (j === i ? [k[0], k[1], kind] : [...k]));
}

// Closest key strictly before / after `t` (outside the tolerance), or null.
export function prevKey(keys, t, tol = TOL) {
  const before = (keys || []).filter(k => k[0] < t - tol);
  return before.length ? before[before.length - 1] : null;
}
export function nextKey(keys, t, tol = TOL) {
  return (keys || []).find(k => k[0] > t + tol) || null;
}

// Keys of the window [a, b] of a key list, re-based so `a` becomes 0. The window edges get keys that hold the
// original value there; an eased segment cut by an edge is rebuilt from short linear pieces so the motion is kept.
// A window past the last key needs no end key (the value is held). Returns [] for an empty list.
export function sliceKeys(keys, a, b) {
  if (!hasKeys(keys)) return [];
  const EPS = 1e-9, last = keys[keys.length - 1][0];
  const bounds = [a, ...keys.filter(k => k[0] > a + EPS && k[0] <= b + EPS).map(k => k[0])];
  if (b < last - EPS && bounds[bounds.length - 1] < b - EPS) bounds.push(b);
  const out = [];
  bounds.forEach((t, i) => {
    const next = bounds[i + 1], own = keys.find(k => Math.abs(k[0] - t) < EPS);
    const at = keys.findLastIndex(k => k[0] <= t + EPS);
    const seg = at >= 0 && at < keys.length - 1 ? keys[at] : null;       // null: before the first key or on the last one (flat)
    const kind = seg ? seg[2] || 'linear' : 'linear';
    const whole = own && seg === own && next !== undefined && Math.abs(keys[at + 1][0] - next) < EPS;
    if (whole || kind === 'linear' || next === undefined) { out.push([t - a, valueAt(keys, t), own ? own[2] || 'linear' : 'linear']); return; }
    for (let s = 0; s < CURVE_STEPS; s++) { const u = t + (next - t) * s / CURVE_STEPS; out.push([u - a, valueAt(keys, u), 'linear']); }
  });
  return out;
}

// The kf object of the window [a, b] (null when no property has keys left).
export function sliceKf(kf, a, b) {
  if (!kf) return null;
  const out = {};
  for (const p of PROPS) if (hasKeys(kf[p])) out[p] = sliceKeys(kf[p], a, b);
  return Object.keys(out).length ? out : null;
}

// kf with every key time multiplied by `ratio` (the clip duration changed because the speed changed).
export function scaleKfTime(kf, ratio) {
  if (!kf) return null;
  const out = {};
  for (const p of PROPS) if (hasKeys(kf[p])) out[p] = kf[p].map(k => [k[0] * ratio, k[1], k[2] || 'linear']);
  return Object.keys(out).length ? out : null;
}
