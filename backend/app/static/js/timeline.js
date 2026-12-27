import { volumeAt, S, on, emit, change, snapshot, touch, select, clipById, trackById, assetById, endOf, duration, srcSpan, kindOf, isMedia,
  freeStart, splitClip, clearTimeline, undo, redo, dropAssetClip, addTrack, removeTrackIfEmpty, topVideoAt, fps, saveSettings,
  trimBounds, dropUnchangedSnapshot, flushRecoveryDraft, selectedIds, setSelection, removeSelection, tracksWithClips, dropEmptiedTracks } from './store.js';
import { $, h, icon, hydrate, clamp, fmtDur, fmtTC, modal, toast, confirmBox } from './util.js';
import { seek, toggle } from './preview.js';
import { openClipMenu, openLaneMenu } from './ctxmenu.js';
import { PROPS, sliceKf } from './keyframes.js';
import { rampOf, sliceRamp } from './speedramp.js';
import { canAppend, insertPoint, reorderDrop } from './reorder.js';
import { marqueeHits, toggleId, selectableIds, clampGroupDelta } from './selection.js';
import { edgeScrollSpeed } from './autoscroll.js';
import { beatsFor, beatSnapTargets, clipBeatTimes, loadBeats, thinMarks } from './beats.js';

const HEAD = 176;
const LANE_H = { video: 106, audio: 46, text: 38 };
const SPRITE_FRAME_PX = 112;
const scroller = $('#tl-scroll'), inner = $('#tl-inner'), toolbar = $('#tl-toolbar');
const peaksCache = {};
let ph, snapLine, tt, playBtn, spriteRefreshPending = false;

// ---------- barra de herramientas ----------
function tb(ic, title, fn, id) { return h('button', { class: 'tb', title, id, onClick: fn }, icon(ic)); }
async function clearTimelineFromToolbar() {
  if (!S.p?.clips?.length) return toast('La línea de tiempo ya está vacía.');
  const confirmed = await confirmBox('Vaciar línea de tiempo',
    'Se quitarán los clips de todas las pistas. Los medios importados y la configuración del proyecto se conservarán. Podés recuperar los clips con Deshacer.',
    'Vaciar');
  if (confirmed && clearTimeline()) toast('Línea de tiempo vaciada. Podés recuperar los clips con Deshacer.', 'ok');
}
export function buildToolbar() {
  tt = h('span', { class: 'tt' }, '00:00 / 00:00');
  playBtn = tb('play', 'Reproducir (Espacio)', toggle);
  const zoom = h('input', { type: 'range', min: 0, max: 100, step: 1, value: ppsToSlider(S.pps), title: 'Zoom', id: 'zoom-range',
    onInput: e => setZoom(sliderToPps(+e.target.value)) });
  toolbar.append(
    h('button', { class: 'btn pri', onClick: () => emit('import-files') }, icon('plus'), 'Importar medios'),
    h('span', { class: 'sep' }), playBtn, tt, h('span', { class: 'sep' }),
    tb('scissors', 'Dividir en el cursor (S)', splitAtPlayhead, 'tb-split'),
    tb('trash', 'Eliminar (Supr)', () => deleteSel(false), 'tb-del'),
    h('button', { class: 'btn sm danger', id: 'tb-clear', title: 'Quitar todos los clips de la línea de tiempo', onClick: clearTimelineFromToolbar }, icon('trash'), 'Vaciar'),
    tb('copy', 'Duplicar (Ctrl+D)', () => emit('duplicate')),
    tb('undo', 'Deshacer (Ctrl+Z)', undo), tb('redo', 'Rehacer (Ctrl+Y)', redo),
    h('span', { class: 'sep' }),
    h('button', { class: 'tb' + (S.snap ? ' on' : ''), id: 'tb-snap', title: 'Imán: pegar a bordes y cursor', onClick: e => { S.snap = !S.snap; S.settings.snap = S.snap; saveSettings(); e.currentTarget.classList.toggle('on', S.snap); } }, icon('magnet')),
    h('button', { class: 'tb' + (S.ripple ? ' on' : ''), id: 'tb-ripple', title: 'Eliminar cerrando el hueco', onClick: e => { S.ripple = !S.ripple; e.currentTarget.classList.toggle('on', S.ripple); } }, icon('ripple')),
    h('span', { class: 'sep' }),
    h('button', { class: 'btn sm', title: 'Agregar pista', onClick: addTrackDialog }, icon('plus'), 'Pista'),
    h('span', { style: { flex: 1 } }),
    tb('zoomout', 'Alejar (-)', () => setZoom(S.pps / 1.3)), zoom, tb('zoomin', 'Acercar (+)', () => setZoom(S.pps * 1.3)),
    tb('fit', 'Ajustar a la ventana', fitZoom));
  hydrate(toolbar);
}
const sliderToPps = v => 8 * Math.pow(60, v / 100);
const ppsToSlider = p => Math.round(Math.log(p / 8) / Math.log(60) * 100);
export function setZoom(p) {
  const anchor = S.t, vx = HEAD + anchor * S.pps - scroller.scrollLeft;
  S.pps = clamp(p, 8, 480);
  const z = $('#zoom-range'); if (z) z.value = ppsToSlider(S.pps);
  renderTimeline();
  scroller.scrollLeft = Math.max(0, HEAD + anchor * S.pps - vx);
}
export function fitZoom() { setZoom((scroller.clientWidth - HEAD - 60) / Math.max(5, duration())); scroller.scrollLeft = 0; }
function addTrackDialog() {
  let m;
  const pick = k => { change(() => addTrack(k)); m.close(); };
  m = modal({ title: 'Agregar pista', body: h('div', { class: 'col' },
    h('button', { class: 'btn block', onClick: () => pick('video') }, icon('film'), 'Video / imagen (capa superior)'),
    h('button', { class: 'btn block', onClick: () => pick('audio') }, icon('wave'), 'Audio (música, voz)'),
    h('button', { class: 'btn block', onClick: () => pick('text') }, icon('type'), 'Texto y subtítulos')) });
}

