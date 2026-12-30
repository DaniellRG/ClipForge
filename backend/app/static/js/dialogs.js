import { helpRows } from './shortcuts.js';
import { S, change, saveSettings, openProject, newProject, projectAssets, saveNow, emit, ASPECTS, assetById, loadAssets, addAssetClip, newClip, addClip, selClip, duration, canvasDims } from './store.js';
import { api, pollJob, runJob, cancelJob } from './api.js';
import { JOB_LABEL, observeJobs, soundEnabled, setSoundEnabled, playChime } from './notifications.js';
import { exportCutList } from './actions.js';
import { captureStyle, applyStyle, styleFile, parseStyleFile } from './mystyle.js';
import { h, icon, hydrate, modal, toast, confirmBox, fmtSize, fmtDur, clamp, task, uid, labelFor } from './util.js';
import { formatClock, parseClock } from './timefmt.js';
import { detectClipLink, PLATFORM_NAMES, HLS_LIBRARY_URL } from './streamlinks.js';
import { createRangeBar, validateRange, nextSelection, defaultSelection } from './rangebar.js';
import { clipLengthsRequest } from './aiclips_lengths.js';
import { defaultExportName, useHardware } from './exportname.js';
import { parseUtc, clockTime, ago, dayLabel } from './when.js';

const field = (label, el) => h('div', { class: 'f nov' }, labelFor(label, el), el);
const sel = (opts, val, fn) => { const s = h('select', { onChange: e => fn(e.target.value) }, opts.map(([v, l]) => h('option', { value: v, selected: String(v) === String(val) }, l))); return s; };

// ---------- formato ----------
export function openAspect() {
  let m;
  const items = Object.keys(ASPECTS).map(a => h('button', { class: 'chip' + (S.p.aspect === a ? ' on' : ''), onClick: () => { change(p => { p.aspect = a; }); m.close(); } }, a));
  m = modal({ title: 'Formato del video', body: h('div', {}, h('div', { class: 'seg' }, items), h('p', { class: 'hint mt' }, '9:16 para Shorts, Reels y TikTok · 16:9 para YouTube · 1:1 y 4:5 para el feed de Instagram.')) });
}

// ---------- exportar ----------
export function openExport() {
  if (!S.p.clips.length) return toast('La línea de tiempo está vacía.');
  const o = { resolution: S.settings.res, fps: String(S.p?.fps || S.settings.fps), quality: S.settings.quality, codec: S.settings.codec || 'h264', hardware: false };
  const prog = h('div', { class: 'prog', style: { display: 'none' } }, h('div')), msg = h('div', { class: 'small muted mt' });
  const out = h('div', { class: 'mt' });
  // 15 s preview: starts by itself when the dialog opens; temporary file on the server, deleted when the dialog closes.
  const pvBox = { width: '146px', aspectRatio: '9 / 16', maxHeight: '260px', borderRadius: '8px', background: '#000' };
  const [cw, ch] = canvasDims(); pvBox.aspectRatio = `${cw} / ${ch}`; if (cw > ch) { pvBox.width = '100%'; pvBox.maxWidth = '420px'; }
  const pvMsg = h('div', { class: 'small muted', 'aria-live': 'polite' }, 'Preparando vista previa…');
  const pvBar = h('div', { class: 'prog', style: { width: '80%' } }, h('div'));
  const pv = h('div', { class: 'mb' }, h('div', { style: { ...pvBox, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '8px', padding: '10px', boxSizing: 'border-box', textAlign: 'center' } }, pvMsg, pvBar));
  let previewId = null, previewJob = null, closed = false;
  const dropPreview = () => {
    closed = true;
    const v = pv.querySelector('video'); if (v) { v.removeAttribute('src'); v.load(); }
    if (previewJob) cancelJob(previewJob).catch(() => {});
    if (previewId) api(`/api/previews/${previewId}`, { method: 'DELETE' }).catch(() => {});
    previewId = previewJob = null;
  };
  const makePreview = async () => {
    try {
      const { job_id } = await api(`/api/projects/${S.pid}/preview`, { body: { data: S.p, start: Math.min(S.t, Math.max(0, duration() - .5)), seconds: 15, fps: o.fps } });
      previewJob = job_id;
      if (closed) return dropPreview();
      const r = await pollJob(job_id, j => { pvBar.firstChild.style.width = j.progress + '%'; pvMsg.textContent = `Generando vista previa… ${Math.round(j.progress)}%`; });
      previewJob = null;
      if (closed) { api(`/api/previews/${r.preview_id}`, { method: 'DELETE' }).catch(() => {}); return; }
      previewId = r.preview_id;
      pv.replaceChildren(h('video', { src: `/api/previews/${previewId}/stream`, controls: true, autoplay: true, 'aria-label': 'Vista previa de 15 segundos', style: { ...pvBox, display: 'block' } }));
    } catch (e) {
      previewJob = null;
      if (!closed && !e.cancelled) { pvMsg.textContent = 'No se pudo generar la vista previa: ' + e.message; pvBar.remove(); }
    }
  };
  // Codecs this PC can really encode (detected by the server; hardware ones only after a successful test encode).
  let codecs = [{ id: 'h264', label: 'H.264', note: 'Compatible con casi todo. Archivos más pesados.', hardware: null }];
  const codecSel = h('select', { onChange: e => { o.codec = e.target.value; S.settings.codec = o.codec; saveSettings(); drawCodecs(); } });
  const codecNotes = h('ul', { class: 'hint codec-notes', style: { margin: '0 0 8px', paddingLeft: '18px' } });
  const hwBox = h('input', { type: 'checkbox', id: 'exp-hw', onChange: e => { o.hardware = e.target.checked; S.settings.hw = o.hardware; saveSettings(); } });
  const hwLabel = h('label', { for: 'exp-hw', class: 'small' }, 'Usar la placa de video');
  const hwRow = h('div', { class: 'row mb', style: { display: 'none' } }, hwBox, hwLabel);
  const drawCodecs = () => {
    if (!codecs.some(c => c.id === o.codec)) o.codec = 'h264';
    codecSel.replaceChildren(...codecs.map(c => h('option', { value: c.id, selected: c.id === o.codec }, c.label)));
    codecNotes.replaceChildren(...codecs.map(c => h('li', { class: c.id === o.codec ? 'on' : '' }, h('b', {}, c.label + ': '), c.note)));
    const cur = codecs.find(c => c.id === o.codec);
    hwRow.style.display = cur && cur.hardware ? 'flex' : 'none';
    hwLabel.textContent = cur && cur.hardware ? `Usar la placa de video (${cur.hardware})` : 'Usar la placa de video';
    o.hardware = useHardware(cur, S.settings.hw);           // never ask for hardware the PC cannot do
    hwBox.checked = o.hardware;
  };
  api('/api/encoders').then(r => { if (!closed && r.codecs && r.codecs.length) { codecs = r.codecs; drawCodecs(); } }).catch(() => {});
  // The file is saved with this name (the main clip's media name by default) instead of the project's.
  const nameIn = h('input', { type: 'text', maxlength: 120, value: defaultExportName(S.p, S.assets), spellcheck: false, 'aria-describedby': 'exp-name-hint' });
  const body = h('div', {},
    field('Nombre del archivo', nameIn),
    h('p', { class: 'hint', id: 'exp-name-hint' }, 'Se guarda como .mp4 en tu carpeta de exportaciones. Si ya existe uno con ese nombre, se le agrega (2), (3)…'),
    field('Calidad', sel([['480', '480p'], ['720', '720p'], ['1080', '1080p (recomendado)'], ['1440', '1440p'], ['2160', '4K (2160p)']], o.resolution, v => { o.resolution = v; S.settings.res = v; saveSettings(); })),
    field('Fotogramas', sel([['24', '24 fps'], ['30', '30 fps'], ['60', '60 fps']], o.fps, v => { o.fps = v; S.settings.fps = v; saveSettings(); })),
    field('Códec', codecSel), codecNotes, hwRow,
    field('Compresión', sel([['alta', 'Alta calidad (lento)'], ['media', 'Equilibrada'], ['ligera', 'Rápida (archivo mayor)']], o.quality, v => { o.quality = v; S.settings.quality = v; saveSettings(); })),
    h('p', { class: 'hint' }, `Duración: ${fmtDur(duration())} · Formato ${S.p.aspect}. Los textos y subtítulos se queman en el video.`),
    h('div', { class: 'row mb' }, h('span', { class: 'small muted' }, 'Lista de cortes para otro editor:'),
      h('button', { class: 'btn sm', onClick: () => exportCutList('csv') }, 'CSV'), h('button', { class: 'btn sm', onClick: () => exportCutList('edl') }, 'EDL')),
    h('p', { class: 'small muted' }, 'Vista previa de 15 s desde el cursor, en 480p. No se guarda en tus videos.'), pv,
    prog, msg, out);
  let busy = false;
  const m = modal({ title: 'Exportar video', body, onClose: dropPreview, actions: [{ label: 'Cerrar' }, {
    label: 'Exportar', primary: true, keepOpen: true, onClick: async (e) => {
      if (busy) return false; busy = true; e.target.disabled = true;
      prog.style.display = 'block'; out.replaceChildren();
      try {
        await saveNow();
        const { job_id } = await api(`/api/projects/${S.pid}/export`, { body: { ...o, hardware: !!o.hardware, filename: nameIn.value.trim(), data: S.p } });
        const stop = h('button', { class: 'btn sm', onClick: () => { stop.disabled = true; cancelJob(job_id).catch(er => toast(er.message, 'err')); } }, 'Cancelar exportación');
        out.replaceChildren(stop);
        const r = await pollJob(job_id, j => { prog.firstChild.style.width = j.progress + '%'; msg.textContent = j.message + ' ' + Math.round(j.progress) + '%'; });
        out.replaceChildren();
        msg.textContent = 'Listo.';
        out.append(h('video', { src: `/api/exports/${r.export_id}/stream`, controls: true, style: { maxHeight: '300px', maxWidth: '100%', borderRadius: '8px', background: '#000' } }),
          r.warning ? h('p', { class: 'hint' }, '⚠ ' + r.warning) : null,
          h('div', { class: 'row mt' }, h('a', { class: 'btn pri', href: `/api/exports/${r.export_id}/download` }, icon('download'), 'Descargar'),
            h('button', { class: 'btn', onClick: () => api('/api/open-exports-folder', { body: {} }).catch(er => toast(er.message, 'err')) }, icon('folder'), 'Abrir carpeta')));
        hydrate(out);
      } catch (er) { out.replaceChildren(); msg.textContent = er.cancelled ? 'Exportación cancelada.' : ''; if (!er.cancelled) toast(er.message, 'err'); }
      busy = false; e.target.disabled = false; return false;
    } }] });
  drawCodecs();
  makePreview();
}

