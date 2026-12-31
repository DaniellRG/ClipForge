import { S, on, emit, change, tracksWithClips, dropEmptiedTracks, selClip, assetById, loadAssets, projectAssets, otherAssets, bringMedia, addAssetClip, addClip, newClip, ensureTrack, addTrack, placeAssetClip, srcToTimeline, cutRange, isVertical, openProject, saveNow, saveSettings, endOf, trackEnd } from './store.js';
import { downsampleMax } from './bars.js';
import { clipPlayer } from './clipplayer.js';
import { $, h, icon, hydrate, fmtDur, toast, confirmBox, modal, uid, labelFor } from './util.js';
import { spaceCuts } from './scenes.js';
import { api, runJob, pollJob } from './api.js';
import { seek, cssFilter } from './preview.js';
import { SHAPE_GROUPS, SHAPE_PRESETS, shapeCss, tileSize, presetSize } from './shapes.js';
import { FILTERS as LOOK_FILTERS, FILTER_CATEGORIES, VFX, VFX_CATEGORIES, VFX_DEFAULT_AMOUNT, vfxSpec } from './effects.js';
import { clearBeats } from './beats.js';
import { OVERLAY_TRACK_NAME, overlayTileState, groupOverlays, overlayTarget, overlayTrackFor, overlayVideoItem, overlaySizeText } from './overlays.js';
import { captionPicker, captionPlacement, captionFineControls, searchBox, groupedItems } from './inspector.js';
import { openYoutube, openYoutubeClips, openHooks, openStyles } from './dialogs.js';
import { openMenu } from './ctxmenu.js';
import { clickSelect, marqueeCards, mergeHits, selectAll, pruneSelection } from './mediaselect.js';
import { pStickers } from './stickers.js';
import { refreshPackFonts, installedFamilies } from './fonts.js';
import { textBase, searchStyles, resolveStyle, byId } from './textstyles.js';
import { FILTERS, SORTS, countByCategory, effectiveFilter, visibleCategories, visibleAssets, showSearch, peakBars } from './mediapanel.js';
import { SFX_GROUPS, buildSfxCatalog, sfxCategories, filterSfx, formatSfxDuration, sfxProgressRatio } from './sfx.js';
import { addSoundEffect, importMany, uploadFile, autoCaptions, removeSilences, reframe, followSubject, autoZoom, cleanVoice, thumbnailMaker, ensureTranscribed, detectScenes, splitAtScenes, applyLayout, pickCutList, removeRetakes, autoPace, openVoiceOver, addScriptCaptions, importSubtitleFile } from './actions.js';

const root = $('#library');
export const TABS = [['media', 'Medios', 'film'], ['sounds', 'Sonidos', 'wave'], ['text', 'Texto', 'type'], ['subs', 'Subtítulos', 'captions'], ['ai', 'IA', 'sparkle'], ['shapes', 'Formas', 'shapes'], ['stickers', 'Stickers', 'image'], ['scenes', 'Escenas', 'scenes'], ['fx', 'Filtros', 'fx'], ['vfx', 'Efectos', 'ripple'], ['tpl', 'Plantillas', 'layers']];
export function buildRail() {
  const rail = $('#rail');
  rail.replaceChildren(...TABS.map(([k, l, i]) => h('button', { 'data-tab': k, class: S.tab === k ? 'on' : '', onClick: () => setTab(k) }, icon(i), l)));
  hydrate(rail);
}
export function setTab(k) { S.tab = k; buildRail(); renderLibrary(); }
const head = (t, ...extra) => h('div', { class: 'ph' }, h('h3', {}, t), ...extra);
const body = (...k) => h('div', { class: 'pb' }, ...k);
const sec = (t, ...k) => h('div', { class: 'sec' }, h('h4', {}, t), ...k);

