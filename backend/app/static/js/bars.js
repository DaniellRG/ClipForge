// Shrinks a waveform to at most n bars, keeping the loudest value of each bucket.
export function downsampleMax(values, n) {
  if (!Array.isArray(values)) return [];
  if (values.length <= n) return values.slice();
  const out = [];
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * values.length / n), b = Math.floor((i + 1) * values.length / n);
    let m = -Infinity;
    for (let j = a; j < b; j++) m = Math.max(m, Number(values[j]) || 0);
    out.push(m);
  }
  return out;
}
