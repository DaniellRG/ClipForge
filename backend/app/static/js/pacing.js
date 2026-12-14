// "Auto-ritmo": cut a clip every few seconds and alternate a punch-in zoom, optionally with a short zoomed hook first.
export const PACING_DEFAULTS = { every: 3, zoom: 1.15, hook: true };
const clampNum = (v, lo, hi, def) => { const n = Number(v); return Number.isFinite(n) && v !== null && v !== '' ? Math.min(hi, Math.max(lo, n)) : def; };
const round = x => Math.round(x * 1e6) / 1e6;

// Cut times (timeline seconds) and the scale of each resulting segment. A tail shorter than
// half the interval stays attached to the last segment; a clip with no cuts keeps its scale.
export function pacingPlan(clip, opts = {}) {
  const every = clampNum(opts.every, 1, 10, PACING_DEFAULTS.every);
  const zoom = clampNum(opts.zoom, 1.05, 1.5, PACING_DEFAULTS.zoom);
  const hook = opts.hook !== false;
  const base = clip.scale || 1, end = clip.start + clip.dur;
  const cuts = [], first = clip.start + (hook ? Math.min(1.5, every) : every);
  // The hook cut only needs 0.5 s after it; later cuts follow the half-interval tail rule.
  if (hook && first < end - .5 - 1e-9 && !(first < end - every / 2 - 1e-9)) cuts.push(round(first));
  else for (let t = first; t < end - every / 2 - 1e-9; t += every) cuts.push(round(t));
  if (!cuts.length) return { cuts, scales: [base] };
  const scales = Array.from({ length: cuts.length + 1 }, (_, i) => ((i % 2 === 1) !== hook ? base * zoom : base));
  return { cuts, scales };
}
