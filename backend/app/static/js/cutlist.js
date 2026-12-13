// Cut list export/import (CSV and CMX3600 EDL). Pure functions: no DOM or store access.
// Imported names are only compared with library media names; they are never used as paths.

export const MAX_BYTES = 1_000_000, MAX_CUTS = 2000, MAX_SECONDS = 24 * 3600;
const MEDIA = ['video', 'audio', 'image'];
const r3 = x => Math.round(x * 1000) / 1000;

class CutListError extends Error {}
const fail = msg => { throw new CutListError(msg); };

// Media clips in timeline order (start, then track order), with their asset.
function mediaClips(project, assets) {
  const order = new Map(project.tracks.map((t, i) => [t.id, i]));
  const byId = new Map(assets.map(a => [a.id, a]));
  return project.clips
    .filter(c => MEDIA.includes(c.type) && byId.has(c.asset))
    .sort((a, b) => a.start - b.start || (order.get(a.track) ?? 0) - (order.get(b.track) ?? 0))
    .map(c => ({ c, asset: byId.get(c.asset), track: project.tracks.find(t => t.id === c.track) }));
}

// ---------- CSV ----------
const FORMULA = /^[=+\-@\t\r]/;
function csvCell(v) {
  let s = String(v ?? '');
  if (FORMULA.test(s)) s = "'" + s;          // a spreadsheet must not run an imported name as a formula
  return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

export function toCSV(project, assets) {
  const rows = [['track', 'kind', 'source', 'in', 'out', 'start', 'speed']];
  for (const { c, asset, track } of mediaClips(project, assets)) {
    const sp = c.speed || 1, inS = c.in || 0;
    rows.push([track ? track.name : '', c.type, asset.name, r3(inS), r3(inS + c.dur * sp), r3(c.start), sp]);
  }
  return rows.map(r => r.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

function splitCSV(text, sep) {
  const rows = [];
  let row = [], cell = '', quoted = false, line = 1, rowLine = 1;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else { if (ch === '\n') line++; cell += ch; }
    } else if (ch === '"' && cell === '') quoted = true;
    else if (ch === sep) { row.push(cell); cell = ''; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(cell); rows.push({ cells: row, line: rowLine }); row = []; cell = ''; line++; rowLine = line;
    } else cell += ch;
  }
  if (cell !== '' || row.length) { row.push(cell); rows.push({ cells: row, line: rowLine }); }
  return rows.filter(r => r.cells.some(x => x.trim() !== ''));
}

function parseCSV(text) {
  const first = text.split(/\r?\n/, 1)[0];
  const sep = first.includes(';') && !first.includes(',') ? ';' : ',';
  const [head, ...body] = splitCSV(text, sep);
  const cols = head.cells.map(x => x.trim().toLowerCase());
  const at = k => cols.indexOf(k);
  if (['source', 'in', 'out', 'start'].some(k => at(k) < 0)) fail('El CSV necesita las columnas source, in, out y start.');
  const num = s => {
    const t = String(s ?? '').trim();
    return /^\d+([.,]\d+)?$/.test(t) && (sep === ';' || !t.includes(',')) ? Number(t.replace(',', '.')) : NaN;
  };
  return body.map(({ cells, line }) => {
    const get = k => (at(k) >= 0 ? (cells[at(k)] ?? '').trim() : '');
    let source = get('source');
    if (/^'[=+\-@\t\r]/.test(source)) source = source.slice(1);   // undo the export's formula guard
    const kind = (get('kind') || 'video').toLowerCase();
    const speedText = get('speed');
    return check({ track: get('track') || null, kind, source, in: num(get('in')), out: num(get('out')), start: num(get('start')),
      speed: speedText === '' ? 1 : num(speedText) }, line);
  });
}

// ---------- EDL (CMX3600) ----------
export function timecode(seconds, fps) {
  const f = Math.round(seconds * fps), pad = n => String(n).padStart(2, '0');
  return [Math.floor(f / (fps * 3600)), Math.floor(f / (fps * 60)) % 60, Math.floor(f / fps) % 60, f % fps].map(pad).join(':');
}

export function toEDL(project, assets) {
  const fps = Math.max(1, Math.round(project.fps || 30));
  const out = [`TITLE: ${String(project.name || 'Proyecto').replace(/[\r\n]+/g, ' ')}`, 'FCM: NON-DROP FRAME'];
  mediaClips(project, assets).forEach(({ c, asset }, i) => {
    const inS = c.in || 0;   // EDL carries no speed: the source span equals the record span
    out.push('', `${String(i + 1).padStart(3, '0')}  ${'AX'.padEnd(9)}${(c.type === 'audio' ? 'A' : 'V').padEnd(6)}${'C'.padEnd(9)}` +
      [inS, inS + c.dur, c.start, c.start + c.dur].map(t => timecode(t, fps)).join(' '),
      `* FROM CLIP NAME: ${String(asset.name).replace(/[\r\n]+/g, ' ')}`);
  });
  return out.join('\r\n') + '\r\n';
}

const TC = '(\\d{2}):(\\d{2}):(\\d{2})[:;.](\\d{2})';
const EVENT = new RegExp(`^\\s*(\\d{1,4})\\s+(\\S+)\\s+(V|A\\d*|AA|B)\\s+C\\s+${TC}\\s+${TC}\\s+${TC}\\s+${TC}\\s*$`, 'i');

function parseEDL(text, fps) {
  const lines = text.split(/\r?\n/), rows = [];
  const tc = (m, k) => ((+m[k] * 60 + +m[k + 1]) * 60 + +m[k + 2]) + +m[k + 3] / fps;
  lines.forEach((ln, i) => {
    const m = ln.match(EVENT);
    if (m && [7, 11, 15, 19].some(k => +m[k] >= fps)) fail(`Línea ${i + 1}: el timecode tiene un cuadro fuera de rango para ${fps} fps.`);
    if (m) {
      const kind = m[3].toUpperCase().startsWith('A') ? 'audio' : 'video';
      rows.push({ track: null, kind, source: m[2], in: tc(m, 4), out: tc(m, 8), recIn: tc(m, 12), speed: 1, line: i + 1 });
    } else {
      const name = ln.match(/^\s*\*\s*FROM CLIP NAME:\s*(.+?)\s*$/i);
      if (name && rows.length) rows[rows.length - 1].source = name[1];
    }
  });
  const base = Math.min(...rows.map(r => r.recIn));
  return rows.map(({ recIn, line, ...r }) => check({ ...r, in: r3(r.in), out: r3(r.out), start: r3(recIn - base) }, line));
}

// ---------- shared ----------
function check(r, line) {
  const bad = msg => fail(`Línea ${line}: ${msg}`);
  if (!r.source) bad('falta el nombre del medio.');
  if (!MEDIA.includes(r.kind)) bad('el tipo debe ser video, audio o image.');
  if (![r.in, r.out, r.start].every(x => Number.isFinite(x) && x >= 0)) bad('los tiempos deben ser números de 0 o más.');
  if ([r.in, r.out, r.start].some(x => x > MAX_SECONDS)) bad('los tiempos no pueden superar 24 horas.');
  if (!(r.out > r.in)) bad('la salida debe ser mayor que la entrada.');
  if (!(Number.isFinite(r.speed) && r.speed >= .1 && r.speed <= 16)) bad('la velocidad debe estar entre 0,1 y 16.');
  return r;
}

// Parses a CSV or EDL cut list. Throws an Error with a user-facing Spanish message on any problem.
export function parseCutList(text, filename = '', fps = 30) {
  if (text.length > MAX_BYTES) fail('El archivo es demasiado grande (máximo 1 MB).');
  text = text.replace(/^﻿/, '');
  const firstLine = text.split(/\r?\n/).find(l => l.trim()) || '';
  // Decided by the extension or the first line only, so a CSV cell starting with "TITLE:" stays a CSV.
  const isEDL = /\.edl$/i.test(filename) || /^\s*TITLE:/i.test(firstLine) || EVENT.test(firstLine);
  if (!isEDL && !/[,;]/.test(firstLine)) fail('No reconozco el formato. Usá un CSV o una EDL CMX3600.');
  const rows = isEDL ? parseEDL(text, Math.max(1, Math.round(fps))) : parseCSV(text);
  if (!rows.length) fail('La lista no tiene cortes.');
  if (rows.length > MAX_CUTS) fail(`La lista tiene más de ${MAX_CUTS} cortes.`);
  return rows;
}

// Pairs each cut with a library asset: exact name first, then ignoring case. Unmatched names are listed once.
export function matchAssets(rows, assets) {
  const exact = new Map(), loose = new Map();
  for (const a of assets) { if (!exact.has(a.name)) exact.set(a.name, a); const k = String(a.name).toLowerCase(); if (!loose.has(k)) loose.set(k, a); }
  const placed = [], missing = [];
  for (const row of rows) {
    const asset = exact.get(row.source) || loose.get(row.source.toLowerCase());
    if (asset) placed.push({ row, asset });
    else if (!missing.includes(row.source)) missing.push(row.source);
  }
  return { placed, missing };
}