// ---------- descargas ----------
// Header above a list: how many items there are and one button that removes them all.
const listBar = (text, onClearAll) => h('div', { class: 'list-bar' }, h('span', { class: 'small muted' }, text),
  onClearAll ? h('button', { class: 'btn sm danger', onClick: onClearAll }, icon('trash'), 'Eliminar todo') : null);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

export async function openDownloads() {
  const list = h('div', { class: 'list' }, h('p', { class: 'hint' }, 'Cargando…'));
  modal({ title: 'Videos exportados', wide: true, body: list, actions: [{ label: 'Abrir carpeta', keepOpen: true, onClick: () => { api('/api/open-exports-folder', { body: {} }).catch(e => toast(e.message, 'err')); return false; } }, { label: 'Cerrar' }] });
  const clearAll = async () => {
    if (!await confirmBox('Eliminar todos los videos exportados', 'Se borran del disco todos los videos de esta lista. Esta acción no se puede deshacer.', 'Eliminar todo')) return;
    try {
      const r = await api('/api/exports', { method: 'DELETE' });
      if (r.busy.length) toast(`No pude borrar ${plural(r.busy.length, 'video porque está abierto', 'videos porque están abiertos')} en otro programa: ${r.busy.join(', ')}`, 'err');
      else toast(`${plural(r.deleted, 'video eliminado', 'videos eliminados')}.`, 'ok');
    } catch (e) { toast(e.message, 'err'); }
    draw();
  };
  const exportRow = r => h('div', { class: 'it' + (r.exists ? '' : ' gone') },
    h('div', { class: 'it-ico', 'aria-hidden': 'true' }, icon('film')),
    h('div', { class: 't' }, h('b', { title: r.name }, r.name),
      h('span', { class: 'small muted meta' }, r.exists ? null : h('span', { class: 'pill warn' }, 'Archivo borrado'),
        h('span', { class: 'pill' }, `${r.width}×${r.height}`), [fmtDur(r.duration_ms / 1000), fmtSize(r.size_bytes), ago(r.created_at)].join(' · '))),
    h('div', { class: 'acts' },
      r.exists ? h('a', { class: 'btn sm', href: `/api/exports/${r.id}/download` }, icon('download'), 'Descargar') : null,
      h('button', { class: 'btn sm icon danger', title: r.exists ? 'Eliminar del disco' : 'Quitar de la lista', 'aria-label': r.exists ? 'Eliminar del disco' : 'Quitar de la lista', onClick: async () => {
        if (r.exists && !await confirmBox('Eliminar exportación', `¿Querés eliminar “${r.name}” del disco? Esta acción no se puede deshacer.`, 'Eliminar')) return;
        try { await api('/api/exports/' + r.id, { method: 'DELETE' }); await draw(); }
        catch (error) { toast(error.message, 'err'); }
      } }, icon('trash'))));
  const draw = async () => {
    const [rows, retries] = await Promise.all([api('/api/exports'), api('/api/jobs/retryable')]);
    const items = [];
    if (retries.length) {
      items.push(h('div', { class: 'day' }, 'Exportaciones interrumpidas'));
      items.push(...retries.map(r => h('div', { class: 'it' },
        h('div', { class: 't' }, h('b', {}, r.message || 'Exportación fallida'), h('span', { class: 'small muted' }, `${ago(r.created_at)}${r.error ? ' · ' + r.error : ''}`)),
        h('button', { class: 'btn sm pri', onClick: async e => {
          e.target.disabled = true;
          const progress = task('Reintentando exportación…');
          try {
            const { job_id } = await api(`/api/jobs/${r.id}/retry`, { method: 'POST', body: {} });
            await pollJob(job_id, j => progress.update(j.progress, j.message), progress);
            progress.done(); toast('Exportación recuperada.', 'ok'); await draw();
          } catch (er) { progress.done(); toast(er.message, 'err'); e.target.disabled = false; }
        } }, 'Reintentar'))));
    }
    if (rows.length) {
      const total = rows.reduce((a, r) => a + (r.exists ? r.size_bytes || 0 : 0), 0);
      items.push(listBar(`${plural(rows.length, 'video', 'videos')} · ${fmtSize(total)} en disco`, clearAll));
      items.push(...rows.map(exportRow));
    }
    if (!items.length) items.push(h('p', { class: 'empty' }, icon('film'), 'Todavía no exportaste nada.'));
    list.replaceChildren(...items);
    hydrate(list);
  };
  draw().catch(e => toast(e.message, 'err'));
}

// ---------- trabajos ----------
const JOB_STATUS = { queued: 'En cola', running: 'En curso', done: 'Terminado', failed: 'Falló', interrupted: 'Interrumpido',
  cancelled: 'Cancelado', retried: 'Reintentado' };
const isActive = j => j.status === 'queued' || j.status === 'running';

// Shows how many jobs are queued or running on the top bar button.
export async function refreshJobsBadge() {
  const badge = document.querySelector('#btn-jobs .badge');
  if (!badge) return;
  try {
    const all = await api('/api/jobs?limit=50');
    observeJobs(all);   // jobs that finished while the user was elsewhere notify through the bell
    const n = all.filter(isActive).length;
    badge.textContent = n ? String(n) : ''; badge.hidden = !n;
    document.querySelector('#btn-jobs').setAttribute('aria-label', n ? `Trabajos (${n} activos)` : 'Trabajos');
  } catch (e) { /* the badge is a hint; the panel reports errors */ }
}

export function openJobs() {
  const list = h('div', { class: 'list', 'aria-live': 'polite' }, h('p', { class: 'hint' }, 'Cargando…'));
  let timer = null, open = true;
  const act = async (fn, okMsg) => { try { await fn(); if (okMsg) toast(okMsg, 'ok'); } catch (e) { toast(e.message, 'err'); } draw(); };
  const row = j => h('div', { class: 'it job ' + j.status },
    h('div', { class: 't' },
      h('b', {}, `${JOB_LABEL[j.type] || j.type} · ${JOB_STATUS[j.status] || j.status}`),
      h('span', { class: 'small muted' }, [j.created_at, isActive(j) ? j.message : j.error].filter(Boolean).join(' · ')),
      isActive(j) ? h('progress', { max: 1, value: j.status === 'running' ? Math.max(0, Math.min(1, j.progress || 0)) : 0, 'aria-label': 'Progreso' }) : null),
    isActive(j) ? h('button', { class: 'btn sm', onClick: () => act(() => cancelJob(j.id), 'Cancelación pedida.') }, 'Cancelar') : null,
    j.retryable ? h('button', { class: 'btn sm pri', onClick: () => act(() => api(`/api/jobs/${j.id}/retry`, { method: 'POST', body: {} }), 'Reintento en cola.') }, 'Reintentar') : null);
  const draw = async () => {
    clearTimeout(timer);
    if (!open) return;
    try {
      const jobs = await api('/api/jobs?limit=50');
      observeJobs(jobs);
      list.replaceChildren(...(jobs.length ? jobs.map(row) : [h('p', { class: 'hint' }, 'Todavía no hay trabajos.')]));
      hydrate(list);
      refreshJobsBadge();
      if (open) timer = setTimeout(draw, jobs.some(isActive) ? 1000 : 4000);
    } catch (e) { list.replaceChildren(h('p', { class: 'hint' }, 'No se pudo cargar: ' + e.message)); if (open) timer = setTimeout(draw, 4000); }
  };
  modal({ title: 'Trabajos', wide: true, body: list, actions: [{ label: 'Cerrar' }], onClose: () => { open = false; clearTimeout(timer); } });
  draw();
}

// ---------- versiones del proyecto ----------
const SNAP_KIND = { auto: 'Copia automática', manual: 'Versión guardada', restore: 'Antes de restaurar' };
const SNAP_ICON = { auto: 'clock', manual: 'save', restore: 'undo' };

