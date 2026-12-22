// Pure clip math for the timeline context menu (trim, join, paste, freeze frame, detach audio).
// No DOM and no store access: every function takes plain clips and returns patches or new objects,
// so the menu applies them inside one change() and each action is a single undo step.

import { sliceKf, hasKf } from './keyframes.js';
import { rampOf, sliceRamp, clipOffset, clipSpan } from './speedramp.js';

const EDGE = .05;                                   // same margin splitClip uses
const HAS_SOURCE = c => c.type === 'video' || c.type === 'audio' || c.type === 'image';
const clone = o => JSON.parse(JSON.stringify(o));

// Volume envelope value at clip-local `time` (keys are [time, value] pairs).
export function volumeAt(keys, time, fallback = 1) {
  if (!keys || !keys.length) return fallback;
  const sorted = [...keys].sort((a, b) => a[0] - b[0]), right = sorted.findIndex(k => k[0] >= time);
  if (right < 0) return sorted[sorted.length - 1][1];
  if (right === 0) return sorted[0][1];
  const [ta, va] = sorted[right - 1], [tb, vb] = sorted[right];
  return va + (vb - va) * ((time - ta) / Math.max(.001, tb - ta));
}

// Motion fields of the window [a, b] of clip `c` (clip-local seconds, re-based to 0): the keyframes are sliced and keep the motion.
// A hard cut (split, cut range) also drops the entrance of the piece that starts at the cut and the exit of the one that ends there;
// a trim leaves the animation alone.
export function motionWindow(c, a, b, { cutStart = false, cutEnd = false } = {}) {
  const patch = {};
  if (c.kf) patch.kf = sliceKf(c.kf, a, b);
  if (c.anim) {
    const anim = { ...c.anim };
    if (cutStart) delete anim.in;
    if (cutEnd) delete anim.out;
    patch.anim = Object.keys(anim).length ? anim : null;
  }
  return patch;
}

export const insideClip = (c, t) => t > c.start + EDGE && t < c.start + c.dur - EDGE;
export const sourceTimeAt = (c, t) => c.in + clipOffset(c, t - c.start);

// Patch that removes the part of `c` before timeline time `t`, or null when it cannot be done.
export function trimLeft(c, t) {
  if (c.type === 'caption' || !insideClip(c, t)) return null;
  const d = t - c.start, patch = { start: t, dur: c.dur - d, fadeIn: 0 };
  const ramp = rampOf(c), win = ramp && sliceRamp(ramp, d, Infinity);
  if (HAS_SOURCE(c)) patch.in = win ? c.in + win.srcStart : sourceTimeAt(c, t);
  if (win) patch.ramp = win.ramp;
  if (c.volKeys && c.volKeys.length) {
    const keys = [...c.volKeys].sort((a, b) => a[0] - b[0]);
    patch.volKeys = [[0, volumeAt(keys, d, c.vol ?? 1)], ...keys.filter(k => k[0] > d).map(k => [k[0] - d, k[1]])];
  }
  if (c.kf) patch.kf = sliceKf(c.kf, d, c.dur);
  return patch;
}

// Patch that removes the part of `c` after timeline time `t`, or null.
export function trimRight(c, t) {
  if (c.type === 'caption' || !insideClip(c, t)) return null;
  const d = t - c.start, patch = { dur: d, fadeOut: 0 };
  const ramp = rampOf(c), win = ramp && sliceRamp(ramp, 0, d);
  if (win) patch.ramp = win.ramp;
  if (c.volKeys && c.volKeys.length) {
    const keys = [...c.volKeys].sort((a, b) => a[0] - b[0]);
    patch.volKeys = [...keys.filter(k => k[0] < d), [d, volumeAt(keys, d, c.vol ?? 1)]];
  }
  if (c.kf) patch.kf = sliceKf(c.kf, 0, d);
  return patch;
}

const LOOK = ['x', 'y', 'scale', 'rot', 'opacity', 'fit', 'crop', 'frame', 'fx', 'vfx', 'mute', 'anim', 'flipH', 'flipV', 'blend'];
const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

// Why `b` cannot be merged into `a` (Spanish, shown as the disabled reason), or null when it can.
export function joinBlocker(a, b, fps = 30) {
  if (!b) return 'No hay otro clip a continuación en esta pista.';
  if (a.type !== 'video' && a.type !== 'audio') return 'Solo se unen clips de video o audio.';
  if (a.type !== b.type || a.track !== b.track || a.asset !== b.asset) return 'El siguiente clip no es del mismo medio.';
  if (a.ramp || b.ramp) return 'Los clips tienen una rampa de velocidad.';
  if ((a.speed || 1) !== (b.speed || 1)) return 'Los clips tienen velocidades distintas.';
  const frame = 1 / (fps || 30);
  if (Math.abs(b.start - (a.start + a.dur)) > frame + 1e-6) return 'Los clips no son contiguos en la pista.';
  if (Math.abs(b.in - (a.in + a.dur * (a.speed || 1))) > frame * (a.speed || 1) + 1e-6) return 'El siguiente clip no continúa el mismo tramo del medio.';
  if (b.transIn) return 'El siguiente clip tiene una transición.';
  if (hasKf(a) || hasKf(b)) return 'Los clips tienen puntos clave de movimiento.';
  if (LOOK.some(k => !same(a[k], b[k])) || !same(a.keys, b.keys)) return 'Los clips tienen ajustes distintos.';
  if (!(a.volKeys && a.volKeys.length) && !(b.volKeys && b.volKeys.length) && (a.vol ?? 1) !== (b.vol ?? 1)) return 'Los clips tienen volúmenes distintos.';
  return null;
}
export const canJoin = (a, b, fps) => joinBlocker(a, b, fps) === null;

