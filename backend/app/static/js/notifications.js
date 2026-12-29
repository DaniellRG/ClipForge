// Notification bell: update news, "what's new" after an update, and background jobs that finish or fail.
// The pure logic (list, dedupe, unread count, relative time, job filter) is exported and has no DOM at import time.
//
// Job types that never notify (internal or already covered by their own window):
//   preview, language, update, audio-range, proxy, thumbnail, waveform.
// Cancelled jobs never notify either (the user did that on purpose).

export const MAX_NOTIFS = 50;
export const STORE_KEY = 'cfs.notifs';

export const JOB_LABEL = {
  export: 'Exportación', import: 'Importación', relink: 'Relocalizar medio', youtube: 'Descarga de YouTube',
  transcribe: 'Transcripción', translation: 'Traducción', language: 'Detección de idioma', scenes: 'Detección de escenas',
  silences: 'Detección de silencios', beats: 'Detección de beats', preview: 'Vista previa', tts: 'Voz en off', 'tts-voice': 'Descarga de voz',
  reframe: 'Reencuadre IA', aiclips: 'Buscar clips con IA', aiproject: 'Proyecto desde clips IA', aibatch: 'Exportación de clips IA',
  'youtube-clips': 'Clips de YouTube', 'youtube-clips-ai': 'Clips IA de YouTube', reverse: 'Invertir clip', stabilize: 'Estabilizar clip',
  'giphy-import': 'Importar GIF', pack: 'Instalar paquete', track: 'Seguir a un sujeto', listen: 'Escuchar el clip',
};
const TRIVIAL = new Set(['preview', 'language', 'update', 'audio-range', 'proxy', 'thumbnail', 'waveform']);
const ACTIVE = new Set(['queued', 'running']);
const EXPORT_LIKE = new Set(['export', 'aibatch']);

// ---------- pure logic ----------
let seq = 0;
export function addNotif(list, n, now = Date.now()) {
  if (n.key && list.some(x => x.key === n.key)) return list;
  const item = { ...n, id: `${now.toString(36)}${(seq++).toString(36)}`, ts: now, read: false };
  return [item, ...list].slice(0, MAX_NOTIFS);
}
export const unreadCount = list => list.filter(n => !n.read).length;
export const markAllRead = list => list.map(n => (n.read ? n : { ...n, read: true }));
export const clearAll = () => [];

export function relativeTime(ts, now = Date.now()) {
  const s = Math.max(0, Math.floor((now - ts) / 1000));
  if (s < 45) return 'ahora';
  const m = Math.floor(s / 60);
  if (m < 60) return `hace ${Math.max(1, m)} min`;
  const hr = Math.floor(m / 60);
  if (hr < 24) return `hace ${hr} h`;
  return `hace ${Math.floor(hr / 24)} d`;
}

export const shouldPlaySound = settings => !settings || settings.notifSound !== false;
export const isTrivialJob = type => TRIVIAL.has(type);

export function jobNotif(job) {
  if (!job || !job.id || isTrivialJob(job.type)) return null;
  const label = JOB_LABEL[job.type] || job.type || 'Trabajo';
  if (job.status === 'done') {
    return { key: 'job:' + job.id, kind: 'ok', title: `${label} terminada`, text: job.message || '', action: EXPORT_LIKE.has(job.type) ? 'downloads' : 'jobs' };
  }
  if (job.status === 'failed' || job.status === 'interrupted') {
    return { key: 'job:' + job.id, kind: 'err', title: `${label} falló`, text: job.error || (job.status === 'interrupted' ? 'Se interrumpió.' : ''), action: 'jobs' };
  }
  return null;
}

// prev: { id: status } from the last poll (null on the first one, which only seeds).
export function diffJobs(prev, jobs) {
  const next = {};
  const finished = [];
  for (const j of jobs || []) {
    next[j.id] = j.status;
    if (prev && ACTIVE.has(prev[j.id]) && !ACTIVE.has(j.status)) finished.push(j);
  }
  return { next, finished };
}

export function updateNotif(info) {
  if (!info || !info.available || !info.version) return null;
  return { key: 'update:' + info.version, kind: 'info', title: `Actualización disponible: ${info.version}`, text: 'Mirá qué cambia y actualizá cuando quieras.', action: 'update-notes',
    data: { ...info, notes: String(info.notes || '').slice(0, 4000) } };
}
// `last` is the version seen on the previous launch (null the very first time: nothing to announce).
export function versionChange(last, current) {
  if (!last || !current || last === current) return null;
  return { key: 'whatsnew:' + current, kind: 'info', title: `Novedades de la versión ${current}`, text: `ClipForge Studio se actualizó a la versión ${current}.`, action: null };
}