export function openVersions() {
  if (!S.pid) return;
  const pid = S.pid;
  const list = h('div', { class: 'list' }, h('p', { class: 'hint' }, 'Cargando…'));
  const label = h('input', { type: 'text', maxlength: 80, placeholder: 'Ej.: antes de cortar el final', onKeydown: e => { if (e.key === 'Enter') saveVersion(); } });
  let m;
  const clearAll = async () => {
    if (!await confirmBox('Eliminar todas las versiones', 'Se borran todas las copias guardadas de este proyecto. El proyecto como está ahora no cambia.', 'Eliminar todo')) return;
    try { const r = await api(`/api/projects/${pid}/snapshots`, { method: 'DELETE' }); toast(`${plural(r.deleted, 'versión eliminada', 'versiones eliminadas')}.`, 'ok'); }
    catch (e) { toast(e.message, 'err'); }
    draw();
  };
  const versionRow = r => {
    const d = parseUtc(r.created_at);
    const meta = [d ? clockTime(d) : r.created_at, r.clips != null ? plural(r.clips, 'clip', 'clips') : '', r.name && r.name !== S.p.name ? r.name : ''].filter(Boolean).join(' · ');
    return h('div', { class: 'it' },
      h('div', { class: 'it-ico ' + r.reason, 'aria-hidden': 'true' }, icon(SNAP_ICON[r.reason] || 'clock')),
      h('div', { class: 't' }, h('b', {}, r.label && r.reason === 'manual' ? r.label : SNAP_KIND[r.reason] || r.reason), h('span', { class: 'small muted' }, meta)),
      h('div', { class: 'acts' },
        h('button', { class: 'btn sm', onClick: () => restore(r) }, 'Restaurar'),
        h('button', { class: 'btn sm icon danger', title: 'Eliminar esta versión', 'aria-label': 'Eliminar esta versión', onClick: async () => {
          if (!await confirmBox('Eliminar versión', 'Esta copia del proyecto se borra.', 'Eliminar')) return;
          try { await api(`/api/projects/${pid}/snapshots/${r.id}`, { method: 'DELETE' }); draw(); } catch (e) { toast(e.message, 'err'); }
        } }, icon('trash'))));
  };
  const draw = async () => {
    try {
      const rows = await api(`/api/projects/${pid}/snapshots`);
      if (!rows.length) {
        list.replaceChildren(h('p', { class: 'empty' }, icon('clock'), 'Todavía no hay versiones. Se guarda una copia automática como máximo cada 5 minutos mientras editás.'));
        return;
      }
      const items = [listBar(plural(rows.length, 'versión', 'versiones'), clearAll)];
      let day = null;
      for (const r of rows) {
        const dl = dayLabel(r.created_at);
        if (dl !== day) { day = dl; items.push(h('div', { class: 'day' }, dl)); }
        items.push(versionRow(r));
      }
      list.replaceChildren(...items);
      hydrate(list);
    } catch (e) { list.replaceChildren(h('p', { class: 'hint' }, 'No se pudo cargar: ' + e.message)); }
  };
  let busy = false;
  const restore = async r => {
    if (busy) return;
    if (!await confirmBox('Restaurar versión', 'El proyecto vuelve a esta versión. Lo que tenés ahora queda guardado como “Antes de restaurar”, así que podés volver.', 'Restaurar')) return;
    busy = true;
    try {
      if (!await saveNow() || S.pid !== pid) return toast('No pude guardar el estado actual; no restauré nada.', 'err');
      await api(`/api/projects/${pid}/snapshots/${r.id}/restore`, { body: { revision: S.rev } });
      await openProject(pid);
      if (m) m.close();
      toast('Versión restaurada.', 'ok');
    } catch (e) { toast(e.message, 'err'); draw(); }
    finally { busy = false; }
  };
  const saveVersion = async () => {
    if (!await saveNow() || S.pid !== pid) return toast('No pude guardar el proyecto antes de crear la versión.', 'err');
    try { await api(`/api/projects/${pid}/snapshots`, { body: { label: label.value.trim() || null } }); label.value = ''; toast('Versión guardada.', 'ok'); draw(); }
    catch (e) { toast(e.message, 'err'); }
  };
  m = modal({ title: 'Versiones del proyecto', wide: true,
    body: h('div', {},
      h('div', { class: 'save-card' }, labelFor('Nombre de la versión', label), label, h('button', { class: 'btn pri', onClick: saveVersion }, icon('save'), 'Guardar versión ahora')),
      h('p', { class: 'hint' }, 'Se conservan las últimas 50 versiones con nombre y las últimas 30 copias automáticas (una cada 5 minutos como máximo mientras editás).'), list),
    actions: [{ label: 'Cerrar' }] });
  draw();
}

// ---------- proyectos ----------
// Turns a name into a text field in place: Enter or leaving the field saves, Esc cancels.
function editInline(nameEl, current, save) {
  const input = h('input', { type: 'text', class: 'inline-name', value: current, maxlength: 120, 'aria-label': 'Nombre del proyecto', 'data-own-escape': '' });
  let done = false;
  const finish = async ok => {
    if (done) return; done = true;
    const n = input.value.trim();
    if (ok && n && n !== current) { input.disabled = true; await save(n); }
    else { input.replaceWith(nameEl); nameEl.focus(); }
  };
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); finish(true); }
    else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
  });
  input.addEventListener('blur', () => finish(true));
  nameEl.replaceWith(input);
  input.focus(); input.select();
}

async function renameProject(r, n) {
  if (r.id === S.pid) { change(p => { p.name = n; }); return; }
  const d = await api('/api/projects/' + r.id);
  d.data.name = n;
  await api('/api/projects/' + r.id, { method: 'PUT', body: { data: d.data, revision: d.revision } });
}

export async function openProjects() {
  const list = h('div', { class: 'list' });
  let m, asp = '9:16';
  const openIt = async r => { try { await openProject(r.id); m.close(); } catch (e) { toast(e.message, 'err'); } };
  const projectRow = r => {
    const current = r.id === S.pid;
    const name = h('button', { class: 'name-btn', title: 'Clic para cambiar el nombre', onClick: () => rename() }, r.name);
    const rename = () => editInline(name, r.name, async n => {
      try { await renameProject(r, n); toast('Nombre cambiado.', 'ok'); } catch (e) { toast(e.message, 'err'); }
      await draw(); emit('project', {});
    });
    return h('div', { class: 'it proj' + (current ? ' current' : '') },
      h('div', { class: 'proj-thumb' + (current ? '' : ' clickable'), 'aria-hidden': 'true', onClick: current ? null : () => openIt(r) },
        r.thumb_asset != null ? h('img', { src: `/api/assets/${r.thumb_asset}/thumb`, alt: '', loading: 'lazy', onError: e => e.currentTarget.remove() }) : icon('film')),
      h('div', { class: 't' },
        h('div', { class: 'name-line' }, name, current ? h('span', { class: 'pill accent' }, 'Abierto') : null),
        h('span', { class: 'small muted meta' }, h('span', { class: 'pill' }, r.aspect || '—'), `${plural(r.clips, 'clip', 'clips')} · editado ${ago(r.updated_at)}`)),
      h('div', { class: 'acts' },
        current ? h('button', { class: 'btn sm', onClick: () => { m.close(); openVersions(); } }, icon('clock'), 'Versiones')
          : h('button', { class: 'btn sm', onClick: () => openIt(r) }, 'Abrir'),
        h('button', { class: 'btn sm icon', title: 'Cambiar nombre', 'aria-label': 'Cambiar nombre', onClick: () => rename() }, icon('pencil')),
        h('button', { class: 'btn sm icon danger', title: current ? 'No podés borrar el proyecto abierto' : 'Borrar proyecto', 'aria-label': 'Borrar proyecto', disabled: current, onClick: async () => {
          if (await confirmBox('Borrar proyecto', `“${r.name}” se borra (los medios quedan en la biblioteca).`, 'Borrar')) {
            try { await api('/api/projects/' + r.id, { method: 'DELETE' }); draw(); } catch (e) { toast(e.message, 'err'); }
          } } }, icon('trash'))));
  };
  const draw = async () => {
    const rows = await api('/api/projects');
    list.replaceChildren(...rows.map(projectRow));
    hydrate(list);
  };
  const chips = h('div', { class: 'seg' }, Object.keys(ASPECTS).map(a => h('button', { class: 'chip' + (a === asp ? ' on' : ''), onClick: e => { asp = a; chips.querySelectorAll('.chip').forEach(c => c.classList.toggle('on', c === e.currentTarget)); } }, a)));
  m = modal({ title: 'Proyectos', wide: true, body: h('div', {}, h('div', { class: 'row mb' }, chips, h('button', { class: 'btn pri', onClick: async () => { await saveNow(); await newProject('Proyecto sin título', asp); m.close(); } }, icon('plus'), 'Nuevo proyecto')), list) });
  draw();
}

// ---------- ajustes ----------
export function openSettings() {
  const hl = S.health || {}, mods = hl.modules || {};
  const st = (ok, name, fix) => h('div', { class: 'row', style: { marginBottom: '4px' } }, h('span', { style: { color: ok ? 'var(--ok)' : 'var(--danger)' } }, ok ? '●' : '●'), h('span', {}, name), ok ? null : h('span', { class: 'small muted' }, fix));
  const soundBox = h('input', { type: 'checkbox', id: 'set-notif-sound', checked: soundEnabled(), onChange: e => setSoundEnabled(e.target.checked) });
  const verText = h('span', { class: 'small muted', id: 'set-version' }, 'Versión instalada: …');
  const showVer = v => { verText.textContent = v ? `Versión instalada: ${v}` : 'Versión instalada: desconocida'; };
  let lastVer = ''; try { lastVer = localStorage.getItem('cfs.lastVersion') || ''; } catch (e) { /* storage unavailable */ }
  showVer(lastVer);
  api('/api/update/check').then(i => showVer(i && i.current)).catch(() => {});
  const noUpdater = !(window.clipforgeUpdater && window.clipforgeUpdater.check);
  modal({ title: 'Ajustes', body: h('div', {},
    h('div', { class: 'sec' }, h('h4', {}, 'Transcripción')),
    field('Modelo de transcripción', sel([['tiny', 'tiny (muy rápido)'], ['base', 'base (recomendado)'], ['small', 'small (más preciso)'], ['medium', 'medium (lento)']], S.settings.whisper, v => { S.settings.whisper = v; saveSettings(); })),
    field('Idioma del audio', sel([['', 'Detectar automáticamente'], ['es', 'Español'], ['en', 'Inglés'], ['pt', 'Portugués'], ['fr', 'Francés'], ['it', 'Italiano'], ['de', 'Alemán']], S.settings.lang, v => { S.settings.lang = v; saveSettings(); })),
    h('div', { class: 'sec' }, h('h4', {}, 'Notificaciones'),
      h('div', { class: 'row' }, h('label', { for: 'set-notif-sound', class: 'row' }, soundBox, h('span', {}, 'Sonido al terminar un trabajo')),
        h('button', { class: 'btn sm', type: 'button', onClick: () => playChime(true) }, 'Probar sonido'))),
    h('div', { class: 'sec' }, h('h4', {}, 'Actualizaciones'),
      h('div', { class: 'row' }, verText,
        h('button', { class: 'btn sm', type: 'button', disabled: noUpdater, onClick: () => window.clipforgeUpdater.check() }, 'Buscar actualizaciones'))),
    h('div', { class: 'sec' }, h('h4', {}, 'Estado de la instalación'),
      st(hl.ffmpeg, 'FFmpeg', '— ejecutá install.bat'), st(mods.faster_whisper, 'Transcripción (faster-whisper)', '— pip install faster-whisper'),
      st(mods.cv2, 'Detección de rostros (OpenCV)', '— cerrá run.bat y ejecutá fix-opencv.bat (necesita OpenCV 4)'), st(mods.yt_dlp, 'YouTube (yt-dlp)', '— ejecutá update.bat')),
    h('p', { class: 'hint mt' }, 'Tus datos están en: ', h('code', {}, hl.storage || ''))), actions: [{ label: 'Listo', primary: true }] });
}