// ---------- Medios ----------
// State of the Medios panel that survives its re-renders (the typed search; filter and sort persist in settings).
const mediaUi = { query: '', selection: { ids: [], anchor: null }, order: [] };
const peaksCache = new Map();   // asset id -> Promise of the 0..99 peak list (empty when there is no waveform)
const scenesCache = new Map();
function loadPeaks(id) {
  if (!peaksCache.has(id)) peaksCache.set(id, api(`/api/assets/${id}/peaks`).then(d => (d && Array.isArray(d.peaks) ? d.peaks : [])).catch(() => { peaksCache.delete(id); return []; }));
  return peaksCache.get(id);
}
function loadSceneTimes(id) {
  if (!scenesCache.has(id)) scenesCache.set(id, runJob('Detectando escenas para revisar sugerencias…', `/api/assets/${id}/scenes`, { threshold: .32 }, { silent: true }).then(r => Array.isArray(r.times) ? r.times : []).catch(() => []));
  return scenesCache.get(id);
}
// Green bars with warmer (amber) tips, mirrored around the centre line.
function drawWave(canvas, peaks) {
  const ctx = canvas.getContext('2d'), W = canvas.width, H = canvas.height, n = 36, bars = peakBars(peaks, n), bw = W / n;
  const grad = ctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0, '#ffc83d'); grad.addColorStop(.3, '#4cd98a'); grad.addColorStop(.7, '#4cd98a'); grad.addColorStop(1, '#ffc83d');
  ctx.clearRect(0, 0, W, H); ctx.fillStyle = grad;
  bars.forEach((v, i) => { const bh = Math.max(6, v * H * .84); ctx.beginPath(); ctx.roundRect(i * bw + bw * .2, (H - bh) / 2, bw * .6, bh, bw * .3); ctx.fill(); });
}
// The icon stays until the peaks arrive; they are fetched when the card scrolls into view.
function waveThumb(a) {
  const canvas = h('canvas', { class: 'wave', width: 240, height: 150, 'aria-hidden': 'true' });
  const fill = () => loadPeaks(a.id).then(peaks => { if (!peaks.length) return; drawWave(canvas, peaks); canvas.parentElement && canvas.parentElement.classList.add('has-wave'); });
  if (a.missing) return canvas;
  if ('IntersectionObserver' in window) { const io = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { io.disconnect(); fill(); } }); io.observe(canvas); } else fill();
  return canvas;
}
function mediaMenu(button, items, x) {
  const r = button.getBoundingClientRect();
  openMenu(items, { x: x ?? r.left, y: r.bottom + 4, focusBack: () => root.querySelector(button.dataset.back) });
}
function importMenuItems(others) {
  return [
    { label: 'Archivos del equipo…', run: () => emit('import-files') },
    { label: 'YouTube…', run: openYoutube },
    { label: 'Clips desde enlace (YouTube, Twitch, Kick)…', run: openYoutubeClips },
    { label: 'Lista de cortes…', run: pickCutList },
    ...(others.length ? [{ separator: true }, { label: `Medios de otros proyectos (${others.length})…`, run: openOtherMedia }] : []),
  ];
}
function mediaCard(a) {
  const card = h('div', { class: 'card', tabindex: '-1', 'data-id': String(a.id), draggable: a.missing ? 'false' : 'true', title: a.missing ? 'Falta el archivo de origen' : 'Arrastrá a la línea de tiempo · doble clic para agregar' },
    h('div', { class: 'im', style: a.kind === 'audio' ? {} : { backgroundImage: `url(/api/assets/${a.id}/thumb)` } }, a.kind === 'audio' ? [icon('wave'), waveThumb(a)] : null),
    h('span', { class: 'du' }, a.missing ? 'Falta el archivo' : (a.kind === 'image' ? 'IMG' : fmtDur(a.duration_ms / 1000))), a.transcribed ? h('span', { class: 'tag' }, 'TXT') : null,
    h('button', { class: 'add', disabled: !!a.missing, title: 'Agregar a la línea de tiempo', 'aria-label': `Agregar ${a.name} a la línea de tiempo`, onClick: e => { e.stopPropagation(); addAssetClip(a); } }, icon('plus')),
    a.missing ? (() => {
      const input = h('input', { type: 'file', accept: '.mp4,.mov,.mkv,.webm,.avi,.m4v,.mp3,.wav,.m4a,.aac,.ogg,.flac,.png,.jpg,.jpeg,.webp', style: { display: 'none' }, onChange: async e => {
        const file = e.target.files[0]; e.target.value = ''; if (!file) return;
        try {
          const form = new FormData(); form.append('file', file, file.name);
          const { job_id } = await api(`/api/assets/${a.id}/relink`, { form });
          await pollJob(job_id);
          clearBeats();   // the old file's beat marks no longer apply
          peaksCache.delete(a.id);   // nor does its waveform
          await loadAssets();
          toast('Medio relocalizado. Los proyectos se conservaron; la transcripción y las sugerencias se regeneran para el archivo nuevo.', 'ok', 5500);
        } catch (er) { toast(er.message, 'err'); }
      } });
      return h('div', {}, h('button', { class: 'btn sm', onClick: e => { e.stopPropagation(); input.click(); } }, 'Relocalizar'), input);
    })() : null,
    h('button', { title: 'Quitar de la biblioteca', 'aria-label': `Quitar ${a.name} de la biblioteca`, style: { position: 'absolute', left: '5px', bottom: '28px', width: '22px', height: '22px', borderRadius: '50%', background: 'rgba(0,0,0,.7)', color: '#fff', alignItems: 'center', justifyContent: 'center' }, class: 'del',
      onClick: async e => {
        e.stopPropagation();
        if (S.p.clips.some(c => c.asset === a.id)) return toast('Ese medio está usado en este proyecto.');
        if (!await confirmBox('Quitar medio', `“${a.name}” se quita de la biblioteca.`, 'Quitar')) return;
        try { await api('/api/assets/' + a.id, { method: 'DELETE' }); await loadAssets(); }
        catch (error) { toast(error.message, 'err'); }
      } }, icon('x')),
    h('div', { class: 'nm' }, a.name));
  card.querySelector('.del').classList.add('reveal');
  card.addEventListener('click', e => {
    if (e.target.closest('button,input')) return;
    mediaUi.selection = clickSelect(mediaUi.selection, a.id, mediaUi.order, { toggle: e.ctrlKey || e.metaKey, range: e.shiftKey });
    card.focus({ preventScroll: true });
    paintSelection();
  });
  if (!a.missing) {
    card.addEventListener('dragstart', e => { e.dataTransfer.setData('application/x-cf-asset', String(a.id)); e.dataTransfer.effectAllowed = 'copy'; });
    card.addEventListener('dblclick', () => addAssetClip(a));
  }
  return card;
}
// ---------- Medios: multi-selection ----------
// Selecting only repaints classes and the toolbar: re-rendering would break drags and lose focus.
function paintSelection() {
  const ids = new Set(mediaUi.selection.ids);
  root.querySelectorAll('.card[data-id]').forEach(card => {
    const on = ids.has(+card.dataset.id);
    card.classList.toggle('selected', on);
    card.setAttribute('aria-selected', String(on));
  });
  const del = root.querySelector('.mp-del');
  if (del) { del.hidden = !ids.size; del.textContent = `Eliminar (${ids.size})`; }
}
function clearSelection() { mediaUi.selection = { ids: [], anchor: null }; paintSelection(); }
let deletingSelection = false;
async function deleteSelection() {
  const ids = [...mediaUi.selection.ids], n = ids.length;
  if (!n || deletingSelection) return;
  deletingSelection = true;
  try {
    const many = n === 1 ? '1 medio' : `${n} medios`;
    if (!await confirmBox(`Eliminar ${many}`, `${n === 1 ? 'Se quitará' : 'Se quitarán'} ${many} de la biblioteca.`, 'Eliminar')) return;
    let failed = 0;
    for (const id of ids) {
      // Same rule as the single delete: media used by the open project (maybe not saved yet) stays.
      if (S.p.clips.some(c => c.asset === id)) { failed++; continue; }
      try { await api('/api/assets/' + id, { method: 'DELETE' }); }
      catch { failed++; }
    }
    try { await loadAssets(); }
    catch (error) { toast(error.message, 'err'); }
    if (failed) toast(`${failed === 1 ? 'No se pudo eliminar 1 medio' : `No se pudieron eliminar ${failed} medios`}: puede que ${failed === 1 ? 'esté' : 'estén'} en uso en algún proyecto.`, 'err', 6000);
  } finally { deletingSelection = false; }
}
// Rubber band over empty space. Coordinates are relative to the panel's content, so wheel scrolling keeps the origin.
function startMarquee(panel, down) {
  if (down.button !== 0 || down.target.closest('.card,.mp-head,.mp-chips,.drop,button,input,select,a,label')) return;
  const bounds = panel.getBoundingClientRect();
  if (down.clientX - bounds.left >= panel.clientWidth) return;   // the scrollbar
  down.preventDefault();
  panel.focus({ preventScroll: true });
  const additive = down.ctrlKey || down.metaKey || down.shiftKey, base = [...mediaUi.selection.ids];
  const point = e => { const r = panel.getBoundingClientRect(); return { x: e.clientX - r.left + panel.scrollLeft, y: e.clientY - r.top + panel.scrollTop }; };
  const from = point(down);
  let box = null, last = down;
  const move = e => {
    last = e;
    const to = point(e);
    if (!box && Math.hypot(to.x - from.x, to.y - from.y) < 4) return;
    if (!box) { box = h('div', { class: 'marquee' }); panel.append(box); }
    Object.assign(box.style, { left: `${Math.min(from.x, to.x)}px`, top: `${Math.min(from.y, to.y)}px`, width: `${Math.abs(to.x - from.x)}px`, height: `${Math.abs(to.y - from.y)}px` });
    const r = panel.getBoundingClientRect(), dx = panel.scrollLeft - r.left, dy = panel.scrollTop - r.top;
    const cards = [...panel.querySelectorAll('.card[data-id]')].map(card => { const c = card.getBoundingClientRect(); return { id: +card.dataset.id, left: c.left + dx, right: c.right + dx, top: c.top + dy, bottom: c.bottom + dy }; });
    mediaUi.selection = { ids: mergeHits(base, marqueeCards({ x0: from.x, y0: from.y, x1: to.x, y1: to.y }, cards), additive), anchor: mediaUi.selection.anchor };
    paintSelection();
  };
  const scroll = () => move(last);
  const end = () => {
    window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', end); window.removeEventListener('pointercancel', end);
    panel.removeEventListener('scroll', scroll);
    if (box) box.remove();
    else if (!additive) clearSelection();   // a plain click on empty space
  };
  window.addEventListener('pointermove', move); window.addEventListener('pointerup', end); window.addEventListener('pointercancel', end);
  panel.addEventListener('scroll', scroll);
}
// Runs before the editor's global shortcuts, so these keys don't also act on the timeline.
root.addEventListener('keydown', e => {
  if (S.tab !== 'media' || !mediaUi.selection.ids.length || e.target.closest('input,textarea,select')) return;
  if (e.key === 'Escape') clearSelection();
  else if (e.key === 'Delete' || e.key === 'Backspace') deleteSelection();
  else return;
  e.preventDefault(); e.stopPropagation();
});
function pMedia() {
  const mine = projectAssets(), others = otherAssets().filter(a => !a.missing);
  const counts = countByCategory(mine), filter = effectiveFilter(S.settings.mediaFilter, counts), sort = SORTS.some(s => s[0] === S.settings.mediaSort) ? S.settings.mediaSort : 'recent';
  const searchable = showSearch(mine.length);
  if (!searchable) mediaUi.query = '';
  const grid = h('div', { class: 'grid' }), empty = h('p', { class: 'hint' });
  const drawGrid = () => {
    const list = visibleAssets(mine, { filter, sort, query: mediaUi.query });
    grid.replaceChildren(...list.map(mediaCard));
    mediaUi.order = list.map(a => a.id);
    mediaUi.selection = pruneSelection(mediaUi.selection, mediaUi.order);   // never delete what is filtered out of sight
    queueMicrotask(paintSelection);   // the first draw happens before the panel is in the document
    empty.textContent = list.length ? '' : (mediaUi.query.trim() ? `Ningún medio coincide con “${mediaUi.query.trim()}”.` : 'No hay medios en este filtro.');
    empty.hidden = !!list.length;
  };
  drawGrid();
  const arrow = h('button', { class: 'btn pri split-arrow', type: 'button', 'aria-haspopup': 'menu', 'data-back': '.split-arrow', title: 'Más formas de importar', 'aria-label': 'Más formas de importar',
    onClick: () => mediaMenu(arrow, importMenuItems(others), split.getBoundingClientRect().left),
    onKeydown: e => { if (e.key === 'ArrowDown') { e.preventDefault(); arrow.click(); } } }, icon('chev'));
  const split = h('div', { class: 'split' }, h('button', { class: 'btn pri', type: 'button', onClick: () => emit('import-files') }, icon('plus'), 'Importar'), arrow);
  const sortBtn = h('button', { class: 'btn mp-sort', type: 'button', 'aria-haspopup': 'menu', 'data-back': '.mp-sort', title: `Ordenar: ${SORTS.find(s => s[0] === sort)[1]}`, 'aria-label': `Ordenar medios (${SORTS.find(s => s[0] === sort)[1]})`,
    onClick: () => mediaMenu(sortBtn, SORTS.map(([k, l]) => ({ label: l, key: k === sort ? '✓' : null, run: () => { S.settings.mediaSort = k; saveSettings(); return renderLibrary().then(() => { const b = root.querySelector('.mp-sort'); if (b) b.focus(); }); } })), Math.max(8, sortBtn.getBoundingClientRect().right - 250)),
    onKeydown: e => { if (e.key === 'ArrowDown') { e.preventDefault(); sortBtn.click(); } } }, icon('clock'));
  const chips = h('div', { class: 'mp-chips', role: 'group', 'aria-label': 'Filtrar medios por tipo' }, visibleCategories(counts).map(k =>
    h('button', { class: 'chip' + (k === filter ? ' on' : ''), type: 'button', 'data-filter': k, 'aria-pressed': String(k === filter), onClick: () => { S.settings.mediaFilter = k; saveSettings(); renderLibrary().then(() => { const c = root.querySelector(`.mp-chips .chip[data-filter="${k}"]`); if (c) c.focus(); }); } },
      FILTERS.find(f => f[0] === k)[1], h('span', { class: 'n' }, String(counts[k])))));
  const search = searchable ? h('input', { type: 'search', class: 'mp-search', placeholder: 'Buscar medios…', 'aria-label': 'Buscar medios', value: mediaUi.query, onInput: e => { mediaUi.query = e.target.value; drawGrid(); } }) : null;
  const drop = h('div', { class: 'drop', onClick: () => emit('import-files') }, 'Soltá archivos acá o tocá para importar', h('br'), h('span', { class: 'small' }, 'Video · audio · imágenes'));
  const selectionBar = h('div', { class: 'mp-selbar' },
    h('button', { class: 'btn sm mp-selall', type: 'button', onClick: () => { mediaUi.selection = selectAll(mediaUi.order); paintSelection(); } }, 'Seleccionar todo'),
    h('button', { class: 'btn sm mp-del', type: 'button', hidden: true, onClick: deleteSelection }));
  const panel = body(h('div', { class: 'mp-head' }, split, mine.length > 1 ? sortBtn : null),
    mine.length ? [chips, search, selectionBar, empty, grid] : drop);
  panel.classList.add('mp-body');
  panel.tabIndex = -1;
  panel.addEventListener('pointerdown', e => startMarquee(panel, e));
  return [head('Medios'), panel];
}
// Media imported in other projects: picking one adds it to this project's library (nothing is copied or re-imported).
function openOtherMedia() {
  const list = h('div', { class: 'grid' });
  const draw = () => {
    const others = otherAssets().filter(a => !a.missing);
    list.replaceChildren(...others.map(a => h('button', { class: 'card pick-asset', title: `Agregar “${a.name}” a este proyecto`, 'aria-label': `Agregar ${a.name} a este proyecto`,
      onClick: () => { bringMedia([a.id]); draw(); } },
      h('div', { class: 'im', style: a.kind === 'audio' ? {} : { backgroundImage: `url(/api/assets/${a.id}/thumb)` } }, a.kind === 'audio' ? icon('wave') : null),
      h('span', { class: 'du' }, a.kind === 'image' ? 'IMG' : fmtDur(a.duration_ms / 1000)), h('div', { class: 'nm' }, a.name))));
    if (!others.length) list.replaceChildren(h('p', { class: 'hint' }, 'No quedan medios de otros proyectos.'));
    hydrate(list);
  };
  modal({ title: 'Medios de otros proyectos', wide: true, body: h('div', {}, h('p', { class: 'hint' }, 'Tocá un medio para usarlo en este proyecto. No se copia ni se vuelve a importar.'), list), actions: [{ label: 'Listo', primary: true }] });
  draw();
}

