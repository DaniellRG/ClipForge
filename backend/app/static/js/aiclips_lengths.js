// Rows of the "Sugerencias con IA" lengths list turned into the /api/youtube/clips/ai request fields.
const COUNT_ERROR = 'Elegí entre 1 y 20 sugerencias.';
const DURATION_ERROR = 'La duración debe estar entre 5 segundos y 30 minutos.';

// rows: [{ count, duration, unit }] as typed. Returns { body } or { error }.
export function clipLengthsRequest(rows) {
  const lengths = [];
  let total = 0;
  for (const row of rows) {
    const count = Number(row.count);
    if (!Number.isInteger(count) || count < 1 || count > 20) return { error: COUNT_ERROR };
    const seconds = Number(row.duration) * (row.unit === 'minutes' ? 60 : 1);
    if (!Number.isFinite(seconds) || seconds < 5 || seconds > 1800) return { error: DURATION_ERROR };
    total += count;
    lengths.push({ count, seconds });
  }
  if (total > 20) return { error: COUNT_ERROR };
  return { body: lengths.length === 1 ? { count: lengths[0].count, duration: lengths[0].seconds } : { lengths } };
}
