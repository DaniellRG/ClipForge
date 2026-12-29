// Runs one assistant tool call with the editor's own functions. It never opens a dialog or a file picker and never
// exports, downloads, publishes or deletes files. The caller groups the undo steps of a whole run.
import { S, change, clipById, assetById, addAssetClip, trackById, loadAssets, placeAssetClip, ensureTrack, addClip, newClip, splitClip, removeClips, cutRange, srcSpan, endOf, select } from './store.js';
import { api, runJob } from './api.js';
import { fmtDur, clone } from './util.js';
import { ensureTranscribed, detectScenes, autoCaptions, reframe, cleanVoice, applyLayout, addSoundEffect } from './actions.js';
import { silenceCuts, totalCut } from './silence.js';
import { findRetakes, takeCuts } from './retakes.js';
import { zoomKeys } from './autozoom.js';
import { pacingPlan, PACING_DEFAULTS } from './pacing.js';
import { FILTERS, VFX, VFX_DEFAULT_AMOUNT } from './effects.js';
import { byId, resolveStyle } from './textstyles.js';
import { installedFamilies } from './fonts.js';
import { scaleKfTime } from './keyframes.js';
import { isVoiceClean } from './audiofx.js';
import { SFX_LABELS } from './sfx.js';
import { validateCall } from './agent_schema.js';
import { clipTranscript, timesInClip } from './assistant_logic.js';

const TEXT_Y = { top: .15, middle: .5, bottom: .82 };
const VISUAL = ['video', 'image'], MEDIA = ['video', 'image', 'audio'];

// An expected failure whose message goes back to the model as it is.
class ToolError extends Error {}
const bail = message => { throw new ToolError(message); };
const done = (summary, data) => ({ ok: true, summary, ...(data ? { data } : {}) });

// "Clip 2" counts the picture clips in timeline order; other clips are named by their kind.
function clipName(clip) {
  if (VISUAL.includes(clip.type)) return `Clip ${S.p.clips.filter(c => VISUAL.includes(c.type)).sort((a, b) => a.start - b.start).indexOf(clip) + 1}`;
  return { audio: 'audio', text: 'texto', caption: 'subtítulo' }[clip.type] || 'elemento';
}

function findClip(id, types) {
  const clip = clipById(id) || bail('Ese clip ya no está en la línea de tiempo.');
  if ((trackById(clip.track) || {}).locked) bail('La pista de ese clip está bloqueada.');
  if (types && !types.includes(clip.type)) bail('Esa acción no se puede hacer con ese tipo de clip.');
  return clip;
}

function findVideoWithAudio(id) {
  const clip = findClip(id, ['video']);
  const asset = assetById(clip.asset) || bail('El medio de ese clip ya no está en la biblioteca.');
  if (!asset.has_audio) bail('Ese video no tiene audio.');
  return { clip, asset };
}

// Call after every await: the person may have pressed Stop or opened another project meanwhile.
function guard(pid, ctx) {
  if (ctx.signal && ctx.signal.aborted) bail('Detenido.');
  if (S.pid !== pid) bail('Se cambió de proyecto; no apliqué el cambio.');
}

const applyCuts = cuts => change(() => { for (const [a, b] of [...cuts].sort((x, y) => y[0] - x[0])) cutRange(a, b, { quiet: true }); });
const captionIds = () => new Set(S.p.clips.filter(c => c.type === 'caption').map(c => c.id));

const round2 = n => Math.round(n * 100) / 100;

