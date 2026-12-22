// Pure transition math (no DOM, no store): which clips pair up, clamped duration and the
// per-type visual state at a given time. Mirrors _track_transitions in timeline_render.py.
export const TRANSITION_CATEGORIES = [['basic', 'Básico'], ['slide', 'Deslizar'], ['light', 'Luz'], ['camera', 'Cámara'], ['blur', 'Desenfocar'], ['glitch', 'Falla'], ['distort', 'Distorsión'], ['mask', 'Máscara']];
const T = (id, label, cat) => ({ id, label, cat });
// The first five keep their historical order; the renderer (TRANSITION_TYPES in timeline_render.py) has the same ids.
export const TRANSITIONS = [
  T('fade', 'Fundido', 'basic'), T('black', 'A negro', 'basic'), T('slide', 'Deslizar', 'slide'), T('wipe', 'Barrido', 'mask'), T('zoom', 'Zoom', 'camera'),
  T('slideright', 'Deslizar a la derecha', 'slide'), T('slideup', 'Subir', 'slide'), T('slidedown', 'Bajar', 'slide'), T('push', 'Empujar', 'slide'),
  T('flash', 'Destello blanco', 'light'), T('zoomout', 'Alejar', 'camera'), T('twirl', 'Giro', 'camera'), T('blur', 'Desenfoque', 'blur'),
  T('glitch', 'Interferencia', 'glitch'), T('pixelize', 'Pixelado', 'distort'),
  T('wipev', 'Cortina', 'mask'), T('wipel', 'Barrido inverso', 'mask'), T('wipediag', 'Diagonal', 'mask'), T('iris', 'Círculo', 'mask'),
];
export const TRANSITION_TYPES = TRANSITIONS.map(t => t.id);
export const TRANSITION_LABELS = Object.fromEntries(TRANSITIONS.map(t => [t.id, t.label]));
export const TRANSITION_DEFAULT = 0.5, TRANSITION_MIN = 0.2, TRANSITION_MAX = 2;
export const ZOOM_FROM = 1.3, ZOOM_OUT_FROM = .7;
const BLUR_STEPS = [.008, .02, .04], PIXEL_STEPS = [.012, .03, .07];   // fractions of the canvas height / width, as in _transition_*_filters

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
// incoming: opacity, dx/dy (canvas widths/heights still to travel), scale, reveal (fraction of the width shown, left to right),
//   rot (degrees still to turn), blur (fraction of the canvas height), pixel (block size as a fraction of the width), white (0-1 towards white),
//   glitch (colour-split burst on) and clip (mask shape, see clipCss) or null.
// outgoing: opacity, dx, dy, blur, pixel, white, glitch.
export function transitionState(type, dur, elapsed) {
  const p = clamp(dur > 0 ? elapsed / dur : 1, 0, 1);
  const inc = { opacity: 1, dx: 0, dy: 0, scale: 1, reveal: 1, rot: 0, blur: 0, pixel: 0, white: 0, glitch: false, clip: null };
  const out = { opacity: 1, dx: 0, dy: 0, blur: 0, pixel: 0, white: 0, glitch: false };
  const step = (n, q) => Math.min(n - 1, Math.floor(q * n));
  if (type === 'fade') inc.opacity = p;
  else if (type === 'black') { out.opacity = clamp(1 - 2 * p, 0, 1); inc.opacity = clamp(2 * p - 1, 0, 1); }
  else if (type === 'slide') inc.dx = 1 - p;
  else if (type === 'wipe') inc.reveal = p;
  else if (type === 'zoom') { inc.opacity = p; inc.scale = 1 + (ZOOM_FROM - 1) * (1 - p); }
  else if (type === 'slideright') inc.dx = -(1 - p);
  else if (type === 'slideup') inc.dy = 1 - p;
  else if (type === 'slidedown') inc.dy = -(1 - p);
  else if (type === 'push') { inc.dx = 1 - p; out.dx = -p; }
  else if (type === 'flash') { out.white = clamp(2 * p, 0, 1); inc.opacity = p >= .5 ? 1 : 0; inc.white = clamp(2 - 2 * p, 0, 1); }
  else if (type === 'zoomout') { inc.opacity = p; inc.scale = ZOOM_OUT_FROM + (1 - ZOOM_OUT_FROM) * p; }
  else if (type === 'twirl') { inc.opacity = p; inc.rot = 90 * (1 - p); }
  else if (type === 'blur') { inc.opacity = p; out.blur = BLUR_STEPS[step(3, p)]; inc.blur = BLUR_STEPS[2 - step(3, p)]; }
  else if (type === 'pixelize') {
    out.pixel = PIXEL_STEPS[step(3, Math.min(p, .5) * 2)];
    inc.opacity = p >= .5 ? 1 : 0; inc.pixel = p >= .5 ? PIXEL_STEPS[2 - step(3, (p - .5) * 2)] : 0;
  }
  else if (type === 'glitch') { out.glitch = p < .5; inc.opacity = p >= .5 ? 1 : 0; inc.glitch = p >= .5; }
  else if (type === 'wipev') inc.clip = { kind: 'inset', t: 0, r: 0, b: (1 - p) * 100, l: 0 };
  else if (type === 'wipel') inc.clip = { kind: 'inset', t: 0, r: 0, b: 0, l: (1 - p) * 100 };
  else if (type === 'iris') inc.clip = { kind: 'circle', r: p * Math.SQRT1_2 * 100 };
  else if (type === 'wipediag') {
    const s = 2 * p, pts = s <= 1 ? [[0, 0], [s * 100, 0], [0, s * 100]] : [[0, 0], [100, 0], [100, (s - 1) * 100], [(s - 1) * 100, 100], [0, 100]];
    inc.clip = { kind: 'polygon', points: pts };
  }
  return { incoming: inc, outgoing: out };
}

// CSS clip-path for a mask shape of transitionState ('none' without one).
export function clipCss(c) {
  if (!c) return 'none';
  const f = v => +v.toFixed(2) + '%';
  if (c.kind === 'inset') return `inset(${f(c.t)} ${f(c.r)} ${f(c.b)} ${f(c.l)})`;
  if (c.kind === 'circle') return `circle(${f(c.r)} at 50% 50%)`;
  return `polygon(${c.points.map(([x, y]) => `${f(x)} ${f(y)}`).join(',')})`;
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
