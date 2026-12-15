// Pure time helpers shared by the clip-from-link dialog (no DOM).

// Same clock the player shows: m:ss under an hour, h:mm:ss from one hour; seconds truncated.
export function formatClock(seconds) {
  const t = Math.max(0, Number(seconds) || 0);
  const total = Math.floor(t);
  const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
  const ss = String(s).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
}

// Parses "27:22", "1:38:29", "1:38:29.5", "95" or "95,5" into seconds; null when invalid.
export function parseClock(text) {
  if (typeof text !== 'string') return null;
  const parts = text.trim().replace(',', '.').split(':');
  if (parts.length > 3 || parts.some(p => p === '')) return null;
  const last = parts.length - 1;
  let total = 0;
  for (let i = 0; i <= last; i++) {
    const p = parts[i];
    const re = i === last ? /^\d+(\.\d+)?$/ : /^\d+$/;
    if (!re.test(p)) return null;
    const n = Number(p);
    if (i > 0 && n >= 60) return null;
    total = total * 60 + n;
  }
  return total;
}