// ---------- persistence ----------
function load() {
  try {
    const l = JSON.parse(localStorage.getItem(STORE_KEY) || '[]');
    return Array.isArray(l) ? l.slice(0, MAX_NOTIFS) : [];
  } catch (e) { return []; }
}
function save(list) { try { localStorage.setItem(STORE_KEY, JSON.stringify(list)); } catch (e) { /* storage full or blocked */ } }

// ---------- browser side ----------
let list = [];
let store = null;            // store.js, loaded lazily (it reads localStorage at import)
let ui = null;
let jobsPrev = null;

function settings() {
  if (store) return store.S.settings;
  try { return JSON.parse(localStorage.getItem('cfs.settings') || '{}'); } catch (e) { return {}; }
}
export const soundEnabled = () => shouldPlaySound(settings());
export function setSoundEnabled(on) {
  if (store) { store.S.settings.notifSound = !!on; store.saveSettings(); }
  else { const s = settings(); s.notifSound = !!on; try { localStorage.setItem('cfs.settings', JSON.stringify(s)); } catch (e) { /* ignore */ } }
  renderPanel();
}

let audioCtx = null;
// A short two-note chime made with WebAudio (no asset file).
export function playChime(force = false) {
  if (!force && !soundEnabled()) return;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    audioCtx = audioCtx || new AC();
    if (audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});
    const t0 = audioCtx.currentTime + 0.02;
    [[659.25, 0], [880, 0.14]].forEach(([f, dt]) => {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + dt);
      g.gain.exponentialRampToValueAtTime(0.14, t0 + dt + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dt + 0.45);
      o.connect(g).connect(audioCtx.destination);
      o.start(t0 + dt); o.stop(t0 + dt + 0.5);
    });
  } catch (e) { /* audio is optional */ }
}

function showToast(msg, kind) {
  import('./util.js').then(u => u.toast(msg, kind === 'err' ? 'err' : kind === 'ok' ? 'ok' : '')).catch(() => {});
}

// Adds a notification. Returns false when its key was already notified.
export function notify(spec, { toast = true, sound = true } = {}) {
  const next = addNotif(list, spec);
  if (next === list) return false;
  list = next; save(list);
  if (toast) showToast(spec.text ? `${spec.title}. ${spec.text}` : spec.title, spec.kind);
  if (sound && spec.kind !== 'info') playChime();
  if (ui) { ui.live.textContent = ''; ui.live.textContent = spec.title; }
  renderBadge(); if (isOpen()) renderPanel();
  return true;
}

// api.js calls this when a job it was polling ends (entry and sound only: the caller already shows its own card/toast).
export function notifyJob(job) {
  const spec = jobNotif(job);
  if (spec) notify(spec, { toast: false });
}
// dialogs.js calls this with every jobs list it fetches; jobs seen finishing here (started elsewhere) get a toast too.
export function observeJobs(jobs) {
  const { next, finished } = diffJobs(jobsPrev, jobs);
  jobsPrev = next;
  for (const j of finished) { const spec = jobNotif(j); if (spec) notify(spec); }
}

async function runAction(n) {
  if (n.action === 'jobs' || n.action === 'downloads') {
    const d = await import('./dialogs.js');
    (n.action === 'jobs' ? d.openJobs : d.openDownloads)();
  } else if (n.action === 'update-notes' && window.clipforgeUpdater && window.clipforgeUpdater.notes) {
    window.clipforgeUpdater.notes(n.data);
  }
}

const isOpen = () => !!ui && !ui.panel.hidden;
function renderBadge() {
  if (!ui) return;
  const c = unreadCount(list);
  ui.badge.textContent = c > 9 ? '9+' : c ? String(c) : '';
  ui.badge.hidden = !c;
  ui.btn.setAttribute('aria-label', c ? `Notificaciones (${c} sin leer)` : 'Notificaciones');
}

function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2).toLowerCase(), v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null) node.append(kid);
  return node;
}