const HANDLERS = {
  get_project() {
    const clips = [...S.p.clips].sort((a, b) => a.start - b.start).map(c => {
      const asset = c.asset != null ? assetById(c.asset) : null;
      return { id: c.id, name: clipName(c), type: c.type, track: (trackById(c.track) || {}).name || c.track,
        start: round2(c.start), end: round2(endOf(c)), ...(asset ? { media: asset.name, media_id: asset.id, media_from: round2(c.in || 0) } : {}),
        ...(c.text ? { text: String(c.text).slice(0, 200) } : {}) };
    });
    const duration = round2(Math.max(0, ...S.p.clips.map(endOf)));
    return done(`Revisé el proyecto: ${clips.length} clips, ${fmtDur(duration)}.`,
      { aspect: S.p.aspect, duration, selected: S.sel || null, clips: clips.slice(0, 200),
        library: S.assets.slice(0, 50).map(a => ({ media_id: a.id, name: a.name, kind: a.kind,
          seconds: round2((a.duration_ms || 0) / 1000), transcribed: !!a.transcribed })) });
  },

  split_clip({ clip_id, at }) {
    const clip = findClip(clip_id), name = clipName(clip);
    if (clip.type === 'caption' || at <= clip.start + .05 || at >= endOf(clip) - .05) bail('No se puede cortar ese clip en ese momento.');
    let right;
    change(() => { right = splitClip(clip_id, at, true); });
    return done(`Corté el ${name} en ${fmtDur(at)}.`, { new_clip_id: right });
  },

  delete_range({ clip_id, from, to }) {
    const clip = findClip(clip_id), name = clipName(clip);
    const a = Math.max(from, clip.start), b = Math.min(to, endOf(clip));
    const cutStart = a > clip.start + .05, cutStop = b < endOf(clip) - .05;
    if (b - a <= .05) bail('Ese tramo queda fuera del clip.');
    if (clip.type === 'caption' && (cutStart || cutStop)) bail('Los subtítulos no se pueden cortar por partes.');
    let target = clip_id;
    if (cutStart || cutStop) change(() => {
      // The end first: the second cut then leaves the range in its right-hand piece.
      if (cutStop) splitClip(clip_id, b, true);
      if (cutStart) target = splitClip(clip_id, a, true);
    });
    removeClips([target], true);
    return done(`Borré del ${name} el tramo ${fmtDur(a)} – ${fmtDur(b)}.`);
  },

  async remove_silences({ clip_id }, ctx, pid) {
    const { asset } = findVideoWithAudio(clip_id);
    const r = await runJob('Buscando silencios…', `/api/assets/${asset.id}/silences`, { noise_db: -35, min_dur: .6 }, { silent: true });
    guard(pid, ctx);
    const clip = findClip(clip_id), name = clipName(clip);
    const cuts = silenceCuts(clip, r.silences, { pad: .12 });
    if (!cuts.length) return done(`No encontré silencios largos en el ${name}.`);
    applyCuts(cuts);
    return done(`Quité ${cuts.length} silencios del ${name} (${totalCut(cuts).toFixed(1)} s).`);
  },

  async remove_retakes({ clip_id }, ctx, pid) {
    const { asset } = findVideoWithAudio(clip_id);
    if (!(await ensureTranscribed(asset))) bail('No pude transcribir el video.');
    guard(pid, ctx);
    const segments = await api(`/api/assets/${asset.id}/transcript`);
    guard(pid, ctx);
    const clip = findClip(clip_id), name = clipName(clip);
    const cuts = takeCuts(clip, findRetakes(segments));
    if (!cuts.length) return done(`No encontré tomas repetidas en el ${name}.`);
    applyCuts(cuts);
    return done(`Quité ${cuts.length} tomas repetidas del ${name} (${totalCut(cuts).toFixed(1)} s).`);
  },

  async add_captions({ clip_id }) {
    if (clip_id) { findVideoWithAudio(clip_id); select(clip_id); }
    const before = captionIds();
    await autoCaptions({ only: !!clip_id });
    const made = [...captionIds()].filter(id => !before.has(id)).length;
    if (!made) bail('No pude crear subtítulos: revisá que haya un video con voz.');
    return done(`Agregué ${made} subtítulos.`, { count: made });
  },

  // Mirrors applyCaptionStyle (inspector.js): a new look keeps size, position and the emojis switch.
  async set_caption_style({ preset, emojis }, ctx, pid) {
    let style;
    if (preset) {
      if (!S.presets) S.presets = await api('/api/presets');
      guard(pid, ctx);
      style = (S.presets.caption || {})[preset] || bail('Ese estilo de subtítulos no está disponible.');
    }
    change(p => {
      let next = { ...p.captionStyle };
      if (style) {
        const { size, pos, emoji } = next;
        next = { ...style, preset, word: true, keywords: true, size };
        if (emoji) next.emoji = true;
        delete next.label; delete next.cat;
        if (pos) next.pos = pos;
      }
      if (emojis !== undefined) next.emoji = emojis;
      p.captionStyle = next;
    });
    const changes = [preset && `estilo «${style.label || preset}»`, emojis !== undefined && `emojis ${emojis ? 'activados' : 'desactivados'}`];
    return done(`Subtítulos: ${changes.filter(Boolean).join(', ')}.`);
  },

  add_text({ text, at, duration, style, position }) {
    const entry = byId(style);
    const look = { ...clone(resolveStyle(entry, installedFamilies()).style), content: text };
    let track;
    change(() => { track = ensureTrack('text', 'Texto'); });
    const clip = newClip('text', { track: track.id, start: at, dur: duration, y: position ? TEXT_Y[position] : entry.y, text: look });
    addClip(clip);
    return done(`Agregué el texto «${text.slice(0, 40)}» en ${fmtDur(clip.start)}.`, { clip_id: clip.id, start: clip.start });
  },

  async add_voiceover({ text, at, voice, speed }, ctx, pid) {
    const info = await api('/api/tts/voices');
    guard(pid, ctx);
    if (!info.available) bail('Falta Piper, el motor de voz local: instalalo desde «Voz en off».');
    const installed = info.voices.filter(v => v.installed), saved = S.settings.tts || {};
    const chosen = voice ? installed.find(v => v.id === voice) : installed.find(v => v.id === saved.voice) || installed[0];
    if (!chosen) bail(voice ? 'Esa voz no está descargada: descargala en «Voz en off».' : 'No hay ninguna voz descargada: descargá una en «Voz en off».');
    const r = await runJob('Generando voz…', '/api/tts', { text, voice: chosen.id, speed: speed ?? saved.speed ?? 1 }, { silent: true });
    await loadAssets();
    guard(pid, ctx);
    const asset = assetById(r.asset_id) || bail('No encontré el audio generado en la biblioteca.');
    let clip;
    change(p => { clip = placeAssetClip(p, asset, { t: at, trackId: ensureTrack('audio', 'Voz en off').id }); });
    return done(`Agregué una voz en off en ${fmtDur(clip.start)}.`, { clip_id: clip.id, start: clip.start, duration: clip.dur });
  },

  async add_sound_effect({ name, at }) {
    const id = await addSoundEffect({ start: at }, name);
    if (!id) bail('No pude agregar el efecto de sonido.');
    const clip = clipById(id);
    return done(`Agregué el efecto «${SFX_LABELS[name]}» en ${fmtDur(clip.start)}.`, { clip_id: id, start: clip.start });
  },

  async auto_zoom({ clip_id, intensity }, ctx, pid) {
    const { clip: source } = findVideoWithAudio(clip_id);
    const r = await api(`/api/assets/${source.asset}/strong-moments`, { method: 'POST', body: { start: source.in, end: source.in + srcSpan(source) } });
    guard(pid, ctx);
    const clip = findClip(clip_id), name = clipName(clip);
    const keys = zoomKeys(r.moments || [], clip, intensity);
    if (!keys.length) return done(`No encontré momentos fuertes en el ${name}.`);
    change(() => { clip.kf = { ...(clip.kf || {}), scale: keys }; });
    const count = keys.filter(k => k[2] === 'out').length;
    return done(`Agregué ${count} zooms al ${name}.`, { count });
  },

  async reframe_follow_speaker({ clip_id }) {
    const clip = findClip(clip_id, ['video']), name = clipName(clip), before = clip.keys;
    await reframe('follow', clip);
    const current = clipById(clip_id);
    if (!current || !current.keys || current.keys === before) bail('No pude reencuadrar: no detecté a nadie o falló el análisis.');
    return done(`Reencuadré el ${name} siguiendo a la persona.`);
  },

  clean_voice({ clip_id }) {
    if (clip_id) {
      const clip = findClip(clip_id, ['video', 'audio']);
      if (clip.type === 'video' && !(assetById(clip.asset) || {}).has_audio) bail('Ese video no tiene audio.');
    }
    select(clip_id || null);
    const dirty = S.p.clips.filter(c => !isVoiceClean(c)).map(c => c.id);
    cleanVoice();
    const count = dirty.filter(id => isVoiceClean(clipById(id))).length;
    if (!count) bail('No había voz para limpiar (o ya estaba limpia).');
    return done(`Limpié la voz en ${count} clips.`, { count });
  },

  set_filter({ clip_id, filter }) {
    const clip = findClip(clip_id, VISUAL), found = FILTERS.find(f => f.id === filter);
    change(() => { clip.fx = { ...found.fx }; });
    return done(`Puse el filtro «${found.label}» al ${clipName(clip)}.`);
  },

  set_effect({ clip_id, effect, amount }) {
    const clip = findClip(clip_id, VISUAL);
    change(() => { clip.vfx = { type: effect, amount: amount ?? VFX_DEFAULT_AMOUNT }; });
    return done(`Puse el efecto «${VFX.find(v => v.id === effect).label}» al ${clipName(clip)}.`);
  },

  // Same rescaling as the constant speed slider (inspector.js).
  set_speed({ clip_id, speed }) {
    const clip = findClip(clip_id, ['video', 'audio']);
    if (clip.ramp) bail('Ese clip tiene una rampa de velocidad; primero hay que quitarla.');
    change(() => {
      const oldDur = clip.dur, span = srcSpan(clip);
      clip.speed = speed;
      clip.dur = Math.max(.1, span / speed);
      if (clip.volKeys && oldDur > 0) clip.volKeys = clip.volKeys.map(([t, level]) => [t * clip.dur / oldDur, level]);
      if (clip.kf && oldDur > 0) clip.kf = scaleKfTime(clip.kf, clip.dur / oldDur);
    });
    return done(`Puse el ${clipName(clip)} a ${speed}×.`, { duration: clip.dur });
  },

  set_fades({ clip_id, fade_in, fade_out }) {
    const clip = findClip(clip_id, MEDIA);
    change(() => { clip.fadeIn = Math.min(fade_in, clip.dur); clip.fadeOut = Math.min(fade_out, clip.dur); });
    return done(`Fundidos del ${clipName(clip)}: entrada ${clip.fadeIn} s, salida ${clip.fadeOut} s.`);
  },

  set_volume({ clip_id, volume, mute }) {
    const clip = findClip(clip_id, ['video', 'audio']);
    if (volume !== undefined && clip.volKeys && clip.volKeys.length) bail('Ese clip tiene puntos de volumen automatizado; hay que ajustarlos a mano.');
    change(() => {
      if (volume !== undefined) clip.vol = volume;
      if (mute !== undefined) clip.mute = mute;
    });
    const what = mute ? 'Silencié' : volume !== undefined ? `Puse el volumen al ${Math.round(volume * 100)} % en` : 'Activé el sonido de';
    return done(`${what} el ${clipName(clip)}.`);
  },

  set_aspect({ aspect }) {
    change(p => { p.aspect = aspect; });
    return done(`Cambié el formato a ${aspect}.`);
  },

  async set_layout({ clip_id, layout }) {
    const clip = findClip(clip_id, ['video']), name = clipName(clip);
    select(clip_id);
    await applyLayout(layout);
    return done(`Apliqué el diseño «${{ fill: 'llenar', fit: 'ajustar', blur: 'fondo desenfocado' }[layout]}» al ${name}.`);
  },

  // Same steps as the «Auto-ritmo» dialog (actions.js autoPace) with its default values.
  auto_pace({ clip_id }) {
    const clip = findClip(clip_id, VISUAL), name = clipName(clip);
    const plan = pacingPlan(clip, PACING_DEFAULTS);
    if (!plan.cuts.length) bail('El clip es demasiado corto para este ritmo.');
    change(() => {
      let id = clip_id;
      const ids = [id];
      for (const t of plan.cuts) { id = splitClip(id, t, true); if (!id) break; ids.push(id); }
      ids.forEach((k, i) => { const part = clipById(k); if (part && plan.scales[i] != null) part.scale = plan.scales[i]; });
    });
    return done(`Di ritmo al ${name} con ${plan.cuts.length} cortes.`);
  },

  async read_transcript({ clip_id }, ctx, pid) {
    const { asset } = findVideoWithAudio(clip_id);
    if (!(await ensureTranscribed(asset))) bail('No pude transcribir el video.');
    guard(pid, ctx);
    const segments = await api(`/api/assets/${asset.id}/transcript`);
    guard(pid, ctx);
    const clip = findClip(clip_id), out = clipTranscript(clip, segments);
    return done(`Leí lo que se dice en el ${clipName(clip)} (${out.segments.length} frases).`, out);
  },

  async find_scenes({ clip_id }, ctx, pid) {
    const clip = findClip(clip_id, ['video']);
    const asset = assetById(clip.asset) || bail('El medio de ese clip ya no está en la biblioteca.');
    const times = await detectScenes(asset);
    guard(pid, ctx);
    const current = findClip(clip_id), cuts = timesInClip(current, times);
    return done(`Encontré ${cuts.length} cambios de escena en el ${clipName(current)}.`, { scene_changes: cuts });
  },

  async find_strong_moments({ clip_id }, ctx, pid) {
    const { clip } = findVideoWithAudio(clip_id);
    const r = await api(`/api/assets/${clip.asset}/strong-moments`, { method: 'POST', body: { start: clip.in || 0, end: (clip.in || 0) + srcSpan(clip) } });
    guard(pid, ctx);
    const current = findClip(clip_id), moments = timesInClip(current, r.moments || []);
    return done(`Encontré ${moments.length} momentos fuertes en el ${clipName(current)}.`, { moments });
  },

  async find_best_clips({ media_id, count = 5, min = 20, max = 60 }, ctx, pid) {
    const asset = assetById(media_id) || bail('Ese medio no está en la biblioteca.');
    if (asset.kind !== 'video') bail('Solo puedo buscar clips en un video.');
    if (max <= min) max = min + 10;
    await runJob('Buscando los mejores momentos…', `/api/assets/${asset.id}/ai-clips`, { count: Math.round(count), min, max }, { silent: true });
    guard(pid, ctx);
    const list = await api(`/api/assets/${asset.id}/ai-clips`);
    guard(pid, ctx);
    const clips = list.slice(0, Math.round(count)).map(c => ({ title: c.title, from: round2(c.start_ms / 1000), to: round2(c.end_ms / 1000),
      score: Math.round(c.total), why: (c.reasons || []).slice(0, 3) }));
    return done(`Encontré ${clips.length} momentos para clips en «${asset.name}».`, { media_id: asset.id, clips });
  },

  add_clip({ media_id, from, to }) {
    const asset = assetById(media_id) || bail('Ese medio no está en la biblioteca.');
    const total = (asset.duration_ms || 0) / 1000;
    if (asset.kind !== 'image' && total && from >= total - .5) bail('Ese tramo empieza después del final del medio.');
    const end = asset.kind !== 'image' && total ? Math.min(to, total) : to;
    const id = addAssetClip(asset, { in: asset.kind === 'image' ? 0 : from, dur: end - from });
    const clip = clipById(id);
    return done(`Agregué un clip de «${asset.name}» (${fmtDur(from)} – ${fmtDur(end)}) en ${fmtDur(clip.start)} de la línea de tiempo.`, { clip_id: id });
  },

  select_clip({ clip_id }) {
    const clip = clipById(clip_id) || bail('Ese clip ya no está en la línea de tiempo.');
    select(clip_id);
    return done(`Seleccioné el ${clipName(clip)}.`);
  },
};

// ctx.signal (optional AbortSignal) stops a long tool before it changes the project.
export async function runTool(name, args, ctx = {}) {
  const call = validateCall(name, args);
  if (!call.ok) return call;
  if (!S.p) return { ok: false, error: 'No hay un proyecto abierto.' };
  if (ctx.signal && ctx.signal.aborted) return { ok: false, error: 'Detenido.' };
  try {
    return await HANDLERS[name](call.args, ctx, S.pid);
  } catch (e) {
    return { ok: false, error: e.message || 'No pude hacer ese cambio.' };
  }
}
