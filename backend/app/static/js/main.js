import { S, on, emit, openProject, newProject, loadAssets, saveNow, flushOnLeave, undo, redo, change, selClip, duplicateClip, select, duration, fps, migrate } from './store.js';
import { api } from './api.js';
import { $, h, hydrate, toast, icon } from './util.js';
import { fit, seek, toggle, play, pause } from './preview.js';
import { buildToolbar, renderTimeline, splitAtPlayhead, deleteSel, selectAll, setZoom, fitZoom } from './timeline.js';
import { renderInspector } from './inspector.js';
import './meter.js';
import { buildRail, renderLibrary, setTab } from './library.js';
import { openExport, openAspect, openDownloads, openJobs, openVersions, refreshJobsBadge, openProjects, openStyles, openSettings, openHelp, openPalette } from './dialogs.js';
import { importMany, autoCaptions, removeSilences, removeRetakes, reframe, exportCutList, pickCutList, autoPace, openVoiceOver, runClipCommand, CLIP_SHORTCUTS } from './actions.js';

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

function commands() {
  return [
    { label: 'Exportar video', key: '', run: openExport }, { label: 'Guardar proyecto', key: 'Ctrl S', run: () => saveNow().then(() => toast('Guardado', 'ok')) },
    { label: 'Dividir en el cursor', key: 'S', run: splitAtPlayhead }, { label: 'Subtítulos automáticos', run: autoCaptions },
    { label: 'Quitar silencios del clip seleccionado', run: () => removeSilences() }, { label: 'Quitar tomas repetidas del clip seleccionado', run: () => removeRetakes() }, { label: 'Auto-ritmo: cortes y zoom cada pocos segundos', run: () => autoPace() }, { label: 'Voz en off (texto a voz)', run: () => openVoiceOver() }, { label: 'Reencuadre IA: seguir persona', run: () => reframe('follow') },
    { label: 'Buscar mejores clips con IA', run: () => setTab('ai') }, { label: 'Importar medios', run: pickFiles },
    { label: 'Cambiar formato (9:16, 16:9, 1:1…)', run: openAspect }, { label: 'Proyectos / nuevo proyecto', run: openProjects }, { label: 'Mi estilo (guardar y aplicar)', run: openStyles }, { label: 'Exportar lista de cortes (CSV)', run: () => exportCutList('csv') }, { label: 'Exportar lista de cortes (EDL)', run: () => exportCutList('edl') }, { label: 'Importar lista de cortes (CSV o EDL)', run: pickCutList }, { label: 'Videos exportados', run: openDownloads }, { label: 'Trabajos en segundo plano', run: openJobs }, { label: 'Versiones del proyecto (restaurar)', run: openVersions },
    { label: 'Ajustes', run: openSettings }, { label: 'Ayuda y atajos', run: openHelp }, { label: 'Ir al texto', run: () => setTab('text') }, { label: 'Ir a plantillas', run: () => setTab('tpl') },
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
  $('#btn-downloads').onclick = openDownloads; $('#btn-settings').onclick = openSettings; $('#btn-help').onclick = openHelp;
  $('#btn-ai').onclick = () => setTab('ai'); $('#btn-export').onclick = openExport;
  $('#tp-play').onclick = toggle; $('#tp-start').onclick = () => seek(0); $('#tp-end').onclick = () => seek(duration());
  $('#tp-back').onclick = () => seek(S.t - 1 / fps()); $('#tp-fwd').onclick = () => seek(S.t + 1 / fps());
  $('#file-input').onchange = e => { const fs = [...e.target.files]; e.target.value = ''; importMany(fs, true); };
  // arrastrar archivos desde el explorador a cualquier parte
  let depth = 0;
  window.addEventListener('dragenter', e => { if (e.dataTransfer.types.includes('Files')) depth++; });
  window.addEventListener('dragleave', e => { if (e.dataTransfer.types.includes('Files')) depth--; });
  window.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
  window.addEventListener('drop', e => { if (e.dataTransfer.files.length) { e.preventDefault(); importMany([...e.dataTransfer.files], true); } depth = 0; });
  window.addEventListener('resize', () => renderTimeline());
  setInterval(() => { if (S.p) saveNow(); }, 60000);
  window.addEventListener('pagehide', flushOnLeave);
  // Restored from the back/forward cache: the keepalive save may have changed the revision.
  window.addEventListener('pageshow', e => { if (e.persisted && S.pid) openProject(S.pid).catch(err => toast(err.message, 'err')); });

  document.addEventListener('keydown', e => {
    const tag = (e.target.tagName || '').toLowerCase(), typing = ['input', 'textarea', 'select'].includes(tag) && e.target.type !== 'range';
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && e.key.toLowerCase() === 's') { e.preventDefault(); saveNow().then(ok => ok ? toast('Guardado', 'ok') : S.conflict && toast('No guardé: este proyecto cambió en otra ventana. Recargalo desde Proyectos.', 'err', 6000)); return; }
    if (ctrl && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(commands()); return; }
    if (typing || document.querySelector('#modal-root .mask')) return;
    // Space/Enter on a focused control activate it; they must not also toggle playback.
    if ((e.key === ' ' || e.key === 'Enter') && e.target.closest && e.target.closest('button,a,summary,[role=button],[role=switch]')) return;
    if (ctrl && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? redo() : undo(); }
    else if (ctrl && e.key.toLowerCase() === 'y') { e.preventDefault(); redo(); }
    else if (ctrl && e.key.toLowerCase() === 'a') { e.preventDefault(); selectAll(); }
    else if (ctrl && e.key.toLowerCase() === 'd') { e.preventDefault(); S.sel && duplicateClip(S.sel); }
    else if (ctrl && !e.shiftKey && !e.altKey && CLIP_SHORTCUTS[e.key.toLowerCase()] && ['c', 'v', 'b'].includes(e.key.toLowerCase())) {
      const name = CLIP_SHORTCUTS[e.key.toLowerCase()], c = selClip();
      if (name === 'copy' && !c) return;             // nothing to copy: leave Ctrl+C to the browser
      e.preventDefault(); runClipCommand(name, c);
    }
    else if (!ctrl && !e.altKey && ['q', 'w', 'f', 'm'].includes(e.key.toLowerCase())) { e.preventDefault(); runClipCommand(CLIP_SHORTCUTS[e.key.toLowerCase()], selClip()); }
    else if (e.key === ' ') { e.preventDefault(); toggle(); }
    else if (e.key.toLowerCase() === 's' && !ctrl) splitAtPlayhead();
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); deleteSel(e.shiftKey); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); seek(S.t - (e.shiftKey ? 1 : 1 / fps())); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); seek(S.t + (e.shiftKey ? 1 : 1 / fps())); }
    else if (e.key === 'Home') seek(0); else if (e.key === 'End') seek(duration());
    else if (e.key === '+' || e.key === '=') setZoom(S.pps * 1.3); else if (e.key === '-') setZoom(S.pps / 1.3);
    else if (e.key === 'Escape') select(null);
  });
}
init().catch(e => { console.error(e); toast('Error al iniciar: ' + e.message, 'err', 15000); });
window.CF = { S };
