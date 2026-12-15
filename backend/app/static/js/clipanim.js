// Pure clip-animation math (no DOM, no store): entrance, exit and loop presets, and the combined motion of a clip
// (static values or keyframes, plus the animation offsets). The export (timeline_render.py: anim_offsets/motion_at)
// mirrors it; backend/tests/snapshots/keyframe_vectors.json pins both.
import { valueAt, hasKeys, setKey } from './keyframes.js';

export const IN_TYPES = ['none', 'fade', 'zoomin', 'zoomout', 'left', 'right', 'up', 'down', 'pop'];
export const IN_LABELS = { none: 'Ninguna', fade: 'Fundido', zoomin: 'Zoom de entrada', zoomout: 'Zoom de salida', left: 'Deslizar desde la izquierda', right: 'Deslizar desde la derecha', up: 'Deslizar desde arriba', down: 'Deslizar desde abajo', pop: 'Pop' };
// The exit set mirrors the entrance one: the same motion played backwards.
export const OUT_LABELS = { none: 'Ninguna', fade: 'Fundido', zoomin: 'Zoom de entrada', zoomout: 'Zoom de salida', left: 'Deslizar hacia la izquierda', right: 'Deslizar hacia la derecha', up: 'Deslizar hacia arriba', down: 'Deslizar hacia abajo', pop: 'Pop' };
export const LOOP_TYPES = ['none', 'pulse', 'shake', 'sway', 'float'];
export const LOOP_LABELS = { none: 'Ninguno', pulse: 'Pulso', shake: 'Sacudida', sway: 'Balanceo', float: 'Flotar' };
export const DUR_DEFAULT = .5, DUR_MIN = .1, DUR_MAX = 3;
export const SPEED_DEFAULT = 1, SPEED_MIN = .25, SPEED_MAX = 4;

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const num = (v, d) => (typeof v === 'number' && Number.isFinite(v) ? v : d);
const easeOut = p => 1 - Math.pow(1 - p, 3);
const smooth = p => p * p * (3 - 2 * p);

// Length of an entrance/exit: within [DUR_MIN, DUR_MAX] and never more than half of the clip.
export const animDur = (dur, clipDur) => Math.min(clamp(num(dur, DUR_DEFAULT), DUR_MIN, DUR_MAX), Math.max(0, clipDur) / 2);
export const loopSpeed = speed => clamp(num(speed, SPEED_DEFAULT), SPEED_MIN, SPEED_MAX);

const IDENTITY = () => ({ dx: 0, dy: 0, scale: 1, rot: 0, opacity: 1 });

// State of an entrance at progress p (0 = start, 1 = finished); an exit plays it from 1 down to 0.
// dx, dy are fractions of the frame width / height.
export function entranceState(type, p) {
  p = clamp(p, 0, 1);
  const s = IDENTITY(), e = easeOut(p);
  if (type === 'fade') s.opacity = e;
  else if (type === 'zoomin') { s.scale = .5 + .5 * e; s.opacity = e; }
  else if (type === 'zoomout') { s.scale = 1.5 - .5 * e; s.opacity = e; }
  else if (type === 'left') s.dx = e - 1;
  else if (type === 'right') s.dx = 1 - e;
  else if (type === 'up') s.dy = e - 1;
  else if (type === 'down') s.dy = 1 - e;
  else if (type === 'pop') {
    s.scale = p < .6 ? 1.15 * easeOut(p / .6) : 1 + .15 * (1 - smooth((p - .6) / .4));
    s.opacity = Math.min(1, p / .2);
  }
  return s;
}

function loopState(type, rel, speed) {
  const s = IDENTITY(), ph = 2 * Math.PI * loopSpeed(speed) * rel;
  if (type === 'pulse') s.scale = 1 + .06 * Math.sin(ph);
  else if (type === 'shake') { s.dx = .012 * Math.sin(ph * 7); s.dy = .008 * Math.sin(ph * 5 + 1.3); }
  else if (type === 'sway') s.rot = 5 * Math.sin(ph);
  else if (type === 'float') s.dy = .02 * Math.sin(ph);
  return s;
}