export function splitAtPlayhead() {
  const c = S.sel ? clipById(S.sel) : topVideoAt(S.t);
  if (!c) return toast('Seleccioná un clip o poné el cursor sobre uno.');
  const rid = splitClip(c.id, S.t);
  if (!rid) toast('El cursor tiene que estar dentro del clip.');
}
export function deleteSel(ripple) {
  if (!S.sel) return;
  removeSelection(S.sel, ripple || S.ripple);
}
export function selectAll() {
  if (!S.p) return;
  const ids = selectableIds(S.p.clips, S.p.tracks);
  if (ids.length) setSelection(ids); else select(null);
}

// ---------- ondas de audio ----------
function loadPeaks(aid) {
  if (peaksCache[aid]) return peaksCache[aid];
  peaksCache[aid] = 'loading';
  fetch(`/api/assets/${aid}/peaks`).then(async r => {
    if (!r.ok) throw new Error('Waveform request failed');
    const data = await r.json();
    if (!data || !Array.isArray(data.peaks) || !Number.isFinite(data.per_sec) || data.per_sec <= 0 || !data.peaks.every(Number.isFinite)) {
      throw new Error('Invalid waveform response');
    }
    peaksCache[aid] = data;
    renderTimeline();
  }).catch(() => { peaksCache[aid] = { peaks: [], per_sec: 20 }; renderTimeline(); });
  return 'loading';
}
function drawWave(canvas, c, w) {
  const pk = peaksCache[c.asset];
  if (!pk || pk === 'loading' || !pk.peaks.length) return;
  const W = Math.min(Math.round(w), 3000), H = canvas.height = 40; canvas.width = W;
  const g = canvas.getContext('2d');
  g.fillStyle = c.type === 'audio' ? 'rgba(170,255,240,.85)' : 'rgba(145,188,255,.85)';
  const sp = srcSpan(c);
  for (let x = 0; x < W; x += 2) {
    const a = Math.floor((c.in + x / W * sp) * pk.per_sec), b = Math.max(a + 1, Math.floor((c.in + (x + 2) / W * sp) * pk.per_sec));
    let m = 0; for (let i = a; i < b && i < pk.peaks.length; i++) m = Math.max(m, pk.peaks[i]);
    const hh = Math.max(1, m / 99 * H);
    g.fillRect(x, H - hh, 1.4, hh);
  }
}

