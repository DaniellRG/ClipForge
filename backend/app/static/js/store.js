import { api } from './api.js';
import { uid, clone, toast, confirmBox } from './util.js';
import { volumeAt, motionWindow } from './clipops.js';
import { rampOf, sliceRamp, clipOffset, clipSpan, timeAtSource } from './speedramp.js';
import { projectAssetIds, addMedia, keepMedia, newAssetIds } from './projectmedia.js';
import { writeDraft, readOwnDraft, newestDraft, removeDrafts, pruneDrafts, sameProjectData } from './drafts.js';

export { volumeAt };
export const bus = new EventTarget();
export const emit = (n, d) => bus.dispatchEvent(new CustomEvent(n, { detail: d || {} }));
export const on = (n, f) => bus.addEventListener(n, e => f(e.detail));

const DEF_SETTINGS = { whisper: 'base', lang: '', captionLang: 'same', res: '1080', fps: '30', quality: 'alta', snap: true };
function loadSettings() {
  try { return { ...DEF_SETTINGS, ...JSON.parse(localStorage.getItem('cfs.settings') || '{}') }; } catch (e) { return { ...DEF_SETTINGS }; }
}
export function saveSettings() { localStorage.setItem('cfs.settings', JSON.stringify(S.settings)); }

export const S = {
  pid: null, p: null, assets: [], sel: null, t: 0, playing: false, pps: 70, snap: true, ripple: false,
  tab: 'media', undo: [], redo: [], health: null, presets: null, settings: loadSettings(), jobs: 0,
};
S.snap = S.settings.snap;

export const ASPECTS = { '9:16': [9, 16], '16:9': [16, 9], '1:1': [1, 1], '4:5': [4, 5], '3:4': [3, 4] };
export const isVertical = a => { const r = ASPECTS[a] || [9, 16]; return r[0] < r[1]; };
export const canvasDims = (aspect = S.p.aspect, short = 1080) => {
  const [w, h] = ASPECTS[aspect] || [9, 16];
  return w < h ? [short, Math.round(short * h / w)] : w > h ? [Math.round(short * w / h), short] : [short, short];
};

// ---------- lectura ----------
export const clipById = id => S.p && S.p.clips.find(c => c.id === id);
export const trackById = id => S.p && S.p.tracks.find(t => t.id === id);
export const assetById = id => S.assets.find(a => a.id === id);
export const kindOf = c => ({ video: 'video', image: 'video', shape: 'video', audio: 'audio', text: 'text', caption: 'text' })[c.type];
export const isMedia = c => c.type === 'video' || c.type === 'audio';
export const endOf = c => c.start + c.dur;
export const srcSpan = clipSpan;
export const duration = () => S.p ? Math.max(0, ...S.p.clips.map(endOf)) : 0;
export const selClip = () => S.sel ? clipById(S.sel) : null;
export const mainVideoTrack = () => [...S.p.tracks].reverse().find(t => t.kind === 'video');
export const fps = () => (S.p && S.p.fps) || 30;

