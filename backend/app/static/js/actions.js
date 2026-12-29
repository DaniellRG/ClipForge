import { S, emit, change, saveSettings, placeAssetClip, duration, clipById, assetById, loadAssets, addAssetClip, addClip, newClip, ensureTrack, addTrack, trackById, cutRange, srcSpan, canvasDims, selClip, endOf, isVertical, snapshot, splitClip, select, freeStart, kindOf, fps, removeSelection, duplicateClip } from './store.js';
import { insideClip, sourceTimeAt, trimLeft, trimRight, joinBlocker, join, pasteClip, freezePlan, detachAudioClip, derivePatch, restorePatch, derivedKind } from './clipops.js';
import { api, runJob } from './api.js';
import { toast, uid, clone, h, icon, modal, hydrate, labelFor, fmtDur, clamp, confirmBox } from './util.js';
import { findRetakes, takeCuts } from './retakes.js';
import { silenceCuts, totalCut } from './silence.js';
import { toCSV, toEDL, parseCutList, matchAssets, MAX_BYTES } from './cutlist.js';
import { SFX_LABELS } from './sfx.js';
import { pacingPlan, PACING_DEFAULTS } from './pacing.js';
import { cropDialog, openHooks } from './dialogs.js';
import { zoomKeys, ZOOM_LEVELS, ZOOM_LABELS } from './autozoom.js';
import { voiceTargets, cleanVoicePatch, isVoiceClean } from './audiofx.js';
import { splitPhrases, maxChars, layoutPhrases, overlapsAny, evenWords, parseCues, posY } from './subtitles.js';

// ---------- importar ----------
// (versión real: sube el archivo y espera el trabajo)
export async function uploadFile(file) {
  const { task } = await import('./util.js');
  const { pollJob } = await import('./api.js');
  const t = task('Importando ' + file.name);
  try {
    const form = new FormData(); form.append('file', file, file.name); form.append('name', file.name.replace(/\.[^.]+$/, ''));
    t.update(3, 'Subiendo…');
    const { job_id } = await api('/api/assets/upload', { form });
    const res = await pollJob(job_id, j => t.update(j.progress, j.message), t);
    await loadAssets();
    return assetById(res.asset_id);
  } catch (e) { toast(e.message, e.cancelled ? '' : 'err'); return null; } finally { t.done(); }
}
export async function importMany(files, addToTimeline = true) {
  for (const f of files) {
    const a = await uploadFile(f);
    if (a && addToTimeline) {
      const first = !S.p.clips.length;
      addAssetClip(a);
      if (first && a.kind === 'video') toast(a.width >= a.height && S.p.aspect === '9:16' ? 'Video horizontal en lienzo vertical: probá Plantillas → Fondo desenfocado, o IA → Reencuadre.' : 'Listo en la línea de tiempo.', 'ok', 5000);
    }
  }
}

// ---------- IA: transcripción y subtítulos ----------
export async function ensureTranscribed(asset) {
  if (asset.transcribed) return true;
  try {
    await runJob('Transcribiendo “' + asset.name + '”', `/api/assets/${asset.id}/transcribe`, { language: S.settings.lang || null, model: S.settings.whisper });
    await loadAssets();
    return true;
  } catch (e) { return false; }
}
// only === false: every video with voice even when one is selected; otherwise the selected video, else every video.
export function captionTargets(only) {
  const c = selClip();
  if (only !== false && c && c.type === 'video') return [c];
  return S.p.clips.filter(x => x.type === 'video' && (assetById(x.asset) || {}).has_audio);
}
export async function autoCaptions(opts) {
  const targets = captionTargets(opts && opts.only);
  if (!targets.length) return toast('Primero poné un video en la línea de tiempo.');
  const targetLang = S.settings.captionLang || 'same';
  const made = [];
  for (const c of targets) {
    let a = assetById(c.asset);
    if (!a || !a.has_audio) continue;
    if (!(await ensureTranscribed(a))) return;
    a = assetById(c.asset);
    let sourceLang = a.detected_language || S.settings.lang;
    if (targetLang !== 'same' && !sourceLang) {
      try {
        await runJob('Detectando idioma del audio', `/api/assets/${a.id}/detect-language`, { model: S.settings.whisper });
        await loadAssets();
        a = assetById(c.asset);
        sourceLang = a.detected_language;
      } catch (e) { return; }
    }
    if (targetLang !== 'same' && !sourceLang) {
      return toast('No pude identificar el idioma. Elegilo en Ajustes > Idioma del audio y volvé a generar los subtítulos.', 'err');
    }
    let lines;
    try { lines = await api(`/api/assets/${a.id}/caption-lines`, { body: { start: c.in, end: c.in + srcSpan(c), vertical: isVertical(S.p.aspect) } }); }
    catch (e) { return toast(e.message, 'err'); }
    if (targetLang !== 'same' && targetLang !== sourceLang) {
      try {
        const result = await runJob(`Traduciendo subtítulos a ${targetLang === 'es' ? 'español' : 'inglés'}`,
          `/api/assets/${a.id}/translate-lines`, { source_language: sourceLang, target_language: targetLang,
            texts: lines.map(ln => ln.words.map(w => w[0]).join(' ')) });
        lines = lines.map((ln, i) => ({ ...ln, translated: true,
          words: [[result.texts[i] || ln.words.map(w => w[0]).join(' '), 0, ln.src_end - ln.src_start]] }));
      } catch (e) { return; }
    }
    made.push({ c, lines });
  }
  let n = 0;
  change(p => {
    const tr = ensureTrack('text', 'Subtítulos');
    for (const { c, lines } of made) {
      const sp = c.speed || 1, a0 = c.start, b0 = endOf(c);
      p.clips = p.clips.filter(x => !(x.type === 'caption' && x.start < b0 && endOf(x) > a0));
      for (const ln of lines) {
        const s = c.start + (ln.src_start - c.in) / sp;
        let d = (ln.src_end - ln.src_start) / sp;
        if (s < a0 - .01 || s >= b0) continue;
        d = Math.min(d, b0 - s); if (d < .06) continue;
        p.clips.push(newClip('caption', { track: tr.id, start: +s.toFixed(3), dur: +d.toFixed(3), y: posY(p.captionStyle && p.captionStyle.pos, isVertical(p.aspect)),
          caption: { words: ln.words.map(w => [w[0], +(w[1] / sp).toFixed(3), +(w[2] / sp).toFixed(3)]) },
          ...(ln.translated ? { style: { word: false, keywords: false } } : {}) }));
        n++;
      }
    }
  });
  toast(n ? `${n} subtítulos creados. Tocá uno para corregir el texto.` : 'No encontré voz para subtitular.', n ? 'ok' : '');
}