// ---------- render ----------
const STEPS = [.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800];
function clipLabel(c) {
  const a = assetById(c.asset);
  if (c.type === 'text') return (c.text && c.text.content || 'Texto').split('\n')[0];
  if (c.type === 'caption') return c.caption.words.map(w => w[0]).join(' ');
  if (c.type === 'shape') return 'Forma';
  return (a ? a.name : 'Medio') + (c.ramp && rampOf(c) ? '  rampa' : c.speed && c.speed !== 1 ? `  ${c.speed}x` : '');
}
export function renderTimeline() {
  if (!S.p) return;
  const pps = S.pps;
  const totalS = Math.max(duration() + 20, (scroller.clientWidth - HEAD) / pps);
  const bodyW = Math.ceil(totalS * pps);
  const keepTop = scroller.scrollTop;   // emptying the container collapses its height and would reset the vertical scroll (a drag between tracks lost its place)
  inner.innerHTML = ''; inner.style.width = (HEAD + bodyW) + 'px';
  // regla
  const step = STEPS.find(s => s * pps >= 90) || 1800;
  const rb = h('div', { class: 'tl-body', style: { width: bodyW + 'px' } });
  for (let t = 0; t <= totalS; t += step) {
    rb.append(h('div', { class: 'tick', style: { left: t * pps + 'px' } }, step < 1 && t % 1 ? fmtDur(Math.floor(t)) + '.5' : fmtDur(t)));
    const sub = step >= 10 ? 5 : step >= 2 ? 4 : 2;
    for (let k = 1; k < sub; k++) rb.append(h('div', { class: 'tick minor', style: { left: (t + step * k / sub) * pps + 'px' } }));
  }
  for (const [a, b] of S.silenceMarks || []) rb.append(h('div', { class: 'sil-mark', title: 'Tramo a quitar', style: { left: a * pps + 'px', width: Math.max(2, (b - a) * pps) + 'px' } }));
  rb.append(h('div', { class: 'rph' }));
  rb.addEventListener('pointerdown', e => {
    e.preventDefault();
    let cx = e.clientX, run = true;
    const loop = () => {
      if (!run) return;
      const sr = scroller.getBoundingClientRect();
      const v = edgeScrollSpeed(cx, sr.left + HEAD, sr.right);   // auto-desplazamiento al llegar a los bordes
      if (v) scroller.scrollLeft += v;
      seek((cx - (inner.getBoundingClientRect().left + HEAD)) / S.pps);
      requestAnimationFrame(loop);
    };
    const mv = ev => { cx = ev.clientX; };
    const up = () => {
      run = false;
      window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up); window.removeEventListener('blur', up);
    };
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up); window.addEventListener('blur', up);
    loop();
  });
  inner.append(h('div', { class: 'tl-row ruler' }, h('div', { class: 'tl-head' }), rb));
  // pistas
  for (const tr of S.p.tracks) inner.append(lane(tr, bodyW));
  if (!S.p.clips.length) inner.append(h('div', { class: 'tl-empty' }, 'Arrastrá medios acá o tocá + en la biblioteca'));
  snapLine = h('div', { class: 'snapline' }); ph = h('div', { id: 'playhead' });
  inner.append(snapLine, ph);
  movePlayhead();
  hydrate(inner);
  if (scroller.scrollTop !== keepTop) scroller.scrollTop = keepTop;
}

function lane(tr, bodyW) {
  const k = { video: 'var(--c-video)', audio: 'var(--c-audio)', text: 'var(--c-text)' }[tr.kind];
  const body = h('div', { class: 'tl-body', style: { width: bodyW + 'px', height: LANE_H[tr.kind] + 'px' } });
  const el = h('div', { class: 'tl-row lane' + (tr.locked ? ' locked' : ''), 'data-track': tr.id, style: { height: LANE_H[tr.kind] + 'px' } },
    h('div', { class: 'tl-head', style: { height: LANE_H[tr.kind] + 'px' } },
      h('span', { class: 'k', style: { background: k } }),
      h('span', { class: 'nm', title: 'Doble clic para renombrar', onDblclick: () => { const n = prompt('Nombre de la pista', tr.name); if (n) change(() => { tr.name = n; }); } }, tr.name),
      tr.kind !== 'audio' ? h('button', { class: tr.hidden ? 'on' : '', title: tr.hidden ? 'Mostrar' : 'Ocultar', onClick: () => change(() => { tr.hidden = !tr.hidden; }) }, icon(tr.hidden ? 'eyeoff' : 'eye')) : null,
      tr.kind !== 'text' ? h('button', { class: tr.muted ? 'on' : '', title: tr.muted ? 'Activar audio' : 'Silenciar', onClick: () => change(() => { tr.muted = !tr.muted; }) }, icon(tr.muted ? 'volmute' : 'vol')) : null,
      h('button', { class: tr.locked ? 'on' : '', title: tr.locked ? 'Desbloquear' : 'Bloquear', onClick: () => change(() => { tr.locked = !tr.locked; }) }, icon(tr.locked ? 'lock' : 'unlock')),
      h('button', { title: 'Eliminar pista', onClick: () => delTrack(tr) }, icon('x'))),
    body);
  for (const c of S.p.clips.filter(x => x.track === tr.id)) body.append(clipEl(c, tr));
  body.addEventListener('pointerdown', e => { if (e.target === body) startMarquee(e); });
  body.addEventListener('contextmenu', e => {
    if (e.target !== body) return;
    e.preventDefault();
    openLaneMenu(tr.id, Math.max(0, (e.clientX - body.getBoundingClientRect().left) / S.pps), { x: e.clientX, y: e.clientY, focusBack: () => $('#tl-scroll') });
  });
  body.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('application/x-cf-asset') && !tr.locked) { e.preventDefault(); el.classList.add('drop-ok'); } });
  body.addEventListener('dragleave', () => el.classList.remove('drop-ok'));
  body.addEventListener('drop', e => {
    el.classList.remove('drop-ok');
    const id = e.dataTransfer.getData('application/x-cf-asset'); if (!id) return;
    e.preventDefault();
    const a = assetById(+id); if (!a) return;
    const t = (e.clientX - body.getBoundingClientRect().left) / S.pps;
    dropAssetClip(a, { t, trackId: tr.id });
  });
  return el;
}
async function delTrack(tr) {
  const n = S.p.clips.filter(c => c.track === tr.id).length;
  if (S.p.tracks.filter(t => t.kind === tr.kind).length <= 1 && tr.kind !== 'text') return toast('Tiene que quedar al menos una pista de ese tipo.');
  if (n && !(await confirmBox('Eliminar pista', `Se borran ${n} clip(s) de “${tr.name}”.`, 'Eliminar'))) return;
  change(p => { p.clips = p.clips.filter(c => c.track !== tr.id); p.tracks = p.tracks.filter(t => t.id !== tr.id); });
}

