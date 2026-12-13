// Pure helper for scene detection: no DOM or store access, so it can be unit-tested.

// Sorts the cut times and drops any cut closer than `minGap` seconds to the previous kept cut
// (or to the start of the media), so a flicker does not produce a burst of tiny clips.
export function spaceCuts(times, minGap) {
  const out = [];
  let prev = 0;
  for (const t of [...times].sort((a, b) => a - b)) {
    if (out.length && t === out[out.length - 1]) continue;
    if (t - prev < minGap) continue;
    out.push(t); prev = t;
  }
  return out;
}
