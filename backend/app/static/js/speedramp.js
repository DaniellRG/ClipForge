// Speed ramps: a curve of speed over the clip's source range, as points [u, speed] with u in 0..1 (normalized source position).
// The speed between two points is linear in u. A clip stores c.ramp = { preset, points, span } where `span` is the source
// range in seconds; the clip's timeline duration is the integral of 1/speed over that range (timelineDuration).
// Pure maths: no DOM and no store. The same maths lives in backend/app/timeline_render.py (shared vectors keep them equal).

export const RAMP_MIN = .1, RAMP_MAX = 10, POINTS_MIN = 2, POINTS_MAX = 6;
const EPS_U = 1e-9, MIN_GAP = .02, BISECT_STEPS = 60;

export const PRESETS = {
  montage: [[0, 1.5], [.25, .5], [.5, 2.5], [.75, .5], [1, 1.5]],
  hero: [[0, 1], [.3, 1], [.45, .25], [.65, .25], [.8, 1], [1, 1]],
  bullet: [[0, 2], [.35, 2], [.5, .15], [.65, 2], [1, 2]],
  jump: [[0, 1], [.45, 1], [.55, 5], [1, 5]],
  flashIn: [[0, 6], [.3, 1], [1, 1]],
  flashOut: [[0, 1], [.7, 1], [1, 6]],
};
export const PRESET_IDS = Object.keys(PRESETS);
export const PRESET_LABELS = { none: 'Ninguna', montage: 'Montaje', hero: 'Héroe', bullet: 'Bala', jump: 'Salto', flashIn: 'Flash entrada', flashOut: 'Flash salida', custom: 'Personalizada' };

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const isNum = v => typeof v === 'number' && Number.isFinite(v);

// Valid points of a curve: 2-6 pairs, positions clamped to 0..1 and increasing (a repeated position keeps the first one),
// speeds clamped to 0.1-10. Returns null when the input is not a usable curve.
export function cleanPoints(raw) {
  if (!Array.isArray(raw) || raw.length < POINTS_MIN || raw.length > POINTS_MAX) return null;
  const list = [];
  for (const p of raw) {
    if (!Array.isArray(p) || p.length < 2 || !isNum(p[0]) || !isNum(p[1])) return null;
    list.push([clamp(p[0], 0, 1), clamp(p[1], RAMP_MIN, RAMP_MAX)]);
  }
  list.sort((a, b) => a[0] - b[0]);
  const out = [];
  for (const p of list) if (!out.length || p[0] > out[out.length - 1][0] + EPS_U) out.push(p);
  return out.length >= POINTS_MIN ? out : null;
}

// Points with explicit ends at u=0 and u=1 (the curve is flat outside the first and last point).
function closed(points) {
  const out = points.map(p => [p[0], p[1]]);
  if (out[0][0] > 0) out.unshift([0, out[0][1]]);
  if (out[out.length - 1][0] < 1) out.push([1, out[out.length - 1][1]]);
  return out;
}

function speedAtU(pts, u) {
  if (u <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) {
    if (u <= pts[i][0]) { const [ua, sa] = pts[i - 1], [ub, sb] = pts[i]; return sa + (sb - sa) * (u - ua) / (ub - ua); }
  }
  return pts[pts.length - 1][1];
}

// Integral of 1/speed from 0 to u (exact for a speed that is linear in u).
function inverseIntegral(pts, u) {
  let acc = 0;
  for (let i = 1; i < pts.length; i++) {
    const [ua, sa] = pts[i - 1], [ub, sb] = pts[i];
    if (u <= ua) break;
    const hi = Math.min(u, ub), sh = sa + (sb - sa) * (hi - ua) / (ub - ua);
    acc += Math.abs(sb - sa) < 1e-12 ? (hi - ua) / sa : Math.log(sh / sa) * (ub - ua) / (sb - sa);
  }
  return acc;
}

// Timeline seconds the source range `span` takes under the curve.
export function timelineDuration(span, points) { return span * inverseIntegral(closed(points), 1); }

// Source seconds (from the start of the range) reached `t` timeline seconds into the clip.
export function sourceTimeAt(t, span, points) {
  const pts = closed(points), total = span * inverseIntegral(pts, 1);
  if (!(t > 0)) return 0;
  if (t >= total) return span;
  let lo = 0, hi = 1;
  for (let i = 0; i < BISECT_STEPS; i++) {
    const mid = (lo + hi) / 2;
    if (span * inverseIntegral(pts, mid) < t) lo = mid; else hi = mid;
  }
  return (lo + hi) / 2 * span;
}

// Clip-local timeline seconds at which the source reaches `src` seconds from the start of the range (inverse of sourceTimeAt).
export function timeAtSource(src, span, points) {
  return span * inverseIntegral(closed(points), clamp(src / span, 0, 1));
}

// Playback speed `t` timeline seconds into the clip (the end speeds hold outside the clip).
export function speedAt(t, span, points) {
  const pts = closed(points);
  return speedAtU(pts, span > 0 ? sourceTimeAt(t, span, points) / span : 0);
}

// Constant-speed pieces covering the whole range, each at most `maxOut` seconds of output. The speed of a piece is its average,
// so the pieces join exactly: [{ src0, src1, out0, out1, speed }] (source seconds from the range start, output seconds from the clip start).
export function segments(span, points, maxOut = .1) {
  if (!(span > 0)) return [];
  const total = timelineDuration(span, points), n = Math.max(1, Math.ceil(total / maxOut - 1e-9));
  const out = [];
  let prevSrc = 0, prevOut = 0;
  for (let i = 1; i <= n; i++) {
    const o = i === n ? total : total * i / n, s = i === n ? span : sourceTimeAt(o, span, points);
    out.push({ src0: prevSrc, src1: s, out0: prevOut, out1: o, speed: (s - prevSrc) / (o - prevOut) });
    prevSrc = s; prevOut = o;
  }
  return out;
}