// ---------- Guion e importación de subtítulos ----------
// The script becomes one caption per phrase, one after another from the playhead; a new text track is used when
// the phrases would overlap clips already on the "Subtítulos" track. One undo step. Returns the number of captions.
export function addScriptCaptions(text) {
  const phrases = splitPhrases(text, maxChars(isVertical(S.p.aspect)));
  if (!phrases.length) { toast('Escribí o pegá el texto que querés mostrar.'); return 0; }
  const items = layoutPhrases(phrases, S.t);
  change(p => {
    let tr = ensureTrack('text', 'Subtítulos');
    if (overlapsAny(items, p.clips.filter(c => c.track === tr.id))) tr = addTrack('text', `Subtítulos ${p.tracks.filter(t => t.kind === 'text' && t.name.startsWith('Subtítulos')).length + 1}`);
    const y = posY(p.captionStyle && p.captionStyle.pos, isVertical(p.aspect));
    for (const it of items) p.clips.push(newClip('caption', { track: tr.id, start: it.start, dur: it.dur, y, caption: { words: evenWords(it.text, it.dur) } }));
  });
  toast(`${items.length} ${items.length === 1 ? 'subtítulo agregado' : 'subtítulos agregados'}.`, 'ok');
  return items.length;
}
// Imports an .srt/.vtt file: every cue at its own time on the "Subtítulos" track; captions overlapping the imported range are replaced.
export async function importSubtitleFile(file) {
  let cues;
  try { cues = parseCues(await file.text()); } catch (e) { return toast('No pude leer ese archivo.', 'err'); }
  if (!cues.length) return toast('No encontré subtítulos válidos en ese archivo.', 'err');
  const a0 = cues[0].start, b0 = Math.max(...cues.map(c => c.end));
  change(p => {
    const tr = ensureTrack('text', 'Subtítulos');
    const y = posY(p.captionStyle && p.captionStyle.pos, isVertical(p.aspect));
    p.clips = p.clips.filter(x => !(x.type === 'caption' && x.start < b0 && endOf(x) > a0));
    for (const c of cues) {
      const dur = +(c.end - c.start).toFixed(3);
      p.clips.push(newClip('caption', { track: tr.id, start: c.start, dur, y, caption: { words: evenWords(c.text, dur) } }));
    }
  });
  toast(`${cues.length} ${cues.length === 1 ? 'subtítulo importado' : 'subtítulos importados'}.`, 'ok');
}

// ---------- IA: quitar silencios ----------
// Opens a dialog: analyse (background job), review the ranges, then apply the checked ones in one undo step.
export function removeSilences(clip) {
  clip = clip || selClip();
  if (!clip || clip.type !== 'video') return toast('Seleccioná un clip de video.');
  const a = assetById(clip.asset); if (!a) return toast('El medio de ese clip ya no está en la biblioteca.', 'err'); if (!a.has_audio) return toast('Ese video no tiene audio.');
  const clipId = clip.id;
  const num = (value, min, max, step) => h('input', { type: 'number', value, min, max, step, class: 'num' });
  const last = S.settings.silence || {};   // last used values, or the ones from a saved style
  const noise = num(last.noise_db ?? -35, -90, 0, 1), minDur = num(last.min_dur ?? .6, .1, 10, .1), pad = num(last.pad ?? .12, 0, .5, .02);
  const list = h('div', { class: 'list sil-list' }), summary = h('p', { class: 'hint', 'aria-live': 'polite' }, 'Ajustá los valores y tocá “Analizar”.');
  let found = [], busy = false;   // found: [{ sil: [s, e] in media time, on: bool }]
  const opts = () => ({ pad: clamp(+pad.value || 0, 0, .5) });
  const current = () => clipById(clipId);
  const draw = () => {
    const c = current();
    const rows = c ? found.map(f => ({ f, cut: silenceCuts(c, [f.sil], opts())[0] })).filter(r => r.cut) : [];
    const picked = rows.filter(r => r.f.on).map(r => r.cut);
    S.silenceMarks = picked; emit('marks');
    summary.textContent = !found.length ? summary.textContent
      : rows.length ? `${picked.length} de ${rows.length} tramos marcados · se quitan ${totalCut(picked).toFixed(1)} s.` : 'No encontré silencios largos con estos valores.';
    list.replaceChildren(...rows.map(({ f, cut }, i) => {
      const box = h('input', { type: 'checkbox', checked: f.on, onChange: () => { f.on = box.checked; draw(); } });
      return h('div', { class: 'it' }, labelFor(`Tramo ${i + 1}: ${fmtDur(cut[0])} – ${fmtDur(cut[1])} (${(cut[1] - cut[0]).toFixed(1)} s)`, box), box,
        h('button', { class: 'btn sm', title: 'Escuchar este tramo', onClick: () => import('./preview.js').then(p => { p.seek(Math.max(0, cut[0] - .5)); p.play(); }) }, 'Escuchar'));
    }));
    hydrate(list);
  };
  const analyse = async () => {
    if (busy) return; busy = true;
    try {
      const r = await runJob('Buscando silencios…', `/api/assets/${a.id}/silences`, { noise_db: +noise.value, min_dur: +minDur.value });
      S.settings.silence = { noise_db: +noise.value, min_dur: +minDur.value, pad: opts().pad }; saveSettings();
      found = r.silences.map(sil => ({ sil, on: true }));
      if (!found.length) summary.textContent = 'No encontré silencios largos con estos valores.';
      draw();
    } catch (e) { /* runJob already showed the error */ }
    finally { busy = false; }
  };
  const apply = () => {
    const c = current();
    if (!c) { toast('El clip ya no está en la línea de tiempo.', 'err'); return false; }
    const cuts = silenceCuts(c, found.filter(f => f.on).map(f => f.sil), opts());
    if (!cuts.length) { toast('No hay tramos marcados para quitar.'); return false; }
    change(() => { for (const [a0, b0] of cuts.slice().sort((x, y) => y[0] - x[0])) cutRange(a0, b0, { quiet: true }); });
    toast(`Quité ${cuts.length} silencios (${totalCut(cuts).toFixed(1)} s).`, 'ok');
  };
  pad.addEventListener('input', draw);
  modal({ title: 'Quitar silencios', wide: true,
    body: h('div', {},
      h('div', { class: 'row mb sil-opts' }, labelFor('Nivel de ruido (dB)', noise), noise, labelFor('Duración mínima (s)', minDur), minDur, labelFor('Margen (s)', pad), pad,
        h('button', { class: 'btn pri', onClick: analyse }, 'Analizar')),
      h('p', { class: 'hint' }, 'Más cerca de 0 dB detecta más silencios. El margen deja un poco de aire antes y después de cada corte.'),
      summary, list),
    actions: [{ label: 'Cancelar' }, { label: 'Quitar los tramos marcados', primary: true, onClick: apply }],
    onClose: () => { S.silenceMarks = null; emit('marks'); } });
}