function timelineWindow() {
  const start = Math.max(0, scroller.scrollLeft / S.pps);
  return { start, end: Math.max(start, (scroller.scrollLeft + scroller.clientWidth - HEAD) / S.pps) };
}

function updateClipSprite(el, c, range = timelineWindow()) {
  const sprite = el.querySelector('.sp');
  if (!sprite) return;
  const visibleStart = Math.max(c.start, range.start), visibleEnd = Math.min(endOf(c), range.end);
  if (visibleEnd <= visibleStart) {
    sprite.dataset.spriteKey = '';
    sprite.style.backgroundImage = 'none'; sprite.style.left = '0'; sprite.style.right = 'auto'; sprite.style.width = '0';
    return;
  }
  const speed = rampOf(c) ? srcSpan(c) / c.dur : c.speed || 1, sourceChunk = Math.max(.5, (range.end - range.start) * 1.25 * speed);
  const sourceAtView = c.in + (visibleStart - c.start) * speed;
  const sourceStart = Math.max(c.in, Math.floor(sourceAtView / sourceChunk) * sourceChunk);
  const sourceEnd = Math.min(c.in + srcSpan(c), sourceStart + sourceChunk);
  const startMs = Math.round(sourceStart * 1000), durationMs = Math.max(1, Math.round((sourceEnd - sourceStart) * 1000));
  const step = Math.max(.1, SPRITE_FRAME_PX * speed / S.pps, durationMs / 1000 / 80);
  const stepMs = Math.max(1, Math.round(step * 1000)), frameStep = stepMs / 1000;
  const key = `${c.asset}:${startMs}:${durationMs}:${stepMs}`;
  if (sprite.dataset.spriteKey === key) return;
  sprite.dataset.spriteKey = key;
  sprite.style.left = `${Math.max(0, (startMs / 1000 - c.in) / speed * S.pps)}px`;
  sprite.style.right = 'auto'; sprite.style.width = `${durationMs / 1000 / speed * S.pps}px`;
  sprite.style.backgroundImage = `url(/api/assets/${c.asset}/sprite?start=${(startMs / 1000).toFixed(3)}&duration=${(durationMs / 1000).toFixed(3)}&step=${frameStep.toFixed(3)})`;
  sprite.style.backgroundSize = `${durationMs / 1000 / speed * S.pps}px 100%`;
}

function refreshVisibleSprites() {
  const range = timelineWindow();
  inner.querySelectorAll('.clip.video').forEach(el => {
    const c = clipById(el.dataset.id);
    if (c) updateClipSprite(el, c, range);
  });
}

function scheduleSpriteRefresh() {
  if (spriteRefreshPending) return;
  spriteRefreshPending = true;
  requestAnimationFrame(() => { spriteRefreshPending = false; refreshVisibleSprites(); });
}

const KEY_NAMES = { x: 'Posición X', y: 'Posición Y', scale: 'Escala', rot: 'Rotación', opacity: 'Opacidad' };
// Times (clip-local) where any motion property has a key, with the names of the keyed properties: one mark per time.
export function keyMarks(c) {
  const marks = [];
  for (const prop of PROPS) for (const k of (c.kf && c.kf[prop]) || []) {
    const mark = marks.find(m => Math.abs(m.t - k[0]) < .02);
    if (mark) mark.names.push(KEY_NAMES[prop]); else marks.push({ t: k[0], names: [KEY_NAMES[prop]] });
  }
  return marks.sort((a, b) => a.t - b.t);
}