// Patch for `a` that absorbs `b` (the caller removes `b`), or null.
export function join(a, b, fps = 30) {
  if (joinBlocker(a, b, fps)) return null;
  const patch = { dur: b.start + b.dur - a.start, fadeOut: b.fadeOut || 0 };
  if ((a.volKeys && a.volKeys.length) || (b.volKeys && b.volKeys.length)) {
    const ka = a.volKeys && a.volKeys.length ? a.volKeys : [[0, a.vol ?? 1], [a.dur, a.vol ?? 1]];
    const kb = b.volKeys && b.volKeys.length ? b.volKeys : [[0, b.vol ?? 1], [b.dur, b.vol ?? 1]];
    patch.volKeys = [...ka.map(k => [...k]), ...kb.map(k => [k[0] + a.dur, k[1]])]
      .filter((k, i, all) => !(i > 0 && all[i - 1][0] === k[0] && all[i - 1][1] === k[1]));
  }
  return patch;
}

// Copy of `src` for pasting: new id, start and track; a transition belongs to its old neighbour so it is dropped.
export function pasteClip(src, { t, trackId, id }) {
  const c = clone(src);
  c.id = id; c.start = Math.max(0, t); c.track = trackId;
  delete c.transIn;
  return c;
}

// Freeze frame: a still of `hold` seconds is inserted at `t`; this lists what shifts right by `hold`.
export function freezePlan(clip, others, t, hold = 2) {
  if (!(hold > 0) || clip.type !== 'video' || !insideClip(clip, t)) return null;
  return { t, hold, sourceT: sourceTimeAt(clip, t), shiftIds: others.filter(o => o.id !== clip.id && o.start >= t - 1e-4).map(o => o.id) };
}

// Audio-only twin of a video clip (same asset, range, speed and volume) plus the patch that mutes the video's own audio.
export function detachAudioClip(v, { trackId, id }) {
  if (v.type !== 'video') return null;
  const audio = {
    id, track: trackId, type: 'audio', start: v.start, dur: v.dur, x: .5, y: .5, scale: 1, rot: 0, opacity: 1,
    asset: v.asset, in: v.in, speed: v.speed || 1, vol: v.vol ?? 1, fadeIn: v.fadeIn || 0, fadeOut: v.fadeOut || 0,
  };
  if (v.volKeys && v.volKeys.length) audio.volKeys = v.volKeys.map(k => [...k]);
  if (v.ramp) audio.ramp = clone(v.ramp);
  return { audio, videoPatch: { mute: true } };
}

// ---------- derived media (Reproducir al revés, Estabilizar) ----------
// A clip points at a derived copy of its source range: `in` restarts at 0 and c.derivedFrom remembers where it came from,
// { asset, in, span, kind: 'reverse' | 'stabilize', prev? } (`prev` is the earlier link when a copy was derived from a copy).
export const derivedKind = c => (c.derivedFrom && c.derivedFrom.kind) || null;

// Source-time keys (the reframe crop) live on the source's clock: move them onto the copy's clock, or back.
const mapKeys = (keys, f) => keys && keys.length ? keys.map(k => [f(k[0]), ...k.slice(1)]).sort((a, b) => a[0] - b[0]) : keys;

// Patch that repoints `c` at asset `assetId`, a copy of [r0, r1] of its current media.
export function derivePatch(c, assetId, kind, r0, r1) {
  const from = { asset: c.asset, in: r0, span: r1 - r0, kind };
  if (c.derivedFrom) from.prev = c.derivedFrom;
  const patch = { asset: assetId, in: 0, derivedFrom: from };
  if (c.keys && c.keys.length) patch.keys = mapKeys(c.keys, kind === 'reverse' ? t => r1 - t : t => t - r0);
  return patch;
}

// Patch that points `c` back at the media its copy came from (one undo step in the caller), or null when it is not a copy.
// A reversed copy plays its window mirrored, so the window [in, in + span] of the copy is [span0 - in - span, span0 - in] of the original.
export function restorePatch(c) {
  const d = c.derivedFrom;
  if (!d) return null;
  const reversed = d.kind === 'reverse';
  const patch = { asset: d.asset, in: reversed ? Math.max(d.in, d.in + d.span - c.in - clipSpan(c)) : d.in + c.in, derivedFrom: d.prev || null };
  if (c.keys && c.keys.length) patch.keys = mapKeys(c.keys, reversed ? t => d.in + d.span - t : t => t + d.in);
  return patch;
}