// ---------- IA: quitar tomas repetidas ----------
// Finds phrases said again shortly after (keeps the last take), lets the user review them, applies in one undo step.
export async function removeRetakes(clip) {
  clip = clip || selClip();
  if (!clip || clip.type !== 'video') return toast('Seleccioná un clip de video.');
  let a = assetById(clip.asset); if (!a) return toast('El medio de ese clip ya no está en la biblioteca.', 'err'); if (!a.has_audio) return toast('Ese video no tiene audio.');
  if (!a.transcribed) {
    if (!await confirmBox('Transcribir primero', 'Para encontrar tomas repetidas necesito la transcripción de este video. ¿La hago ahora?', 'Transcribir')) return;
    if (!await ensureTranscribed(a)) return;
    a = assetById(clip.asset) || a;
  }
  let segs;
  try { segs = await api(`/api/assets/${a.id}/transcript`); } catch (e) { return toast(e.message, 'err'); }
  const clipId = clip.id, current = () => clipById(clipId);
  const takes = findRetakes(segs).filter(t => takeCuts(clip, [t]).length).map(t => ({ ...t, on: true }));
  if (!takes.length) return toast('No encontré tomas repetidas en este clip.');
  const list = h('div', { class: 'list sil-list' }), summary = h('p', { class: 'hint', 'aria-live': 'polite' });
  const draw = () => {
    const c = current();
    const picked = c ? takeCuts(c, takes.filter(t => t.on)) : [];
    S.silenceMarks = picked; emit('marks');
    summary.textContent = `${takes.filter(t => t.on).length} de ${takes.length} tomas marcadas · se quitan ${totalCut(picked).toFixed(1)} s. Se conserva siempre la última toma.`;
    list.replaceChildren(...takes.map((t, i) => {
      const box = h('input', { type: 'checkbox', checked: t.on, onChange: () => { t.on = box.checked; draw(); } });
      const cut = c && takeCuts(c, [t])[0];
      return h('div', { class: 'it' }, labelFor(`Toma ${i + 1} (${fmtDur(t.start)}): “${t.text.trim()}” → queda “${t.keptText.trim()}”`, box), box,
        cut ? h('button', { class: 'btn sm', title: 'Escuchar esta toma', onClick: () => import('./preview.js').then(p => { p.seek(Math.max(0, cut[0] - .3)); p.play(); }) }, 'Escuchar') : null);
    }));
    hydrate(list);
  };
  const apply = () => {
    const c = current();
    if (!c) { toast('El clip ya no está en la línea de tiempo.', 'err'); return false; }
    const cuts = takeCuts(c, takes.filter(t => t.on));
    if (!cuts.length) { toast('No hay tomas marcadas para quitar.'); return false; }
    change(() => { for (const [a0, b0] of cuts.slice().sort((x, y) => y[0] - x[0])) cutRange(a0, b0, { quiet: true }); });
    toast(`Quité ${cuts.length} toma${cuts.length === 1 ? '' : 's'} repetida${cuts.length === 1 ? '' : 's'} (${totalCut(cuts).toFixed(1)} s).`, 'ok');
  };
  modal({ title: 'Quitar tomas repetidas', wide: true,
    body: h('div', {}, h('p', { class: 'hint' }, 'Estas frases se repiten poco después. Destildá las que quieras conservar.'), summary, list),
    actions: [{ label: 'Cancelar' }, { label: 'Quitar las tomas marcadas', primary: true, onClick: apply }],
    onClose: () => { S.silenceMarks = null; emit('marks'); } });
  draw();
}

// ---------- IA: reencuadre automático ----------
export async function reframe(mode = 'follow', clip) {
  clip = clip || selClip();
  if (!clip || clip.type !== 'video') return toast('Seleccioná un clip de video.');
  let r;
  try { r = await runJob('Buscando personas…', `/api/assets/${clip.asset}/reframe`, { start: clip.in, end: clip.in + srcSpan(clip), mode, person: 0 }); } catch (e) { return; }
  if (!r.keys) return toast(r.message || 'No detecté rostros.', 'err');
  // The project may have been replaced by undo/redo while the job ran: re-resolve the clip by id.
  const current = clipById(clip.id);
  if (!current) return toast('El clip ya no está en la línea de tiempo.', 'err');
  change(() => { current.keys = r.keys; current.fit = 'fill'; current.crop = null; });
  toast(`Reencuadre listo (${r.persons} persona${r.persons > 1 ? 's' : ''}).`, 'ok');
}
// ---------- IA: seguir a un sujeto marcado ----------
const MAX_SUBJECTS = 6;   // same limit as tracking.MAX_SUBJECTS
export async function followSubject(clip) {
  clip = clip || selClip();
  if (!clip || clip.type !== 'video') return toast('Seleccioná un clip de video.');
  const asset = assetById(clip.asset);
  if (!asset) return toast('No encuentro el video de este clip.', 'err');
  const start = clip.in, end = clip.in + srcSpan(clip);
  const now = clamp(clip.in + (S.t - clip.start) * (clip.speed || 1), start, end);
  // One dialog per subject: "Agregar otro sujeto" keeps the boxes so far and opens the next one (a dialogue, a duo).
  const subjects = [];
  let t = now;
  while (subjects.length < MAX_SUBJECTS) {
    const n = subjects.length + 1, last = n === MAX_SUBJECTS;
    let pick;
    try {
      pick = await cropDialog(asset, t, null, n === 1 ? 'Marcá a quién seguir' : `Sujeto ${n}: marcá a quién más seguir`, false, false, {
        min: +start.toFixed(1), max: +end.toFixed(1), free: true,
        okLabel: n === 1 ? 'Seguir a este sujeto' : `Seguir a los ${n} sujetos`, moreLabel: last ? null : 'Agregar otro sujeto',
        hint: n === 1
          ? 'Dibujá un recuadro sobre la persona o el personaje que la cámara tiene que seguir. Si no se ve bien, mové la barra hasta un momento donde se vea. Si en el video hablan varios, usá «Agregar otro sujeto».'
          : 'Mové la barra hasta un momento donde se vea a este otro sujeto y dibujá su recuadro. En cada escena la cámara sigue al que aparece y, si están los dos, al que habla.' });
    } catch (e) { return; }       // Cancelar on any dialog cancels the whole thing
    subjects.push({ t: clamp(pick.t, start, end), box: [pick.x, pick.y, pick.w, pick.h] });
    t = pick.t;
    if (!pick.more) break;
  }
  let r;
  try { r = await runJob('Siguiendo al sujeto…', `/api/assets/${clip.asset}/track`, { start, end, subjects }); } catch (e) { return; }
  const current = clipById(clip.id);
  if (!current) return toast('El clip ya no está en la línea de tiempo.', 'err');
  change(() => { current.keys = r.keys; current.fit = 'fill'; current.crop = null; });
  const cuts = r.cuts ? ` · ${r.cuts} cambio${r.cuts > 1 ? 's' : ''} de escena` : '';
  const who = subjects.length > 1 ? `a los ${subjects.length} sujetos` : 'al sujeto';
  toast(r.found_pct >= 60 ? `Listo: la cámara sigue ${who} (visible${subjects.length > 1 ? 's' : ''} el ${r.found_pct}% del clip${cuts}).`
    : `Lo seguí donde se ve (${r.found_pct}% del clip${cuts}); en el resto la cámara va hacia donde hay movimiento.`, r.found_pct >= 60 ? 'ok' : undefined);
}
// ---------- IA: zoom en los momentos fuertes ----------
// Asks the intensity, finds the loud moments of the clip's range and writes them as scale keyframes, in one undo step.
// ---------- thumbnail maker: the best frames of the clip, a title over one, a PNG to download ----------
const THUMB_STYLES = [['impacto', 'Impacto'], ['caja', 'Caja'], ['brillo', 'Brillo']];
const THUMB_SIZES = [['h', 'Horizontal 1280×720'], ['v', 'Vertical 1080×1920']];
export async function thumbnailMaker(clip) {
  clip = clip || selClip();
  if (!clip || clip.type !== 'video') return toast('Seleccioná un clip de video.');
  if (!assetById(clip.asset)) return toast('No encuentro el video de este clip.', 'err');
  const st = { pick: 0, style: 'impacto', color: '#FFD400', size: isVertical(S.p.aspect) ? 'v' : 'h', frames: [] };
  const pics = h('div', { class: 'thumb-picks', role: 'listbox', 'aria-label': 'Cuadros elegidos' }, h('p', { class: 'hint' }, 'Buscando los mejores cuadros del clip…'));
  const title = h('input', { type: 'text', maxlength: 120, placeholder: 'Título de la miniatura (opcional)', 'aria-label': 'Título de la miniatura' });
  const chips = (list, key) => { const seg = h('div', { class: 'seg' }); const draw = () => seg.replaceChildren(...list.map(([k, l]) =>
    h('button', { class: 'chip' + (st[key] === k ? ' on' : ''), type: 'button', 'aria-pressed': String(st[key] === k), onClick: () => { st[key] = k; draw(); } }, l))); draw(); return seg; };
  const color = h('input', { type: 'color', class: 'thumb-color', value: st.color, 'aria-label': 'Color del título', onInput: e => { st.color = e.target.value; } });
  const drawPics = () => pics.replaceChildren(...st.frames.map((f, i) => h('button', { class: 'thumb-pick' + (i === st.pick ? ' on' : ''), type: 'button', role: 'option',
    'aria-selected': String(i === st.pick), title: `Cuadro en ${f.t.toFixed(1)} s`, onClick: () => { st.pick = i; drawPics(); } }, h('img', { src: f.img, alt: `Cuadro ${i + 1}` }))));
  let busy = false;
  const make = async () => {
    const f = st.frames[st.pick];
    if (!f || busy) return false;
    busy = true;
    try {
      const r = await api(`/api/assets/${clip.asset}/thumbnail`, { method: 'POST',
        body: { t: f.t, title: title.value.trim(), style: st.style, color: st.color, size: st.size, face_box: f.face_box } });
      const link = h('a', { href: `/api/thumbnails/${r.token}/download?name=${encodeURIComponent(r.name)}`, download: r.name });
      document.body.append(link); link.click(); link.remove();
      toast('Descargando la miniatura…', 'ok');
    } catch (e) { toast(e.message, 'err'); return false; } finally { busy = false; }
  };
  modal({ title: 'Miniatura', wide: true,
    body: h('div', { class: 'col thumb-maker' }, h('p', { class: 'hint' }, 'Elegí uno de los mejores cuadros del clip (nítidos, con cara y con acción) y ponele un título.'), pics,
      h('div', { class: 'row' }, title, h('button', { class: 'btn sm nowrap', type: 'button', onClick: () => openHooks(clip, t => { title.value = t; }, 'Usar en la miniatura') }, icon('sparkle'), 'Ideas de título')),
      h('div', { class: 'row' }, h('span', { class: 'small muted' }, 'Estilo'), chips(THUMB_STYLES, 'style'), h('span', { class: 'small muted' }, 'Color'), color),
      h('div', { class: 'row' }, h('span', { class: 'small muted' }, 'Tamaño'), chips(THUMB_SIZES, 'size'))),
    actions: [{ label: 'Cerrar' }, { label: 'Descargar miniatura', primary: true, onClick: () => { make(); return false; } }] });
  try {
    const r = await api(`/api/assets/${clip.asset}/thumb-candidates`, { method: 'POST', body: { start: clip.in, end: clip.in + srcSpan(clip) } });
    st.frames = r.frames || [];
    if (st.frames.length) drawPics(); else pics.replaceChildren(h('p', { class: 'hint' }, 'No encontré cuadros útiles en este clip.'));
  } catch (e) { pics.replaceChildren(h('p', { class: 'hint' }, e.message)); }
}