function clipEl(c, tr) {
  const pps = S.pps, a = assetById(c.asset), w = Math.max(5, c.dur * pps);
  const hasAudio = c.type === 'audio' || (c.type === 'video' && a && a.has_audio);
  const el = h('div', { class: `clip ${c.type}${hasAudio ? ' with-audio' : ''}${selectedIds().includes(c.id) ? ' sel' : ''}${tr.muted ? ' muted' : ''}`, 'data-id': c.id, style: { left: c.start * pps + 'px', width: w + 'px' },
    tabindex: 0, role: 'button', 'aria-label': `${clipLabel(c)}, ${c.start.toFixed(1)} s`,
    // Enter/Space select the clip; on a selected clip they open it like a double click.
    onKeydown: e => { if (e.target !== el || (e.key !== 'Enter' && e.key !== ' ')) return; e.preventDefault(); e.stopPropagation(); if (S.sel === c.id) emit('clip-dblclick', { id: c.id }); else select(c.id); } });
  if (c.type === 'video' && a && a.kind === 'video') {
    el.append(h('div', { class: 'sp' }));
    updateClipSprite(el, c);
  }
  if (c.type === 'image' && a) el.append(h('div', { class: 'sp', style: { backgroundImage: `url(/api/assets/${a.id}/thumb)`, backgroundSize: 'auto 100%' } }));
  if (hasAudio && a) {
    loadPeaks(a.id);
    const waveArea = h('div', { class: 'wave-area' });
    const cv = h('canvas', { class: 'wf' }); waveArea.append(cv);
    const volume = clamp(c.vol ?? 1, 0, 2), volKeys = c.volKeys || [];
    if (!volKeys.length) waveArea.append(h('div', { class: 'vol-line', title: `Volumen del clip: ${Math.round(volume * 100)}%`, style: { top: `${(1 - volume / 2) * 100}%` } }));
    else {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('class', 'vol-envelope'); svg.setAttribute('viewBox', '0 0 100 100'); svg.setAttribute('preserveAspectRatio', 'none');
      const line = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
      line.setAttribute('points', volKeys.map(([time, value]) => `${clamp(time / Math.max(.01, c.dur), 0, 1) * 100},${100 - clamp(value / 2, 0, 1) * 100}`).join(' '));
      line.setAttribute('fill', 'none'); line.setAttribute('stroke', '#8bc7ff'); line.setAttribute('stroke-width', '2');
      svg.append(line); waveArea.append(svg);
    }
    volKeys.forEach(([time, value], index) => waveArea.append(h('div', { class: 'vol-point', 'data-key-index': index,
      title: `${time.toFixed(2)} s · ${Math.round(value * 100)}%`, style: { left: `${clamp(time / Math.max(.01, c.dur), 0, 1) * 100}%`, top: `${(1 - clamp(value, 0, 2) / 2) * 100}%` } })));
    el.append(waveArea);
    requestAnimationFrame(() => drawWave(cv, c, w));
  }
  if (hasAudio && c.beats === true && a) {
    const data = beatsFor(a.id);
    if (!data) loadBeats(a.id, () => { renderTimeline(); emit('inspect-refresh'); });
    else {
      const marks = thinMarks(clipBeatTimes(data.beats, c), 3 / pps);
      if (marks.length) el.append(h('div', { class: 'beat-marks', 'aria-hidden': 'true' }, marks.map(t => h('i', { style: { left: ((t - c.start) * pps) + 'px' } }))));
    }
  }
  const marks = keyMarks(c);
  if (marks.length) el.append(h('div', { class: 'kf-marks', 'aria-hidden': 'true' }, marks.map(m => h('i', { class: 'kf-dia', 'data-t': m.t, title: `${m.t.toFixed(2)} s · ${m.names.join(', ')}`, style: { left: clamp(m.t / Math.max(.01, c.dur), 0, 1) * 100 + '%' } }))));
  el.append(h('div', { class: 'lbl' }, clipLabel(c)));
  if (c.type !== 'caption') el.append(h('div', { class: 'hd l' }));
  el.append(h('div', { class: 'hd r' }));
  el.addEventListener('pointerdown', e => {
    const dia = e.target.closest('.kf-dia');
    if (dia) { e.stopPropagation(); select(c.id); seek(c.start + Number(dia.dataset.t)); return; }   // a key mark seeks to its time
    const mode = e.target.closest('.vol-point') ? 'volume-point' : e.target.closest('.vol-line') ? 'volume' : e.target.classList.contains('hd') ? (e.target.classList.contains('l') ? 'trimL' : 'trimR') : 'move';
    startDrag(e, c.id, mode);
  });
  el.addEventListener('dblclick', () => emit('clip-dblclick', { id: c.id }));
  el.addEventListener('contextmenu', e => {
    e.preventDefault(); e.stopPropagation();
    const ids = selectedIds();
    if (ids.length > 1 && ids.includes(c.id)) setSelection(ids, c.id); else select(c.id);   // inside a multi-selection the menu keeps it
    // From the keyboard (ContextMenu key / Shift+F10) the pointer position is meaningless: anchor on the clip.
    const r = el.getBoundingClientRect(), kbd = e.clientX === 0 && e.clientY === 0;
    openClipMenu(c.id, { x: kbd ? r.left + 8 : e.clientX, y: kbd ? r.bottom : e.clientY, focusBack: () => inner.querySelector(`.clip[data-id="${c.id}"]`) });
  });
  return el;
}


// ---------- arrastre de clips ----------
function snapTargets(excludeId, excludeIds = [excludeId]) {
  const out = [0, S.t], skip = new Set(excludeIds);
  for (const o of S.p.clips) if (!skip.has(o.id)) out.push(o.start, endOf(o));
  out.push(...beatSnapTargets(S.p.clips, excludeId));      // beats of clips with "Ritmo" on
  return out;
}

