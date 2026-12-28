// Friendly dates for lists. The database stores UTC as "YYYY-MM-DD HH:MM:SS".

export function parseUtc(t) {
  const d = new Date(String(t || '').replace(' ', 'T') + (/[zZ]|[+-]\d\d:?\d\d$/.test(String(t)) ? '' : 'Z'));
  return isNaN(d) ? null : d;
}

const startOfDay = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
const daysBetween = (d, now) => Math.round((startOfDay(now) - startOfDay(d)) / 86400000);

export const clockTime = d => d.toLocaleTimeString('es', { hour: '2-digit', minute: '2-digit' });

// "hace un momento", "hace 5 min", "hace 3 h", "ayer, 16:40", "27 dic 2026".
export function ago(t, now = new Date()) {
  const d = parseUtc(t);
  if (!d) return String(t || '');
  const min = Math.floor((now - d) / 60000);
  if (min < 1) return 'hace un momento';
  if (min < 60) return `hace ${min} min`;
  const days = daysBetween(d, now);
  if (days === 0) return `hace ${Math.floor(min / 60)} h`;
  if (days === 1) return `ayer, ${clockTime(d)}`;
  return d.toLocaleDateString('es', { day: 'numeric', month: 'short', year: 'numeric' });
}

// Group heading for a list sorted by date: "Hoy", "Ayer" or "sábado, 27 de diciembre".
export function dayLabel(t, now = new Date()) {
  const d = parseUtc(t);
  if (!d) return '';
  const days = daysBetween(d, now);
  if (days === 0) return 'Hoy';
  if (days === 1) return 'Ayer';
  const opts = { weekday: 'long', day: 'numeric', month: 'long' };
  if (d.getFullYear() !== now.getFullYear()) opts.year = 'numeric';
  const s = d.toLocaleDateString('es', opts);
  return s.charAt(0).toUpperCase() + s.slice(1);
}