export async function autoZoom(clip) {
  clip = clip || selClip();
  if (!clip || clip.type !== 'video') return toast('Seleccioná un clip de video.');
  const asset = assetById(clip.asset);
  if (!asset) return toast('No encuentro el video de este clip.', 'err');
  if (!asset.has_audio) return toast('Este video no tiene audio, así que no puedo encontrar momentos fuertes.');
  const level = await new Promise(res => {
    let pick = 'medio', done = false;
    const seg = h('div', { class: 'seg' });
    const draw = () => seg.replaceChildren(...Object.keys(ZOOM_LEVELS).map(k =>
      h('button', { class: 'chip' + (k === pick ? ' on' : ''), onClick: () => { pick = k; draw(); } }, ZOOM_LABELS[k])));
    draw();
    modal({ title: 'Zoom en momentos fuertes',
      body: h('div', { class: 'col' }, h('p', { class: 'hint' }, 'Busco los gritos, risas y golpes del clip y hago un zoom corto en cada uno, como en los Shorts.'),
        h('div', { class: 'row' }, h('span', { class: 'small muted' }, 'Intensidad'), seg)),
      actions: [{ label: 'Cancelar' }, { label: 'Aplicar zoom', primary: true, onClick: () => { done = true; res(pick); } }],
      onClose: () => { if (!done) res(null); } });
  });
  if (!level) return;
  let r;
  try { r = await api(`/api/assets/${clip.asset}/strong-moments`, { method: 'POST', body: { start: clip.in, end: clip.in + srcSpan(clip) } }); }
  catch (e) { return toast(e.message, 'err'); }
  const current = clipById(clip.id);
  if (!current) return toast('El clip ya no está en la línea de tiempo.', 'err');
  const keys = zoomKeys(r.moments || [], current, level);
  if (!keys.length) return toast('No encontré momentos fuertes en este clip.');
  change(() => { current.kf = { ...(current.kf || {}), scale: keys }; });
  const n = keys.filter(k => k[2] === 'out').length;
  toast(`Listo: ${n} zoom${n > 1 ? 's' : ''} en los momentos fuertes. Ctrl+Z lo deshace.`, 'ok');
}
export function clearReframe(clip) { change(() => { clip.keys = null; }); }

// ---------- escenas ----------
export async function detectScenes(asset, threshold = .32) {
  const r = await runJob('Detectando escenas…', `/api/assets/${asset.id}/scenes`, { threshold });
  return r.times;
}
export function splitAtScenes(clip, times) {
  const pts = times.filter(t => t > clip.in + .3 && t < clip.in + srcSpan(clip) - .3).map(t => clip.start + (t - clip.in) / (clip.speed || 1)).sort((a, b) => b - a);
  if (!pts.length) return toast('No hay cortes de escena dentro de este clip.');
  import('./store.js').then(({ splitClip, snapshot, touch }) => {
    snapshot();
    let id = clip.id;
    // dividir de atrás hacia adelante sobre el mismo clip
    for (const t of pts) splitClip(id, t, true);
    touch(); toast(`${pts.length} cortes hechos.`, 'ok');
  });
}