// ---------- selección con rectángulo ----------
function startMarquee(e) {
  if (e.button !== 0) return;
  e.preventDefault();
  if (document.activeElement && document.activeElement !== document.body && document.activeElement.blur) document.activeElement.blur();
  const additive = e.ctrlKey || e.metaKey || e.shiftKey, base = additive ? selectedIds() : [];
  const ir = inner.getBoundingClientRect(), x0 = e.clientX - ir.left, y0 = e.clientY - ir.top;
  const lanes = [...inner.querySelectorAll('.lane')].filter(l => !(trackById(l.dataset.track) || {}).locked).map(l => {
    const r = l.getBoundingClientRect(); return { id: l.dataset.track, top: r.top - ir.top, height: r.height };
  });
  const box = h('div', { class: 'marquee' });
  let moved = false;
  const move = ev => {
    const x1 = ev.clientX - ir.left, y1 = ev.clientY - ir.top;
    if (!moved && Math.abs(x1 - x0) < 3 && Math.abs(y1 - y0) < 3) return;
    moved = true;
    if (!box.isConnected) inner.append(box);   // a re-render (late waveform, media refresh) drops the rectangle: put it back
    Object.assign(box.style, { left: Math.min(x0, x1) + 'px', top: Math.min(y0, y1) + 'px', width: Math.abs(x1 - x0) + 'px', height: Math.abs(y1 - y0) + 'px' });
    const hits = marqueeHits({ t0: (x0 - HEAD) / S.pps, t1: (x1 - HEAD) / S.pps, y0, y1 }, S.p.clips, lanes);
    const ids = [...base.filter(id => !hits.includes(id)), ...hits];
    if (ids.length) setSelection(ids); else select(null);
  };
  const up = () => {
    for (const [type, fn] of [['pointermove', move], ['pointerup', up], ['pointercancel', up], ['blur', up]]) window.removeEventListener(type, fn);
    box.remove();
    if (!moved && !additive) select(null);   // a plain click on empty space clears the selection
  };
  window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  window.addEventListener('pointercancel', up); window.addEventListener('blur', up);
}
function startDrag(e, id, mode) {
  if (e.button !== 0) return;
  const c0 = clipById(id); if (!c0) return;
  e.stopPropagation();
  if (mode === 'move' && (e.ctrlKey || e.metaKey || e.shiftKey)) {   // Ctrl/Shift+click toggles the clip in the selection
    const t = toggleId(selectedIds(), S.sel, id);
    setSelection(t.ids, t.primary);
    return;
  }
  const tr0 = trackById(c0.track);
  const group = mode === 'move' && selectedIds().length > 1 && selectedIds().includes(id) && !tr0.locked
    ? selectedIds().filter(gid => { const g = clipById(gid); return g && !(trackById(g.track) || {}).locked; }) : null;
  if (group) setSelection(group, id); else select(id);   // pressing inside a multi-selection keeps it so the whole group can be dragged
  if (tr0.locked) return;
  const volumeArea = mode === 'volume' || mode === 'volume-point' ? e.target.closest('.wave-area') : null;
  const volumeRect = volumeArea && volumeArea.getBoundingClientRect();
  const volumeKeyIndex = mode === 'volume-point' ? Number(e.target.closest('.vol-point').dataset.keyIndex) : -1;
  const o = { start: c0.start, dur: c0.dur, in: c0.in, ramp: rampOf(c0), track: c0.track, vol: c0.vol ?? 1, volKeys: c0.volKeys ? c0.volKeys.map(k => [...k]) : null, kf: c0.kf ? JSON.parse(JSON.stringify(c0.kf)) : null };
  const x0 = e.clientX, y0 = e.clientY, thr = 8 / S.pps, tg = snapTargets(id, group || [id]), sp = c0.speed || 1;
  const members = group ? group.map(gid => { const g = clipById(gid); return { id: gid, start: g.start }; }) : null;
  let tracksBefore = null;
  const a = assetById(c0.asset);
  const maxDur = o.ramp ? o.dur : (isMedia(c0) && a && a.duration_ms && !a.loops) ? (a.duration_ms / 1000 - c0.in) / sp : Infinity;
  const bounds = trimBounds(c0);   // a trim never grows into the neighbouring clips
  let moved = false, insertAt = null, mouseAt = null, frame = 0, paintLine = null;
  const clipEl = e.target.closest('.clip'), grab = clipEl ? (x0 - clipEl.getBoundingClientRect().left) / S.pps : 0;   // seconds from the clip's start to the mouse
  const scroll0 = scroller.scrollLeft;   // the timeline may scroll under the pointer during the drag (edge auto-scroll)
  let lastEv = null, edgeFrame = 0;
  const snap = v => { if (!S.snap) return [v, false]; let best = null; for (const t of tg) if (Math.abs(t - v) < thr && (best == null || Math.abs(t - v) < Math.abs(best - v))) best = t; return best == null ? [v, false] : [best, true]; };
  // Held near the left or right edge, the timeline keeps scrolling and the dragged clip (or trim edge) follows it.
  const edgeLoop = () => {
    edgeFrame = 0;
    if (!lastEv || !moved) return;
    const sr = scroller.getBoundingClientRect(), v = edgeScrollSpeed(lastEv.clientX, sr.left + HEAD, sr.right);
    if (!v) return;
    edgeFrame = requestAnimationFrame(edgeLoop);   // scheduled first so move() below does not start a second loop
    const before = scroller.scrollLeft;
    scroller.scrollLeft = Math.max(0, before + v);
    if (scroller.scrollLeft !== before) move(lastEv);
  };
  const move = ev => {
    if (!moved && Math.abs(ev.clientX - x0) < 3 && Math.abs(ev.clientY - y0) < 3) return;
    if (!moved) { snapshot(); moved = true; tracksBefore = tracksWithClips(S.p); }
    const c = clipById(id); if (!c) return;
    lastEv = { clientX: ev.clientX, clientY: ev.clientY };
    if (!edgeFrame && mode !== 'volume' && mode !== 'volume-point') edgeFrame = requestAnimationFrame(edgeLoop);
    const dx = (ev.clientX - x0 + scroller.scrollLeft - scroll0) / S.pps; let lineAt = null;
    if (members) {
      let ns = Math.max(0, o.start + dx);
      const [s1, h1] = snap(ns), [s2, h2] = snap(ns + o.dur);
      if (h1) { ns = s1; lineAt = s1; } else if (h2) { ns = s2 - o.dur; lineAt = s2; }
      const gd = clampGroupDelta(members.map(m => m.start), ns - o.start);
      for (const m of members) { const g = clipById(m.id); if (g) g.start = m.start + gd; }
    } else if (mode === 'move') {
      let ns = Math.max(0, o.start + dx);
      const [s1, h1] = snap(ns), [s2, h2] = snap(ns + o.dur);
      if (h1) { ns = s1; lineAt = s1; } else if (h2) { ns = s2 - o.dur; lineAt = s2; }
      c.start = Math.max(0, ns);
      const lane = document.elementsFromPoint(ev.clientX, ev.clientY).find(n => n.classList && n.classList.contains('lane'));
      if (lane) { const t = trackById(lane.dataset.track); if (t && !t.locked && t.kind === kindOf(c)) c.track = t.id; }
      // over another clip: show where it will be inserted (the rest of the track shifts on drop)
      mouseAt = o.start + grab + dx;
      const ins = insertPoint(S.p.clips.filter(x => x.track === c.track && x.id !== id), c.start, c.dur, mouseAt, canAppend(S.p.clips, id, { start: o.start, track: o.track }));
      insertAt = ins;
      if (ins != null) lineAt = ins;
    } else if (mode === 'trimL') {
      const lowest = Math.max(o.ramp ? 0 : Math.max(-o.start, isMedia(c) ? -o.in / sp : -Infinity), bounds.lo - o.start);   // a ramped clip only shrinks: its curve cannot grow
      let d = clamp(dx, lowest, o.dur - .1);
      const [s1, h1] = snap(o.start + d); if (h1 && s1 - o.start >= lowest && s1 - o.start <= o.dur - .1) { d = s1 - o.start; lineAt = s1; }
      c.start = o.start + d; c.dur = o.dur - d; if (isMedia(c) || c.type === 'image') c.in = o.in + d * sp;
      if (o.ramp) { const w = sliceRamp(o.ramp, d, Infinity); if (w) { c.in = o.in + w.srcStart; c.ramp = w.ramp; } }
      if (o.volKeys && o.volKeys.length) c.volKeys = [[0, volumeAt(o.volKeys, d, o.vol)], ...o.volKeys.filter(k => k[0] > d).map(k => [k[0] - d, k[1]])];
      if (o.kf) c.kf = sliceKf(o.kf, d, o.dur);
    } else if (mode === 'trimR') {
      const longest = Math.min(maxDur, bounds.hi - o.start);
      let nd = clamp(o.dur + dx, .1, longest);
      const [s1, h1] = snap(o.start + nd); if (h1 && s1 - o.start <= longest) { nd = s1 - o.start; lineAt = s1; }
      c.dur = Math.max(.1, nd);
      if (o.ramp) { const w = sliceRamp(o.ramp, 0, c.dur); if (w) c.ramp = w.ramp; }
      if (o.volKeys && o.volKeys.length) c.volKeys = [...o.volKeys.filter(k => k[0] < c.dur), [c.dur, volumeAt(o.volKeys, c.dur, o.vol)]];
      if (o.kf) c.kf = sliceKf(o.kf, 0, c.dur);
    } else if (mode === 'volume' || mode === 'volume-point') {
      if (!volumeRect || !volumeRect.height) return;
      const level = clamp((volumeRect.bottom - ev.clientY) / volumeRect.height, 0, 1);
      if (mode === 'volume-point') {
        const time = clamp((ev.clientX - volumeRect.left) / Math.max(1, volumeRect.width) * c.dur, 0, c.dur);
        if (!c.volKeys || !c.volKeys[volumeKeyIndex]) return;
        c.volKeys[volumeKeyIndex] = [time, Math.round(level * 200) / 100];
      } else c.vol = Math.round(level * 200) / 100;
    } else {
      const longest = Math.min(maxDur, bounds.hi - o.start);
      let nd = clamp(o.dur + dx, .1, longest);
      const [s1, h1] = snap(o.start + nd); if (h1 && s1 - o.start <= longest) { nd = s1 - o.start; lineAt = s1; }
      c.dur = Math.max(.1, nd);
    }
    paintLine = lineAt;
    if (!frame) frame = requestAnimationFrame(paint);   // many pointermoves per frame: the data follows every one, the DOM is rebuilt once
  };
  const paint = () => {
    frame = 0;
    touch('timeline');                                  // its 'project' listener rebuilds the timeline (and the snap line), so style it afterwards
    snapLine.classList.toggle('insert', insertAt != null);
    snapLine.style.display = paintLine == null ? 'none' : 'block';
    if (paintLine != null) snapLine.style.left = (HEAD + paintLine * S.pps) + 'px';
  };
  // Release, a cancelled pointer (touch gesture taken over by the browser) and losing focus all end the drag the same way,
  // so the listeners never outlive it.
  const up = () => {
    for (const [type, fn] of [['pointermove', move], ['pointerup', up], ['pointercancel', up], ['blur', up]]) window.removeEventListener(type, fn);
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    if (edgeFrame) { cancelAnimationFrame(edgeFrame); edgeFrame = 0; }
    lastEv = null;
    if (moved) {
      const c = clipById(id);
      // Only a moved clip lands in a free slot (or is reordered); trims were already limited to the room they have.
      if (members) {   // each moved clip settles on its own track, in time order
        for (const g of members.map(m => clipById(m.id)).filter(Boolean).sort((a, b) => a.start - b.start)) g.start = freeStart(g.track, g.start, g.dur, g.id);
      } else if (c && mode === 'move' && !reorderDrop(S.p.clips, id, { start: o.start, track: o.track }, mouseAt)) c.start = freeStart(c.track, c.start, c.dur, id);
      if (mode === 'move' && tracksBefore) dropEmptiedTracks(tracksBefore, S.p);   // a clip dragged onto another track may have emptied its old one
      if (c && mode === 'volume-point') c.volKeys.sort((a, b) => a[0] - b[0]);
      if (dropUnchangedSnapshot()) renderTimeline();   // dragged out and back: nothing changed, so no undo step and no save
      else { touch('timeline'); flushRecoveryDraft(); }
    }
    if (!moved && group) select(id);   // a click (no drag) inside a multi-selection narrows it to that clip
    snapLine && (snapLine.style.display = 'none', snapLine.classList.remove('insert'));
  };
  window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  window.addEventListener('pointercancel', up); window.addEventListener('blur', up);
}

