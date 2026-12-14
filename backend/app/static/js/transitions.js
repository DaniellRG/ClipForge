// Pure transition math (no DOM, no store): which clips pair up, clamped duration and the
// per-type visual state at a given time. Mirrors _track_transitions in timeline_render.py.
export const TRANSITION_TYPES = ['fade', 'black', 'slide', 'wipe', 'zoom'];
export const TRANSITION_LABELS = { fade: 'Fundido', black: 'A negro', slide: 'Deslizar', wipe: 'Barrido', zoom: 'Zoom' };
export const TRANSITION_DEFAULT = 0.5, TRANSITION_MIN = 0.2, TRANSITION_MAX = 2;
export const ZOOM_FROM = 1.3;

const isVisual = c => c && (c.type === 'video' || c.type === 'image');
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

// The clip placed right before `clip` on its track when it ends where `clip` starts (within one frame).
export function previousClip(clips, clip, fps = 30) {
  if (!isVisual(clip)) return null;
  const tol = 1 / Math.max(1, fps) + 1e-3;
  const media = clips.filter(c => c.track === clip.track && isVisual(c)).sort((a, b) => a.start - b.start);
  const i = media.findIndex(c => c.id === clip.id);
  if (i < 1) return null;
  const prev = media[i - 1];
  return Math.abs(prev.start + prev.dur - clip.start) <= tol ? prev : null;
}

// Clamped duration for a requested one: 0.2-2 s, never more than half of either clip. Null when too short to be useful.
export function clampDuration(dur, prev, clip) {
  const d = typeof dur === 'number' && Number.isFinite(dur) ? dur : TRANSITION_DEFAULT;
  const out = Math.min(clamp(d, TRANSITION_MIN, TRANSITION_MAX), prev.dur / 2, clip.dur / 2);
  return out >= 0.05 ? out : null;
}

// The effective transition of `clip` ({type, dur, prev}) or null when it has none / it is not eligible.
export function transitionFor(clips, clip, fps = 30) {
  const spec = clip && clip.transIn;
  if (!spec || !TRANSITION_TYPES.includes(spec.type)) return null;
  const prev = previousClip(clips, clip, fps);
  if (!prev) return null;
  const dur = clampDuration(spec.dur, prev, clip);
  return dur == null ? null : { type: spec.type, dur, prev };
}

// The transition that leaves `clip` towards the next clip: { type, dur, next } or null.
export function outgoingFor(clips, clip, fps = 30) {
  if (!isVisual(clip)) return null;
  for (const n of clips) {
    if (n.track !== clip.track || n.id === clip.id) continue;
    const tr = transitionFor(clips, n, fps);
    if (tr && tr.prev.id === clip.id) return { type: tr.type, dur: tr.dur, next: n };
  }
  return null;
}

// Visual state of both clips `elapsed` seconds into a transition of `dur` seconds.
// incoming: opacity, dx (canvas widths still to travel), scale, reveal (fraction of the width shown, left to right).
// outgoing: opacity.
export function transitionState(type, dur, elapsed) {
  const p = clamp(dur > 0 ? elapsed / dur : 1, 0, 1);
  const inc = { opacity: 1, dx: 0, scale: 1, reveal: 1 }, out = { opacity: 1 };
  if (type === 'fade') inc.opacity = p;
  else if (type === 'black') { out.opacity = clamp(1 - 2 * p, 0, 1); inc.opacity = clamp(2 * p - 1, 0, 1); }
  else if (type === 'slide') inc.dx = 1 - p;
  else if (type === 'wipe') inc.reveal = p;
  else if (type === 'zoom') { inc.opacity = p; inc.scale = 1 + (ZOOM_FROM - 1) * (1 - p); }
  return { incoming: inc, outgoing: out };
}

// All effective transitions of a project in one pass (the editor preview calls this on every frame).
// incoming: clip id -> {type, dur, prev}; outgoing: clip id -> {type, dur, next}.
export function transitionMap(clips, fps = 30) {
  const incoming = new Map(), outgoing = new Map();
  const tracks = new Map();
  for (const c of clips) if (isVisual(c)) (tracks.get(c.track) || tracks.set(c.track, []).get(c.track)).push(c);
  const tol = 1 / Math.max(1, fps) + 1e-3;
  for (const list of tracks.values()) {
    list.sort((a, b) => a.start - b.start);
    for (let i = 1; i < list.length; i++) {
      const prev = list[i - 1], clip = list[i], spec = clip.transIn;
      if (!spec || !TRANSITION_TYPES.includes(spec.type) || Math.abs(prev.start + prev.dur - clip.start) > tol) continue;
      const dur = clampDuration(spec.dur, prev, clip);
      if (dur == null) continue;
      incoming.set(clip.id, { type: spec.type, dur, prev });
      outgoing.set(prev.id, { type: spec.type, dur, next: clip });
    }
  }
  return { incoming, outgoing };
}

// Clips of `clip`'s track that may take an incoming transition (have a valid previous clip).
export const eligibleClips = (clips, trackId, fps = 30) =>
  clips.filter(c => c.track === trackId && isVisual(c) && previousClip(clips, c, fps));