// ---------- guardado ----------
let timer, lastDraftAt = 0, recoveryWarned = false, dirty = false, saving = Promise.resolve(true);
const TAB = uid();  // per page load: a duplicated or second tab never shares this tab's draft
function writeRecoveryDraft() {
  if (!S.pid || !S.p) return;
  try { lastDraftAt = writeDraft(localStorage, S.pid, TAB, S.p, Math.max(Date.now(), lastDraftAt + 1)); }
  catch (e) { if (!recoveryWarned) { toast('No pude guardar la copia de recuperación local; revisá el espacio del navegador.', 'err', 6000); recoveryWarned = true; } }
}
export function scheduleSave() { dirty = true; clearTimeout(timer); writeRecoveryDraft(); emit('saving'); timer = setTimeout(saveNow, 900); }
// Saves run one at a time and only when something changed, so an idle tab never overwrites newer work.
// Resolves true when the server has the current project.
export function saveNow() {
  clearTimeout(timer);
  saving = saving.then(doSave, doSave);
  return saving;
}
async function doSave() {
  if (!S.pid || !S.p) return true;
  if (S.conflict) return false;
  if (!dirty) return true;
  const id = S.pid, data = clone(S.p);
  dirty = false;
  const draftAt = readOwnDraft(localStorage, id, TAB)?.savedAt ?? null;
  try {
    const r = await api(`/api/projects/${id}`, { method: 'PUT', body: { data, revision: S.rev } });
    if (S.pid === id) S.rev = r.revision;
    // Only this tab's draft, and only if no edit happened while the request was in flight.
    if (draftAt !== null && readOwnDraft(localStorage, id, TAB)?.savedAt === draftAt) removeDrafts(localStorage, id, { only: TAB });
    emit('saved');
    return true;
  } catch (e) {
    if (S.pid === id) dirty = true;
    if (e.status === 409 && S.pid === id) {
      S.conflict = true;
      confirmBox('Proyecto modificado en otra ventana', e.message + ' Tus cambios de esta pestaña quedan en la copia de recuperación local.', 'Recargar')
        .then(ok => { if (ok && S.pid === id) openProject(id); });
    } else toast('No pude guardar: ' + e.message, 'err');
    return false;
  }
}