// ---------- clip helpers ----------
// The clip's valid ramp as { preset, points, span }, or null (no ramp, or a broken one that must be ignored).
export function rampOf(c) {
  const r = c && c.ramp;
  if (!r || typeof r !== 'object') return null;
  const points = cleanPoints(r.points);
  if (!points || !isNum(r.span) || !(r.span > 0) || r.span > 1e5) return null;
  return { preset: typeof r.preset === 'string' ? r.preset : 'custom', points, span: r.span };
}
export function makeRamp(preset, span, points) {
  if (preset === 'custom') { const p = cleanPoints(points) || [[0, 1], [1, 1]]; return { preset, points: p, span }; }
  return PRESETS[preset] ? { preset, points: PRESETS[preset].map(p => [...p]), span } : null;
}
// Source seconds of the clip's range (the clip's `in` is where it starts).
export const clipSpan = c => { const r = rampOf(c); return r ? r.span : c.dur * (c.speed || 1); };
// Source seconds from the clip's `in` at clip-local timeline time `local`; beyond the clip it keeps the end speed.
export function clipOffset(c, local) {
  const r = rampOf(c);
  if (!r) return local * (c.speed || 1);
  const total = timelineDuration(r.span, r.points);
  if (local <= 0) return local * speedAt(0, r.span, r.points);
  if (local >= total) return r.span + (local - total) * speedAt(total, r.span, r.points);
  return sourceTimeAt(local, r.span, r.points);
}

// Playback speed of the clip at clip-local timeline time `local` (the constant speed without a ramp).
export function clipSpeedAt(c, local) {
  const r = rampOf(c);
  return r ? speedAt(Math.max(0, local), r.span, r.points) : (c.speed || 1);
}

// The window [a, b] of the clip's timeline (clip-local seconds) as its own ramp, plus where it starts in the source.
// Null when the window is empty. The whole timeline keeps the preset; any other window becomes a custom curve.
export function sliceRamp(ramp, a, b) {
  const total = timelineDuration(ramp.span, ramp.points);
  a = Math.max(0, a); b = Math.min(total, b);
  if (!(b - a > 1e-6)) return null;
  if (a <= 1e-9 && b >= total - 1e-9) return { ramp: { preset: ramp.preset, points: ramp.points.map(p => [...p]), span: ramp.span }, srcStart: 0 };
  const pts = closed(ramp.points);
  const s0 = sourceTimeAt(a, ramp.span, ramp.points), s1 = sourceTimeAt(b, ramp.span, ramp.points);
  const u0 = s0 / ramp.span, u1 = s1 / ramp.span, width = u1 - u0;
  if (!(width > 1e-9)) return null;
  let list = [[0, speedAtU(pts, u0)], ...ramp.points.filter(p => p[0] > u0 + EPS_U && p[0] < u1 - EPS_U).map(p => [(p[0] - u0) / width, p[1]]), [1, speedAtU(pts, u1)]];
  while (list.length > POINTS_MAX) {                  // drop the inner point that bends the curve least
    let best = 1, bestErr = Infinity;
    for (let i = 1; i < list.length - 1; i++) {
      const [ua, sa] = list[i - 1], [ub, sb] = list[i + 1], err = Math.abs(list[i][1] - (sa + (sb - sa) * (list[i][0] - ua) / (ub - ua)));
      if (err < bestErr) { bestErr = err; best = i; }
    }
    list = list.filter((_, i) => i !== best);
  }
  return { ramp: { preset: 'custom', points: list, span: s1 - s0 }, srcStart: s0 };
}

// ---------- curve drawing and editing (the inspector's SVG) ----------
// SVG path of the curve in a w x h box: x is the source position, y is the speed on a log scale from 0.1x (bottom) to 10x (top).
export const speedToY = (s, h) => h * (1 - (Math.log10(clamp(s, RAMP_MIN, RAMP_MAX)) + 1) / 2);
export const yToSpeed = (y, h) => clamp(Math.pow(10, (1 - clamp(y / h, 0, 1)) * 2 - 1), RAMP_MIN, RAMP_MAX);
export function curvePath(points, w, h) {
  return closed(points).map(([u, s], i) => `${i ? 'L' : 'M'}${(u * w).toFixed(1)},${speedToY(s, h).toFixed(1)}`).join(' ');
}
export function addPoint(points, u, s) {
  if (points.length >= POINTS_MAX || points.some(p => Math.abs(p[0] - u) < MIN_GAP) || u <= 0 || u >= 1) return points.map(p => [...p]);
  return [...points.map(p => [...p]), [u, clamp(s, RAMP_MIN, RAMP_MAX)]].sort((a, b) => a[0] - b[0]);
}
export function movePoint(points, i, u, s) {
  const out = points.map(p => [...p]);
  if (!out[i]) return out;
  out[i][1] = clamp(s, RAMP_MIN, RAMP_MAX);
  if (i > 0 && i < out.length - 1) out[i][0] = clamp(u, out[i - 1][0] + MIN_GAP, out[i + 1][0] - MIN_GAP);
  return out;
}
export function removePoint(points, i) {
  if (i <= 0 || i >= points.length - 1 || points.length <= POINTS_MIN) return points.map(p => [...p]);
  return points.filter((_, k) => k !== i).map(p => [...p]);
}
