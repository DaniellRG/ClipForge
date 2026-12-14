// Pure text-animation math (no DOM/store). The ASS export in subs_ass.py mirrors these timings and curves:
// keep ENTRANCE, the ease-out exponent and the bounce stages in sync with it.
export const ENTRANCE = 0.4;       // seconds, every eased entrance except typewriter
export const EASE_POW = 0.4;       // ease-out: p ** 0.4 (same as the ASS \t accel exponent)
export const SLIDE_EM = 0.6;       // slide starts this many font sizes below its final position
export const ZOOM_FROM = 2;        // zoom starts at 2x
export const BLUR_EM = 0.12;       // blur radius at the start, in font sizes
export const BOUNCE = { from: 0.5, peak: 1.12, t1: 0.24, t2: ENTRANCE };
export const CHAR_STEP = 0.05;     // typewriter seconds per character
export const TYPE_CAP = 1.5;       // typewriter total cap (seconds), also limited to half the clip

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const easeOut = p => Math.pow(clamp(p, 0, 1), EASE_POW);

export const countChars = content => [...String(content || '')].filter(ch => ch !== '\n').length;

export function typewriterStep(n, dur) {
  if (n <= 0) return CHAR_STEP;
  return Math.min(CHAR_STEP, Math.min(TYPE_CAP, dur / 2) / n);
}

// First k characters of content, ignoring newlines in the count but keeping them in the output.
export function revealText(content, k) {
  let left = k, out = '';
  for (const ch of String(content || '')) {
    if (ch === '\n') { if (left > 0) out += ch; continue; }
    if (left <= 0) break;
    out += ch; left--;
  }
  return out;
}

// rel: seconds since the clip started; remaining: seconds until it ends.
// dy and blur are in font sizes (em); visibleChars is null unless the animation is typewriter.
export function textAnimState(anim, rel, remaining, content) {
  const s = { scale: 1, opacity: 1, dy: 0, blur: 0, visibleChars: null };
  rel = Math.max(0, rel);
  const p = rel / ENTRANCE, e = easeOut(p);
  if (anim === 'pop') s.scale = .7 + .3 * clamp(rel / .16, 0, 1);
  else if (anim === 'fade') s.opacity = clamp(Math.min(rel / .25, remaining / .25), 0, 1);
  else if (anim === 'bounce') {
    const { from, peak, t1, t2 } = BOUNCE;
    s.scale = rel < t1 ? from + (peak - from) * Math.pow(clamp(rel / t1, 0, 1), EASE_POW)
      : peak + (1 - peak) * Math.pow(clamp((rel - t1) / (t2 - t1), 0, 1), EASE_POW);
  } else if (anim === 'slide') { s.dy = SLIDE_EM * (1 - e); s.opacity = e; }
  else if (anim === 'zoom') { s.scale = 1 + (ZOOM_FROM - 1) * (1 - e); s.opacity = e; }
  else if (anim === 'blur') { s.blur = BLUR_EM * (1 - e); s.opacity = e; }
  else if (anim === 'typewriter') {
    const n = countChars(content), step = typewriterStep(n, rel + Math.max(0, remaining));
    s.visibleChars = n ? Math.min(n, Math.floor(rel / step) + 1) : 0;
  }
  return s;
}