// ---------- plantillas / layouts ----------
function resetLook(c) { c.frame = null; c.crop = null; c.keys = null; c.x = .5; c.y = .5; c.scale = 1; c.rot = 0; }
// The streamer's webcam box in the clip, or null when there is none (or the search fails: then it is marked by hand).
async function findFacecam(c) {
  const span = srcSpan(c);
  toast('Buscando la cámara del streamer…');
  try {
    const r = await api(`/api/assets/${c.asset}/facecam`, { method: 'POST', body: { start: c.in, end: c.in + span } });
    return r && r.box ? { box: r.box, t: c.in + span / 2 } : null;
  } catch (e) { return null; }
}
export async function applyLayout(kind) {
  const c = selClip();
  if (!c || c.type !== 'video') return toast('Seleccioná primero un clip de video en la línea de tiempo.');
  const a = assetById(c.asset);
  if (kind === 'fill' || kind === 'fit') { change(() => { resetLook(c); c.fit = kind; }); return; }
  if (kind === 'blur') {
    change(p => {
      resetLook(c); c.fit = 'fit';
      const i = p.tracks.findIndex(t => t.id === c.track);
      const bt = { id: uid(), kind: 'video', name: 'Fondo' };
      p.tracks.splice(i + 1, 0, bt);
      const bg = clone(c); bg.id = uid(); bg.track = bt.id; bg.fit = 'fill'; bg.scale = 1.15; bg.mute = true; bg.fx = { blur: 3, bright: -.08 };
      p.clips.push(bg);
    });
    return;
  }
  if (kind === 'stack' || kind === 'two') {
    const share = kind === 'stack' ? .35 : .5;
    const [W, H] = canvasDims();
    const t0 = c.in + Math.min(srcSpan(c) / 2, Math.max(0, (S.t - c.start) * (c.speed || 1)));
    let A, B;
    try {
      // Streamer: look for the webcam box first, so it only needs a confirmation; otherwise it is marked by hand as before.
      const cam = kind === 'stack' ? await findFacecam(c) : null;
      A = await cropDialog(a, cam ? cam.t : t0, W / (H * share),
        cam ? 'Encontré la cámara: revisá el recuadro y confirmá' : kind === 'stack' ? 'Marcá SOLO la cámara / al streamer (llenará toda la parte de arriba)' : 'Marcá la persona de ARRIBA',
        false, kind === 'stack', cam ? { initial: cam.box, okLabel: 'Usar esta cámara' } : {});
      B = await cropDialog(a, t0, W / (H * (1 - share)), kind === 'stack' ? 'Marcá el juego (llenará toda la parte de abajo)' : 'Marcá la persona de ABAJO', true);
    } catch (e) { return; }
    change(p => {
      const overlayName = kind === 'stack' ? 'Cámara' : 'Persona 2';
      const oldTrack = p.tracks.find(t => t.id !== c.track && t.kind === 'video' && t.name === overlayName);
      if (oldTrack) {
        const oldClips = p.clips.filter(x => x.track === oldTrack.id);
        if (oldClips.length === 1 && oldClips[0].asset === c.asset) {
          p.clips = p.clips.filter(x => x.track !== oldTrack.id);
          p.tracks = p.tracks.filter(t => t.id !== oldTrack.id);
        }
      }
      resetLook(c); c.fit = 'fill';
      c.frame = { w: 1, h: 1 - share }; c.y = share + (1 - share) / 2; c.crop = B;
      const tt = { id: uid(), kind: 'video', name: overlayName };
      p.tracks.splice(p.tracks.findIndex(t => t.id === c.track), 0, tt);
      const top = clone(c); top.id = uid(); top.track = tt.id; top.frame = { w: 1, h: share }; top.y = share / 2; top.crop = A; top.mute = true;
      p.clips.push(top);
    });
    toast('Layout aplicado. Podés ajustar cada parte seleccionándola.', 'ok');
  }
}

// ---------- lista de cortes (CSV / EDL) ----------
export function exportCutList(format = 'csv') {
  if (!S.p) return;
  const text = format === 'edl' ? toEDL(S.p, S.assets) : toCSV(S.p, S.assets);
  if (text.split(/\r\n/).filter(Boolean).length <= (format === 'edl' ? 2 : 1)) return toast('No hay clips de video, audio o imagen para exportar.');
  const base = (S.p.name || 'proyecto').replace(/[^\w\- ]+/g, '').trim() || 'proyecto';
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([format === 'csv' ? '\uFEFF' + text : text], { type: format === 'csv' ? 'text/csv' : 'text/plain' }));
  a.download = `${base} - cortes.${format}`;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

// Adds the cuts of a CSV/EDL file after the current end of the timeline, in one undo step.
export async function importCutList(file) {
  if (!file || !S.p) return;
  if (file.size > MAX_BYTES) return toast('El archivo es demasiado grande (máximo 1 MB).', 'err');
  let rows;
  try { rows = parseCutList(await file.text(), file.name, S.p.fps || 30); } catch (e) { return toast(e.message, 'err', 6000); }
  const { placed, missing } = matchAssets(rows, S.assets.filter(x => !x.missing));
  const names = missing.slice(0, 3).join(', ') + (missing.length > 3 ? ` y ${missing.length - 3} más` : '');
  if (!placed.length) return toast(`No encontré en la biblioteca los medios de la lista (${names}). Importalos primero con el mismo nombre.`, 'err', 6000);
  // Work out every clip first: a list where nothing fits must not leave an empty undo step.
  const offset = duration(), todo = [];
  let outside = 0;
  for (const { row, asset } of placed) {
    const full = asset.kind === 'image' ? Infinity : (asset.duration_ms || 0) / 1000;
    const out = Math.min(row.out, full);
    if (!(out - row.in >= .05)) { outside++; continue; }
    todo.push({ row, asset, out });
  }
  const added = todo.length;
  if (added) change(p => {
    for (const { row, asset, out } of todo) {
      const kind = asset.kind === 'audio' ? 'audio' : 'video';
      const trackId = row.track ? ensureTrack(kind, row.track).id : undefined;
      placeAssetClip(p, asset, { t: offset + row.start, trackId, in: asset.kind === 'image' ? 0 : row.in, dur: (out - row.in) / row.speed, speed: row.speed });
    }
  });
  const notes = [missing.length ? `faltan en la biblioteca: ${names}` : '', outside ? `${outside} fuera de la duración del medio` : ''].filter(Boolean);
  toast(`Importé ${added} corte${added === 1 ? '' : 's'}${notes.length ? ' · ' + notes.join(' · ') : ''}.`, notes.length ? '' : 'ok', 6000);
}
export function pickCutList() {
  const input = Object.assign(document.createElement('input'), { type: 'file', accept: '.csv,.edl,.txt' });
  input.addEventListener('change', () => importCutList(input.files[0]));
  input.click();
}

// ---------- sound effects ----------
// Adds a built-in effect on the "Efectos" audio track at the clip's start, as one undo step.
export async function addSoundEffect(clip, name) {
  try {
    const { asset_id } = await api(`/api/sfx/${encodeURIComponent(name)}`, { method: 'POST' });
    if (!assetById(asset_id)) await loadAssets();
    const asset = assetById(asset_id);
    if (!asset) throw new Error('No encontré el efecto en la biblioteca.');
    let id;
    change(p => { id = placeAssetClip(p, asset, { t: clip.start, trackId: ensureTrack('audio', 'Efectos').id }).id; });
    toast(`Efecto «${SFX_LABELS[name] || name}» agregado`);
    return id;
  } catch (e) {
    toast(e.message, 'err');
    return null;
  }
}

