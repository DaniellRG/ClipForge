import { S, on, emit, openProject, newProject, loadAssets, saveNow, flushOnLeave, undo, redo, change, selClip, duplicateClip, select, duration, fps, migrate } from './store.js';
import { api } from './api.js';
import { $, h, hydrate, toast, icon } from './util.js';
import { fit, seek, toggle, play, pause } from './preview.js';
import { buildToolbar, renderTimeline, splitAtPlayhead, deleteSel, selectAll, setZoom, fitZoom } from './timeline.js';
import { renderInspector } from './inspector.js';
import './meter.js';
import { buildRail, renderLibrary, setTab } from './library.js';
import { openExport, openAspect, openDownloads, openJobs, openVersions, refreshJobsBadge, openProjects, openStyles, openSettings, openHelp, openPalette } from './dialogs.js';
import { importMany, autoCaptions, removeSilences, removeRetakes, reframe, exportCutList, pickCutList, autoPace, openVoiceOver, runClipCommand } from './actions.js';
import { findShortcut, keyLabel } from './shortcuts.js';
import { toggleRecording } from './recorder.js';
import { toggle as toggleAssistant } from './assistant.js';
import { startTour } from './tour.js';
import { openVincular } from './vincular.js';

async function init() {
  hydrate(document);
  try { [S.health, S.presets] = await Promise.all([api('/api/health'), api('/api/presets')]); } catch (e) { toast(e.message, 'err'); return; }
  if (!S.health.ffmpeg) toast('No encuentro FFmpeg. Ejecutá install.bat otra vez.', 'err', 10000);
  await loadAssets();
  buildToolbar(); buildRail();
  const last = +localStorage.getItem('cfs.last');
  let opened = false;
  if (last) { try { await openProject(last); opened = true; } catch (e) { /* proyecto borrado */ } }
  if (!opened) {
    const list = await api('/api/projects');
    if (list.length) await openProject(list[0].id); else await newProject();
  }
  renderLibrary(); renderInspector(); renderTimeline(); fit();
  bind();
  startTour(S.health.version, S.health.desktopTour);
}

function refreshTop() {
  $('#proj-name').textContent = S.p.name || 'Proyecto';
  $('#aspect-label').textContent = S.p.aspect;
  document.title = `${S.p.name || 'Proyecto'} · ClipForge Studio`;
}
on('project', refreshTop);
on('saving', () => $('#top .dot').classList.remove('saved'));
on('saved', () => $('#top .dot').classList.add('saved'));

function pickFiles() { $('#file-input').click(); }
on('import-files', pickFiles);
on('open-downloads', openDownloads);
on('duplicate', () => S.sel && duplicateClip(S.sel));

const saveWithToast = () => saveNow().then(ok => ok ? toast('Guardado', 'ok') : S.conflict && toast('No guardé: este proyecto cambió en otra ventana. Recargalo desde Proyectos.', 'err', 6000));

// Preview in fullscreen (button, Shift+F). The stage refits through its ResizeObserver.
function toggleFullscreen() {
  const panel = $('#preview');
  if (document.fullscreenElement) return document.exitFullscreen().catch(() => {});
  if (!panel.requestFullscreen) return toast('Este visor no permite pantalla completa.');
  panel.requestFullscreen().catch(() => toast('No se pudo pasar a pantalla completa.'));
}
document.addEventListener('fullscreenchange', () => {
  const on = !!document.fullscreenElement, btn = $('#tp-full');
  if (!btn) return;
  btn.setAttribute('aria-pressed', String(on));
  btn.title = on ? 'Salir de pantalla completa (Shift+F o Esc)' : 'Pantalla completa (Shift+F)';
  btn.setAttribute('aria-label', on ? 'Salir de pantalla completa' : 'Pantalla completa');
  btn.replaceChildren(icon(on ? 'fullscreen-exit' : 'fullscreen'));
  fit();
});

// Start or end of any clip: the points the up/down arrows jump between.
function editPoints() {
  const pts = new Set([0, duration()]);
  for (const c of (S.p && S.p.clips) || []) { pts.add(+c.start.toFixed(4)); pts.add(+(c.start + c.dur).toFixed(4)); }
  return [...pts].sort((a, b) => a - b);
}
function jumpEdit(dir) {
  const pts = editPoints(), eps = .5 / fps();
  const t = dir < 0 ? [...pts].reverse().find(x => x < S.t - eps) : pts.find(x => x > S.t + eps);
  if (t !== undefined) seek(t);
}
const clickEl = sel => () => { const el = $(sel); if (el) el.click(); };
const clip = name => () => runClipCommand(name, selClip());