// ---------- ayuda ----------
export function openHelp() {
  const groups = helpRows().map(({ group, items }) => h('section', { class: 'help-group' },
    h('h4', {}, group),
    h('div', { class: 'list' }, items.map(({ keys, label }) => h('div', { class: 'it help-row' },
      h('span', { class: 'help-keys' }, keys.map(k => h('kbd', {}, k))), h('span', { class: 't' }, label))))));
  modal({ title: 'Atajos y ayuda', wide: true, body: h('div', {},
    h('p', { class: 'hint' }, 'También podés ver el atajo de cada comando en la búsqueda (Ctrl+K). Ctrl + rueda del mouse hace zoom en la línea de tiempo.'),
    h('div', { class: 'help-grid' }, groups),
    h('p', { class: 'hint mt' }, 'YouTube: “YouTube” descarga el video completo a Medios. “Clips desde enlace” muestra una vista previa, permite marcar tramos o pedir sugerencias con IA, y descarga solo los clips seleccionados. La IA analiza audio temporalmente. Agregalos a la línea de tiempo para editarlos, reencuadrarlos, subtitularlos o exportarlos.')), actions: [{ label: 'Ver tutorial', onClick: () => import('./tour.js').then(m => m.replayTour(S.health && S.health.version)) }, { label: 'Cerrar', primary: true }] });
}

// ---------- YouTube ----------
export function openYoutube() {
  const url = h('input', { type: 'text', placeholder: 'https://www.youtube.com/watch?v=…' });
  const info = h('div', { class: 'mt' });
  let height = 'max', meta = null;
  const m = modal({ title: 'Importar de YouTube', body: h('div', {}, url, info, h('p', { class: 'hint mt' }, 'Usá solo videos tuyos o con permiso.')), actions: [{ label: 'Cancelar' },
    { label: 'Buscar', keepOpen: true, onClick: async () => {
      try { meta = await api('/api/youtube/info?url=' + encodeURIComponent(url.value.trim())); } catch (e) { toast(e.message, 'err'); return false; }
      info.replaceChildren(h('div', { class: 'it' }, meta.thumbnail ? h('img', { src: meta.thumbnail, style: { width: '110px', borderRadius: '6px' } }) : null, h('div', { class: 't' }, h('b', {}, meta.title), h('span', { class: 'small muted' }, `${meta.uploader || ''} · ${fmtDur(meta.duration)}`))),
        field('Calidad', sel([['max', 'Máxima'], ...meta.heights.map(x => [x, x + 'p'])], 'max', v => { height = v; }))); return false; } },
    { label: 'Descargar', primary: true, onClick: async () => {
      if (!meta) { toast('Primero tocá “Buscar”.'); return false; }
      const t = task('Descargando de YouTube');
      api('/api/assets/import-youtube', { body: { url: url.value.trim(), height } }).then(({ job_id }) => pollJob(job_id, j => t.update(j.progress, j.message), t))
        .then(async r => { await loadAssets(); const a = assetById(r.asset_id); toast('Descargado: ' + (a ? a.name : 'video'), 'ok'); }).catch(e => toast(e.message, e.cancelled ? '' : 'err')).finally(() => t.done());
    } }] });
  url.focus();
}

let youtubePlayerApiPromise;
function youtubePlayerApi() {
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT);
  if (youtubePlayerApiPromise) return youtubePlayerApiPromise;
  youtubePlayerApiPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    const previous = window.onYouTubeIframeAPIReady;
    const timeout = setTimeout(() => reject(new Error('YouTube tardó demasiado en cargar el reproductor.')), 15000);
    window.onYouTubeIframeAPIReady = () => {
      try { if (previous) previous(); } finally { clearTimeout(timeout); resolve(window.YT); }
    };
    script.src = 'https://www.youtube.com/iframe_api';
    script.onerror = () => { clearTimeout(timeout); reject(new Error('No pude cargar el reproductor de YouTube.')); };
    document.head.append(script);
  }).finally(() => { youtubePlayerApiPromise = null; });
  return youtubePlayerApiPromise;
}

let hlsLibraryPromise;
function hlsLibrary() {
  if (window.Hls) return Promise.resolve(window.Hls);
  if (hlsLibraryPromise) return hlsLibraryPromise;
  hlsLibraryPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = HLS_LIBRARY_URL;
    script.onload = () => window.Hls ? resolve(window.Hls) : reject(new Error('No pude iniciar el reproductor de la vista previa.'));
    script.onerror = () => reject(new Error('No pude cargar el reproductor de la vista previa.'));
    document.head.append(script);
  }).catch(e => { hlsLibraryPromise = null; throw e; });
  return hlsLibraryPromise;
}

const CLIP_LINK_HINT = 'Pegá un enlace de un video de YouTube, de un VOD de Twitch (twitch.tv/videos/…) o de Kick (kick.com/canal/videos/…).';
const FALLBACK_TITLES = { youtube: 'Video de YouTube', twitch: 'Video de Twitch', kick: 'VOD de Kick' };
const STREAM_AI_NOTE = 'Para sugerir momentos se descarga primero el audio de toda la transmisión (en Kick, el video en la calidad más baja). En transmisiones largas puede tardar.';

function youtubePlayerError(code) {
  if (code === 2) return 'El enlace contiene un identificador de video no válido.';
  if (code === 5) return 'YouTube no pudo reproducir este video en el reproductor integrado.';
  if (code === 100) return 'El video no existe, es privado o ya fue retirado.';
  if (code === 101 || code === 150) return 'El propietario no permite reproducir este video dentro de ClipForge.';
  if (code === 153) return 'YouTube no recibió la identificación de origen requerida. Abrí ClipForge desde su servidor local y revisá que el navegador no bloquee el referer.';
  return 'YouTube no pudo mostrar este video en la vista previa.';
}

