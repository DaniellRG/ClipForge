// Pure helpers for Vincular metadata validation and timezone-aware scheduling.
export const YT_MAX_TITLE_CHARS = 100;
export const YT_MAX_DESCRIPTION_BYTES = 5000;

const encoder = new TextEncoder();

export function utf8ByteLength(text) {
  return encoder.encode(String(text || '')).length;
}

export function validatePublishDraft({ title = '', description = '', destinations = [] } = {}) {
  const errors = [];
  const trimmed = String(title).trim();
  const hasYouTube = destinations.some(dest => String(dest).startsWith('youtube:'));

  if (!trimmed) errors.push('El título es obligatorio.');
  else if (trimmed.length > YT_MAX_TITLE_CHARS) errors.push(`El título no puede superar los ${YT_MAX_TITLE_CHARS} caracteres.`);
  if (/[\r\n]/.test(String(title))) errors.push('El título debe ocupar una sola línea.');

  if (String(description).length > 5000) errors.push('La descripción no puede superar los 5000 caracteres.');
  if (hasYouTube) {
    if (utf8ByteLength(description) > YT_MAX_DESCRIPTION_BYTES) {
      errors.push(`La descripción de YouTube no puede superar los ${YT_MAX_DESCRIPTION_BYTES} bytes.`);
    }
    if (/[<>]/.test(trimmed) || /[<>]/.test(String(description))) {
      errors.push('En YouTube el título y la descripción no pueden contener < ni >.');
    }
  }
  return errors;
}

function zoneOffsetMs(utcMs, timeZone) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(utcMs));
  const map = {};
  for (const part of parts) {
    if (part.type !== 'literal') map[part.type] = Number(part.value);
  }
  const asUtc = Date.UTC(map.year, map.month - 1, map.day, map.hour, map.minute, map.second);
  return asUtc - utcMs;
}

export function zonedLocalToIso(localDateTime, timeZone) {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(String(localDateTime || '').trim());
  if (!match || !timeZone) return null;
  const [, y, m, d, hh, mm, ss = '0'] = match;
  const wallUtc = Date.UTC(Number(y), Number(m) - 1, Number(d), Number(hh), Number(mm), Number(ss));
  try {
    // Two passes stabilize across DST transitions.
    const first = wallUtc - zoneOffsetMs(wallUtc, timeZone);
    const second = wallUtc - zoneOffsetMs(first, timeZone);
    return new Date(second).toISOString();
  } catch {
    return null;
  }
}

export function formatJobDue(job) {
  if (!job || !job.due) return '';
  const date = new Date(job.due * 1000);
  const options = {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  };
  let formatted;
  try {
    formatted = date.toLocaleString(undefined, job.time_zone ? { ...options, timeZone: job.time_zone } : options);
  } catch {
    formatted = date.toLocaleString(undefined, options);
  }
  return `${formatted}${job.time_zone ? ` · ${job.time_zone}` : ''}`;
}

export function availableTimeZones(localZone) {
  const fallback = [localZone || 'UTC', 'UTC'];
  try {
    if (typeof Intl.supportedValuesOf === 'function') {
      const list = Intl.supportedValuesOf('timeZone');
      if (localZone && !list.includes(localZone)) list.unshift(localZone);
      return list;
    }
  } catch {
    // Older runtimes fall back cleanly.
  }
  return [...new Set(fallback)];
}