// What each shortcut of shortcuts.js does. Returning false leaves the key to the browser.
const HANDLERS = {
  save: saveWithToast, palette: () => openPalette(commands()), export: openExport, import: pickFiles, projects: openProjects,
  downloads: openDownloads, vincular: openVincular, jobs: openJobs, settings: openSettings, help: openHelp,
  play: toggle, frameBack: () => seek(S.t - 1 / fps()), frameFwd: () => seek(S.t + 1 / fps()), secBack: () => seek(S.t - 1), secFwd: () => seek(S.t + 1),
  jumpBack: () => seek(S.t - 5), jumpFwd: () => seek(S.t + 5), prevEdit: () => jumpEdit(-1), nextEdit: () => jumpEdit(1),
  start: () => seek(0), end: () => seek(duration()), fullscreen: toggleFullscreen, guides: clickEl('#tp-guides'),
  undo, redo, selectAll, deselect: () => select(null), split: splitAtPlayhead, delete: () => deleteSel(false), rippleDelete: () => deleteSel(true),
  captions: () => autoCaptions(),
  record: toggleRecording,
  'clip:copy': () => { const c = selClip(); if (!c) return false; runClipCommand('copy', c); },   // nothing selected: the browser copies text
  'clip:paste': clip('paste'), 'clip:duplicate': () => { if (S.sel) duplicateClip(S.sel); else toast('Seleccioná un clip primero.'); },
  'clip:trimLeft': clip('trimLeft'), 'clip:trimRight': clip('trimRight'), 'clip:join': clip('join'), 'clip:freeze': clip('freeze'),
  'clip:mute': clip('mute'), 'clip:detach': clip('detach'), 'clip:reverse': clip('reverse'), 'clip:lock': clip('lock'),
  'clip:fit': () => { const c = selClip(); runClipCommand(c && c.fit === 'fit' ? 'fill' : 'fit', c); },
  zoomIn: () => setZoom(S.pps * 1.3), zoomOut: () => setZoom(S.pps / 1.3), zoomFit: () => fitZoom(),
  snap: clickEl('#tb-snap'), ripple: clickEl('#tb-ripple'),
};
for (const tab of ['media', 'text', 'subs', 'ai', 'shapes', 'stickers', 'scenes', 'fx', 'vfx', 'tpl']) HANDLERS['tab:' + tab] = () => setTab(tab);

function commands() {
  const k = id => keyLabel(id);
  return [
    { label: 'Exportar video', key: k('export'), run: openExport }, { label: 'Guardar proyecto', key: k('save'), run: () => saveNow().then(() => toast('Guardado', 'ok')) },
    { label: 'Dividir en el cursor', key: k('split'), run: splitAtPlayhead }, { label: 'Subtítulos automáticos', key: k('captions'), run: autoCaptions },
    { label: 'Quitar silencios del clip seleccionado', run: () => removeSilences() }, { label: 'Quitar tomas repetidas del clip seleccionado', run: () => removeRetakes() }, { label: 'Auto-ritmo: cortes y zoom cada pocos segundos', run: () => autoPace() }, { label: 'Voz en off (texto a voz)', run: () => openVoiceOver() }, { label: 'Reencuadre IA: seguir persona', run: () => reframe('follow') },
    { label: 'Buscar mejores clips con IA', key: k('tab:ai'), run: () => setTab('ai') }, { label: 'Asistente IA (chat sobre tus clips)', run: () => toggleAssistant(true) }, { label: 'Importar medios', key: k('import'), run: pickFiles },
    { label: 'Cambiar formato (9:16, 16:9, 1:1…)', run: openAspect }, { label: 'Proyectos / nuevo proyecto', key: k('projects'), run: openProjects }, { label: 'Mi estilo (guardar y aplicar)', run: openStyles }, { label: 'Exportar lista de cortes (CSV)', run: () => exportCutList('csv') }, { label: 'Exportar lista de cortes (EDL)', run: () => exportCutList('edl') }, { label: 'Importar lista de cortes (CSV o EDL)', run: pickCutList }, { label: 'Videos exportados', key: k('downloads'), run: openDownloads }, { label: 'Trabajos en segundo plano', key: k('jobs'), run: openJobs }, { label: 'Versiones del proyecto (restaurar)', run: openVersions },
    { label: 'Vincular YouTube o Facebook', run: openVincular }, { label: 'Vista previa en pantalla completa', key: k('fullscreen'), run: toggleFullscreen }, { label: 'Ver toda la línea de tiempo', key: k('zoomFit'), run: () => fitZoom() },
    { label: 'Ajustes', key: k('settings'), run: openSettings }, { label: 'Ayuda y atajos', key: k('help'), run: openHelp }, { label: 'Ir al texto', key: k('tab:text'), run: () => setTab('text') }, { label: 'Ir a plantillas', key: k('tab:tpl'), run: () => setTab('tpl') },
  ];
}