// ---------- Texto ----------
function addText(text, y = .5, dur = 3) {
  const tr = ensureTrack('text', 'Texto');
  addClip(newClip('text', { start: S.t, dur, y, text: JSON.parse(JSON.stringify(text)), track: tr.id }));
}
const textUi = { query: '' };
// Live sample of a text style on a dark tile (the same look the preview gives the clip).
const textSample = t => h('span', { style: { fontFamily: `"${t.font}",Arial`, fontSize: '13px', color: t.color, fontWeight: t.bold ? 800 : 400, fontStyle: t.italic ? 'italic' : 'normal', textTransform: t.upper ? 'uppercase' : 'none', background: t.bgOpacity > .01 ? t.bg : 'transparent', padding: t.bgOpacity > .01 ? '2px 6px' : 0, webkitTextStroke: t.strokeW ? `${Math.min(2, t.strokeW * 18)}px ${t.stroke}` : 0, paintOrder: 'stroke fill', textShadow: t.shadow ? `0 0 8px ${t.color}` : 'none' } }, t.content);
function pText() {
  refreshPackFonts().then(changed => { if (changed && S.tab === 'text') renderLibrary(); });
  const installed = installedFamilies();
  const tile = e => {
    const { style, missing } = resolveStyle(e, installed);
    return h('div', { class: 'tx-tile' }, h('div', { class: 'preset', role: 'button', tabindex: 0, 'aria-label': `Agregar texto con el estilo ${e.label}`, title: missing ? 'Se ve con una tipografía parecida hasta que descargues el pack de fuentes.' : '',
      onClick: () => addText(style, e.y), onKeydown: ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); addText(style, e.y); } } }, textSample(style)),
    h('div', { class: 'plabel' }, e.label, missing ? h('span', { class: 'tx-dl', 'aria-hidden': 'true' }, ' ↓') : null));
  };
  const grid = h('div', {});
  let anyMissing = false;
  const draw = q => {
    textUi.query = q;
    const groups = searchStyles(q), mine = S.settings.textStyle && (!q.trim() || 'mi estilo'.includes(q.trim().toLowerCase()));
    anyMissing = groups.some(g => g.items.some(i => resolveStyle(i, installed).missing));
    grid.replaceChildren(...(mine ? [h('div', { class: 'grp-h' }, 'Mi estilo'), h('div', { class: 'grp-items tx-grid' }, tile({ id: 'mine', label: 'Mi estilo', y: .5, style: textBase({ content: 'Tu texto', ...S.settings.textStyle }) }))] : []),
      ...(groups.length ? groups.flatMap(g => [h('div', { class: 'grp-h' }, g.label), h('div', { class: 'grp-items tx-grid' }, g.items.map(tile))]) : (mine ? [] : [h('p', { class: 'hint' }, 'Sin resultados.')])));
    hint.hidden = !anyMissing;
  };
  const hint = h('div', { class: 'tx-pack-hint', hidden: true }, h('span', {}, 'Algunos estilos usan tipografías que todavía no descargaste (marcados con ↓). Mientras tanto se ven con una parecida. '),
    h('button', { class: 'btn sm', type: 'button', onClick: () => setTab('stickers') }, 'Descargá el pack de fuentes'));
  const search = searchBox('Buscar estilo de texto', draw); search.value = textUi.query;
  draw(textUi.query);
  return [head('Texto'), body(search, hint, grid, h('p', { class: 'hint mt' }, 'Tocá un estilo para agregarlo en el cursor. Después editá el texto en el panel del centro y arrastralo en la vista previa.'))];
}

