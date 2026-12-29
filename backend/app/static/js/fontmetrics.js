// libass sizes text so that a font's ascent + descent equals \fs, while CSS font-size is the em.
// The preview divides by this ratio so captions and texts look as big as in the exported video.

const cache = new Map();
let ctx = null;

// (ascent + descent) / em of a font, e.g. ~1.12 for Arial and ~1.41 for Arial Black.
export function lineRatio(font, weight = 700) {
  const spec = `${weight} 100px "${font}", Arial, sans-serif`;
  if (cache.has(spec)) return cache.get(spec);
  ctx = ctx || document.createElement('canvas').getContext('2d');
  ctx.font = spec;
  const m = ctx.measureText('Hg');
  const r = (m.fontBoundingBoxAscent + m.fontBoundingBoxDescent) / 100;
  const ok = Number.isFinite(r) && r > .5 && r < 3;
  // A pack font still loading measures as the fallback: only keep the answer once the font is there.
  if (ok && (!document.fonts || document.fonts.check(spec))) cache.set(spec, r);
  return ok ? r : 1.15;
}

// CSS font-size (px) that draws text the size libass draws \fs = fs.
export const cssFontSize = (fs, ratio) => fs / ratio;
