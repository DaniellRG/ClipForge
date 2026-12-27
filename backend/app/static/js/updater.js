// In-app updates: a notes window, a download progress window and a restart window.
// Release notes come from the network, so they are only ever inserted as text (never as HTML).

export const KNOWN_SECTIONS = ['Corregido', 'Arreglado', 'Mejorado'];

const strip = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9 ]/g, '').trim();
const KNOWN = new Map(KNOWN_SECTIONS.map(t => [strip(t), t]));

// Inline markdown to plain text: links keep their label, emphasis and code marks go away.
export function cleanInline(text) {
  return String(text)
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/(\*\*|__)(.+?)\1/g, '$2')
    .replace(/(^|[^\w*])[*_]([^*_\n]+)[*_](?=[^\w*]|$)/g, '$1$2')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/<[^>]+>/g, '')
    .trim();
}

function headingOf(line) {
  let m = /^\s{0,3}#{1,6}\s*(.+?)\s*#*\s*$/.exec(line);
  if (!m) m = /^\s*(?:\*\*|__)(.+?)(?:\*\*|__)\s*:?\s*$/.exec(line);
  if (!m) { const k = /^\s*([^\s:][^:]*?)\s*:\s*$/.exec(line); if (k && KNOWN.has(strip(k[1]))) m = k; }
  return m ? cleanInline(m[1]).replace(/:\s*$/, '') : null;
}

// Splits release notes (markdown) into { intro, sections: [{ title, items }] }.
// Corregido / Arreglado / Mejorado come first, in that order; any other heading follows in document order.
export function groupNotes(markdown) {
  const intro = [];
  const byTitle = new Map();
  let current = null;
  for (const raw of String(markdown || '').replace(/\r/g, '').split('\n')) {
    if (!raw.trim() || /^\s*sha256\s*:/i.test(raw) || /^\s*(-{3,}|\*{3,})\s*$/.test(raw)) continue;
    const head = headingOf(raw);
    if (head) {
      const title = KNOWN.get(strip(head)) || head;
      if (!byTitle.has(title)) byTitle.set(title, { title, items: [] });
      current = byTitle.get(title);
      continue;
    }
    const bullet = /^\s*(?:[-*+]|\d+[.)])\s+(.*)$/.exec(raw);
    const text = cleanInline(bullet ? bullet[1] : raw);
    if (!text) continue;
    (current ? current.items : intro).push(text);
  }
  const all = [...byTitle.values()].filter(s => s.items.length);
  const known = KNOWN_SECTIONS.map(t => all.find(s => s.title === t)).filter(Boolean);
  return { intro, sections: [...known, ...all.filter(s => !KNOWN_SECTIONS.includes(s.title))] };
}

export function formatMB(bytes) {
  return bytes ? `${(bytes / 1048576).toFixed(bytes < 10485760 ? 1 : 0)} MB` : '';
}

// ---------- dismissed versions (this session only) ----------
const memory = new Set();
export function isDismissed(version) {
  try { if (sessionStorage.getItem('clipforge.update.dismissed') === version) return true; } catch (e) { /* storage unavailable */ }
  return memory.has(version);
}
export function dismiss(version) {
  memory.add(version);
  try { sessionStorage.setItem('clipforge.update.dismissed', version); } catch (e) { /* memory only */ }
}

// ---------- tiny DOM helpers ----------
function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2).toLowerCase(), v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null) node.append(kid);   // strings become text nodes
  return node;
}

async function call(path, body) {
  const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch (e) { /* no body */ }
  if (!r.ok) throw new Error((data && data.error) || `Error ${r.status}`);
  return data;
}

// ---------- the dialog ----------
const FOCUSABLE = 'button:not([disabled]),a[href],[tabindex="0"]';
let mask = null, box = null, opener = null, onEsc = null;

function openDialog() {
  if (mask) return;
  opener = document.activeElement;
  box = el('div', { class: 'modal upd-modal', role: 'dialog', 'aria-modal': 'true' });
  mask = el('div', { class: 'upd-mask' }, box);
  document.body.append(mask);
  document.addEventListener('keydown', keydown, true);
}