// ---------- cursor ----------
function movePlayhead() {
  if (!ph) return;
  ph.style.left = (HEAD + S.t * S.pps) + 'px';
  const m = inner.querySelector('.rph'); if (m) m.style.left = (S.t * S.pps) + 'px';
  if (S.playing) {
    const x = HEAD + S.t * S.pps - scroller.scrollLeft;
    if (x > scroller.clientWidth - 40 || x < HEAD) scroller.scrollLeft = Math.max(0, S.t * S.pps - 60);
  }
}
on('marks', () => renderTimeline());
on('time', () => { movePlayhead(); updateTimes(); });
function updateTimes() {
  const d = duration();
  if (tt) tt.textContent = `${fmtDur(S.t)} / ${fmtDur(d)}`;
  const tc = $('#tc'); if (tc) tc.textContent = `${fmtTC(S.t, fps())} / ${fmtTC(d, fps())}`;
}
on('play', () => {
  const ic = icon(S.playing ? 'pause' : 'play'); hydrate(ic);
  playBtn.replaceChildren(ic);
  const tp = $('#tp-play'); tp.replaceChildren(icon(S.playing ? 'pause' : 'play')); hydrate(tp);
});
on('project', d => { if (d.src !== 'preview') { renderTimeline(); updateTimes(); } });
on('select', () => {
  const ids = new Set(selectedIds());
  inner.querySelectorAll('.clip').forEach(el => el.classList.toggle('sel', ids.has(el.dataset.id)));
});
on('assets', () => renderTimeline());
scroller.addEventListener('scroll', scheduleSpriteRefresh, { passive: true });
scroller.addEventListener('wheel', e => { if (e.ctrlKey) { e.preventDefault(); setZoom(S.pps * (e.deltaY < 0 ? 1.15 : 1 / 1.15)); } }, { passive: false });

// redimensionar la altura de la línea de tiempo
$('#tl-resizer').addEventListener('pointerdown', e => {
  const app = $('#app'), y0 = e.clientY, h0 = $('#timeline').getBoundingClientRect().height;
  const mv = ev => { const nh = clamp(h0 + (y0 - ev.clientY), 150, window.innerHeight - 260); document.documentElement.style.setProperty('--tlh', nh + 'px'); };
  window.addEventListener('pointermove', mv);
  window.addEventListener('pointerup', () => window.removeEventListener('pointermove', mv), { once: true });
});