// ---------- auto-pacing ----------
// Cuts the clip every few seconds and alternates a punch-in zoom (optionally a short zoomed hook first), as one undo step.
export function autoPace(clip) {
  clip = clip || selClip();
  if (!clip || (clip.type !== 'video' && clip.type !== 'image')) return toast('Seleccioná un clip de video o imagen.');
  const clipId = clip.id, saved = { ...PACING_DEFAULTS, ...(S.settings.pacing || {}) };
  const every = h('input', { type: 'number', min: 1, max: 10, step: .5, value: saved.every, class: 'inp' });
  const zoom = h('input', { type: 'number', min: 5, max: 50, step: 1, value: Math.round((saved.zoom - 1) * 100), class: 'inp' });
  const hook = h('input', { type: 'checkbox', checked: saved.hook });
  const summary = h('p', { class: 'hint', 'aria-live': 'polite' });
  const opts = () => ({ every: +every.value, zoom: 1 + (+zoom.value) / 100, hook: hook.checked });
  const current = () => clipById(clipId);
  const draw = () => {
    const c = current(), plan = c && pacingPlan(c, opts());
    S.silenceMarks = plan ? plan.cuts.map(t => [t, t + .04]) : null; emit('marks');
    summary.textContent = !plan ? 'El clip ya no está en la línea de tiempo.'
      : plan.cuts.length ? `Se harán ${plan.cuts.length} cortes y ${plan.scales.filter(s => s !== (c.scale || 1)).length} tramos con zoom.` : 'El clip es demasiado corto para este ritmo.';
  };
  const apply = () => {
    const c = current();
    if (!c) { toast('El clip ya no está en la línea de tiempo.', 'err'); return false; }
    const o = opts(), plan = pacingPlan(c, o);
    if (!plan.cuts.length) { toast('El clip es demasiado corto para este ritmo.'); return false; }
    S.settings.pacing = { every: o.every, zoom: o.zoom, hook: o.hook }; saveSettings();
    change(() => {
      let id = c.id;
      const ids = [id];
      for (const t of plan.cuts) { id = splitClip(id, t, true); if (!id) break; ids.push(id); }
      ids.forEach((k, i) => { const seg = clipById(k); if (seg && plan.scales[i] != null) seg.scale = plan.scales[i]; });
    });
    toast(`Auto-ritmo aplicado: ${plan.cuts.length} cortes.`, 'ok');
  };
  [every, zoom, hook].forEach(el => el.addEventListener('input', draw));
  modal({ title: 'Auto-ritmo', wide: true,
    body: h('div', {},
      h('div', { class: 'row mb sil-opts' }, labelFor('Cortar cada (s)', every), every, labelFor('Zoom (%)', zoom), zoom, labelFor('Gancho al inicio', hook), hook),
      h('p', { class: 'hint' }, 'Corta el clip cada pocos segundos y alterna un zoom de acercamiento para mantener la atención. El gancho hace el primer tramo más corto y ya con zoom. La duración total no cambia.'),
      summary),
    actions: [{ label: 'Cancelar' }, { label: 'Aplicar auto-ritmo', primary: true, onClick: apply }],
    onClose: () => { S.silenceMarks = null; emit('marks'); } });
  draw();
}

// ---------- voice-over (local text-to-speech with Piper) ----------
export async function openVoiceOver() {
  let info;
  try { info = await api('/api/tts/voices'); } catch (e) { return toast(e.message, 'err'); }
  if (!info.available) {
    return modal({ title: 'Voz en off', body: h('div', {},
      h('p', {}, 'Para generar voz en off hace falta Piper, el motor de voz local (gratis y sin internet una vez instalado).'),
      h('p', { class: 'hint' }, 'Instalalo una vez desde la carpeta del programa con:'),
      h('pre', {}, '.venv\\Scripts\\python -m pip install -r requirements-tts.txt'),
      h('p', { class: 'hint' }, 'Después reiniciá ClipForge Studio.')),
      actions: [{ label: 'Cerrar', primary: true }] });
  }
  const saved = S.settings.tts || {}, sel = selClip();
  const text = h('textarea', { rows: 6, maxlength: 5000, placeholder: 'Escribí lo que querés que diga la voz…' }, sel && sel.type === 'text' ? sel.text.content : '');
  const voice = h('select', {});
  const speed = h('input', { type: 'number', min: .5, max: 2, step: .05, value: saved.speed || 1, class: 'inp' });
  const dl = h('button', { class: 'btn sm' }, 'Descargar voz');
  const note = h('p', { class: 'hint', 'aria-live': 'polite' });
  const fill = () => {
    const cur = voice.value || saved.voice || info.voices[0].id;
    voice.replaceChildren(...info.voices.map(v => h('option', { value: v.id, selected: v.id === cur }, v.installed ? v.label : `${v.label} · sin descargar (~${v.size_mb} MB)`)));
    const v = info.voices.find(x => x.id === voice.value);
    dl.hidden = !v || v.installed;
    note.textContent = v && !v.installed ? 'Esta voz se descarga una sola vez; después funciona sin internet.' : '';
  };
  voice.addEventListener('change', fill);
  dl.addEventListener('click', async () => {
    dl.disabled = true;
    try { await runJob('Descargando voz…', `/api/tts/voices/${encodeURIComponent(voice.value)}/download`, {}); info = await api('/api/tts/voices'); fill(); }
    catch (e) { /* runJob already showed the error */ }
    finally { dl.disabled = false; }
  });
  const generate = async () => {
    const v = info.voices.find(x => x.id === voice.value);
    if (!text.value.trim()) { toast('Escribí el texto que querés escuchar.'); return false; }
    if (!v || !v.installed) { toast('Primero descargá esa voz.'); return false; }
    S.settings.tts = { voice: voice.value, speed: +speed.value }; saveSettings();
    const at = S.t;
    try {
      const r = await runJob('Generando voz…', '/api/tts', { text: text.value, voice: voice.value, speed: +speed.value });
      await loadAssets();
      const asset = assetById(r.asset_id);
      if (!asset) throw new Error('No encontré el audio generado en la biblioteca.');
      let id;
      change(p => { id = placeAssetClip(p, asset, { t: at, trackId: ensureTrack('audio', 'Voz en off').id }).id; });
      S.sel = id; emit('select');
      toast('Voz en off agregada en el cursor.', 'ok');
    } catch (e) { return false; }
  };
  modal({ title: 'Voz en off', wide: true,
    body: h('div', {}, labelFor('Texto', text), text,
      h('div', { class: 'row mt' }, labelFor('Voz', voice), voice, dl, labelFor('Velocidad', speed), speed),
      note, h('p', { class: 'hint' }, 'La voz se genera en tu PC con Piper y se agrega en la pista “Voz en off”, en la posición del cursor.')),
    actions: [{ label: 'Cancelar' }, { label: 'Generar e insertar', primary: true, onClick: generate }] });
  fill();
}