const known = (list, type) => typeof type === 'string' && type !== 'none' && list.includes(type);

// Combined animation offsets of `anim` at clip-local time `rel` for a clip lasting `dur`.
export function animOffsets(anim, rel, dur) {
  const o = IDENTITY();
  if (!anim || typeof anim !== 'object') return o;
  const add = s => { o.dx += s.dx; o.dy += s.dy; o.scale *= s.scale; o.rot += s.rot; o.opacity *= s.opacity; };
  const inn = anim.in, out = anim.out, loop = anim.loop;
  if (inn && known(IN_TYPES, inn.type)) { const d = animDur(inn.dur, dur); if (d > 0 && rel < d) add(entranceState(inn.type, rel / d)); }
  if (out && known(IN_TYPES, out.type)) { const d = animDur(out.dur, dur), left = dur - rel; if (d > 0 && left < d) add(entranceState(out.type, Math.max(0, left) / d)); }
  if (loop && known(LOOP_TYPES, loop.type)) add(loopState(loop.type, rel, loop.speed));
  return o;
}

export const hasAnim = c => !!c && !!c.anim && ['in', 'out', 'loop'].some(k => c.anim[k] && c.anim[k].type && c.anim[k].type !== 'none');
export const hasMotion = c => !!c && (hasAnim(c) || (!!c.kf && Object.values(c.kf).some(hasKeys)));

// Final x, y (frame fractions), scale, rotation (degrees) and opacity of clip `c` at clip-local time `rel`:
// keyed properties replace the static field, then the animation offsets are added or multiplied on top.
export function motionAt(c, rel) {
  const kf = c.kf || {}, dur = c.dur || 0;
  rel = clamp(rel, 0, dur);
  const m = {
    x: valueAt(kf.x, rel, num(c.x, .5)), y: valueAt(kf.y, rel, num(c.y, .5)), scale: valueAt(kf.scale, rel, num(c.scale, 1)),
    rot: valueAt(kf.rot, rel, num(c.rot, 0)), opacity: valueAt(kf.opacity, rel, num(c.opacity, 1)),
  };
  if (c.anim) {
    const o = animOffsets(c.anim, rel, dur);
    m.x += o.dx; m.y += o.dy; m.scale *= o.scale; m.rot += o.rot; m.opacity *= o.opacity;
  }
  m.opacity = clamp(m.opacity, 0, 1);
  m.scale = Math.max(.01, m.scale);
  return m;
}

const STATIC_DEFAULT = { x: .5, y: .5, scale: 1, rot: 0, opacity: 1 };
// The clip's value for `prop` at clip-local time `rel` without the animation offsets (keys, else the static field): what the sliders and drags edit.
export const baseValue = (c, prop, rel) => valueAt(c.kf && c.kf[prop], rel, num(c[prop], STATIC_DEFAULT[prop]));
// Writes `value` for `prop`: into the key at `rel` (added when none is near) when the property has keys, else into the static field.
export function setMotionProp(c, prop, value, rel) {
  if (c.kf && hasKeys(c.kf[prop])) c.kf[prop] = setKey(c.kf[prop], clamp(rel, 0, c.dur), value);
  else c[prop] = value;
}
// Motion of `c` at `rel`, or its plain static fields when it has neither keys nor animation (so untouched clips render exactly as before).
export const visualState = (c, rel) => (hasMotion(c) ? motionAt(c, rel) : { x: c.x, y: c.y, scale: c.scale || 1, rot: c.rot || 0, opacity: c.opacity ?? 1 });

// New anim object with one slot changed ({} / null removes it); null when nothing is left.
export function setAnimSlot(anim, slot, spec) {
  const out = { ...(anim || {}) };
  if (!spec || spec.type === 'none') delete out[slot]; else out[slot] = spec;
  return Object.keys(out).length ? out : null;
}

// The anim of the two halves of a split at clip-local time: the left half keeps the entrance and loop, the right half the exit and loop.
export function splitAnim(anim) {
  if (!anim) return [null, null];
  const left = { ...anim }, right = { ...anim };
  delete left.out; delete right.in;
  return [Object.keys(left).length ? left : null, Object.keys(right).length ? right : null];
}