// ---------- Subtítulos ----------
function toSrt() {
  const caps = S.p.clips.filter(c => c.type === 'caption').sort((a, b) => a.start - b.start);
  if (!caps.length) return toast('No hay subtítulos para exportar.');
  const f = t => { const ms = Math.round(t * 1000); const p = (n, l = 2) => String(n).padStart(l, '0'); return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`; };
  const txt = caps.map((c, i) => `${i + 1}\n${f(c.start)} --> ${f(c.start + c.dur)}\n${c.caption.words.map(w => w[0]).join(' ')}\n`).join('\n');
  const url = URL.createObjectURL(new Blob([txt], { type: 'text/plain' }));
  const a = h('a', { href: url, download: (S.p.name || 'subtitulos') + '.srt' }); a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
// State of the Subtítulos panel that has to survive its re-renders (selection and asset changes redraw it).
const subsState = { tab: 'auto', only: true, script: '', moreOpen: false };
const SUBS_TABS = [['auto', 'Automáticos'], ['script', 'Guion'], ['style', 'Estilo']];
function subsAuto() {
  const wrap = h('div', {});
  const subtitleLang = h('select', { onChange: e => { S.settings.captionLang = e.target.value; saveSettings(); } },
    [['same', 'Igual al audio'], ['es', 'Español'], ['en', 'Inglés']].map(([value, label]) =>
      h('option', { value, selected: (S.settings.captionLang || 'same') === value }, label)));
  wrap.append(sec('Idioma de los subtítulos', h('div', { class: 'f nov' }, h('label', {}, 'Traducir a'), subtitleLang),
    h('p', { class: 'hint' }, 'El idioma hablado se detecta automáticamente o se fija en Ajustes. La primera traducción descarga el modelo local.')));
  const c = selClip(), hasSel = !!c && c.type === 'video', only = hasSel && subsState.only;
  const target = hasSel ? c : S.p.clips.find(x => x.type === 'video');
  const a = target && assetById(target.asset);
  const flip = () => { if (!hasSel) return; subsState.only = !subsState.only; renderLibrary(); };
  const tog = h('div', { class: 'tog' + (only ? ' on' : '') + (hasSel ? '' : ' disabled'), role: 'switch', tabindex: hasSel ? '0' : '-1', 'aria-checked': String(only), 'aria-disabled': String(!hasSel),
    title: hasSel ? 'Activado: solo el video seleccionado. Desactivado: todos los videos con voz.' : 'Seleccioná un clip de video en la línea de tiempo para usar esta opción.',
    onClick: flip, onKeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(); } } });
  const file = h('input', { type: 'file', accept: '.srt,.vtt', style: { display: 'none' }, 'aria-label': 'Archivo de subtítulos .srt o .vtt',
    onChange: e => { const f = e.target.files[0]; e.target.value = ''; if (f) importSubtitleFile(f); } });
  wrap.append(h('div', { class: 'f nov subs-only' }, labelFor('Solo el clip seleccionado', tog), h('div', { class: 'sw' }, tog)),
    h('button', { class: 'btn pri block', onClick: () => autoCaptions({ only }) }, icon('sparkle'), 'Subtítulos automáticos'),
    h('p', { class: 'hint' }, only ? 'Se generan para el clip seleccionado.' : 'Se generan para todos los videos con voz de la línea de tiempo. La primera vez descarga el modelo de IA.'),
    h('div', { class: 'seg mt' }, h('button', { class: 'btn sm', onClick: toSrt }, 'Exportar .SRT'), h('button', { class: 'btn sm', title: 'Importar subtítulos de un archivo .srt o .vtt', onClick: () => file.click() }, 'Importar .SRT'), file,
      h('button', { class: 'btn sm danger', onClick: async () => { if (await confirmBox('Borrar subtítulos', 'Se eliminan todos los subtítulos del proyecto.', 'Borrar')) change(p => { const had = tracksWithClips(p); p.clips = p.clips.filter(x => x.type !== 'caption'); dropEmptiedTracks(had, p); }); } }, 'Borrar todos')));
  if (a && a.transcribed) {
    const list = h('div', {}, h('p', { class: 'hint' }, 'Cargando…'));
    wrap.append(sec('Transcripción · tocá para ir · 🗑 corta ese tramo del video', list));
    api(`/api/assets/${a.id}/transcript`).then(segs => {
      list.replaceChildren(...segs.map(s => h('div', { class: 'tline', tabindex: 0, role: 'button', onClick: () => { const t = srcToTimeline(a.id, s.start_ms / 1000); if (t != null) seek(t); else toast('Ese tramo no está en la línea de tiempo.'); },
        onKeydown: e => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); e.stopPropagation(); e.currentTarget.click(); } } },
        h('span', { class: 'tm' }, fmtDur(s.start_ms / 1000)), h('span', { class: 'tx' }, s.text),
        h('button', { class: 'del', title: 'Cortar este tramo del video', 'aria-label': 'Cortar este tramo del video', onClick: e => { e.stopPropagation(); const t0 = srcToTimeline(a.id, s.start_ms / 1000), t1 = srcToTimeline(a.id, s.end_ms / 1000); if (t0 == null || t1 == null) return toast('Ese tramo no está en la línea de tiempo.'); change(() => cutRange(t0, t1, { quiet: true })); } }, icon('trash')))));
      hydrate(list);
    }).catch(() => list.replaceChildren(h('p', { class: 'hint' }, 'No se pudo cargar.')));
  }
  return wrap;
}
function subsScript() {
  const ta = h('textarea', { class: 'subs-script', rows: 8, placeholder: 'Escribí o pegá el texto que querés mostrar en pantalla…', 'aria-label': 'Guion de los subtítulos', onInput: e => { subsState.script = e.target.value; } }, subsState.script);
  return h('div', {}, ta,
    h('button', { class: 'btn pri block mt', onClick: () => { if (addScriptCaptions(ta.value)) { subsState.script = ''; renderLibrary(); } } }, icon('plus'), 'Agregar subtítulos'),
    h('p', { class: 'hint' }, 'Un subtítulo por frase, con el tiempo que lleva leerlo, uno detrás de otro desde el cabezal.'));
}
function subsStyle() {
  const redraw = () => renderLibrary();
  const more = h('details', { class: 'cs-more', open: subsState.moreOpen, onToggle: e => { subsState.moreOpen = e.target.open; } },
    h('summary', {}, 'Más opciones'), captionFineControls(redraw));
  return h('div', {}, sec('Estilo (todos los subtítulos)', captionPicker(redraw)), sec('Posición y tamaño', captionPlacement(redraw)), h('div', { class: 'sec' }, more));
}
async function pSubs() {
  refreshPackFonts().then(changed => { if (changed && S.tab === 'subs') renderLibrary(); });
  const tabs = h('div', { class: 'seg subtabs', role: 'tablist' }, SUBS_TABS.map(([k, l]) =>
    h('button', { class: 'chip' + (subsState.tab === k ? ' on' : ''), type: 'button', role: 'tab', 'aria-selected': String(subsState.tab === k), onClick: () => { subsState.tab = k; renderLibrary(); } }, l)));
  const content = subsState.tab === 'script' ? subsScript() : subsState.tab === 'style' ? subsStyle() : subsAuto();
  return [head('Subtítulos'), body(tabs, content)];
}

// ---------- IA ----------
let aiState = { asset: null, count: 5, range: '20,60', aspect: '9:16', layout: 'fill', style: 'karaoke', picked: new Set(), clips: [] };
async function pAI() {
  const vids = projectAssets().filter(a => a.kind === 'video');
  const sc = selClip();
  if (sc && sc.asset && vids.some(a => a.id === sc.asset) && !aiState._touched) aiState.asset = sc.asset;
  if (!vids.some(a => a.id === aiState.asset)) aiState.asset = vids[0] && vids[0].id;
  const wrap = h('div', {});
  if (!vids.length) return [head('IA'), body(h('p', { class: 'hint' }, 'Importá un video en “Medios” y acá vas a poder buscar los mejores momentos, subtitular, quitar silencios y reencuadrar.'))];
  const opt = (v, l, cur) => h('option', { value: v, selected: String(v) === String(cur) }, l);
  const sel = (items, cur, fn) => h('select', { onChange: e => fn(e.target.value) }, items.map(([v, l]) => opt(v, l, cur)));
  const asset = assetById(aiState.asset);
  const card = (key, title, ...kids) => h('section', { class: 'ai-card', 'data-ai-sec': key }, h('h4', {}, ...[].concat(title)), ...kids);
  const transcribed = !!(asset && asset.transcribed);
  wrap.append(card('find', ['Buscar momentos', h('span', { class: 'ai-badge' + (transcribed ? ' ok' : ''), title: transcribed ? 'Ya está transcrito: el análisis usa lo que se dice.' : 'Primero transcribo el audio (tarda según la duración). Sin transcripción solo uso el volumen del audio.' }, transcribed ? '✓ Transcrito' : 'Sin transcribir')],
    h('div', { class: 'col' }, sel(vids.map(a => [a.id, a.name]), aiState.asset, v => { aiState.asset = +v; aiState._touched = true; aiState.picked.clear(); renderLibrary(); }),
      h('div', { class: 'row ai-two' }, sel([[3, '3 clips'], [5, '5 clips'], [8, '8 clips'], [12, '12 clips']], aiState.count, v => aiState.count = +v), sel([['15,30', '15–30 s'], ['20,60', '20–60 s'], ['45,90', '45–90 s'], ['60,180', '1–3 min']], aiState.range, v => aiState.range = v)),
      h('button', { class: 'btn pri block', onClick: findClips }, icon('sparkle'), 'Buscar mejores clips'))));
  const res = h('div', { class: 'list' });
  wrap.append(card('results', 'Resultados', res));
  const out = h('div', { class: 'col' });
  wrap.append(card('batch', 'Exportar en lote', out));
  // refresh=false reuses the list already fetched for this video (re-renders happen on every selection change).
  const load = async (refresh = true) => {
    if (!aiState.asset) return;
    if (refresh || aiState.loadedFor !== aiState.asset) {
      aiState.clips = await api(`/api/assets/${aiState.asset}/ai-clips`);
      aiState.loadedFor = aiState.asset;
    }
    const evidence = await Promise.all([loadPeaks(aiState.asset).catch(() => []), loadSceneTimes(aiState.asset)]);
    if (aiState.asset !== asset.id) return;
    const peaks = downsampleMax(evidence[0], 72), scenes = evidence[1];
    res.replaceChildren(...(aiState.clips.length ? aiState.clips.map(c => {
      const col = c.total >= 75 ? 'var(--ok)' : c.total >= 55 ? 'var(--accent)' : '#888';
      const duration = Math.max(1, (asset.duration_ms || 1) / 1000);
      const left = Math.max(0, Math.min(100, c.start_ms / 10 / duration));
      const width = Math.max(.5, Math.min(100 - left, (c.end_ms - c.start_ms) / 10 / duration));
      const picked = aiState.picked.has(c.id);
      const timeField = (label, value, which) => h('label', { class: 'ai-time' }, h('span', { class: 'small muted' }, label),
        h('input', { type: 'number', min: 0, max: (asset.duration_ms / 1000).toFixed(1), step: .1, value: (value / 1000).toFixed(1), 'aria-label': `${label} de ${c.title}`,
          onChange: e => { e.target.dataset.changed = '1'; },
          onBlur: e => { if (e.target.dataset.changed) { delete e.target.dataset.changed; which === 'start' ? updateRange(c, e.target.value, null) : updateRange(c, null, e.target.value); } } }));
      return h('div', { class: 'it ai-res' + (picked ? ' picked' : '') },
        h('div', { class: 'ai-res-head' },
          h('input', { type: 'checkbox', checked: picked, 'aria-label': `Elegir ${c.title}`, onChange: e => { e.target.checked ? aiState.picked.add(c.id) : aiState.picked.delete(c.id); updBtn(); } }),
          h('div', { class: 'score', style: { '--p': c.total, '--c': col }, title: `Puntaje ${c.total} de 100` }, h('span', {}, c.total)),
          h('div', { class: 't' }, h('b', { title: c.title + ' · doble clic para cambiar el título', ondblclick: async () => { const n = prompt('Título', c.title); if (n) { await api('/api/ai-clips/' + c.id, { method: 'PATCH', body: { title: n } }); load(); } } }, c.title),
            h('span', { class: 'small muted' }, `${Math.round((c.end_ms - c.start_ms) / 1000)}s · ${c.label}`)),
          h('button', { class: 'btn sm icon', title: 'Ver este momento', 'aria-label': 'Ver este momento', onClick: () => preview(c) }, icon('play'))),
        h('div', { class: 'ai-evidence-track', title: 'Forma de onda, cambios de escena y rango sugerido dentro del video' },
          peaks.map(v => h('i', { class: 'ai-evidence-peak', style: { height: `${Math.max(3, Number(v) * .28)}px` }, title: 'Nivel de audio' })),
          scenes.map(t => h('i', { class: 'ai-evidence-scene', style: { left: `${t / duration * 100}%` }, title: `Cambio de escena · ${fmtDur(t)}` })),
          h('span', { class: 'ai-evidence-range', style: { left: `${left}%`, width: `${width}%` } }),
          h('span', { class: 'ai-evidence-label' }, `${fmtDur(c.start_ms / 1000)} — ${fmtDur(c.end_ms / 1000)} · ${scenes.filter(t => t * 1000 >= c.start_ms && t * 1000 <= c.end_ms).length} escenas`)),
        h('div', { class: 'ai-times' }, timeField('Inicio', c.start_ms, 'start'), timeField('Final', c.end_ms, 'end')),
        (c.reasons || []).length ? h('p', { class: 'ai-reasons small muted' }, (c.reasons || []).slice(0, 2).join(' · ')) : null,
        h('div', { class: 'ai-actions' },
          h('button', { class: 'btn sm' + (picked ? ' on' : ''), title: picked ? 'Quitar de la selección para exportar' : 'Aceptar para exportar', onClick: () => { picked ? aiState.picked.delete(c.id) : aiState.picked.add(c.id); load(false); } }, picked ? '✓ Aceptado' : 'Aceptar'),
          h('button', { class: 'btn sm', title: 'Abrir el editor para corregir el clip y sus subtítulos', onClick: () => editClip(c) }, 'Editar clip'),
          h('button', { class: 'btn sm', title: 'Agregar a este proyecto', 'aria-label': 'Agregar a este proyecto', onClick: () => addToTimeline(c) }, icon('plus'), 'Agregar'),
          h('button', { class: 'btn sm icon danger', title: 'Descartar esta sugerencia', 'aria-label': 'Descartar esta sugerencia', onClick: async () => { if (await confirmBox('Descartar sugerencia', 'Se quitará esta sugerencia de la lista.', 'Descartar')) { await api('/api/ai-clips/' + c.id, { method: 'DELETE' }); aiState.picked.delete(c.id); await load(); } } }, icon('trash'))));
    }) : [h('p', { class: 'hint ai-empty' }, icon('sparkle'), 'Todavía no hay resultados para este video. Tocá “Buscar mejores clips” y van a aparecer acá, ordenados por puntaje.')]));
    hydrate(res); updBtn();
  };
  const expBtn = h('button', { class: 'btn pri block', onClick: exportPicked }, icon('upload'), 'Exportar seleccionados');
  const batchNote = h('p', { class: 'hint ai-note' }, 'Marcá uno o más resultados de arriba para exportarlos juntos.');
  const batchControls = h('div', { class: 'col' });
  const updBtn = () => {
    const none = !aiState.picked.size;
    expBtn.lastChild.textContent = `Exportar seleccionados (${aiState.picked.size})`;
    expBtn.disabled = none; batchNote.style.display = none ? '' : 'none';
    batchControls.classList.toggle('is-off', none);
    batchControls.querySelectorAll('select').forEach(el => { el.disabled = none; });
  };
  const savedStyles = S.presets.saved_caption || [];
  const captionOptions = Object.entries(S.presets.caption).map(([k, p]) => [k, 'Subtítulos: ' + p.label])
    .concat(savedStyles.map(p => [`saved:${p.id}`, `Estilo guardado: ${p.name}`]), [['none', 'Sin subtítulos']]);
  const deleteStyle = h('button', { class: 'btn sm', style: { display: aiState.style.startsWith('saved:') ? '' : 'none' }, onClick: async () => {
    if (!aiState.style.startsWith('saved:')) return;
    const id = Number(aiState.style.slice(6));
    const selected = savedStyles.find(p => p.id === id);
    if (!selected || !(await confirmBox('Eliminar estilo', `Se eliminará “${selected.name}”.`, 'Eliminar'))) return;
    try { await api('/api/caption-styles/' + id, { method: 'DELETE' }); S.presets = await api('/api/presets'); aiState.style = 'karaoke'; renderLibrary(); }
    catch (e) { toast(e.message, 'err'); }
  } }, 'Eliminar estilo');
  batchControls.append(
    h('div', { class: 'row ai-two' }, sel([['9:16', '9:16 Shorts/Reels'], ['1:1', '1:1'], ['4:5', '4:5'], ['16:9', '16:9']], aiState.aspect, v => aiState.aspect = v),
      sel([['fill', 'Centrado'], ['follow', 'Seguir persona'], ['blur', 'Fondo desenfocado']], aiState.layout, v => aiState.layout = v)),
    h('div', { class: 'row' }, sel(captionOptions, aiState.style, v => { aiState.style = v; deleteStyle.style.display = v.startsWith('saved:') ? '' : 'none'; }), deleteStyle), expBtn);
  out.append(batchNote, batchControls);
  // Tools that act on the selected clip stay disabled (with the reason in the title) until one is selected.
  const isVid = !!(sc && sc.type === 'video');
  const NEED = 'Seleccioná un clip de video en la línea de tiempo para usar esta herramienta.';
  const tool = (key, ic, label, tip, fn, needs, full) => {
    const off = needs === 'clip' ? !isVid : needs === 'visual' ? !(sc && (sc.type === 'video' || sc.type === 'image')) : false;
    return h('button', { class: 'btn ai-tool', type: 'button', 'data-tool': key, 'aria-label': full || label, disabled: off, title: off ? NEED : tip, onClick: fn }, icon(ic), h('span', {}, label));
  };
  wrap.append(card('tools', 'Herramientas del clip', h('div', { class: 'ai-tools' },
    tool('captions', 'captions', 'Subtítulos auto', 'Transcribe y agrega subtítulos automáticos a los videos de la línea de tiempo', autoCaptions, null, 'Subtítulos automáticos'),
    tool('silences', 'scissors', 'Quitar silencios', 'Corta los silencios del clip seleccionado', () => removeSilences(), 'clip'),
    tool('retakes', 'split', 'Quitar repetidas', 'Detecta y quita las tomas repetidas del clip seleccionado', () => removeRetakes(), 'clip', 'Quitar tomas repetidas'),
    tool('pace', 'ripple', 'Auto-ritmo', 'Ajusta el ritmo del clip seleccionado', () => autoPace(), 'visual'),
    tool('clean-voice', 'mic', 'Limpiar voz', 'Menos ruido, voz más clara y volumen parejo en el clip seleccionado o en todos los videos con voz', () => cleanVoice()),
    tool('voiceover', 'mic', 'Voz en off', 'Grabá o generá una voz en off', () => openVoiceOver()),
    tool('styles', 'type', 'Mi estilo', 'Tus estilos de subtítulos guardados', openStyles),
    tool('reframe-follow', 'user', 'Seguir al que habla', 'Reencuadre: la cámara virtual sigue a quien habla', () => reframe('follow'), 'clip', 'Reencuadre: seguir a quien habla'),
    tool('reframe-subject', 'cursor', 'Seguir a un sujeto', 'Reencuadre: marcá a una persona o personaje y la cámara lo sigue, aunque cambie la escena', () => followSubject(), 'clip', 'Reencuadre: seguir a un sujeto'),
    tool('auto-zoom', 'sparkle', 'Zoom en momentos fuertes', 'Zoom corto en los gritos, risas y golpes del clip seleccionado', () => autoZoom(), 'clip'),
    tool('thumbnail', 'image', 'Miniatura', 'Los mejores cuadros del clip seleccionado con un título encima, en PNG', () => thumbnailMaker(), 'clip'),
    tool('reframe-person', 'fit', 'Persona fija', 'Reencuadre: encuadra a una persona fija', () => reframe('person'), 'clip', 'Reencuadre: persona fija'),
    tool('titles', 'sparkle', 'Ideas de título', 'Títulos que enganchan para el clip seleccionado', () => { const c = selClip(); if (!c || c.type !== 'video') return toast('Seleccioná un clip de video.'); openHooks(c, t => addText({ ...byId('impacto').style, content: t }, .25, Math.min(4, c.dur))); }, 'clip'))));
  load(false).catch(e => toast(e.message, 'err'));
  return [head('IA'), body(wrap)];

  async function findClips() {
    const a = assetById(aiState.asset); if (!a) return;
    if (!a.transcribed) await ensureTranscribed(a);
    const [mn, mx] = aiState.range.split(',').map(Number);
    try { await runJob('Buscando los mejores momentos…', `/api/assets/${a.id}/ai-clips`, { count: aiState.count, min: mn, max: mx }); aiState.picked.clear(); await load(); toast('Listo: ordenados por puntaje.', 'ok'); } catch (e) { /* ya avisó */ }
  }
  function opts() {
    const profile = savedStyles.find(p => `saved:${p.id}` === aiState.style);
    return { aspect: aiState.aspect, layout: aiState.layout,
      style: profile ? (profile.style.preset || 'karaoke') : (aiState.style === 'none' ? 'karaoke' : aiState.style),
      captions: aiState.style !== 'none', ...(profile ? { captionStyle: profile.style } : {}) };
  }
  async function updateRange(c, startValue, endValue) {
    const start = startValue == null ? c.start_ms : Math.round(Number(startValue) * 1000);
    const end = endValue == null ? c.end_ms : Math.round(Number(endValue) * 1000);
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end > asset.duration_ms || end - start < 100) {
      toast('El inicio y el final tienen que quedar dentro del video y dejar al menos 0,1 s.', 'err');
      await load();
      return;
    }
    try {
      await api('/api/ai-clips/' + c.id, { method: 'PATCH', body: { start_ms: start, end_ms: end } });
      await load();
    } catch (e) { toast(e.message, 'err'); await load(); }
  }
  async function editClip(c) {
    await saveNow();
    try { const r = await runJob('Armando el proyecto…', `/api/ai-clips/${c.id}/project`, opts()); await openProject(r.project_id); toast('Proyecto creado. Ajustá y exportá.', 'ok'); } catch (e) { /* aviso mostrado */ }
  }
  function addToTimeline(c) {
    const a = assetById(c.asset_id);
    addAssetClip(a, { in: c.start_ms / 1000, dur: (c.end_ms - c.start_ms) / 1000 });
    toast('Clip agregado al final de la línea de tiempo.', 'ok');
  }
  async function exportPicked() {
    const ids = [...aiState.picked]; if (!ids.length) return;
    try {
      const r = await runJob(`Exportando ${ids.length} clips…`, '/api/ai-clips/export', { ids, ...opts(), resolution: S.settings.res, fps: S.settings.fps, quality: 'media' });
      toast(`${r.exports.length} clips exportados. Mirá “Descargas”.`, 'ok', 6000); emit('open-downloads');
    } catch (e) { /* aviso mostrado */ }
  }
  function preview(c) {
    const player = clipPlayer(`/api/assets/${c.asset_id}/media`, c.start_ms / 1000, c.end_ms / 1000);
    modal({ title: c.title, wide: true, body: h('div', {}, player.el,
      h('p', { class: 'hint mt' }, `Del ${fmtDur(c.start_ms / 1000)} al ${fmtDur(c.end_ms / 1000)} del video · ${Math.round((c.end_ms - c.start_ms) / 1000)} s`),
      c.text ? h('p', { class: 'hint' }, c.text) : null), onClose: player.stop });
  }
}

// ---------- Formas ----------
function addShape(p) {
  const tr = ensureTrack('video', 'Formas');
  const [aw, ah] = String(S.p.aspect || '9:16').split(':').map(Number);
  const { w, h } = presetSize(p, aw || 9, ah || 16);
  const shape = { w, h, color: p.color };
  if (p.kind !== 'rect') shape.kind = p.kind;      // rectangles stay kind-less so old and new projects look the same
  if (p.stroke) shape.stroke = p.stroke;
  addClip(newClip('shape', { track: tr.id, start: S.t, dur: 3, y: p.y, opacity: p.op ?? 1, shape }));
}
function pStickersTab() {
  const box = h('div');
  pStickers(box, { api, h, icon, toast, runJob, addAssetClip: async id => {
    await loadAssets();
    const a = assetById(id);
    if (a) addAssetClip(a);
  } });
  return [head('Stickers'), body(box)];
}

function shapeTile(p) {
  const t = tileSize(p, 64, 36);
  return h('div', {}, h('div', { class: 'preset', title: p.name, onClick: () => addShape(p) },
    h('div', { style: { width: t.w + 'px', height: t.h + 'px', opacity: p.op ?? 1, flex: 'none', ...shapeCss(p, t.w, t.h) } })), h('div', { class: 'plabel' }, p.name));
}
function pShapes() {
  const groups = SHAPE_GROUPS.map(g => [h('div', { class: 'hint mt', style: { fontWeight: '600' } }, g),
    h('div', { class: 'grid', style: { gridTemplateColumns: 'repeat(3,1fr)' } }, SHAPE_PRESETS.filter(p => p.group === g).map(shapeTile))]);
  return [head('Formas'), body(h('div', {}, ...groups.flat()),
    h('p', { class: 'hint mt' }, 'Útiles como fondo de textos, marcos, flechas, globos o separadores. Se agregan en una pista “Formas” encima del video; el tipo de forma se cambia en el panel del clip.'))];
}

// ---------- Escenas ----------
// times: every detected cut (media time); off: cuts the user unchecked.
let sceneState = { times: [], asset: null, threshold: .32, minGap: 1, off: new Set() };
function pScenes() {
  const c = selClip(), a = c && c.type === 'video' ? assetById(c.asset) : null, st = sceneState;
  const cuts = st.asset === (a && a.id) ? spaceCuts(st.times, st.minGap) : [];
  const picked = cuts.filter(t => !st.off.has(t));
  const sensVal = h('span', { class: 'v' }, st.threshold.toFixed(2));
  const sens = h('input', { type: 'range', min: .1, max: .9, step: .02, value: st.threshold,
    onInput: e => { st.threshold = +e.target.value; sensVal.textContent = st.threshold.toFixed(2); } });
  const gap = h('input', { type: 'number', min: 0, max: 30, step: .5, value: st.minGap, class: 'num',
    onChange: e => { st.minGap = Math.max(0, Math.min(30, +e.target.value || 0)); renderLibrary(); } });
  const list = h('div', {});
  if (cuts.length) list.append(
    h('p', { class: 'hint', 'aria-live': 'polite' }, `${picked.length} de ${cuts.length} cortes marcados.`),
    h('div', { class: 'list' }, cuts.map((t, i) => {
      const box = h('input', { type: 'checkbox', checked: !st.off.has(t), onChange: () => { box.checked ? st.off.delete(t) : st.off.add(t); renderLibrary(); } });
      return h('div', { class: 'it' }, box, h('span', { class: 't', style: { cursor: 'pointer' }, onClick: () => { const tt = srcToTimeline(a.id, t); if (tt != null) seek(tt); } }, `Escena ${i + 2}`),
        h('span', { class: 'small muted' }, fmtDur(t)));
    })),
    h('button', { class: 'btn pri block mt', disabled: !picked.length, onClick: () => splitAtScenes(selClip(), picked) }, icon('scissors'), 'Dividir el clip en los cortes marcados'));
  const detect = async () => {
    try {
      const times = await detectScenes(a, st.threshold);
      Object.assign(st, { times, asset: a.id, off: new Set() }); renderLibrary();
      if (!times.length) toast('No encontré cambios de escena claros.');
    } catch (e) { }
  };
  return [head('Escenas'), body(h('p', { class: 'hint mb' }, 'Detecta los cambios de plano del video seleccionado para cortar rápido o armar compilaciones.'),
    h('div', { class: 'f' }, labelFor('Umbral (más bajo detecta más cortes)', sens), sens, sensVal),
    h('div', { class: 'f nov' }, labelFor('Separación mínima (s)', gap), gap),
    h('button', { class: 'btn block', disabled: !a, onClick: detect }, icon('scenes'), a ? 'Detectar escenas' : 'Seleccioná un clip de video'), h('div', { style: { height: '12px' } }), list)];
}

// ---------- Filtros y Efectos ----------
// Filtros are colour looks stored in clip.fx; Efectos are animated video effects stored in clip.vfx = {type, amount}.
let fxQuery = '', vfxQuery = '';
const visualClip = () => { const x = selClip(); return x && ['video', 'image'].includes(x.type) ? x : null; };
function pFx() {
  const c = selClip();
  const grid = h('div', { class: 'fxgrid' });
  const draw = q => { fxQuery = q; grid.replaceChildren(...groupedItems(LOOK_FILTERS, FILTER_CATEGORIES, q, f => h('div', {},
    h('div', { class: 'preset fx-sample', style: { filter: cssFilter(f.fx) }, onClick: () => { const x = visualClip(); if (!x) return toast('Seleccioná un clip de video o imagen.'); change(() => { x.fx = { ...f.fx }; }); } }),
    h('div', { class: 'plabel' }, f.label)))); };
  draw(fxQuery);
  const search = searchBox('Buscar filtro', draw); search.value = fxQuery;
  return [head('Filtros'), body(h('p', { class: 'hint mb' }, c && (c.type === 'video' || c.type === 'image') ? 'Tocá un filtro para aplicarlo al clip seleccionado.' : 'Seleccioná un clip de video o imagen.'),
    search, grid,
    sec('Fundidos', h('div', { class: 'seg' }, h('button', { class: 'btn sm', onClick: () => { const x = selClip(); if (x) change(() => { x.fadeIn = .5; x.fadeOut = .5; }); else toast('Seleccioná un clip.'); } }, 'Entrada y salida 0.5 s'), h('button', { class: 'btn sm', onClick: () => { const x = selClip(); if (x) change(() => { x.fadeIn = 0; x.fadeOut = 0; }); } }, 'Quitar'))))];
}
function pVfx() {
  const c = visualClip(), cur = c && vfxSpec(c);
  const grid = h('div', { class: 'fxgrid' });
  const draw = q => { vfxQuery = q; grid.replaceChildren(...groupedItems(VFX, VFX_CATEGORIES, q, v => h('div', {},
    h('div', { class: 'preset fx-sample vfx-tile ' + v.css + (cur && cur.type === v.id ? ' on' : ''), onClick: () => {
      const x = visualClip(); if (!x) return toast('Seleccioná un clip de video o imagen.');
      change(() => { x.vfx = { type: v.id, amount: x.vfx && x.vfx.type === v.id ? x.vfx.amount : VFX_DEFAULT_AMOUNT }; }); renderLibrary();
    } }), h('div', { class: 'plabel' }, v.label)))); };
  const ovBox = h('div', { class: 'fxgrid ovgrid' });
  const drawOv = () => ovBox.replaceChildren(...overlayTiles(vfxQuery));
  const drawAll = q => { draw(q); drawOv(); };
  draw(vfxQuery);
  if (overlayPacks) drawOv(); else loadOverlayPacks().then(drawOv);
  const search = searchBox('Buscar efecto', drawAll); search.value = vfxQuery;
  return [head('Efectos'), body(h('p', { class: 'hint mb' }, c ? 'Tocá un efecto para aplicarlo al clip seleccionado (uno por clip). La intensidad se ajusta en el panel de la derecha.' : 'Seleccioná un clip de video o imagen.'),
    cur ? h('button', { class: 'btn sm mb', onClick: () => { const x = visualClip(); if (x) { change(() => { delete x.vfx; }); renderLibrary(); } } }, 'Quitar efecto') : null,
    search,
    sec('Superposiciones', h('p', { class: 'hint mb' }, 'Efectos con video real (nieve, lluvia, luces, polvo de película…). Los que muestran la flecha se descargan al tocarlos y se aplican como una capa encima del clip.'), ovBox),
    sec('Efectos incluidos', grid, h('p', { class: 'hint mt' }, 'Vienen con la app. La vista previa aproxima cada efecto; la exportación lo aplica con FFmpeg.')))];
}

// ---------- Superposiciones (downloadable overlay effects) ----------
// Each overlay is a catalog pack (kind "overlay") holding a looping black-background mp4. Applying one imports that mp4 as a
// library asset and puts it on a video track above the target clip with the "screen" blend, as a single undo step.
let overlayPacks = null;
const overlayAssets = new Map();   // pack id -> library asset id, so applying the same effect twice does not import it twice
const overlayBusy = new Set();
async function loadOverlayPacks() {
  try { overlayPacks = (await api('/api/packs?kind=overlay')).packs || []; } catch (e) { overlayPacks = []; }
}
function overlayTiles(query) {
  const groups = groupOverlays(overlayPacks, query);
  if (!groups.length) return [h('p', { class: 'hint' }, overlayPacks && overlayPacks.length ? 'Sin resultados.' : (overlayPacks ? 'No hay superposiciones disponibles.' : 'Cargando…'))];
  return groups.flatMap(g => [h('div', { class: 'grp-h' }, g.label), h('div', { class: 'grp-items' }, g.items.map(overlayTile))]);
}
function overlayTile(pack) {
  const state = overlayTileState(pack), busy = overlayBusy.has(pack.id);
  const hint = state === 'installed' ? 'Aplicar' : state === 'downloadable' ? `Descargar y aplicar (${overlaySizeText(pack)})` : 'Todavía no está publicado';
  return h('div', {},
    h('button', { class: 'preset ov-tile', type: 'button', disabled: state === 'unavailable' || busy, title: `${pack.label}: ${hint}`, 'aria-label': `${pack.label}. ${hint}`, onClick: () => applyOverlay(pack) },
      pack.preview ? h('img', { class: 'ov-img', src: pack.preview, alt: '' }) : null,
      state === 'downloadable' ? h('span', { class: 'ov-dl' }, icon('download'), overlaySizeText(pack)) : null,
      busy ? h('span', { class: 'ov-busy' }, 'Un momento…') : null),
    h('div', { class: 'plabel' }, pack.label));
}
async function applyOverlay(pack) {
  const proj = S.p;
  if (!proj || overlayBusy.has(pack.id)) return;
  const target = overlayTarget(visualClip(), S.t);
  overlayBusy.add(pack.id); renderLibrary();
  try {
    let cur = pack;
    if (!cur.installed) {
      try { await runJob(`Descargando ${pack.label}`, `/api/packs/${pack.id}/download`, {}); } catch (e) { return; }   // runJob already told the user
      await loadOverlayPacks();
      cur = overlayPacks.find(p => p.id === pack.id) || cur;
    }
    const name = overlayVideoItem(cur);
    if (!name) throw new Error('No encontré el efecto descargado.');
    let asset = assetById(overlayAssets.get(cur.id));
    if (!asset) {
      const { asset_id } = await api(`/api/packs/${cur.id}/items/${encodeURIComponent(name)}/import`, { method: 'POST', body: {} });
      await loadAssets();
      asset = assetById(asset_id);
      if (!asset) throw new Error('No pude agregar el efecto a la biblioteca.');
      overlayAssets.set(cur.id, asset_id);
    }
    if (S.p !== proj) return;     // another project was opened meanwhile
    let id;
    change(p => {
      const found = overlayTrackFor(p.tracks, p.clips, target.aboveTrack, target.start, target.dur);
      const tr = (found && p.tracks.find(t => t.id === found)) || addTrack('video', OVERLAY_TRACK_NAME);
      const c = placeAssetClip(p, asset, { t: target.start, trackId: tr.id, dur: target.dur });
      c.blend = 'screen'; c.fit = 'fill'; id = c.id;
    });
    S.sel = id; emit('select');
    toast(`${pack.label} aplicado. Ajustá la opacidad desde el panel de la derecha.`, 'ok');
  } catch (e) { toast(e.message, 'err'); }
  finally { overlayBusy.delete(pack.id); renderLibrary(); }
}

// ---------- Plantillas ----------
function pTpl() {
  const mk = (inner) => h('div', { style: { width: '34px', height: '60px', background: '#111', border: '1px solid #444', borderRadius: '4px', position: 'relative', overflow: 'hidden' } }, ...inner);
  const bx = (t, hh, bg, extra = {}) => h('div', { style: { position: 'absolute', left: 0, right: 0, top: t + '%', height: hh + '%', background: bg, ...extra } });
  const T = [['fill', 'Pantalla completa', [bx(0, 100, '#5b7db1')]], ['fit', 'Ajustar (con bordes)', [bx(35, 30, '#5b7db1')]], ['blur', 'Fondo desenfocado', [bx(0, 100, '#34445f', { filter: 'blur(2px)' }), bx(35, 30, '#5b7db1')]],
    ['stack', 'Cámara + juego', [bx(0, 35, '#c2708a'), bx(36, 64, '#5b7db1')]], ['two', 'Dos personas', [bx(0, 49, '#c2708a'), bx(51, 49, '#6bb28a')]]];
  return [head('Plantillas'), body(h('p', { class: 'hint mb' }, 'Reorganizá el clip seleccionado para formato vertical.'),
    h('div', { class: 'grid', style: { gridTemplateColumns: 'repeat(3,1fr)' } }, T.map(([k, n, parts]) => h('div', {}, h('div', { class: 'preset', style: { aspectRatio: '3/4' }, onClick: () => applyLayout(k) }, mk(parts)), h('div', { class: 'plabel' }, n)))),
    h('p', { class: 'hint mt' }, '“Cámara + juego” busca sola la cámara del streamer y te la muestra para confirmar (si no la encuentra, la marcás vos). “Dos personas” te pide marcar con un recuadro qué parte del video va en cada mitad.'))];
}

// ---------- Sonidos ----------
const soundsUi = {
  query: '',
  category: 'all',
  apiItems: [],
  fetched: false,
  fetching: false,
  durations: new Map(),
  savedNotice: null,
  busyDownload: new Set(),
  audio: null,
  raf: 0,
  playToken: 0,
  playback: { name: null, state: 'idle', currentTime: 0, duration: 0 },
  syncCards: null,
};

function ensureSoundsAudio() {
  if (soundsUi.audio) return soundsUi.audio;
  const audio = new Audio();
  audio.preload = 'metadata';
  audio.addEventListener('loadedmetadata', () => {
    const name = soundsUi.playback.name;
    if (name && Number.isFinite(audio.duration) && audio.duration > 0) {
      soundsUi.durations.set(name, audio.duration);
      soundsUi.playback.duration = audio.duration;
      soundsUi.syncCards?.();
    }
  });
  audio.addEventListener('timeupdate', () => {
    if (!soundsUi.playback.name) return;
    soundsUi.playback.currentTime = audio.currentTime || 0;
    soundsUi.syncCards?.();
  });
  audio.addEventListener('ended', () => {
    stopSoundsRaf();
    soundsUi.playback.state = 'idle';
    soundsUi.playback.currentTime = 0;
    soundsUi.syncCards?.();
  });
  audio.addEventListener('error', () => {
    if (!soundsUi.playback.name || !audio.getAttribute('src')) return;
    stopSoundsRaf();
    soundsUi.playback.state = 'idle';
    soundsUi.playback.currentTime = 0;
    soundsUi.syncCards?.();
    toast('No se pudo reproducir el sonido.', 'err');
  });
  soundsUi.audio = audio;
  return audio;
}

function stopSoundsRaf() {
  if (soundsUi.raf) {
    cancelAnimationFrame(soundsUi.raf);
    soundsUi.raf = 0;
  }
}

function startSoundsRaf() {
  stopSoundsRaf();
  const tick = () => {
    if (soundsUi.playback.state !== 'playing' || !soundsUi.audio) {
      soundsUi.raf = 0;
      return;
    }
    soundsUi.playback.currentTime = soundsUi.audio.currentTime || 0;
    if (Number.isFinite(soundsUi.audio.duration) && soundsUi.audio.duration > 0) {
      soundsUi.playback.duration = soundsUi.audio.duration;
    }
    soundsUi.syncCards?.();
    soundsUi.raf = requestAnimationFrame(tick);
  };
  soundsUi.raf = requestAnimationFrame(tick);
}

function stopSoundsPreview() {
  soundsUi.playToken++;
  stopSoundsRaf();
  if (soundsUi.audio) {
    soundsUi.audio.pause();
    soundsUi.audio.removeAttribute('src');
    soundsUi.audio.load();
  }
  soundsUi.playback = { name: null, state: 'idle', currentTime: 0, duration: 0 };
  soundsUi.syncCards?.();
}

function soundsCatalog() {
  const items = buildSfxCatalog(soundsUi.apiItems, SFX_GROUPS, S.assets);
  for (const item of items) {
    if (soundsUi.durations.has(item.name)) {
      item.durationSec = soundsUi.durations.get(item.name);
    } else if (item.durationSec != null) {
      soundsUi.durations.set(item.name, item.durationSec);
    }
  }
  return items;
}

function pSounds() {
  let catalog = soundsCatalog();
  const countBadge = h('span', { class: 'sfx-count', 'aria-live': 'polite' });
  const chipsWrap = h('div', { class: 'sfx-chips', role: 'group', 'aria-label': 'Filtrar sonidos por categoría' });
  const savedBox = h('div', { class: 'sfx-saved', hidden: true, 'aria-live': 'polite' });
  const listEl = h('div', { class: 'sfx-list', role: 'list', 'aria-label': 'Lista de efectos de sonido' });
  const cardRefs = new Map();

  const renderSavedNotice = () => {
    const info = soundsUi.savedNotice;
    if (!info) {
      savedBox.hidden = true;
      savedBox.replaceChildren();
      return;
    }
    savedBox.hidden = false;
    savedBox.replaceChildren(
      h('div', { class: 'sfx-saved-main' },
        icon('folder'),
        h('div', { class: 'sfx-saved-copy' },
          h('strong', {}, 'WAV guardado'),
          h('span', { class: 'sfx-saved-file', title: info.filename }, `Guardado en la carpeta de exportaciones: ${info.filename}`))),
      h('div', { class: 'sfx-saved-acts' },
        h('button', {
          class: 'btn sm',
          type: 'button',
          onClick: () => api('/api/open-exports-folder', { body: {} }).catch(e => toast(e.message, 'err')),
        }, 'Abrir carpeta'),
        h('button', {
          class: 'sfx-saved-close',
          type: 'button',
          title: 'Ocultar aviso',
          'aria-label': 'Ocultar aviso',
          onClick: () => { soundsUi.savedNotice = null; renderSavedNotice(); },
        }, icon('x'))));
    hydrate(savedBox);
  };

  const syncCardStates = () => {
    if (!listEl.isConnected) return;
    const pb = soundsUi.playback;
    for (const [name, ref] of cardRefs.entries()) {
      const isCurrent = pb.name === name;
      const state = isCurrent ? pb.state : 'idle';
      const isPlaying = state === 'playing';
      const isPaused = state === 'paused';
      const isLoading = state === 'loading';
      const dur = (isCurrent && pb.duration > 0 ? pb.duration : null) ?? soundsUi.durations.get(name) ?? ref.item.durationSec ?? 0;
      const cur = isCurrent ? pb.currentTime : 0;
      const ratio = sfxProgressRatio(cur, dur);
      const active = isPlaying || isPaused || isLoading;

      ref.card.classList.toggle('is-active', active);
      ref.card.classList.toggle('is-playing', isPlaying);
      ref.card.classList.toggle('is-loading', isLoading);

      ref.playBtn.setAttribute('aria-label', `${isPlaying ? 'Pausar' : 'Reproducir'} ${ref.item.label}`);
      ref.playBtn.setAttribute('aria-pressed', String(isPlaying));
      ref.playBtn.title = isLoading ? 'Generando sonido…' : isPlaying ? 'Pausar' : 'Escuchar';
      const nextIcon = isPlaying ? 'pause' : 'play';
      if (ref.playBtn.dataset.icon !== nextIcon) {
        ref.playBtn.dataset.icon = nextIcon;
        ref.playBtn.replaceChildren(icon(nextIcon));
      }

      const durText = formatSfxDuration(dur);
      const metaDur = active && dur > 0
        ? `${cur.toFixed(1)} / ${durText}`
        : durText;
      ref.durEl.textContent = metaDur;
      ref.durEl.hidden = !metaDur;

      ref.fillEl.style.width = `${(ratio * 100).toFixed(2)}%`;
      ref.progEl.classList.toggle('is-seekable', isCurrent && (isPlaying || isPaused) && dur > 0);
      ref.progEl.setAttribute('aria-valuemax', dur > 0 ? dur.toFixed(2) : '0');
      ref.progEl.setAttribute('aria-valuenow', cur.toFixed(2));
      ref.progEl.tabIndex = isCurrent && dur > 0 ? 0 : -1;

      const busyDl = soundsUi.busyDownload.has(name);
      ref.dlBtn.disabled = busyDl;
      ref.dlBtn.classList.toggle('is-busy', busyDl);
    }
  };
  soundsUi.syncCards = syncCardStates;

  const togglePlay = async (item) => {
    const audio = ensureSoundsAudio();
    const pb = soundsUi.playback;

    if (pb.name === item.name && pb.state === 'playing') {
      audio.pause();
      stopSoundsRaf();
      pb.state = 'paused';
      syncCardStates();
      return;
    }

    if (pb.name === item.name && pb.state === 'paused' && audio.getAttribute('src')) {
      try {
        if (audio.ended || (audio.duration > 0 && audio.currentTime >= audio.duration - 0.02)) {
          audio.currentTime = 0;
        }
        pb.state = 'playing';
        syncCardStates();
        await audio.play();
        startSoundsRaf();
      } catch (e) {
        pb.state = 'idle';
        stopSoundsRaf();
        syncCardStates();
        toast('No se pudo reproducir el sonido. ' + e.message, 'err');
      }
      return;
    }

    const token = ++soundsUi.playToken;
    stopSoundsRaf();
    audio.pause();
    soundsUi.playback = {
      name: item.name,
      state: 'loading',
      currentTime: 0,
      duration: soundsUi.durations.get(item.name) ?? item.durationSec ?? 0,
    };
    syncCardStates();

    try {
      const { asset_id } = await api(`/api/sfx/${encodeURIComponent(item.name)}`, { method: 'POST' });
      if (token !== soundsUi.playToken) return;
      if (!assetById(asset_id)) await loadAssets();
      const asset = assetById(asset_id);
      if (asset && typeof asset.duration_ms === 'number' && asset.duration_ms > 0) {
        const sec = asset.duration_ms / 1000;
        soundsUi.durations.set(item.name, sec);
        soundsUi.playback.duration = sec;
      }
      if (token !== soundsUi.playToken || !listEl.isConnected) return;
      audio.src = `/api/assets/${asset_id}/media`;
      audio.currentTime = 0;
      await audio.play();
      if (token !== soundsUi.playToken) {
        audio.pause();
        return;
      }
      soundsUi.playback.state = 'playing';
      syncCardStates();
      startSoundsRaf();
    } catch (e) {
      if (token !== soundsUi.playToken) return;
      stopSoundsRaf();
      soundsUi.playback = { name: null, state: 'idle', currentTime: 0, duration: 0 };
      syncCardStates();
      if (listEl.isConnected) toast('No se pudo preparar el sonido. ' + e.message, 'err');
    }
  };

  const downloadSound = async (item) => {
    if (soundsUi.busyDownload.has(item.name)) return;
    soundsUi.busyDownload.add(item.name);
    syncCardStates();
    try {
      const desktopSave = S.health?.desktopTour != null;
      const { asset_id, filename } = await api(`/api/sfx/${encodeURIComponent(item.name)}${desktopSave ? '/download' : ''}`, { method: 'POST' });
      if (desktopSave) {
        soundsUi.savedNotice = { name: item.name, label: item.label, filename };
        renderSavedNotice();
        toast(`Guardado en exportaciones: ${filename}`, 'ok', 4200);
      }
      if (!assetById(asset_id)) await loadAssets();
      const asset = assetById(asset_id);
      if (asset && typeof asset.duration_ms === 'number' && asset.duration_ms > 0) {
        soundsUi.durations.set(item.name, asset.duration_ms / 1000);
      }
      if (desktopSave || !listEl.isConnected) return;
      const href = `/api/assets/${asset_id}/media`;
      // The media endpoint supplies an internal filename in Content-Disposition.
      const response = await fetch(href);
      if (!response.ok) throw new Error('No se pudo descargar el archivo.');
      const url = URL.createObjectURL(await response.blob());
      h('a', { href: url, download: `${item.name}.wav` }).click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (e) {
      if (listEl.isConnected) toast('No se pudo preparar el sonido. ' + e.message, 'err');
    } finally {
      soundsUi.busyDownload.delete(item.name);
      syncCardStates();
    }
  };

  const seekCard = (item, clientX, progEl) => {
    const audio = soundsUi.audio;
    if (!audio || soundsUi.playback.name !== item.name) return;
    const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : soundsUi.playback.duration;
    if (!dur) return;
    const rect = progEl.getBoundingClientRect();
    if (!rect.width) return;
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    const target = ratio * dur;
    audio.currentTime = target;
    soundsUi.playback.currentTime = target;
    syncCardStates();
  };

  const renderCard = (item) => {
    const playBtn = h('button', {
      class: 'sfx-play',
      type: 'button',
      'data-icon': 'play',
      'aria-label': `Reproducir ${item.label}`,
      'aria-pressed': 'false',
      title: 'Escuchar',
      onClick: () => togglePlay(item),
    }, icon('play'));

    const durEl = h('span', { class: 'sfx-dur', hidden: true });
    const fillEl = h('span', { class: 'sfx-progress-fill' });
    const progEl = h('div', {
      class: 'sfx-progress',
      role: 'slider',
      tabindex: '-1',
      'aria-label': `Progreso de ${item.label}`,
      'aria-valuemin': '0',
      'aria-valuemax': '0',
      'aria-valuenow': '0',
      onPointerdown: e => {
        if (soundsUi.playback.name !== item.name || !['playing', 'paused'].includes(soundsUi.playback.state)) return;
        e.preventDefault();
        seekCard(item, e.clientX, progEl);
      },
      onKeydown: e => {
        const audio = soundsUi.audio;
        if (!audio || soundsUi.playback.name !== item.name) return;
        const dur = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : soundsUi.playback.duration;
        if (!dur) return;
        let next = null;
        if (e.key === 'ArrowRight') next = Math.min(dur, (audio.currentTime || 0) + 0.1);
        else if (e.key === 'ArrowLeft') next = Math.max(0, (audio.currentTime || 0) - 0.1);
        else if (e.key === 'Home') next = 0;
        else if (e.key === 'End') next = dur;
        if (next == null) return;
        e.preventDefault();
        audio.currentTime = next;
        soundsUi.playback.currentTime = next;
        syncCardStates();
      },
    }, h('span', { class: 'sfx-progress-track' }, fillEl));

    const dlBtn = h('button', {
      class: 'sfx-act-btn sfx-dl',
      type: 'button',
      title: 'Descargar WAV',
      'aria-label': `Descargar ${item.label} en WAV`,
      onClick: () => downloadSound(item),
    }, icon('download'));

    const addBtn = h('button', {
      class: 'sfx-act-btn sfx-add',
      type: 'button',
      title: 'Agregar en la pista Efectos',
      'aria-label': `Agregar ${item.label} a la línea de tiempo`,
      onClick: () => addSoundEffect({ start: S.t }, item.name),
    }, icon('plus'), h('span', { class: 'sfx-add-lbl' }, 'Agregar'));

    const card = h('article', { class: 'sfx-card', role: 'listitem', 'data-sfx': item.name },
      playBtn,
      h('div', { class: 'sfx-mid' },
        h('div', { class: 'sfx-head-line' },
          h('span', { class: 'sfx-name', title: item.label }, item.label)),
        h('div', { class: 'sfx-meta' },
          h('span', { class: 'sfx-cat' }, item.category),
          durEl),
        progEl),
      h('div', { class: 'sfx-actions' }, dlBtn, addBtn));

    cardRefs.set(item.name, { item, card, playBtn, durEl, progEl, fillEl, dlBtn });
    return card;
  };

  const drawChips = () => {
    const categories = sfxCategories(catalog);
    if (soundsUi.category !== 'all' && !categories.some(c => c.id === soundsUi.category)) {
      soundsUi.category = 'all';
    }
    chipsWrap.replaceChildren(...categories.map(c =>
      h('button', {
        class: 'chip sfx-chip' + (soundsUi.category === c.id ? ' on' : ''),
        type: 'button',
        'data-cat': c.id,
        'aria-pressed': String(soundsUi.category === c.id),
        onClick: () => {
          soundsUi.category = c.id;
          drawChips();
          drawList();
          const btn = chipsWrap.querySelector(`.sfx-chip[data-cat="${CSS.escape ? CSS.escape(c.id) : c.id}"]`);
          btn?.focus();
        },
      }, c.label, h('span', { class: 'n' }, String(c.count)))));
  };

  const drawList = () => {
    const filtered = filterSfx(catalog, { category: soundsUi.category, query: soundsUi.query });
    countBadge.textContent = filtered.length === catalog.length
      ? String(catalog.length)
      : `${filtered.length} / ${catalog.length}`;
    cardRefs.clear();

    if (!filtered.length) {
      listEl.replaceChildren(
        h('div', { class: 'sfx-empty', role: 'status' },
          icon('search'),
          h('p', { class: 'sfx-empty-title' }, 'No se encontraron sonidos'),
          h('p', { class: 'sfx-empty-sub' }, 'Probá con otro nombre o cambiá de categoría.'),
          (soundsUi.query || soundsUi.category !== 'all') ? h('button', {
            class: 'btn sm',
            type: 'button',
            onClick: () => {
              soundsUi.query = '';
              soundsUi.category = 'all';
              searchInput.value = '';
              drawChips();
              drawList();
              searchInput.focus();
            },
          }, 'Limpiar filtros') : null));
      hydrate(listEl);
      return;
    }

    listEl.replaceChildren(...filtered.map(renderCard));
    hydrate(listEl);
    syncCardStates();
  };

  const searchInput = h('input', {
    type: 'search',
    class: 'sfx-search-inp',
    placeholder: 'Buscar sonido o categoría…',
    'aria-label': 'Buscar sonidos',
    value: soundsUi.query,
    onInput: e => {
      soundsUi.query = e.target.value;
      drawList();
    },
  });

  const panelBody = h('div', { class: 'pb sfx-panel' },
    h('div', { class: 'sfx-top' },
      h('p', { class: 'sfx-sub' }, 'Se generan localmente y se insertan en la pista «Efectos» en el cursor.'),
      h('div', { class: 'sfx-search' }, icon('search'), searchInput),
      chipsWrap,
      savedBox),
    listEl);

  drawChips();
  renderSavedNotice();
  drawList();

  if (!soundsUi.fetched && !soundsUi.fetching) {
    soundsUi.fetching = true;
    api('/api/sfx').then(items => {
      soundsUi.fetched = true;
      if (Array.isArray(items) && items.length) {
        soundsUi.apiItems = items;
        if (S.tab === 'sounds' && listEl.isConnected) {
          catalog = soundsCatalog();
          drawChips();
          drawList();
        }
      }
    }).catch(() => { /* Keep built-in SFX_GROUPS catalog when offline or unavailable. */ })
      .finally(() => { soundsUi.fetching = false; });
  }

  return [head('Sonidos', countBadge), panelBody];
}

const PANELS = { media: pMedia, sounds: pSounds, text: pText, subs: pSubs, ai: pAI, shapes: pShapes, stickers: pStickersTab, scenes: pScenes, fx: pFx, vfx: pVfx, tpl: pTpl };
export async function renderLibrary() {
  if (!S.p) return;
  const keepScroll = root.querySelector('.pb') ? root.querySelector('.pb').scrollTop : 0;
  if (S.tab !== 'sounds') {
    stopSoundsPreview();
    soundsUi.syncCards = null;
  }
  const parts = await PANELS[S.tab]();
  root.querySelector('audio')?.pause();
  root.replaceChildren(...parts); hydrate(root);
  const pb = root.querySelector('.pb'); if (pb) pb.scrollTop = keepScroll;
}
on('assets', () => { if (['media', 'ai', 'subs'].includes(S.tab)) renderLibrary(); });
on('select', () => { if (['ai', 'scenes', 'fx', 'vfx', 'subs'].includes(S.tab)) renderLibrary(); });
on('goto-tab', d => setTab(d.tab));
on('project', d => { if (d.src === 'load') renderLibrary(); });