// ---------- timeline context menu ----------
// Every command is { label, key (shortcut hint), why(clip) -> reason it is unavailable or null, run(clip) }.
// The menu, the keyboard shortcuts and the tests all go through the same table, and each run() is ONE undo step.
let clipboard = null;                    // in-app clipboard: a deep copy of one clip
export const clipboardKind = () => clipboard ? kindOf(clipboard) : null;
const FREEZE_SECONDS = 2;
const TEXT_DEFAULT = { content: 'Tu texto', font: 'Arial', size: .05, color: '#ffffff', stroke: '#000000', strokeW: .06, bg: '#000000', bgOpacity: 0, bold: true, italic: false, upper: false, anim: 'none', shadow: 0 };
const trackLockedWhy = trackId => { const tr = trackById(trackId); return tr && tr.locked ? 'La pista está bloqueada.' : null; };
const insideWhy = c => insideClip(c, S.t) ? null : 'Poné el cabezal dentro del clip.';
const hasAudio = c => c.type === 'audio' || (c.type === 'video' && !!(assetById(c.asset) || {}).has_audio);
// «Limpiar voz»: Reducir ruido + Mejorar voz + Normalizar on the selected clip, or on every video with sound, in one undo step.
export function cleanVoice() {
  const free = c => !(trackById(c.track) || {}).locked;
  const targets = voiceTargets(S.p.clips.filter(free), S.sel, hasAudio);
  if (!targets.length) return toast('No encontré clips con voz para limpiar.');
  const todo = targets.filter(c => !isVoiceClean(c));
  if (!todo.length) return toast(targets.length === 1 ? 'Ese clip ya tiene la voz limpia.' : 'Todos los clips ya tienen la voz limpia.');
  const ids = new Set(todo.map(c => c.id));
  change(p => p.clips.forEach(k => { if (ids.has(k.id)) k.audio = cleanVoicePatch(k.audio); }));
  toast(`Listo: voz limpia en ${todo.length} clip${todo.length === 1 ? '' : 's'} (menos ruido, voz más clara y volumen parejo). Ctrl+Z lo deshace.`, 'ok');
}
const nextOnTrack = c => S.p.clips.filter(x => x.track === c.track && x.id !== c.id && x.start > c.start).sort((a, b) => a.start - b.start)[0] || null;
const patchClip = (id, patch) => change(p => { const k = p.clips.find(x => x.id === id); if (k) Object.assign(k, patch); });

// Existing track a paste lands on: the requested one, else the copied clip's own, else any free track of its kind (null = create one).
function pasteTrack(trackId) {
  const kind = kindOf(clipboard), ok = id => { const t = id && trackById(id); return t && t.kind === kind ? t : null; };
  return ok(trackId) || ok(clipboard.track) || S.p.tracks.find(x => x.kind === kind && !x.locked) || null;
}
export function pasteClipboard({ t = S.t, trackId } = {}) {
  if (!clipboard) return toast('No hay nada copiado.');
  const kind = kindOf(clipboard), tr = pasteTrack(trackId);
  if (tr && tr.locked) return toast('La pista está bloqueada.');
  let id;
  change(p => {
    const target = tr || ensureTrack(kind), copy = pasteClip(clipboard, { t, trackId: target.id, id: uid() });
    copy.start = freeStart(target.id, t, copy.dur);
    p.clips.push(copy); id = copy.id;
  });
  select(id);
  return id;
}

export function addTextAt(trackId, t) {
  const tr = trackById(trackId);
  if (!tr || tr.kind !== 'text') return null;
  let id;
  change(p => {
    const c = newClip('text', { start: 0, dur: 3, y: .5, text: clone(TEXT_DEFAULT), track: tr.id });
    c.start = freeStart(tr.id, t, c.dur);
    p.clips.push(c); id = c.id;
  });
  select(id);
  return id;
}

export async function freezeFrame(clip) {
  const t = S.t, srcT = sourceTimeAt(clip, t), assetId = clip.asset, id = clip.id;
  let r;
  try { r = await api(`/api/assets/${assetId}/frame`, { body: { t: srcT } }); } catch (e) { return toast(e.message, 'err'); }
  if (!assetById(r.asset_id)) await loadAssets();
  const asset = assetById(r.asset_id), c = clipById(id);
  if (!asset) return toast('No encontré el fotograma en la biblioteca.', 'err');
  if (!c || c.asset !== assetId || !insideClip(c, t) || Math.abs(sourceTimeAt(c, t) - srcT) > .01) return toast('El clip cambió mientras se extraía el fotograma.', 'err');
  let still;
  change(p => {
    const k = p.clips.find(x => x.id === id), plan = freezePlan(k, p.clips.filter(x => x.track === k.track), t, FREEZE_SECONDS);
    const rightId = splitClip(id, t, true), shift = new Set([rightId, ...plan.shiftIds]);
    for (const o of p.clips) if (shift.has(o.id)) o.start += plan.hold;
    const s = placeAssetClip(p, asset, { t, trackId: k.track, dur: plan.hold });
    Object.assign(s, { fit: k.fit, x: k.x, y: k.y, scale: k.scale, rot: k.rot, opacity: k.opacity, crop: clone(k.crop), frame: clone(k.frame) });
    still = s.id;
  });
  select(still);
  toast('Fotograma congelado (2 s).');
}

export async function saveAudioAs(clip) {
  const a = assetById(clip.asset);
  if (!a) return toast('No encuentro el medio de este clip.', 'err');
  const start = clip.in || 0, dur = Math.min(srcSpan(clip), a.duration_ms / 1000 - start);
  try {
    const res = await runJob('Exportando audio', `/api/assets/${a.id}/audio-range`, { in: start, dur, speed: clip.speed || 1 });
    const link = h('a', { href: `/api/audio-ranges/${res.token}/download`, download: res.name });
    document.body.append(link); link.click(); link.remove();
    toast('Descargando el audio…');
  } catch (e) { /* runJob already told the user */ }
}

export function detachAudio(clip) {
  let id;
  change(p => {
    const v = p.clips.find(x => x.id === clip.id);
    let tr = p.tracks.filter(x => x.kind === 'audio' && !x.locked).find(x => freeStart(x.id, v.start, v.dur) === v.start);
    if (!tr) tr = addTrack('audio');
    const { audio, videoPatch } = detachAudioClip(v, { trackId: tr.id, id: uid() });
    Object.assign(v, videoPatch); p.clips.push(audio); id = audio.id;
  });
  toast('Audio separado en una pista de audio.');
  return id;
}

// ---------- medios derivados: reproducir al revés y estabilizar ----------
export const STABILIZE_LEVELS = [['suave', 'Suave'], ['normal', 'Normal'], ['fuerte', 'Fuerte']];
const applyPatch = (k, patch) => { Object.assign(k, patch); if (!k.derivedFrom) delete k.derivedFrom; };