export function openYoutubeClips() {
  const url = h('input', { type: 'url', class: 'youtube-clip-url', placeholder: 'Pegá el enlace', 'aria-label': 'Enlace del video de YouTube, Twitch o Kick' });
  const status = h('p', { class: 'hint mt' }, CLIP_LINK_HINT + ' Podés agregar varios tramos antes de procesar el video.');
  const metaBox = h('div', { class: 'it mt', style: { display: 'none' } });
  const playerEmpty = h('div', { class: 'clip-link-empty' }, icon('yt'), h('b', {}, 'Pegá un enlace y tocá Vista previa'), h('span', { class: 'small muted' }, 'Vas a poder marcar tramos sobre el video o pedirle clips a la IA.'));
  const playerBox = h('div', { class: 'clip-link-player' }, playerEmpty);
  const barBox = h('div', { class: 'clip-link-bar' });
  const rangeList = h('div', { class: 'list mt' });
  const outputList = h('div', { class: 'list mt' });
  const lengthRows = [];
  const lengthList = h('div', { style: { display: 'flex', flexDirection: 'column', gap: '8px' } });
  const addLengthButton = h('button', { class: 'btn sm', title: 'Pedir además clips de otra duración', onClick: () => addLengthRow('1') }, 'Agregar duración');
  const browser = h('select', { style: { width: '150px' }, 'aria-label': 'Navegador con sesión de YouTube' },
    h('option', { value: '', selected: true }, 'Sin sesión'),
    h('option', { value: 'chrome' }, 'Google Chrome'), h('option', { value: 'edge' }, 'Microsoft Edge'),
    h('option', { value: 'firefox' }, 'Firefox'), h('option', { value: 'brave' }, 'Brave'),
    h('option', { value: 'opera' }, 'Opera'), h('option', { value: 'vivaldi' }, 'Vivaldi'),
    h('option', { value: 'chromium' }, 'Chromium'), h('option', { value: 'whale' }, 'Whale'));
  const previewButton = h('button', { class: 'btn pri', onClick: loadPreview }, icon('yt'), 'Vista previa');
  const aiNote = h('p', { class: 'hint', style: { display: 'none', margin: 0 } }, STREAM_AI_NOTE);
  const sessionRow = h('label', { class: 'clip-link-session', title: 'Elegí tu navegador si YouTube bloquea la descarga. No se guardan las cookies.' },
    h('span', { class: 'small muted' }, 'Sesión'), browser);
  const addRangeButton = h('button', { class: 'btn sm pri', disabled: true, onClick: addManualRange }, 'Agregar clip');
  const newClipButton = h('button', { class: 'btn sm', style: { display: 'none' }, onClick: () => { editing = -1; resetSelection(); syncBar(); } }, 'Nuevo clip');
  const edgeHere = which => () => { const t = timeNow(); if (bar && t != null) bar.setEdge(which, t); };
  const startHereButton = h('button', { class: 'btn sm', disabled: true, title: 'Poner el inicio en la posición actual del video', onClick: edgeHere('start') }, '⇤ Inicio aquí');
  const endHereButton = h('button', { class: 'btn sm', disabled: true, title: 'Poner el final en la posición actual del video', onClick: edgeHere('end') }, 'Final aquí ⇥');
  const playRangeButton = h('button', { class: 'btn sm', disabled: true, title: 'Reproducir solo el tramo elegido', onClick: playRange }, icon('play'), 'Ver tramo');
  const createManual = h('button', { class: 'btn pri', disabled: true, onClick: createManualClips }, 'Crear clips marcados');
  const analyze = h('button', { class: 'btn pri', onClick: analyzeVideo }, icon('sparkle'), 'Clips con IA');
  const body = h('div', { class: 'clip-link' },
    h('div', { class: 'clip-link-top' },
      h('div', { class: 'clip-link-url' }, url, previewButton),
      h('div', { class: 'clip-link-sub' },
        h('span', { class: 'clip-link-chips', 'aria-label': 'Plataformas compatibles' }, ['YouTube', 'Twitch', 'Kick'].map(n => h('span', { class: 'chip' }, n))),
        sessionRow)),
    status,
    h('div', { class: 'clip-link-main' },
      h('div', { class: 'clip-link-stage' }, metaBox, playerBox, barBox,
        h('div', { class: 'row clip-link-mark' },
          h('span', { class: 'row' }, startHereButton, endHereButton, playRangeButton),
          h('span', { class: 'row' }, newClipButton, addRangeButton)),
        h('p', { class: 'hint clip-link-keys' }, 'Teclado: ← → mueven el borde 1 s · Shift + flecha, 0,1 s.')),
      h('aside', { class: 'clip-link-side' },
        h('section', { class: 'clip-card' },
          h('div', { class: 'clip-card-head' }, h('b', {}, 'Clips marcados'), h('span', { class: 'small muted' }, 'Se descargan solo los tramos elegidos.')),
          rangeList, createManual),
        h('section', { class: 'clip-card clip-link-ai' },
          h('div', { class: 'clip-link-ai-head' }, icon('sparkle'), h('b', {}, 'Sugerencias con IA'), h('span', { class: 'small muted' }, 'Analiza el audio temporalmente; descarga solo los clips.')),
          h('div', { class: 'small muted', style: { display: 'flex', gap: '6px' } }, h('span', {}, 'Cantidad'), h('span', {}, '·'), h('span', {}, 'Duración')),
          lengthList, h('div', { class: 'row' }, addLengthButton),
          analyze, aiNote))),
    outputList,
    h('p', { class: 'hint clip-link-foot' }, 'Los clips no llevan subtítulos automáticos: podés agregarlos al editarlos. Usá solo videos tuyos o con permiso; el video completo no se descarga en este flujo.'));
  let player = null, video = null, hls = null, platform = null, meta = null, videoId = null, bar = null, editing = -1, ranges = [], outputs = [], selected = new Set(), clock = null, previewUntil = null, playerReadyTimer = null, playerReady = false, playerFailed = false, closed = false, busy = false;
  const m = modal({ title: 'Crear clips desde un enlace (YouTube, Twitch o Kick)', body, wide: true, actions: [{ label: 'Cerrar' }], onClose: cleanup });

  function cleanup() {
    closed = true;
    clearInterval(clock);
    clearTimeout(playerReadyTimer);
    destroyPlayers();
  }
  function destroyPlayers() {
    if (player && player.destroy) player.destroy();
    player = null;
    if (hls) { try { hls.destroy(); } catch { /* ya liberado */ } hls = null; }
    if (video) { video.pause(); video.removeAttribute('src'); video.load(); video = null; }
  }
  function timeNow() {
    try {
      if (video) return Number.isFinite(video.currentTime) ? video.currentTime : null;
      return player && player.getCurrentTime ? player.getCurrentTime() : null;
    } catch { return null; }
  }
  function seekPlayer(t) {
    try {
      if (video) video.currentTime = t;
      else if (player && player.seekTo) player.seekTo(t, true);
    } catch { /* el reproductor todavía no responde */ }
  }
  function playPlayer() {
    try { if (video) video.play().catch(() => {}); else if (player && player.playVideo) player.playVideo(); } catch { /* el reproductor todavía no responde */ }
  }
  function pausePlayer() {
    try { if (video) video.pause(); else if (player && player.pauseVideo) player.pauseVideo(); } catch { /* el reproductor todavía no responde */ }
  }
  function playRange() {
    if (!bar) return;
    const sel = bar.getSelection();
    seekPlayer(sel.start); previewUntil = sel.end; playPlayer();
  }
  function tick() {
    const t = timeNow();
    if (t == null) return;
    if (bar) bar.setPlayhead(t);
    if (previewUntil != null && t >= previewUntil) { previewUntil = null; pausePlayer(); }
  }
  function setMarking(enabled) {
    if (bar) bar.setDisabled(!enabled);
    for (const b of [addRangeButton, newClipButton, startHereButton, endHereButton, playRangeButton]) b.disabled = !enabled;
  }
  function resetSelection() {
    if (bar && meta) bar.setSelection(defaultSelection(meta.duration));
  }
  function syncBar() {
    if (!bar) return;
    bar.setRanges(ranges, editing);
    addRangeButton.textContent = editing >= 0 ? 'Actualizar clip' : 'Agregar clip';
    newClipButton.style.display = editing >= 0 ? '' : 'none';
  }
  function mountBar() {
    bar = createRangeBar({ duration: meta.duration, onSeek: t => { previewUntil = null; seekPlayer(t); }, onSelectRange: i => {
      editing = i; bar.setSelection(ranges[i]); syncBar(); seekPlayer(ranges[i].start);
    } });
    barBox.replaceChildren(bar.el);
    editing = -1; syncBar();
    setMarking(false);
  }
  function setBusy(value) {
    busy = value;
    url.disabled = value; previewButton.disabled = value; browser.disabled = value;
    setMarking(!value && !!(player || video));
    createManual.disabled = value || !ranges.length; analyze.disabled = value; addLengthButton.disabled = value;
    for (const r of lengthRows) for (const el of [r.count, r.duration, r.unit, r.remove]) el.disabled = value;
  }
  function addLengthRow(initialCount) {
    const count = h('input', { type: 'number', min: '1', max: '20', value: initialCount, 'aria-label': 'Cantidad de clips', style: { width: '58px' } });
    const duration = h('input', { type: 'number', min: '5', max: '1800', step: '1', value: '45', 'aria-label': 'Duración de cada clip', style: { width: '64px' }, title: 'Duración objetivo de cada clip' });
    const unit = h('select', { 'aria-label': 'Unidad', style: { width: '76px' } }, h('option', { value: 'seconds' }, 'seg'), h('option', { value: 'minutes' }, 'min'));
    const row = { count, duration, unit };
    row.remove = h('button', { class: 'btn sm', onClick: () => {
      lengthRows.splice(lengthRows.indexOf(row), 1);
      row.el.remove();
      syncLengthRows();
    } }, '✕');
    row.remove.setAttribute('aria-label', 'Quitar esta duración'); row.remove.title = 'Quitar esta duración';
    // One compact line per length: "[2] × [20] [seg] ✕"
    row.el = h('div', { class: 'row', style: { gap: '6px', flexWrap: 'nowrap', alignItems: 'center' } },
      count, h('span', { class: 'muted', 'aria-hidden': 'true' }, '×'), duration, unit, row.remove);
    unit.addEventListener('change', () => {
      if (unit.value === 'minutes') {
        duration.value = (Number(duration.value || 45) / 60).toFixed(1);
        duration.min = '0.1'; duration.max = '30'; duration.step = '0.1';
      } else {
        duration.value = String(Math.round(Number(duration.value || .8) * 60));
        duration.min = '5'; duration.max = '1800'; duration.step = '1';
      }
    });
    lengthRows.push(row);
    lengthList.append(row.el);
    syncLengthRows();
  }
  // The only row cannot be removed, so it has no remove button.
  function syncLengthRows() {
    for (const r of lengthRows) r.remove.style.display = lengthRows.length > 1 ? '' : 'none';
  }
  addLengthRow('5');
  function timeField(i, key, label) {
    const input = h('input', { type: 'text', class: 'clip-time', inputmode: 'decimal', autocomplete: 'off', spellcheck: 'false', 'aria-label': label, title: label + ' del clip (m:ss, h:mm:ss o segundos)' });
    const show = () => { input.value = formatClock(ranges[i][key]); input.dataset.seconds = String(ranges[i][key]); input.classList.remove('bad'); input.removeAttribute('aria-invalid'); };
    input.addEventListener('change', () => {
      let value = parseClock(input.value);
      if (value == null) { input.classList.add('bad'); input.setAttribute('aria-invalid', 'true'); toast('Escribí el tiempo como m:ss, h:mm:ss o en segundos (por ejemplo 27:22).', 'err'); return; }
      if (meta) value = Math.min(value, meta.duration);
      value = +value.toFixed(3);
      const other = ranges[i][key === 'start' ? 'end' : 'start'];
      if (key === 'start' ? value >= other : value <= other) { toast('El inicio debe ser anterior al final.', 'err'); show(); return; }
      ranges[i][key] = value;
      show(); syncBar();
    });
    show();
    return input;
  }
  function drawRanges() {
    rangeList.replaceChildren(...ranges.map((r, i) => {
      return h('div', { class: 'it row clip-link-range' }, h('b', {}, `Clip ${i + 1}`),
        h('label', { class: 'clip-link-field' }, h('span', { class: 'small muted' }, 'Inicio'), timeField(i, 'start', 'Inicio')),
        h('label', { class: 'clip-link-field' }, h('span', { class: 'small muted' }, 'Final'), timeField(i, 'end', 'Final')),
        h('button', { class: 'btn sm', onClick: () => {
          ranges.splice(i, 1);
          if (editing === i) editing = -1; else if (editing > i) editing--;
          drawRanges(); createManual.disabled = !ranges.length;
        } }, 'Quitar'));
    }));
    createManual.disabled = !ranges.length;
    syncBar();
  }
  function addManualRange() {
    if (!bar || !meta) return;
    const picked = bar.getSelection();
    const range = { start: +picked.start.toFixed(3), end: +picked.end.toFixed(3) };
    const problem = validateRange(range, meta.duration);
    if (problem === 'order') return toast('El inicio debe ser anterior al final.', 'err');
    if (problem === 'short') return toast('El clip debe durar al menos 0,5 segundos.', 'err');
    if (problem) return toast('El tramo supera la duración del video.', 'err');
    if (editing >= 0 && ranges[editing]) {
      ranges[editing] = range; editing = -1;
      toast('Clip actualizado.', 'ok');
    } else {
      ranges.push(range);
    }
    bar.setSelection(nextSelection(range, meta.duration));
    drawRanges();
  }
  function showPlatform(kind) {
    platform = kind;
    const stream = kind === 'twitch' || kind === 'kick';
    sessionRow.style.display = stream ? 'none' : '';
    aiNote.style.display = stream ? '' : 'none';
  }
  async function mountStreamPreview(src, link, requestedId) {
    const Hls = await hlsLibrary().catch(e => { if (!document.createElement('video').canPlayType('application/vnd.apple.mpegurl')) throw e; return null; });
    if (closed || url.value.trim() !== link || videoId !== requestedId) return;
    destroyPlayers();
    video = h('video', { controls: true, playsinline: true, preload: 'metadata', 'aria-label': 'Vista previa del video',
      style: { width: '100%', height: '100%', background: '#000', display: 'block' } });
    playerBox.replaceChildren(video);
    const ready = () => {
      if (closed || !video || !(video.duration > 0)) return;
      setMarking(!busy);
      status.textContent = 'Vista previa lista (calidad baja, solo para elegir tiempos). Arrastrá los extremos de la barra para elegir el tramo y tocá Agregar clip.';
    };
    const fail = text => {
      if (closed) return;
      setMarking(false);
      status.textContent = text;
    };
    for (const ev of ['loadedmetadata', 'durationchange', 'canplay']) video.addEventListener(ev, ready);   // HLS may report the duration late
    video.addEventListener('error', () => fail('El navegador no pudo reproducir la vista previa de ' + PLATFORM_NAMES[platform] + '.'));
    status.textContent = 'Cargando la vista previa de ' + PLATFORM_NAMES[platform] + '…';
    if (Hls && Hls.isSupported()) {
      let recovered = false;
      hls = new Hls({ enableWorker: true, lowLatencyMode: false, maxBufferLength: 20, backBufferLength: 30 });
      hls.on(Hls.Events.ERROR, (_event, data) => {
        if (!data || !data.fatal || closed) return;
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !recovered) { recovered = true; hls.recoverMediaError(); return; }
        fail(data.type === Hls.ErrorTypes.NETWORK_ERROR
          ? 'No pude descargar la vista previa. Si pasó mucho tiempo, cargá el enlace otra vez.'
          : 'No pude reproducir la vista previa de ' + PLATFORM_NAMES[platform] + '.');
        try { hls.destroy(); } catch { /* ya liberado */ } hls = null;
      });
      hls.loadSource(src);
      hls.attachMedia(video);
    } else {
      video.src = src;
    }
    clearInterval(clock);
    clock = setInterval(tick, 300);
  }
  async function loadPreview() {
    const link = url.value.trim(), detected = detectClipLink(link);
    if (!detected) return toast(CLIP_LINK_HINT, 'err');
    const requestedId = detected.id;
    videoId = requestedId;
    showPlatform(detected.platform);
    previewButton.disabled = true;
    status.textContent = 'Cargando información del video…'; status.style.color = '';
    let iframeInserted = false;
    try {
      const result = await api('/api/youtube/clips/info?url=' + encodeURIComponent(link) + (browser.value ? '&browser=' + encodeURIComponent(browser.value) : ''));
      if (closed || url.value.trim() !== link || videoId !== requestedId) return;
      meta = result;
      if (!Number.isFinite(Number(meta.duration)) || Number(meta.duration) <= 0) throw new Error('Este enlace no tiene una duración disponible para crear clips.');
      meta.duration = Number(meta.duration);
      mountBar();
      metaBox.style.display = 'flex';
      const thumb = meta.thumbnail ? h('img', { src: meta.thumbnail, alt: '', style: { width: '110px', borderRadius: '6px', flex: 'none' } }) : null;
      const details = [PLATFORM_NAMES[detected.platform], meta.uploader, formatClock(meta.duration)].filter(Boolean).join(' · ');
      metaBox.replaceChildren(...[thumb, h('div', { class: 't' }, h('b', { title: meta.title || '' }, meta.title || FALLBACK_TITLES[detected.platform]), h('span', { class: 'small muted' }, details))].filter(Boolean));
      if (detected.platform !== 'youtube') {
        if (!meta.preview) {
          destroyPlayers(); playerBox.replaceChildren(playerEmpty);
          status.textContent = 'No pude preparar la vista previa de ' + PLATFORM_NAMES[detected.platform] + '. Igual podés pedir sugerencias con IA.';
          return;
        }
        await mountStreamPreview(meta.preview, link, requestedId);
        return;
      }
      destroyPlayers();
      const embed = new URL(`https://www.youtube.com/embed/${requestedId}`);
      embed.searchParams.set('enablejsapi', '1');
      embed.searchParams.set('controls', '1');
      embed.searchParams.set('rel', '0');
      embed.searchParams.set('origin', location.origin);
      const target = h('iframe', {
        id: 'yt-clip-player-' + uid(), title: 'Vista previa de YouTube', src: embed.toString(),
        referrerpolicy: 'strict-origin-when-cross-origin',
        allow: 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share',
        allowfullscreen: true,
        style: { width: '100%', height: '100%', border: '0', display: 'block' }
      });
      playerBox.replaceChildren(target);
      iframeInserted = true;
      status.textContent = 'Cargando el reproductor de YouTube…';
      const YT = await youtubePlayerApi();
      if (closed || url.value.trim() !== link || videoId !== requestedId) return;
      playerReady = false; playerFailed = false;
      player = new YT.Player(target, {
        events: {
          onReady: () => {
            if (!closed) {
              playerReady = true;
              clearTimeout(playerReadyTimer);
              setMarking(!busy);
              status.textContent = 'Vista previa lista. Arrastrá los extremos de la barra para elegir el tramo y tocá Agregar clip.';
            }
          },
          onError: event => {
            if (closed) return;
            playerFailed = true;
            clearTimeout(playerReadyTimer);
            setMarking(false);
            status.replaceChildren(youtubePlayerError(event.data), ' ', h('a', {
              href: `https://www.youtube.com/watch?v=${videoId}`, target: '_blank', rel: 'noopener noreferrer'
            }, 'Abrir en YouTube'));
          }
        }
      });
      playerReadyTimer = setTimeout(() => {
        if (closed || playerReady || playerFailed || !player || !player.getIframe || !player.getIframe()) return;
        setMarking(false);
        status.replaceChildren('YouTube no terminó de cargar la vista previa. ', h('a', {
          href: `https://www.youtube.com/watch?v=${videoId}`, target: '_blank', rel: 'noopener noreferrer'
        }, 'Abrir en YouTube'));
      }, 12000);
      clearInterval(clock);
      clock = setInterval(tick, 300);
    } catch (e) {
      if (!closed && url.value.trim() === link) {
        // Said once, next to the link and the session selector: no toast repeating it.
        status.style.color = 'var(--danger)';
        status.textContent = iframeInserted
          ? `El video quedó en vista previa, pero no pude activar el control de tiempos: ${e.message || 'falló el reproductor de YouTube.'}`
          : e.message || `No pude cargar la vista previa de ${PLATFORM_NAMES[detected.platform]}.`;
      }
    }
    finally { previewButton.disabled = false; }
  }
  async function showOutputs(result, kind) {
    await loadAssets();
    outputs = result.clips || [];
    selected = new Set(outputs.map((_, i) => i));
    const addButton = h('button', { class: 'btn pri mt', disabled: !selected.size, onClick: e => {
      if (!selected.size) return toast('Seleccioná al menos un clip.', 'err');
      for (const i of selected) { const asset = assetById(outputs[i].asset_id); if (asset) addAssetClip(asset); }
      toast(`${selected.size} clips agregados a la línea de tiempo.`, 'ok');
      e.currentTarget.disabled = true;
    } }, 'Agregar seleccionados a la línea de tiempo');
    outputList.replaceChildren(result.warning && h('div', { class: 'hint mt', style: { color: 'var(--danger, #ff7777)' } },
      `Se guardaron ${outputs.length} clips; algunos tramos fallaron: ${result.warning}`),
      h('div', { class: 'hint mt' }, `${outputs.length} clips listos en la biblioteca. Seleccioná cuáles querés poner en la línea de tiempo.`),
      ...outputs.map((clip, i) => {
        const box = h('input', { type: 'checkbox', checked: true });
        box.addEventListener('change', () => {
          box.checked ? selected.add(i) : selected.delete(i);
          addButton.disabled = !selected.size;
        });
        const asset = assetById(clip.asset_id);
        return h('div', { class: 'it row' }, box, h('div', { class: 't' }, h('b', {}, clip.title || (asset && asset.name) || `Clip ${i + 1}`),
          h('span', { class: 'small muted' }, `${fmtDur(clip.end_ms / 1000 - clip.start_ms / 1000)} · ${fmtDur(clip.start_ms / 1000)}–${fmtDur(clip.end_ms / 1000)} del video${clip.total == null ? '' : ` · puntaje ${clip.total}`}`)),
          h('span', { class: 'small muted' }, kind === 'ai' && clip.text ? clip.text.slice(0, 100) : 'Editable en la línea de tiempo'));
      }), addButton);
  }
  async function createManualClips() {
    if (busy) return;
    const selectedRanges = ranges.map(r => ({ start_ms: Math.round(Number(r.start) * 1000), end_ms: Math.round(Number(r.end) * 1000) }));
    if (!selectedRanges.length || selectedRanges.some(r => !Number.isFinite(r.start_ms) || !Number.isFinite(r.end_ms) || r.start_ms < 0 || r.end_ms <= r.start_ms || r.end_ms > meta.duration * 1000)) {
      return toast('Revisá que cada tramo tenga un inicio y un final válidos dentro del video.', 'err');
    }
    setBusy(true);
    try {
      const result = await runJob('Descargando los clips marcados…', '/api/youtube/clips/manual', { url: url.value.trim(), ranges: selectedRanges, browser: browser.value || null });
      await showOutputs(result, 'manual');
      toast('Los tramos se procesaron. El video fuente temporal ya se eliminó.', 'ok');
    } catch { /* runJob ya muestra el error */ } finally { setBusy(false); }
  }
  async function analyzeVideo() {
    if (busy) return;
    if (!meta || !videoId) return toast('Cargá primero la vista previa del video.', 'err');
    const request = clipLengthsRequest(lengthRows.map(r => ({ count: r.count.value, duration: r.duration.value, unit: r.unit.value })));
    if (request.error) return toast(request.error, 'err');
    setBusy(true);
    outputs = []; selected.clear(); outputList.replaceChildren();
    try {
      const result = await runJob('Analizando audio y descargando clips…', '/api/youtube/clips/ai', { url: url.value.trim(), ...request.body,
        language: S.settings.lang || null, model: S.settings.whisper, browser: browser.value || null });
      await showOutputs(result, 'ai');
      toast(result.warning ? `La IA guardó ${result.clips.length} clips; algunos tramos no se pudieron descargar.` : 'La IA preparó los clips editables y se eliminó el video fuente temporal.', result.warning ? 'err' : 'ok');
    } catch { /* runJob ya muestra el error */ } finally { setBusy(false); }
  }
  browser.addEventListener('change', () => {
    if (!meta && !busy && detectClipLink(url.value.trim())) loadPreview();
  });
  url.addEventListener('input', () => {
    meta = null; videoId = null; platform = null; showPlatform(null); bar = null; editing = -1; ranges = []; outputs = []; selected.clear(); playerReady = false; playerFailed = false;
    clearInterval(clock);
    clearTimeout(playerReadyTimer);
    destroyPlayers(); playerBox.replaceChildren(playerEmpty); metaBox.replaceChildren(); metaBox.style.display = 'none';
    previewUntil = null; barBox.replaceChildren();
    setMarking(false); newClipButton.style.display = 'none'; addRangeButton.textContent = 'Agregar clip'; createManual.disabled = true;
    outputList.replaceChildren(); drawRanges();
    status.textContent = 'El enlace cambió. Cargá la vista previa antes de elegir o analizar clips.'; status.style.color = '';
  });
}