function renderPanel() {
  if (!ui) return;
  const on = soundEnabled();
  ui.mute.setAttribute('aria-checked', String(!on));
  ui.mute.querySelector('.sw-state').textContent = on ? 'No' : 'Sí';
  ui.clear.disabled = !list.length;
  const now = Date.now();
  const items = list.map(n => {
    const li = el('li', { class: 'notif-li' });
    const b = el('button', { type: 'button', class: `notif-item ${n.kind || ''}${n.unread ? ' unread' : ''}`, 'data-id': n.id,
      onClick: () => { close(true); runAction(n).catch(() => {}); } },
    el('span', { class: 'ni-dot', 'aria-hidden': 'true' }),
    el('span', { class: 'ni-body' }, el('b', { class: 'ni-title' }, n.title), n.text ? el('span', { class: 'ni-text' }, n.text) : null),
    el('time', { class: 'ni-time', datetime: new Date(n.ts).toISOString() }, relativeTime(n.ts, now)));
    li.append(b); return li;
  });
  ui.list.replaceChildren(...items);
  ui.empty.hidden = !!list.length;
}

function position() {
  const r = ui.btn.getBoundingClientRect();
  ui.panel.style.top = Math.round(r.bottom + 6) + 'px';
  ui.panel.style.right = Math.max(8, Math.round(window.innerWidth - r.right)) + 'px';
}

function open() {
  if (isOpen()) return;
  // unread entries stay highlighted while the panel is open, then count as read.
  list = list.map(n => ({ ...n, unread: !n.read }));
  renderPanel(); position();
  ui.panel.hidden = false;
  ui.btn.setAttribute('aria-expanded', 'true');
  list = markAllRead(list).map(n => ({ ...n }));
  save(list.map(({ unread, ...n }) => n)); renderBadge();
  const first = ui.list.querySelector('.notif-item');
  (first || ui.panel).focus();
  document.addEventListener('keydown', onKey, true);
  document.addEventListener('mousedown', onOutside, true);
  window.addEventListener('resize', position);
}
function close(skipFocus) {
  if (!isOpen()) return;
  ui.panel.hidden = true;
  ui.btn.setAttribute('aria-expanded', 'false');
  document.removeEventListener('keydown', onKey, true);
  document.removeEventListener('mousedown', onOutside, true);
  window.removeEventListener('resize', position);
  if (!skipFocus) ui.btn.focus();
}
function onOutside(e) { if (!ui.panel.contains(e.target) && !ui.btn.contains(e.target)) close(true); }
function onKey(e) {
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); return; }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    const items = [...ui.panel.querySelectorAll('.notif-item')];
    if (!items.length) return;
    e.preventDefault();
    const i = items.indexOf(document.activeElement);
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus();
  } else if (e.key === 'Tab' && !ui.panel.contains(document.activeElement)) close(true);
}

function build() {
  const btn = document.getElementById('btn-bell');
  if (!btn) return;
  const badge = btn.querySelector('.badge');
  const live = el('div', { class: 'sr-only', 'aria-live': 'polite', role: 'status' });
  const clear = el('button', { type: 'button', class: 'btn sm', onClick: () => { list = clearAll(list); save(list); renderBadge(); renderPanel(); ui.btn.focus(); } }, 'Borrar todas');
  const mute = el('button', { type: 'button', class: 'btn sm notif-mute', role: 'switch', 'aria-checked': 'false', onClick: () => setSoundEnabled(!soundEnabled()) },
    'Silenciar sonido: ', el('span', { class: 'sw-state' }, 'No'));
  const listEl = el('ul', { class: 'notif-list', role: 'list', 'aria-label': 'Notificaciones' });
  const empty = el('p', { class: 'notif-empty hint' }, 'No hay notificaciones.');
  const panel = el('div', { id: 'notif-panel', class: 'notif-panel', role: 'dialog', 'aria-label': 'Notificaciones', tabindex: '-1', hidden: true },
    el('div', { class: 'notif-head' }, el('b', {}, 'Notificaciones'), el('span', { class: 'spacer' }), clear),
    listEl, empty, el('div', { class: 'notif-foot' }, mute));
  document.body.append(panel, live);
  ui = { btn, badge, panel, list: listEl, empty, clear, mute, live };
  btn.addEventListener('click', () => (isOpen() ? close() : open()));
  list = load(); renderBadge(); renderPanel();
  import('./store.js').then(m => { store = m; renderPanel(); }).catch(() => {});
}

function onUpdateInfo(info) {
  if (!info) return;
  const up = updateNotif(info);
  if (up) notify(up, { toast: true, sound: false });
  if (info.current) {
    let last = null;
    try { last = localStorage.getItem('cfs.lastVersion'); localStorage.setItem('cfs.lastVersion', info.current); } catch (e) { /* ignore */ }
    const wn = versionChange(last, info.current);
    if (wn) notify(wn, { toast: true, sound: false });
  }
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  const init = () => { build(); window.addEventListener('clipforge:update-info', e => onUpdateInfo(e.detail)); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
}