// Runs the server job on the clip's source range, then points the clip at the new copy in ONE change() (one undo step).
async function deriveClip(clip, kind, label, path, extra = {}) {
  const a = assetById(clip.asset);
  if (!a) return toast('No encuentro el medio de este clip.', 'err');
  const start = clip.in || 0, end = Math.min(start + srcSpan(clip), a.duration_ms / 1000);
  if (!(end - start >= .1)) return toast('El tramo del clip es demasiado corto.', 'err');
  const id = clip.id, assetId = clip.asset;
  let r;
  try { r = await runJob(label, path, { start, end, ...extra }); } catch (e) { return; }   // runJob already told the user
  if (!assetById(r.asset_id)) await loadAssets();
  const c = clipById(id);
  if (!c || c.asset !== assetId || Math.abs((c.in || 0) - start) > .01) return toast('El clip cambió mientras se procesaba. La copia quedó en la biblioteca.', 'err');
  change(p => { const k = p.clips.find(x => x.id === id); applyPatch(k, derivePatch(k, r.asset_id, kind, start, end)); });
  toast(kind === 'reverse' ? 'Listo: el clip se reproduce al revés.' : 'Listo: el clip está estabilizado.', 'ok');
}
// Points the clip back at the media its copy came from (one undo step).
export function restoreDerived(clip) {
  const patch = restorePatch(clip);
  if (patch) change(p => applyPatch(p.clips.find(x => x.id === clip.id), patch));
}
// Reversing a reversed clip returns to the original media instead of reversing twice.
export function reverseClip(clip) {
  if (derivedKind(clip) === 'reverse') return restoreDerived(clip);
  return deriveClip(clip, 'reverse', 'Invirtiendo el clip…', `/api/assets/${clip.asset}/reverse`);
}
export function stabilizeClip(clip, strength) {
  if (derivedKind(clip) === 'stabilize') return restoreDerived(clip);
  const level = STABILIZE_LEVELS.some(l => l[0] === strength) ? strength : 'normal';
  return deriveClip(clip, 'stabilize', 'Estabilizando el clip…', `/api/assets/${clip.asset}/stabilize`, { strength: level });
}
const derivedWhy = (c, kinds) => !kinds.includes(c.type) ? (kinds.length === 1 ? 'Solo para clips de video.' : 'Solo para video y audio.')
  : trackLockedWhy(c.track) || ((assetById(c.asset) || {}).missing ? 'El archivo del medio ya no existe.' : null);

export const CLIP_COMMANDS = {
  copy: { label: 'Copiar', key: 'Ctrl+C', why: () => null, run: c => { clipboard = clone(c); toast('Clip copiado'); } },
  duplicate: { label: 'Duplicar', key: 'Ctrl+D', why: c => trackLockedWhy(c.track), run: c => duplicateClip(c.id) },
  paste: { label: 'Pegar', key: 'Ctrl+V', why: c => { if (!clipboard) return 'No hay nada copiado.'; const tr = pasteTrack(c && c.track); return tr && tr.locked ? 'La pista está bloqueada.' : null; },
    run: c => pasteClipboard({ trackId: c ? c.track : undefined }) },
  split: { label: 'Dividir en el cabezal', key: 'Ctrl+B', why: c => trackLockedWhy(c.track) || (c.type === 'caption' ? 'Los subtítulos no se dividen.' : insideWhy(c)), run: c => splitClip(c.id, S.t) },
  trimLeft: { label: 'Cortar a la izquierda del cabezal', key: 'Q', why: c => trackLockedWhy(c.track) || (c.type === 'caption' ? 'No disponible para subtítulos.' : insideWhy(c)),
    run: c => { const p = trimLeft(c, S.t); if (p) patchClip(c.id, p); } },
  trimRight: { label: 'Cortar a la derecha del cabezal', key: 'W', why: c => trackLockedWhy(c.track) || (c.type === 'caption' ? 'No disponible para subtítulos.' : insideWhy(c)),
    run: c => { const p = trimRight(c, S.t); if (p) patchClip(c.id, p); } },
  join: { label: 'Unir con el siguiente', key: '', why: c => trackLockedWhy(c.track) || joinBlocker(c, nextOnTrack(c), fps()),
    run: c => { const n = nextOnTrack(c), p = join(c, n, fps()); if (!p) return;
      change(proj => { Object.assign(proj.clips.find(x => x.id === c.id), p); proj.clips = proj.clips.filter(x => x.id !== n.id); }); } },
  freeze: { label: 'Congelar fotograma', key: 'F', why: c => c.type !== 'video' ? 'Solo para clips de video.' : trackLockedWhy(c.track) || insideWhy(c) || ((assetById(c.asset) || {}).missing ? 'El archivo del video ya no existe.' : null), run: c => freezeFrame(c) },
  fit: { label: 'Ajustar al cuadro', key: '', why: c => !['video', 'image'].includes(c.type) ? 'Solo para video e imágenes.' : trackLockedWhy(c.track) || (c.fit === 'fit' ? 'Ya está ajustado al cuadro.' : null), run: c => patchClip(c.id, { fit: 'fit' }) },
  fill: { label: 'Rellenar cuadro', key: '', why: c => !['video', 'image'].includes(c.type) ? 'Solo para video e imágenes.' : trackLockedWhy(c.track) || (c.fit !== 'fit' ? 'Ya rellena el cuadro.' : null), run: c => patchClip(c.id, { fit: 'fill' }) },
  reverse: { label: c => derivedKind(c) === 'reverse' ? 'Volver al sentido original' : 'Reproducir al revés', key: '', why: c => derivedWhy(c, ['video', 'audio']), run: c => reverseClip(c) },
  stabilize: { label: c => derivedKind(c) === 'stabilize' ? 'Quitar estabilización' : 'Estabilizar', key: '', why: c => derivedWhy(c, ['video']), run: c => stabilizeClip(c, S.settings.stabilize || 'normal') },
  detach: { label: 'Separar audio', key: '', why: c => c.type !== 'video' ? 'Solo para clips de video.' : !hasAudio(c) ? 'Este video no tiene audio.' : c.mute ? 'Este clip ya está sin audio.' : trackLockedWhy(c.track), run: c => detachAudio(c) },
  saveAudio: { label: 'Guardar audio como…', key: '', why: c => hasAudio(c) ? null : 'Este clip no tiene audio.', run: c => saveAudioAs(c) },
  captions: { label: 'Generar subtítulos', key: '', why: c => c.type === 'video' && hasAudio(c) ? null : 'Solo para videos con audio.', run: () => autoCaptions() },
  mute: { label: c => c && c.mute ? 'Activar sonido' : 'Silenciar', key: 'M', why: c => !hasAudio(c) ? 'Este clip no tiene audio.' : trackLockedWhy(c.track), run: c => patchClip(c.id, { mute: !c.mute }) },
  lock: { label: c => (trackById(c.track) || {}).locked ? 'Desbloquear pista' : 'Bloquear pista', key: '', why: () => null, run: c => toggleTrackFlag(c.track, 'locked') },
  remove: { label: 'Eliminar', key: 'Supr', why: c => trackLockedWhy(c.track), run: c => removeSelection(c.id, S.ripple) },
  silences: { label: 'Quitar silencios', key: '', why: c => c.type === 'video' && hasAudio(c) ? trackLockedWhy(c.track) : 'Solo para videos con audio.', run: c => removeSilences(c) },
  retakes: { label: 'Quitar tomas repetidas', key: '', why: c => c.type === 'video' && hasAudio(c) ? trackLockedWhy(c.track) : 'Solo para videos con audio.', run: c => removeRetakes(c) },
  pace: { label: 'Auto-ritmo', key: '', why: c => c.type === 'video' ? trackLockedWhy(c.track) : 'Solo para clips de video.', run: c => autoPace(c) },
};
export function toggleTrackFlag(trackId, flag) { change(p => { const t = p.tracks.find(x => x.id === trackId); if (t) t[flag] = !t[flag]; }); }

// Runs a menu item on a clip and says why when it cannot (shortcuts.js maps keys to these names).
export function runClipCommand(name, clip) {
  const cmd = CLIP_COMMANDS[name];
  if (!clip && name !== 'paste') return toast('Seleccioná un clip primero.');
  const why = cmd.why(clip);
  if (why) return toast(why);
  return cmd.run(clip);
}