// ---------- recorte con rectángulo ----------
// Devuelve {x,y,w,h} (fracciones del video) o null si "Omitir". `ratio` = ancho/alto de la zona donde se verá (para la opción "mantener proporción").
// opts: { min, max } limits the moment slider; { hint, okLabel } change the texts; { free: true } hides the proportion switch;
// { moreLabel } adds an action that resolves the same result with `more: true` (to mark one more).
// The result also carries `t`, the moment (seconds in the source) the rectangle was drawn on.
export function cropDialog(asset, t0, ratio, title, optional = false, fillCrop = false, opts = {}) {
  return new Promise((resolve, reject) => {
    const v = h('video', { src: `/api/assets/${asset.id}/media`, muted: true, preload: 'auto' });
    v.addEventListener('loadedmetadata', () => { v.currentTime = clamp(t0, 0, (asset.duration_ms || 1000) / 1000 - .1); });
    const HS = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
    const rect = h('div', { class: 'rect' }, HS.map(k => h('i', { class: 'ch ' + k, 'data-h': k })));
    const box = h('div', { class: 'cropbox' }, v, rect);
    const aw = asset.width || 16, ah = asset.height || 9, MIN = .04;
    let lock = !!ratio && !fillCrop;
    let R = opts.initial ? { x: opts.initial.x, y: opts.initial.y, w: opts.initial.w, h: opts.initial.h } : { x: .25, y: .2, w: .5, h: .5 };
    const hFrom = w => w * aw / (ah * (ratio || aw / ah));       // alto (fracción) para un ancho dado, con la proporción de destino
    const wFrom = hh => hh * ah * (ratio || aw / ah) / aw;
    const draw = () => Object.assign(rect.style, { left: R.x * 100 + '%', top: R.y * 100 + '%', width: R.w * 100 + '%', height: R.h * 100 + '%' });
    const fix = () => { // mantiene la proporción de destino y dentro del cuadro
      if (!lock) return;
      let w = R.w, hh = hFrom(w);
      if (hh > 1) { hh = 1; w = wFrom(hh); }
      R.w = w; R.h = hh; R.x = clamp(R.x, 0, 1 - R.w); R.y = clamp(R.y, 0, 1 - R.h);
    };
    fix(); draw();
    box.addEventListener('pointerdown', e => {
      const b = box.getBoundingClientRect(), fx = ev => (ev.clientX - b.left) / b.width, fy = ev => (ev.clientY - b.top) / b.height;
      const k = e.target.dataset && e.target.dataset.h, R0 = { ...R }, px = fx(e), py = fy(e);
      let mv;
      if (k) {                                                   // arrastrar una manija
        mv = ev => {
          let x1 = R0.x, y1 = R0.y, x2 = R0.x + R0.w, y2 = R0.y + R0.h;
          const X = clamp(fx(ev), 0, 1), Y = clamp(fy(ev), 0, 1);
          if (k.includes('w')) x1 = Math.min(X, x2 - MIN); if (k.includes('e')) x2 = Math.max(X, x1 + MIN);
          if (k.includes('n')) y1 = Math.min(Y, y2 - MIN); if (k.includes('s')) y2 = Math.max(Y, y1 + MIN);
          if (lock) {                                            // proporción fija: manda el eje que se movió
            let w = x2 - x1, hh = y2 - y1;
            if (k === 'n' || k === 's') w = wFrom(hh); else hh = hFrom(w);
            if (k.length === 2) { /* esquina: manda el ancho */ hh = hFrom(w); }
            if (k.includes('w')) x1 = x2 - w; else if (k.includes('e')) x2 = x1 + w; else { const cx = (R0.x + R0.w / 2); x1 = cx - w / 2; x2 = cx + w / 2; }
            if (k.includes('n')) y1 = y2 - hh; else if (k.includes('s')) y2 = y1 + hh; else { const cy = (R0.y + R0.h / 2); y1 = cy - hh / 2; y2 = cy + hh / 2; }
            if (x1 < 0 || y1 < 0 || x2 > 1 || y2 > 1) return;    // no salir del cuadro
          }
          R = { x: x1, y: y1, w: x2 - x1, h: y2 - y1 }; draw();
        };
      } else if (e.target === rect) {                            // mover
        const ox = px - R0.x, oy = py - R0.y;
        mv = ev => { R.x = clamp(fx(ev) - ox, 0, 1 - R.w); R.y = clamp(fy(ev) - oy, 0, 1 - R.h); draw(); };
      } else {                                                   // dibujar uno nuevo
        mv = ev => {
          const X = clamp(fx(ev), 0, 1), Y = clamp(fy(ev), 0, 1);
          let w = Math.max(MIN, Math.abs(X - px)), hh = Math.max(MIN, Math.abs(Y - py));
          if (lock) { hh = hFrom(w); const mh = Y >= py ? 1 - py : py; if (hh > mh) { hh = mh; w = wFrom(hh); } }
          R = { x: X >= px ? px : px - w, y: Y >= py ? py : py - hh, w, h: hh }; if (R.x < 0) R.x = 0; if (R.y < 0) R.y = 0; draw();
        };
      }
      window.addEventListener('pointermove', mv); window.addEventListener('pointerup', () => window.removeEventListener('pointermove', mv), { once: true });
    });
    const sMin = opts.min ?? 0, sMax = opts.max ?? Math.max(1, Math.floor((asset.duration_ms || 1000) / 1000));
    const slider = h('input', { type: 'range', min: sMin, max: sMax, step: opts.max != null ? .1 : .5, value: t0, 'aria-label': 'Momento del video', onInput: e => { v.currentTime = +e.target.value; } });
    const lockTog = h('div', { class: 'tog' + (lock ? ' on' : ''), onClick: () => { lock = !lock; lockTog.classList.toggle('on', lock); fix(); draw(); } });
    // Al aceptar, el recuadro se ajusta a la proporción del destino SIN perder lo marcado (así la persona/juego llena toda su zona)
    const cover = r => {
      if (fillCrop || !ratio) return r;
      let w = r.w, hh = r.h;
      if ((r.w * aw) / (r.h * ah) > ratio) hh = hFrom(w); else w = wFrom(hh);
      let x = r.x + (r.w - w) / 2, y = r.y + (r.h - hh) / 2;
      if (w > 1) { hh /= w; w = 1; } if (hh > 1) { w /= hh; hh = 1; }
      return { x: clamp(x, 0, 1 - w), y: clamp(y, 0, 1 - hh), w, h: hh };
    };
    let finished = false;
    modal({ title, wide: true, body: h('div', { class: 'col' }, box, h('div', { class: 'row' }, h('span', { class: 'small muted' }, 'Momento'), slider),
      opts.free ? null : fillCrop
        ? h('p', { class: 'hint' }, 'Marcá solo la cámara. Al aplicar la plantilla, este recorte se ampliará para llenar toda la franja superior y se recortará lo que sobre.')
        : h('div', { class: 'sw' }, lockTog, h('span', {}, 'Mantener la proporción de destino'), h('span', { class: 'small muted' }, '(apagado = forma libre; al aceptar se ajusta para que llene toda su zona)')),
      h('p', { class: 'hint' }, opts.hint || 'Tirá de las esquinas o de los bordes para agrandar, achicar o estirar. Arrastrá dentro del recuadro para moverlo, o dibujá uno nuevo sobre la imagen.')),
      onClose: () => { if (!finished) reject(new Error('cancelado')); },
      actions: [{ label: 'Cancelar' }, optional ? { label: 'Omitir (centrar)', onClick: () => { finished = true; resolve(null); } } : null,
        opts.moreLabel ? { label: opts.moreLabel, onClick: () => done(true) } : null,
        { label: opts.okLabel || 'Usar este recuadro', primary: true, onClick: () => done(false) }].filter(Boolean) });
    function done(more) {
      finished = true;
      const q = cover(R), r = { x: +q.x.toFixed(4), y: +q.y.toFixed(4), w: +q.w.toFixed(4), h: +q.h.toFixed(4), t: +v.currentTime.toFixed(3) };
      resolve(more ? { ...r, more: true } : r);
    }
  });
}

