// Repeated-take detection over transcript segments. Pure: no DOM or store access.
import { silenceCuts } from './silence.js';

const WINDOW_S = 30, MIN_WORDS = 2, MIN_PREFIX = 3, PREFIX = .6, JACCARD = .7;

const words = text => String(text || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
  .replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);

function isRetakeOf(a, b) {
  if (a.length < MIN_WORDS) return false;
  let p = 0;
  while (p < a.length && p < b.length && a[p] === b[p]) p++;
  // A shared opening counts when it is the whole earlier phrase (a false start such as "hola soy")
  // or at least 3 words; two common words ("vamos a…", "y luego…") open too many different sentences.
  if (p === a.length || (p >= MIN_PREFIX && p / a.length >= PREFIX)) return true;
  const A = new Set(a), B = new Set(b);
  const inter = [...A].filter(w => B.has(w)).length;
  return inter / (A.size + B.size - inter) >= JACCARD;
}

// Segments [{start_ms, end_ms, text}] → discarded takes [{start, end, text, keptText}] in media seconds.
// A segment is discarded when a later one (starting within 30 s of its end) repeats it, so the last
// take of each phrase is kept. The cut runs to the start of the next segment to drop the pause too.
export function findRetakes(segments) {
  const segs = segments.map(s => ({ start: s.start_ms / 1000, end: s.end_ms / 1000, text: s.text, w: words(s.text) }))
    .sort((x, y) => x.start - y.start);
  const out = [];
  segs.forEach((s, i) => {
    const later = segs.slice(i + 1).filter(n => n.start - s.end <= WINDOW_S).find(n => isRetakeOf(s.w, n.w));
    // Cut to the next segment (drops the pause) but never short of this take's end, nor into the kept take.
    const next = i + 1 < segs.length ? segs[i + 1].start : s.end;
    if (later) out.push({ start: s.start, end: Math.min(Math.max(next, s.end), later.start), text: s.text, keptText: later.text });
  });
  return out;
}

// Timeline ranges [[a, b], ...] of the takes that fall inside `clip` (same mapping as silences, no padding).
export const takeCuts = (clip, takes) => silenceCuts(clip, takes.map(t => [t.start, t.end]), { pad: 0, minLen: .1 });