function closeDialog() {
  if (!mask) return;
  document.removeEventListener('keydown', keydown, true);
  mask.remove(); mask = box = onEsc = null;
  if (opener && opener.isConnected && opener.focus) opener.focus();
  opener = null;
}

function keydown(e) {
  if (!box) return;
  if (e.key === 'Escape') {
    e.stopPropagation();
    if (onEsc) { e.preventDefault(); onEsc(); }
    return;
  }
  if (e.key !== 'Tab') return;
  const items = [...box.querySelectorAll(FOCUSABLE)].filter(x => !x.hidden);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (e.shiftKey && (document.activeElement === first || !box.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
}

// view = { title, body, buttons: [{ label, primary, onClick }], esc }; focus goes to the primary button.
function show({ title, body, buttons, esc }) {
  openDialog();
  onEsc = esc || null;
  const id = 'upd-title';
  box.setAttribute('aria-labelledby', id);
  const primary = buttons.find(b => b.primary) || buttons[0];
  const nodes = buttons.map(b => el('button', { type: 'button', class: 'btn' + (b.primary ? ' pri' : ''), 'data-act': b.act, onClick: b.onClick }, b.label));
  box.replaceChildren(
    el('div', { class: 'mh' }, el('h3', { id }, title)),
    el('div', { class: 'mb upd-body' }, body),
    buttons.length ? el('div', { class: 'mf' }, nodes) : null);
  const target = nodes[buttons.indexOf(primary)];
  if (target) target.focus();
}

// ---------- window 1: what is new ----------
function notesBody(info) {
  const { intro, sections } = groupNotes(info.notes);
  const parts = [];
  if (intro.length) parts.push(...intro.map(t => el('p', { class: 'upd-intro' }, t)));
  for (const s of sections) parts.push(el('section', { class: 'upd-sec' }, el('h4', {}, s.title), el('ul', {}, s.items.map(t => el('li', {}, t)))));
  if (!parts.length) parts.push(el('p', { class: 'hint' }, 'Esta versión incluye mejoras y correcciones generales.'));
  const size = formatMB(info.size);
  parts.push(el('p', { class: 'small muted upd-meta' }, `Versión actual ${info.current || ''}`.trim() + (size ? ` · Descarga de ${size}` : '')));
  return parts;
}

function showNotes(info) {
  const later = () => { dismiss(info.version); closeDialog(); };
  show({
    title: `Nueva versión ${info.version} disponible`,
    body: notesBody(info),
    esc: later,
    buttons: [
      { label: 'Cerrar', act: 'close', onClick: later },
      { label: 'Actualizar', act: 'update', primary: true, onClick: () => startDownload(info) },
    ],
  });
}

// ---------- window 1b: progress ----------
function showProgress(info) {
  const bar = el('div', { class: 'upd-bar-fill' });
  const track = el('div', { class: 'prog upd-bar', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': '0', 'aria-label': 'Progreso de la descarga' }, bar);
  const pct = el('span', { class: 'upd-pct' }, '0%');
  const msg = el('div', { class: 'small muted', 'aria-live': 'polite' }, 'Preparando la descarga…');
  const state = { cancelled: false, jobId: null };
  show({
    title: `Descargando la versión ${info.version}`,
    body: [el('div', { class: 'upd-pct-row' }, pct), track, msg],
    buttons: [{ label: 'Cancelar', act: 'cancel', onClick: () => cancel() }],
  });
  const cancel = async () => {
    state.cancelled = true;
    if (state.jobId) { try { await call(`/api/jobs/${state.jobId}/cancel`, {}); } catch (e) { /* already finished */ } }
    closeDialog();
  };
  return {
    state,
    update(job) {
      const p = Math.max(0, Math.min(100, Math.round(job.progress || 0)));
      bar.style.width = p + '%';
      track.setAttribute('aria-valuenow', String(p));
      pct.textContent = p + '%';
      if (job.message) msg.textContent = job.message;
    },
  };
}

async function startDownload(info) {
  const view = showProgress(info);
  try {
    const { job_id } = await call('/api/update/download', {});
    view.state.jobId = job_id;
    for (;;) {
      if (view.state.cancelled) return;
      const job = await call(`/api/jobs/${job_id}`);
      if (view.state.cancelled) return;
      view.update(job);
      if (job.status === 'done') return showRestart(info);
      if (job.status === 'cancelled') return closeDialog();
      if (job.status === 'failed' || job.status === 'interrupted') throw new Error(job.error || 'La descarga falló.');
      await new Promise(r => setTimeout(r, 400));
    }
  } catch (e) {
    if (!view.state.cancelled) showFailure(info, e.message);
  }
}

function showFailure(info, message) {
  show({
    title: 'No se pudo descargar la actualización',
    body: [el('p', {}, message || 'Ocurrió un error.'), el('p', { class: 'hint' }, 'Tu proyecto no se tocó. Podés volver a intentarlo.')],
    esc: closeDialog,
    buttons: [
      { label: 'Cerrar', act: 'close', onClick: closeDialog },
      { label: 'Reintentar', act: 'retry', primary: true, onClick: () => startDownload(info) },
    ],
  });
}

// ---------- window 2: restart ----------
async function applyUpdate(info, when) {
  try {
    await call('/api/update/apply', { when });
  } catch (e) {
    return showFailure(info, e.message);
  }
  if (when === 'now') {
    show({ title: 'Actualizando…', body: [el('p', { 'aria-live': 'polite' }, 'ClipForge Studio se va a cerrar y se abrirá de nuevo con la versión nueva.')], buttons: [] });
  } else {
    closeDialog();
  }
}

function showRestart(info) {
  show({
    title: 'Reinicio necesario',
    body: [
      el('p', {}, `La versión ${info.version} ya se descargó. ClipForge Studio debe reiniciarse para aplicar los cambios.`),
      el('p', { class: 'hint' }, 'Si elegís "Después", la actualización se instala al cerrar la aplicación.'),
      info.platform === 'linux' && info.needs_password !== false ? el('p', { class: 'hint' }, 'En Linux el sistema te va a pedir tu contraseña para instalarla.') : null,
    ].filter(Boolean),
    esc: () => applyUpdate(info, 'later'),
    buttons: [
      { label: 'Después', act: 'later', onClick: () => applyUpdate(info, 'later') },
      { label: 'Ahora', act: 'now', primary: true, onClick: () => applyUpdate(info, 'now') },
    ],
  });
}

// What a manual "Buscar actualizaciones" tells the user when there is nothing to install (null: an update is shown instead).
export function manualCheckMessage(info) {
  if (info && info.available) return null;
  if (!info || info.reason === 'unreachable') {
    return { title: 'No se pudo buscar actualizaciones', text: 'No hubo conexión con el servidor de actualizaciones. Revisá tu conexión a internet y volvé a intentarlo.' };
  }
  if (info.reason === 'dev') return { title: 'Actualizaciones desactivadas', text: 'Esta copia se ejecuta desde el código fuente: actualizala con git.' };
  return { title: 'Tenés la última versión', text: `ClipForge Studio ${info.current} está al día.` };
}

function showManualResult(info) {
  const m = manualCheckMessage(info);
  if (!m) return;
  show({ title: m.title, body: [el('p', {}, m.text)], esc: closeDialog, buttons: [{ label: 'Aceptar', act: 'close', primary: true, onClick: closeDialog }] });
}

// ---------- entry points ----------
// Asks the server for a newer release. `manual` also reports "up to date" and ignores a dismissed version.
export async function checkForUpdates({ manual = false } = {}) {
  let info;
  try { info = await call('/api/update/check' + (manual ? '?force=1' : '')); } catch (e) { if (manual) showManualResult(null); return null; }
  if (info && typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('clipforge:update-info', { detail: info }));   // the notification bell listens
  if (!info || !info.available) { if (manual) showManualResult(info); return info; }
  if (!manual && isDismissed(info.version)) return info;
  showNotes(info);
  return info;
}

if (typeof document !== 'undefined' && typeof window !== 'undefined' && !window.__CLIPFORGE_NO_UPDATER__) {
  window.clipforgeUpdater = { check: () => checkForUpdates({ manual: true }), notes: info => showNotes(info) };
  window.addEventListener('clipforge:check-updates', () => checkForUpdates({ manual: true }));
  setTimeout(() => checkForUpdates(), 2500);   // once per launch, after the editor has settled
}
