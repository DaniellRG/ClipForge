// Pure subtitle helpers (no DOM, no store): script splitting, reading times, SRT/VTT parsing,
// one-click position/size tables and the sample style of a preset.

const EPS = 1e-4;
const round3 = n => Math.round(n * 1000) / 1000;

// ---------- script ----------
export const maxChars = vertical => (vertical ? 42 : 60);

// Greedy word packing: every piece is at most `max` characters, except a single word longer than that.
function cutWords(phrase, max) {
  const out = [];
  let cur = '';
  for (const w of phrase.split(/\s+/).filter(Boolean)) {
    if (!cur) cur = w;
    else if (cur.length + 1 + w.length <= max) cur += ' ' + w;
    else { out.push(cur); cur = w; }
  }
  if (cur) out.push(cur);
  return out;
}

// Line breaks and sentence punctuation (. ! ? …) end a phrase; "3.5" does not (the dot is not followed by a space).
export function splitPhrases(text, max) {
  const out = [];
  for (const line of String(text || '').split(/\r\n|\r|\n/)) {
    for (const part of line.split(/(?<=[.!?…])\s+/)) {
      const phrase = part.trim();
      if (phrase) out.push(...cutWords(phrase, max));
    }
  }
  return out;
}

export const readingSeconds = text => round3(Math.min(6, Math.max(1.2, String(text).length / 15)));

// Words of `text` spread evenly over `dur` seconds, as [word, t0, t1] relative to the clip start.
export function evenWords(text, dur) {
  const words = String(text || '').trim().split(/\s+/).filter(Boolean);
  return words.map((w, i) => [w, round3(i * dur / words.length), round3((i + 1) * dur / words.length)]);
}

export function layoutPhrases(phrases, start) {
  let t = start;
  return phrases.map(text => { const dur = readingSeconds(text), item = { start: round3(t), dur, text }; t += dur; return item; });
}

export const overlapsAny = (items, clips) => items.some(it => clips.some(c => it.start < c.start + c.dur - EPS && it.start + it.dur > c.start + EPS));

// ---------- SRT / WebVTT ----------
function stamp(token) {
  const m = /^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})$/.exec(token || '');
  if (!m) return null;
  const [, h = '0', mi, s, f] = m;
  if (+mi > 59 || +s > 59) return null;
  return +h * 3600 + +mi * 60 + +s + +('0.' + f);
}

// Cues sorted by start. Malformed cues (bad times, end <= start, no text) are ignored.
export function parseCues(text) {
  const src = String(text || '').replace(/^﻿/, '').replace(/\r\n?/g, '\n');
  const cues = [];
  for (const block of src.split(/\n\s*\n/)) {
    const lines = block.split('\n');
    const i = lines.findIndex(l => l.includes('-->'));
    if (i < 0) continue;
    const m = /^\s*(\S+)\s*-->\s*(\S+)/.exec(lines[i]);
    if (!m) continue;
    const start = stamp(m[1]), end = stamp(m[2]);
    if (start == null || end == null || end <= start) continue;
    const body = lines.slice(i + 1).join(' ').replace(/<[^>]*>/g, '').replace(/\{[^}]*\}/g, '').replace(/\s+/g, ' ').trim();
    if (body) cues.push({ start: round3(start), end: round3(end), text: body });
  }
  return cues.sort((a, b) => a.start - b.start);
}

// ---------- position and size ----------
export const POSITIONS = [['bottom', 'Abajo'], ['middle', 'Centro'], ['top', 'Arriba']];
export const SIZE_NAMES = [['small', 'Pequeño'], ['medium', 'Mediano'], ['large', 'Grande']];
const POS_Y = { bottom: [.74, .85], middle: [.5, .5], top: [.18, .18] };   // [vertical, horizontal]
const SIZES = { small: [.035, .045], medium: [.045, .06], large: [.06, .075] };

export const posY = (pos, vertical) => (POS_Y[pos] || POS_Y.bottom)[vertical ? 0 : 1];
export const sizeValue = (name, vertical) => (SIZES[name] || SIZES.medium)[vertical ? 0 : 1];

// Name of the size preset equal to `size` (undefined means the default, medium); null when it matches none.
export function activeSize(size, vertical) {
  if (size == null) return 'medium';
  return Object.keys(SIZES).find(k => Math.abs(sizeValue(k, vertical) - size) < 5e-4) || null;
}

// Active position from the y of every caption clip; with no captions it is the stored choice (default bottom).
export function activePos(ys, vertical, stored) {
  if (!ys.length) return POS_Y[stored] ? stored : 'bottom';
  return Object.keys(POS_Y).find(k => ys.every(y => Math.abs(posY(k, vertical) - y) < .005)) || null;
}

// ---------- preset sample ----------
// Inline CSS (camelCase keys) that previews a caption preset on the letters "Aa".
export function sampleStyle(p) {
  const ow = p.ow || 0;
  return {
    fontFamily: `"${p.font || 'Arial'}",Arial`, color: p.base || '#ffffff', fontWeight: 800,
    textTransform: p.upper ? 'uppercase' : 'none',
    WebkitTextStroke: ow ? `${Math.min(2, ow * 18)}px ${p.out || '#000000'}` : '0',
    paintOrder: 'stroke fill',
    background: p.box ? 'rgba(0,0,0,.72)' : 'transparent', padding: p.box ? '1px 6px' : '0',
    textShadow: p.shadow ? `0 1px 3px ${p.out || '#000000'}` : 'none',
  };
}