// ---------- ideas de título ----------
async function copyText(t) {
  try { await navigator.clipboard.writeText(t); return true; } catch { /* fall back to a hidden textarea */ }
  const ta = h('textarea', { style: { position: 'fixed', opacity: '0', left: '-1000px' } }); ta.value = t;
  document.body.append(ta); ta.select();
  let ok = false; try { ok = document.execCommand('copy'); } catch { /* not allowed */ }
  ta.remove(); return ok;
}

// "¿De qué trata este clip?": resolves the trimmed text, or '' when cancelled.
export function askAbout() {
  return new Promise(res => {
    let done = false;
    const input = h('input', { type: 'text', maxlength: 80, placeholder: 'Ej.: pelea con el jefe final, misión de la villa' });
    const ok = () => { const v = input.value.trim(); if (!v) { input.focus(); return false; } done = true; res(v); return true; };
    input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); if (ok()) m.close(); } });
    const m = modal({ title: '¿De qué trata este clip?',
      body: h('div', { class: 'col' }, h('p', { class: 'hint' }, 'No escuché voz en este clip. Contame en pocas palabras qué pasa y armo los títulos con eso.'), input),
      actions: [{ label: 'Cancelar' }, { label: 'Ver ideas', primary: true, onClick: ok }],
      onClose: () => { if (!done) res(''); } });
    setTimeout(() => input.focus(), 50);
  });
}

