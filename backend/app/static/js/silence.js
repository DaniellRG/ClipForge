// Pure helpers for "Quitar silencios": no DOM or store access, so they can be unit-tested.

// Maps media-time silences [[start, end], ...] to the timeline ranges [[a, b], ...] they occupy
// in `clip`, keeping only the part the clip actually uses, shrunk by `pad` seconds on each side
// so speech edges are not clipped. Ranges shorter than `minLen` after padding are dropped.
export function silenceCuts(clip, silences, { pad = 0.12, minLen = 0.15 } = {}) {
  const sp = clip.speed || 1, lo = clip.in || 0, hi = lo + clip.dur * sp, out = [];
  for (const [s, e] of silences) {
    const a = Math.max(s, lo) + pad, b = Math.min(e, hi) - pad;
    if (b - a > minLen) out.push([clip.start + (a - lo) / sp, clip.start + (b - lo) / sp]);
  }
  return out.sort((x, y) => x[0] - y[0]);
}

export const totalCut = cuts => cuts.reduce((s, [a, b]) => s + b - a, 0);