function bind() {
  refreshTop();
  $('#btn-projects').onclick = openProjects;
  $('#btn-save').onclick = () => saveNow().then(() => toast('Proyecto guardado', 'ok'));
  $('#btn-aspect').onclick = openAspect;
  $('#btn-search').onclick = () => openPalette(commands());
  $('#btn-search').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPalette(commands()); } };
  $('#btn-jobs').onclick = openJobs; refreshJobsBadge();
  setInterval(() => { if (document.visibilityState === 'visible' && !document.querySelector('#modal-root .mask')) refreshJobsBadge(); }, 4000);
  $('#btn-downloads').onclick = openDownloads; $('#btn-vincular').onclick = openVincular; $('#btn-settings').onclick = openSettings; $('#btn-help').onclick = openHelp;
  $('#btn-assistant').onclick = () => toggleAssistant(); $('#btn-ai').onclick = () => setTab('ai'); $('#btn-export').onclick = openExport;
  $('#tp-play').onclick = toggle; $('#tp-start').onclick = () => seek(0); $('#tp-end').onclick = () => seek(duration());
  $('#tp-back').onclick = () => seek(S.t - 1 / fps()); $('#tp-fwd').onclick = () => seek(S.t + 1 / fps());
  $('#file-input').onchange = e => { const fs = [...e.target.files]; e.target.value = ''; importMany(fs, true); };
  // arrastrar archivos desde el explorador a cualquier parte
  let depth = 0;
  window.addEventListener('dragenter', e => { if (e.dataTransfer.types.includes('Files')) depth++; });
  window.addEventListener('dragleave', e => { if (e.dataTransfer.types.includes('Files')) depth--; });
  window.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
  window.addEventListener('drop', e => { if (e.dataTransfer.files.length) { e.preventDefault(); importMany([...e.dataTransfer.files], true); } depth = 0; });
  let resizeQueued = false;              // one timeline rebuild per frame while the window is being resized
  window.addEventListener('resize', () => {
    if (resizeQueued) return;
    resizeQueued = true;
    requestAnimationFrame(() => { resizeQueued = false; renderTimeline(); });
  });
  setInterval(() => { if (S.p) saveNow(); }, 60000);
  window.addEventListener('pagehide', flushOnLeave);
  // Restored from the back/forward cache: the keepalive save may have changed the revision.
  window.addEventListener('pageshow', e => { if (e.persisted && S.pid) openProject(S.pid).catch(err => toast(err.message, 'err')); });

  $('#tp-full').onclick = toggleFullscreen;
  document.addEventListener('keydown', e => {
    const tag = (e.target.tagName || '').toLowerCase(), typing = ['input', 'textarea', 'select'].includes(tag) && e.target.type !== 'range';
    const modal = !!document.querySelector('#modal-root .mask');
    const sc = findShortcut(e, { typing: typing || modal });       // only save and the palette work over fields and dialogs
    if (!sc) return;
    // Space/Enter on a focused control activate it; they must not also toggle playback.
    if ((e.key === ' ' || e.key === 'Enter') && e.target.closest && e.target.closest('button,a,summary,[role=button],[role=switch]')) return;
    const fn = HANDLERS[sc.id];
    if (!fn || fn() === false) return;
    e.preventDefault();
  });
}
init().catch(e => { console.error(e); toast('Error al iniciar: ' + e.message, 'err', 15000); });
window.CF = { S };