export async function openHooks(clip, addText, useLabel = 'Agregar como texto') {
  let about = '';
  const url = page => `/api/assets/${clip.asset}/hooks?start=${clip.in}&end=${clip.in + clip.dur * (clip.speed || 1)}&seed=${page}`
    + (about ? `&about=${encodeURIComponent(about)}` : '');
  let r, page = 0, filter = 'Todas';
  try { r = await api(url(page)); } catch (e) { return toast(e.message, 'err'); }
  const asset = assetById(clip.asset);
  if (!r.listened && asset && asset.has_audio) {
    // First listen to what this clip says (only its range), so the ideas are about the clip and not the file name.
    try {
      await runJob('Escuchando el clip para entender de qué trata…', `/api/assets/${clip.asset}/listen`,
        { start: clip.in, end: clip.in + clip.dur * (clip.speed || 1), language: S.settings.lang || null, model: S.settings.whisper });
      r = await api(url(page));
    } catch (e) { return; }
  }
  if ((!r.ideas || !r.ideas.length) && r.speech === false) {
    // Nothing is said and the file name says nothing: ask, a few words beat any guess.
    about = await askAbout();
    if (!about) return;
    try { r = await api(url(page)); } catch (e) { return toast(e.message, 'err'); }
  }
  if (!r.ideas || !r.ideas.length) return toast('No pude generar ideas para este clip.');
  const chips = h('div', { class: 'seg' }), list = h('div', { class: 'list' });
  let m;
  const draw = () => {
    const types = ['Todas', ...new Set(r.ideas.map(i => i.type))];
    if (!types.includes(filter)) filter = 'Todas';
    chips.replaceChildren(...types.map(t => h('button', { class: 'chip' + (t === filter ? ' on' : ''), onClick: () => { filter = t; draw(); } }, t)));
    list.replaceChildren(...r.ideas.filter(i => filter === 'Todas' || i.type === filter).map(i => h('div', { class: 'it' },
      h('div', { class: 't' }, h('b', { style: { whiteSpace: 'normal' } }, i.text), h('span', { class: 'small muted' }, i.type)),
      h('button', { class: 'btn sm', onClick: async () => toast(await copyText(i.text) ? 'Copiado.' : 'No pude copiar: seleccioná el texto a mano.') }, 'Copiar'),
      h('button', { class: 'btn sm', onClick: () => { addText(i.text); m.close(); } }, useLabel))));
  };
  draw();
  m = modal({ title: 'Ideas de título', wide: true,
    body: h('div', { class: 'col' }, h('p', { class: 'hint' }, `Tema detectado: ${r.topic}`), chips, list),
    actions: [{ label: 'Cerrar' }, { label: 'Más ideas', primary: true, keepOpen: true, onClick: async () => {
      try { r = await api(url(page + 1)); page += 1; draw(); } catch (e) { toast(e.message, 'err'); }
    } }] });
}

// ---------- paleta de comandos ----------
export function openPalette(cmds) {
  const inp = h('input', { type: 'search', placeholder: 'Escribí un comando o el nombre de un medio…' });
  const list = h('div', { style: { marginTop: '8px', maxHeight: '50vh', overflow: 'auto' } });
  let idx = 0, shown = [];
  const m = modal({ title: 'Buscar', body: h('div', { style: { width: 'min(80vw,520px)' } }, inp, list) });
  const draw = () => {
    const q = inp.value.trim().toLowerCase();
    const all = [...cmds, ...projectAssets().map(a => ({ label: 'Agregar a la línea de tiempo: ' + a.name, run: () => addAssetClip(a) }))];
    shown = all.filter(c => !q || c.label.toLowerCase().includes(q)).slice(0, 12); idx = Math.min(idx, Math.max(0, shown.length - 1));
    list.replaceChildren(...shown.map((c, i) => h('div', { class: 'cmd' + (i === idx ? ' on' : ''), onClick: () => { m.close(); c.run(); } }, h('span', {}, c.label), c.key ? h('kbd', { style: { marginLeft: 'auto' } }, c.key) : null)));
  };
  inp.addEventListener('input', () => { idx = 0; draw(); });
  inp.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { idx = Math.min(shown.length - 1, idx + 1); draw(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { idx = Math.max(0, idx - 1); draw(); e.preventDefault(); }
    else if (e.key === 'Enter' && shown[idx]) { m.close(); shown[idx].run(); }
  });
  draw(); inp.focus();
}

// ---------- Mi estilo ----------
export function openStyles() {
  if (!S.p) return;
  const list = h('div', { class: 'list' }, h('p', { class: 'hint' }, 'Cargando…'));
  const name = h('input', { type: 'text', maxlength: 60, placeholder: 'Ej.: Reels de tecnología' });
  const draw = async () => {
    try {
      const rows = await api('/api/styles');
      list.replaceChildren(...(rows.length ? rows.map(r => h('div', { class: 'it' },
        h('div', { class: 't' }, h('b', {}, r.name), h('span', { class: 'small muted' },
          [r.data.aspect, r.data.captionStyle ? 'subtítulos' : '', r.data.text ? 'textos' : '', r.data.silence ? 'silencios' : ''].filter(Boolean).join(' · '))),
        h('button', { class: 'btn sm pri', onClick: () => use(r) }, 'Aplicar'),
        h('button', { class: 'btn sm', title: 'Guardar como archivo para compartir o usar en otra PC', onClick: () => download(r) }, 'Exportar'),
        h('button', { class: 'btn sm danger', title: 'Eliminar este estilo', 'aria-label': `Eliminar el estilo ${r.name}`, onClick: async () => {
          if (!await confirmBox('Eliminar estilo', `“${r.name}” se borra.`, 'Eliminar')) return;
          try { await api('/api/styles/' + r.id, { method: 'DELETE' }); draw(); } catch (e) { toast(e.message, 'err'); }
        } }, icon('trash'))))
        : [h('p', { class: 'hint' }, 'Todavía no guardaste ningún estilo. Armá un proyecto como te gusta y guardalo acá.')]));
      hydrate(list);
    } catch (e) { list.replaceChildren(h('p', { class: 'hint' }, 'No se pudo cargar: ' + e.message)); }
  };
  const use = r => {
    let n = 0;
    change(p => { n = applyStyle(p, r.data); });
    if (r.data.text) S.settings.textStyle = r.data.text;
    if (r.data.silence) S.settings.silence = r.data.silence;
    saveSettings();
    toast(`Estilo “${r.name}” aplicado${n ? ` (${n} texto${n === 1 ? '' : 's'})` : ''}. Se deshace con Ctrl+Z.`, 'ok');
  };
  const download = r => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([styleFile(r.name, r.data)], { type: 'application/json' }));
    a.download = `${r.name.replace(/[^\w\- ]+/g, '').trim() || 'estilo'}.clipforge-style.json`;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  };
  const save = async (styleName, data) => {
    try { await api('/api/styles', { body: { name: styleName, data } }); toast(`Estilo “${styleName}” guardado.`, 'ok'); draw(); return true; }
    catch (e) { toast(e.message, 'err'); return false; }
  };
  const saveCurrent = async () => {
    const n = name.value.trim();
    if (!n) return toast('Poné un nombre para el estilo.');
    if (await save(n, captureStyle(S.p, S.sel, S.settings))) name.value = '';
  };
  const importFile = () => {
    const input = Object.assign(document.createElement('input'), { type: 'file', accept: '.json' });
    input.addEventListener('change', async () => {
      const file = input.files[0]; if (!file) return;
      try { const f = parseStyleFile(await file.text()); await save(f.name, f.data); } catch (e) { toast(e.message, 'err'); }
    });
    input.click();
  };
  modal({ title: 'Mi estilo', wide: true,
    body: h('div', {},
      h('p', { class: 'hint' }, 'Guarda el formato, el diseño de los subtítulos, el aspecto de los textos (el seleccionado o el primero) y los valores de “Quitar silencios”. Al aplicarlo, los textos nuevos también usan ese aspecto.'),
      h('div', { class: 'row mb' }, labelFor('Nombre del estilo', name), name, h('button', { class: 'btn pri', onClick: saveCurrent }, 'Guardar el estilo actual'),
        h('button', { class: 'btn', onClick: importFile }, 'Importar archivo')),
      list),
    actions: [{ label: 'Cerrar' }] });
  draw();
}