// Closing or hiding the page: push pending edits with a keepalive request (the local draft stays as a fallback).
export function flushOnLeave() {
  if (!dirty || S.conflict || !S.pid || !S.p) return;
  clearTimeout(timer);
  writeRecoveryDraft();
  dirty = false;
  try {
    fetch(`/api/projects/${S.pid}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data: S.p, revision: S.rev }) }).catch(() => {});
  } catch (e) { /* body too large for keepalive: the draft is offered on the next open */ }
}

// ---------- cambios con deshacer ----------
export function snapshot() { S.undo.push(JSON.stringify(S.p)); if (S.undo.length > 120) S.undo.shift(); S.redo = []; }
export function touch(src) { scheduleSave(); emit('project', { src }); }
export function change(fn, opts = {}) { if (opts.snap !== false) snapshot(); fn(S.p); touch(opts.src); }
function fixSel() { if (S.sel && !clipById(S.sel)) { S.sel = null; emit('select'); } }
export function undo() { if (!S.undo.length) return; S.redo.push(JSON.stringify(S.p)); S.p = keepMedia(S.p, JSON.parse(S.undo.pop())); fixSel(); touch(); }
export function redo() { if (!S.redo.length) return; S.undo.push(JSON.stringify(S.p)); S.p = keepMedia(S.p, JSON.parse(S.redo.pop())); fixSel(); touch(); }
export function select(id) { if (S.sel === id) return; S.sel = id; emit('select'); }

// ---------- proyecto ----------
export function migrate(p) {
  p.fps = p.fps || 30; p.bg = p.bg || '#000000'; p.aspect = p.aspect || '9:16';
  p.tracks = p.tracks || []; p.clips = p.clips || [];
  p.captionStyle = p.captionStyle || (S.presets ? { ...S.presets.caption_default } : {});
  addMedia(p, projectAssetIds(p));   // media used by clips stays in the project's library even after its clips are deleted
  return p;
}
export async function openProject(id) {
  if (S.p && !S.conflict) await saveNow();
  const r = await api('/api/projects/' + id);
  S.conflict = false; S.rev = r.revision; dirty = false;
  let data = r.data, recovered = false;
  try {
    pruneDrafts(localStorage);
    const draft = newestDraft(localStorage, id);
    if (draft && !sameProjectData(draft.data, r.data)
      && await confirmBox('Recuperar cambios', 'Encontré cambios locales más recientes que el proyecto guardado. ¿Querés recuperarlos?', 'Recuperar')) { data = draft.data; recovered = true; }
    removeDrafts(localStorage, id);  // a recovered copy is saved again below
  } catch (e) { /* storage unavailable: the server copy is used */ }
  S.pid = id; S.p = migrate(clone(data)); S.p.name = S.p.name || r.name;
  S.sel = null; S.t = 0; S.undo = []; S.redo = [];
  localStorage.setItem('cfs.last', String(id));
  emit('project', { src: 'load' }); emit('select'); emit('time');
  if (recovered) scheduleSave();
}
export async function newProject(name = 'Proyecto sin título', aspect = '9:16') {
  const r = await api('/api/projects', { method: 'POST', body: { name, aspect } });
  await openProject(r.id);
  return r.id;
}
// Media imported while a project is open belongs to that project; the library only lists the open project's media.
let knownAssets = null;
export async function loadAssets() {
  const list = await api('/api/assets');
  const fresh = newAssetIds(knownAssets, list);
  knownAssets = new Set(list.map(a => a.id));
  S.assets = list;
  if (fresh.length && S.p && !S.conflict && addMedia(S.p, fresh)) scheduleSave();
  emit('assets');
}
export const projectAssets = () => { const ids = projectAssetIds(S.p); return S.assets.filter(a => ids.has(a.id)); };
export const otherAssets = () => { const ids = projectAssetIds(S.p); return S.assets.filter(a => !ids.has(a.id)); };
export function bringMedia(ids) { change(p => { addMedia(p, ids); }); emit('assets'); }

// ---------- pistas ----------
const LABEL = { video: 'Video', audio: 'Audio', text: 'Texto' };
export function addTrack(kind, name) {
  const n = S.p.tracks.filter(t => t.kind === kind).length + 1;
  const t = { id: uid(), kind, name: name || `${LABEL[kind]} ${n}` };
  const tr = S.p.tracks;
  if (kind === 'text') tr.unshift(t);
  else if (kind === 'video') { const i = tr.findIndex(x => x.kind === 'video'); i < 0 ? tr.splice(tr.findIndex(x => x.kind === 'audio') < 0 ? tr.length : tr.findIndex(x => x.kind === 'audio'), 0, t) : tr.splice(i, 0, t); }
  else tr.push(t);
  return t;
}
export function ensureTrack(kind, name) {
  let t = name ? S.p.tracks.find(x => x.kind === kind && x.name === name) : (kind === 'video' ? mainVideoTrack() : S.p.tracks.find(x => x.kind === kind));
  if (!t) { t = addTrack(kind, name); }
  return t;
}
export function removeTrackIfEmpty(id) {
  const t = trackById(id);
  if (t && !S.p.clips.some(c => c.track === id) && S.p.tracks.filter(x => x.kind === t.kind).length > 1) S.p.tracks = S.p.tracks.filter(x => x.id !== id);
}

// ---------- clips ----------
export function newClip(type, over = {}) {
  const base = { id: uid(), track: null, type, start: 0, dur: 3, x: .5, y: .5, scale: 1, rot: 0, opacity: 1 };
  if (type === 'video' || type === 'image' || type === 'audio')
    Object.assign(base, { asset: null, in: 0, speed: 1, vol: 1, fadeIn: 0, fadeOut: 0 });
  if (type === 'video' || type === 'image') Object.assign(base, { fit: 'fill', crop: null, keys: null, frame: null, fx: {} });
  return Object.assign(base, over);
}
export function freeStart(trackId, start, dur, ignoreId) {
  const others = S.p.clips.filter(c => c.track === trackId && c.id !== ignoreId).sort((a, b) => a.start - b.start);
  const ok = s => others.every(o => s + dur <= o.start + 1e-4 || s >= endOf(o) - 1e-4);
  start = Math.max(0, start);
  if (ok(start)) return start;
  const cands = [0, ...others.map(endOf), ...others.map(o => o.start - dur)].filter(s => s >= 0 && ok(s));
  cands.sort((a, b) => Math.abs(a - start) - Math.abs(b - start));
  return cands.length ? cands[0] : endOf(others[others.length - 1]);
}
export function trackEnd(trackId) { return Math.max(0, ...S.p.clips.filter(c => c.track === trackId).map(endOf)); }

// Places one clip of `asset` in project `p` (no undo step of its own): the shared path for adding media
// so the fit-to-canvas and free-slot rules stay identical everywhere.
export function placeAssetClip(p, asset, { t, trackId, in: inS = 0, dur, speed = 1 } = {}) {
  const type = asset.kind === 'audio' ? 'audio' : asset.kind === 'image' ? 'image' : 'video';
  const full = asset.kind === 'image' ? 5 : asset.duration_ms / 1000;
  const d = dur || Math.max(.2, full - inS);
  const tr = trackId ? trackById(trackId) : ensureTrack(type === 'audio' ? 'audio' : 'video');
  const orient = a => (a.width >= a.height ? 'h' : 'v');
  const proj = isVertical(p.aspect) ? 'v' : (p.aspect === '1:1' ? 's' : 'h');
  const c = newClip(type, { asset: asset.id, track: tr.id, dur: d, in: inS, speed });
  if (type !== 'audio') c.fit = (proj === 's' || orient(asset) === proj) ? 'fill' : 'fit';
  c.start = freeStart(tr.id, t == null ? trackEnd(tr.id) : t, d);
  p.clips.push(c);
  return c;
}
export function addAssetClip(asset, opts = {}) {
  let id;
  change(p => { id = placeAssetClip(p, asset, opts).id; });
  S.sel = id; emit('select');
  return id;
}
export function addClip(c, trackKind) {
  change(p => {
    const tr = trackKind ? ensureTrack(trackKind) : trackById(c.track);
    c.track = tr.id;
    c.start = freeStart(tr.id, c.start, c.dur);
    p.clips.push(c);
    S.sel = c.id;
    if (S.t < c.start || S.t >= endOf(c)) S.t = c.start;   // el cursor salta al clip nuevo para verlo
  });
  emit('time'); emit('select');
}
export function removeClip(id, ripple = false) {
  const c = clipById(id); if (!c) return;
  change(p => {
    p.clips = p.clips.filter(x => x.id !== id);
    if (ripple) for (const o of p.clips) if (o.track === c.track && o.start >= endOf(c) - 1e-4) o.start = Math.max(0, o.start - c.dur);
  });
  if (S.sel === id) { S.sel = null; emit('select'); }
}
export function splitClip(id, t, quiet = false) {
  const c = clipById(id);
  if (!c || c.type === 'caption' || t <= c.start + .05 || t >= endOf(c) - .05) return null;
  let rid;
  const op = p => {
    const d = t - c.start, r = clone(c);
    r.id = uid(); r.start = t; r.dur = c.dur - d;
    const ramp = rampOf(c), left = ramp && sliceRamp(ramp, 0, d), right = ramp && sliceRamp(ramp, d, Infinity);
    if (isMedia(c) || c.type === 'image') r.in = right ? c.in + right.srcStart : c.in + clipOffset(c, d);
    if (left && right) { c.ramp = left.ramp; r.ramp = right.ramp; }
    if (c.volKeys && c.volKeys.length) {
      const keys = c.volKeys.map(k => [...k]).sort((a, b) => a[0] - b[0]);
      const value = volumeAt(keys, d, c.vol ?? 1);
      c.volKeys = [...keys.filter(k => k[0] < d), [d, value]];
      r.volKeys = [[0, value], ...keys.filter(k => k[0] > d).map(k => [k[0] - d, k[1]])];
    }
    if (c.kf || c.anim) { Object.assign(r, motionWindow(c, d, c.dur, { cutStart: true })); Object.assign(c, motionWindow(c, 0, d, { cutEnd: true })); }
    c.dur = d; r.fadeIn = 0; c.fadeOut = 0; delete r.transIn;
    p.clips.push(r); rid = r.id;
  };
  quiet ? op(S.p) : change(op);
  return rid;
}
export function duplicateClip(id) {
  const c = clipById(id); if (!c) return;
  let nid;
  change(p => {
    const d = clone(c); d.id = uid();
    d.start = freeStart(c.track, endOf(c), c.dur);
    p.clips.push(d); nid = d.id;
  });
  S.sel = nid; emit('select');
}
function trimCaption(c, cut) { // recorta el inicio de un subtítulo `cut` segundos
  c.caption.words = c.caption.words.map(w => [w[0], Math.max(0, w[1] - cut), w[2] - cut]).filter(w => w[2] > .02);
}
function sliceVolumeKeys(c, from, to) {
  if (!c.volKeys || !c.volKeys.length) return;
  c.volKeys = [[0, volumeAt(c.volKeys, from, c.vol ?? 1)],
    ...c.volKeys.filter(k => k[0] > from && k[0] < to).map(k => [k[0] - from, k[1]]),
    [to - from, volumeAt(c.volKeys, to, c.vol ?? 1)]];
}
// Quita el tramo [a,b] de TODAS las pistas y cierra el hueco (ripple global)
export function cutRange(a, b, opts = {}) {
  const len = b - a; if (len <= 0.01) return;
  const op = p => {
    const out = [];
    for (const c of p.clips) {
      const s = c.start, e = endOf(c);
      if (e <= a + 1e-4) { out.push(c); continue; }
      if (s >= b - 1e-4) { c.start -= len; out.push(c); continue; }
      if (c.type === 'caption' && s >= a && e <= b) continue;
      const left = s < a - .03, right = e > b + .03;
      if (!left && !right) continue;
      const ramp = rampOf(c), rampL = ramp && sliceRamp(ramp, 0, a - s), rampR = ramp && sliceRamp(ramp, b - s, Infinity);
      if (left) { const L = clone(c); L.dur = a - s; L.fadeOut = 0; if (ramp && rampL) L.ramp = rampL.ramp; sliceVolumeKeys(L, 0, L.dur); if (c.kf || c.anim) Object.assign(L, motionWindow(c, 0, a - s, { cutEnd: true })); out.push(L); }
      if (right) {
        const R = left ? clone(c) : c;
        if (left) R.id = uid();
        R.start = a; R.dur = e - b; R.fadeIn = 0;
        if (isMedia(c) || c.type === 'image') R.in = rampR ? c.in + rampR.srcStart : c.in + clipOffset(c, b - s);
        if (ramp && rampR) R.ramp = rampR.ramp;
        if (c.type === 'caption') trimCaption(R, b - s);
        sliceVolumeKeys(R, b - s, e - s);
        if (c.kf || c.anim) Object.assign(R, motionWindow(c, b - s, e - s, { cutStart: left || b - s > .03, cutEnd: false }));
        out.push(R);
      }
    }
    p.clips = out;
  };
  opts.quiet ? op(S.p) : change(op);
}
// tiempo de línea de tiempo donde aparece el instante `src` (s) de un medio
export function srcToTimeline(assetId, src) {
  for (const c of S.p.clips) if (c.asset === assetId && isMedia(c) && src >= c.in - 1e-3 && src <= c.in + srcSpan(c)) { const r = rampOf(c); return c.start + (r ? timeAtSource(src - c.in, r.span, r.points) : (src - c.in) / (c.speed || 1)); }
  return null;
}
export function videoClipsOfAsset(assetId) { return S.p.clips.filter(c => c.asset === assetId && c.type === 'video'); }
export function topVideoAt(t) {
  const order = S.p.tracks.map(x => x.id);
  return S.p.clips.filter(c => (c.type === 'video' || c.type === 'image') && t >= c.start && t < endOf(c))
    .sort((a, b) => order.indexOf(a.track) - order.indexOf(b.track))[0] || null;
}
