// Pure audio math and catalogs for the Audio tab (no DOM). The export validates the same fields in timeline_render.audio_options.

export const MAX_VOL = 2;                       // +6 dB: the export clamps keyframes at 2.0 and the timeline line is drawn up to 2.0
export const MIN_DB = -60;                      // below this the slider snaps to silence
export const MARKS = [-24, -12, -6, 0, 6];
// Slider position (0..1) for each dB anchor; positions between anchors are linear in dB. 0 is silence (−∞).
const ANCHORS = [[-60, .04], [-24, .30], [-12, .52], [-6, .70], [0, .86], [6, 1]];

export const dbToLinear = db => (db === -Infinity || db == null || Number.isNaN(db)) ? 0 : Math.pow(10, db / 20);
export const linearToDb = v => (!(v > 0) ? -Infinity : 20 * Math.log10(v));

export function sliderToDb(p) {
  p = Math.min(1, Math.max(0, p));
  if (p < ANCHORS[0][1] / 2) return -Infinity;
  if (p <= ANCHORS[0][1]) return MIN_DB;
  for (let i = 1; i < ANCHORS.length; i++) {
    const [d0, p0] = ANCHORS[i - 1], [d1, p1] = ANCHORS[i];
    if (p <= p1) return d0 + (d1 - d0) * (p - p0) / (p1 - p0);
  }
  return ANCHORS.at(-1)[0];
}
export function dbToSlider(db) {
  if (!(db > -Infinity)) return 0;
  if (db <= MIN_DB) return ANCHORS[0][1];
  for (let i = 1; i < ANCHORS.length; i++) {
    const [d0, p0] = ANCHORS[i - 1], [d1, p1] = ANCHORS[i];
    if (db <= d1) return p0 + (p1 - p0) * (db - d0) / (d1 - d0);
  }
  return 1;
}
export const volToSlider = vol => dbToSlider(linearToDb(vol));
export const sliderToVol = p => Math.min(MAX_VOL, dbToLinear(sliderToDb(p)));

export function formatDb(vol) {
  const db = linearToDb(vol);
  if (db === -Infinity || db < MIN_DB) return '−∞';
  const r = Math.round(db * 10) / 10;
  return (r > 0 ? '+' : r < 0 ? '−' : '') + Math.abs(r).toFixed(1);
}
// Text typed by the user ("-6", "−6 dB", "+3,5", "-inf") to a linear volume, or null when it is not a level.
export function parseDb(text) {
  const s = String(text ?? '').trim().toLowerCase().replace('−', '-').replace(',', '.').replace(/\s*db$/, '');
  if (/^[-+]?\s*(inf|infinito|∞)$/.test(s) || s === '-∞') return 0;
  if (!/^[-+]?\d+(\.\d+)?$/.test(s)) return null;
  return Math.min(MAX_VOL, dbToLinear(parseFloat(s)));
}

// Gain curve of the clip's fades, as [time, gain] points (linear, like FFmpeg afade); used by the small curve preview.
export function fadeCurve(clipDur, fadeIn = 0, fadeOut = 0, steps = 24) {
  const dur = Math.max(0.001, +clipDur || 0), fi = Math.min(Math.max(0, +fadeIn || 0), dur), fo = Math.min(Math.max(0, +fadeOut || 0), dur);
  const gain = t => Math.min(fi > 0 ? t / fi : 1, fo > 0 ? (dur - t) / fo : 1, 1);
  const pts = [];
  for (let i = 0; i <= steps; i++) { const t = dur * i / steps; pts.push([t, Math.max(0, gain(t))]); }
  return pts;
}

export const TREATMENTS = [
  ['normalize', 'Normalizar sonoridad'], ['denoise', 'Reducir ruido'], ['voice', 'Mejorar voz'],
];
// [id, label, usesAmount]
export const EFFECTS = [
  ['none', 'Ninguno', false], ['echo', 'Eco', true], ['reverb', 'Reverberación', true], ['phone', 'Teléfono', false],
  ['radio', 'Radio', true], ['deep', 'Voz grave', true], ['high', 'Voz aguda', true], ['robot', 'Robot', false],
];
export const EFFECT_IDS = EFFECTS.map(e => e[0]);
export const AMOUNT_DEFAULT = 0.5;
export const effectUsesAmount = id => !!(EFFECTS.find(e => e[0] === id) || [])[2];

// Same rules as the server: only real booleans, known effects and finite numbers count; everything else is ignored.
export function cleanAudio(raw) {
  const a = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  const amount = typeof a.amount === 'number' && Number.isFinite(a.amount) ? Math.min(1, Math.max(0, a.amount)) : AMOUNT_DEFAULT;
  return {
    pitchWithSpeed: a.pitchWithSpeed === true, normalize: a.normalize === true, denoise: a.denoise === true, voice: a.voice === true,
    effect: EFFECT_IDS.includes(a.effect) ? a.effect : 'none', amount,
  };
}
// «Limpiar voz»: the three existing treatments at once, keeping every other audio setting of the clip.
export const cleanVoicePatch = audio => ({ ...(audio || {}), denoise: true, voice: true, normalize: true });
export const isVoiceClean = c => { const a = cleanAudio(c && c.audio); return a.denoise && a.voice && a.normalize; };
// The clips it works on: the selected clip when it has sound, else every unmuted video with sound (music clips stay as they are).
export function voiceTargets(clips, selId, hasSound) {
  const sel = clips.find(c => c.id === selId);
  if (sel && hasSound(sel)) return [sel];
  return clips.filter(c => c.type === 'video' && !c.mute && hasSound(c));
}

// True when the clip has a treatment or effect that is only audible after server-side rendering (preview 15 s / export).
export const hasRenderedAudioFx = c => { const a = cleanAudio(c && c.audio); return a.normalize || a.denoise || a.voice || a.effect !== 'none'; };

// ---------- level meter math ----------
export const METER_MIN = -60, METER_YELLOW = -12, METER_RED = -6, METER_HOLD_MS = 1000, METER_FALL_DB_PER_S = 40;
// Peak level (dB, -Infinity for silence) of a block of samples.
export function peakDb(samples) {
  let m = 0;
  for (let i = 0; i < samples.length; i++) { const a = Math.abs(samples[i]); if (a > m) m = a; }
  return m > 0 ? 20 * Math.log10(m) : -Infinity;
}
// 0 (bottom, −60 dB or lower) .. 1 (top, 0 dB).
export const meterFraction = db => (db > METER_MIN ? Math.min(1, (db - METER_MIN) / -METER_MIN) : 0);
export const meterColor = db => (db > METER_RED ? 'red' : db >= METER_YELLOW ? 'yellow' : 'green');
export const newMeter = () => ({ level: -Infinity, peak: -Infinity, peakAt: 0, t: 0 });
// Instant attack, steady fall for the level; the peak marker holds for one second and then falls.
export function stepMeter(s, db, now) {
  const dt = s.t ? Math.max(0, now - s.t) / 1000 : 0;
  s.t = now;
  s.level = db >= s.level ? db : Math.max(db, s.level - METER_FALL_DB_PER_S * dt);
  if (s.level < METER_MIN - 20) s.level = -Infinity;
  if (db >= s.peak) { s.peak = db; s.peakAt = now; }
  else if (now - s.peakAt > METER_HOLD_MS) { s.peak = Math.max(db, s.peak - METER_FALL_DB_PER_S * dt); if (s.peak < METER_MIN - 20) s.peak = -Infinity; }
  return s;
}
