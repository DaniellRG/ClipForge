// Emojis over captions (preview side). Mirrors backend/app/emojis.py; both read /emoji/emoji.json and
// tests/snapshots/emoji_vectors.json pins that they pick the same emoji. Pure functions, no DOM.

export const SIZE_EM = 1.6;     // emoji height in caption font sizes (emojis.SIZE_EM)
export const GAP_EM = 0.1;      // space between the emoji and the top of the caption text (emojis.GAP_EM)
const MIN_GAP_S = 2.0, PREFIX_LEN = 5;

const norm = w => w.toLowerCase().normalize('NFD').replace(/\p{Mn}/gu, '');

// emoji.json -> [[code, [normalised words]]]
export const prepareMap = data => (data && data.emoji || []).map(([code, words]) => [code, words.map(norm)]);

export function pickEmoji(text, map) {
  const toks = (String(text || '').match(/[\p{L}]+/gu) || []).map(norm);
  if (!toks.length) return null;
  for (const [code, words] of map) {
    for (const w of words) if (toks.some(t => t === w || (w.length >= PREFIX_LEN && t.startsWith(w)))) return code;
  }
  return null;
}

// Map(captionClipId -> code) for the captions that get an emoji. `visible(trackId)` says whether a track is shown.
export function planEmojis(clips, captionStyle, map, visible) {
  const out = new Map();
  let last = null;
  const caps = clips.filter(c => c.type === 'caption').sort((a, b) => a.start - b.start);
  for (const c of caps) {
    const st = { ...(captionStyle || {}), ...(c.style || {}) };
    if (!st.emoji || !visible(c.track) || !(c.dur > 0)) continue;
    if (last !== null && c.start - last < MIN_GAP_S) continue;
    const code = pickEmoji(((c.caption && c.caption.words) || []).map(w => w[0]).join(' '), map);
    if (!code) continue;
    out.set(c.id, code);
    last = c.start;
  }
  return out;
}

// The word list, fetched once in the app.
let loaded = null;
export function emojiMap() {
  if (!loaded) loaded = fetch('/emoji/emoji.json').then(r => r.json()).then(prepareMap).catch(() => []);
  return loaded;
}
