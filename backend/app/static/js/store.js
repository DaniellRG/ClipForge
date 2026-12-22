import { api } from './api.js';
import { uid, clone, toast, confirmBox } from './util.js';
import { volumeAt, motionWindow } from './clipops.js';
import { rampOf, sliceRamp, clipOffset, clipSpan, timeAtSource } from './speedramp.js';
import { projectAssetIds, addMedia, keepMedia, newAssetIds } from './projectmedia.js';
import { writeDraft, readOwnDraft, newestDraft, removeDrafts, pruneDrafts, sameProjectData } from './drafts.js';

export { volumeAt };
export const bus = new EventTarget();
let projVer = 0;  // bumped before 'project' listeners run: render caches key on it
export const emit = (n, d) => { if (n === 'project') projVer++; bus.dispatchEvent(new CustomEvent(n, { detail: d || {} })); };
export const projectVersion = () => projVer;
export const on = (n, f) => bus.addEventListener(n, e => f(e.detail));

const DEF_SETTINGS = { whisper: 'base', lang: '', captionLang: 'same', res: '1080', fps: '30', quality: 'alta', snap: true, notifSound: true };
function loadSettings() {
  try { return { ...DEF_SETTINGS, ...JSON.parse(localStorage.getItem('cfs.settings') || '{}') }; } catch (e) { return { ...DEF_SETTINGS }; }
}
export function saveSettings() { localStorage.setItem('cfs.settings', JSON.stringify(S.settings)); }

export const S = {
  pid: null, p: null, assets: [], sel: null, selIds: [], t: 0, playing: false, pps: 70, snap: true, ripple: false,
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
let timer, draftTimer, lastDraftAt = 0, recoveryWarned = false, dirty = false, saving = Promise.resolve(true);
const DRAFT_EVERY_MS = 400;   // a burst of edits (a drag) writes the recovery draft at most this often
const LEAVE_KEY = 'cfs.leave-save';
export const leaveWait = { tries: 10, ms: 150 };   // how long a fresh load waits for the keepalive save of the page it replaces
const TAB = uid();  // per page load: a duplicated or second tab never shares this tab's draft
function writeRecoveryDraft() {
  if (!S.pid || !S.p) return;
  try { lastDraftAt = writeDraft(localStorage, S.pid, TAB, S.p, Math.max(Date.now(), lastDraftAt + 1)); }
  catch (e) { if (!recoveryWarned) { toast('No pude guardar la copia de recuperación local; revisá el espacio del navegador.', 'err', 6000); recoveryWarned = true; } }
}
// Writes the draft now (release, leave) and drops the pending trailing write.
export function flushRecoveryDraft() { clearTimeout(draftTimer); draftTimer = undefined; writeRecoveryDraft(); }
export function scheduleSave() {
  dirty = true; clearTimeout(timer); emit('saving'); timer = setTimeout(saveNow, 900);
  if (draftTimer === undefined) draftTimer = setTimeout(flushRecoveryDraft, DRAFT_EVERY_MS);   // throttled: writing the whole project on every pointermove froze drags
}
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
  clearTimeout(draftTimer); draftTimer = undefined;   // this save supersedes a pending draft write (a late one would resurrect a stale draft)
  const draftAt = readOwnDraft(localStorage, id, TAB)?.savedAt ?? null;
  try {
    const r = await api(`/api/projects/${id}`, { method: 'PUT', body: { data, revision: S.rev } });
    if (S.pid === id) S.rev = r.revision;
    // Only this tab's draft, and only if no edit happened while the request was in flight.
    if (draftAt !== null && readOwnDraft(localStorage, id, TAB)?.savedAt === draftAt) removeDrafts(localStorage, id, { only: TAB });
    emit('saved');
    return true;
  } catch (e) {
    if (S.pid === id) { dirty = true; flushRecoveryDraft(); }   // the server does not have it: keep the local copy current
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
  flushRecoveryDraft();
  dirty = false;
  // The page that replaces this one may load before this request lands; it reads the marker and waits for the new revision.
  try { localStorage.setItem(LEAVE_KEY, JSON.stringify({ pid: S.pid, rev: S.rev, at: Date.now() })); } catch (e) { /* storage unavailable */ }
  try {
    fetch(`/api/projects/${S.pid}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data: S.p, revision: S.rev }) }).catch(() => {});
  } catch (e) { /* body too large for keepalive: the draft is offered on the next open */ }
}

// ---------- cambios con deshacer ----------
export function snapshot() { S.undo.push(JSON.stringify(S.p)); if (S.undo.length > 120) S.undo.shift(); S.redo = []; }
// A drag that ended where it started leaves no undo step behind.
export function dropUnchangedSnapshot() {
  if (!S.undo.length || S.undo[S.undo.length - 1] !== JSON.stringify(S.p)) return false;
  S.undo.pop();
  return true;
}
export function touch(src) { scheduleSave(); emit('project', { src }); }
export function change(fn, opts = {}) { if (opts.snap !== false) snapshot(); fn(S.p); touch(opts.src); }
export function clearTimeline() {
  if (!S.p || !Array.isArray(S.p.clips) || S.p.clips.length === 0) return false;
  change(p => { p.clips = []; });
  select(null);
  if (S.t !== 0) { S.t = 0; emit('time'); }
  return true;
}
function fixSel() { if (S.sel && !clipById(S.sel)) { S.sel = null; S.selIds = []; emit('select'); } }
export function undo() { if (!S.undo.length) return; S.redo.push(JSON.stringify(S.p)); S.p = keepMedia(S.p, JSON.parse(S.undo.pop())); fixSel(); touch(); }
export function redo() { if (!S.redo.length) return; S.undo.push(JSON.stringify(S.p)); S.p = keepMedia(S.p, JSON.parse(S.redo.pop())); fixSel(); touch(); }
// S.sel is the primary selected clip (inspector, single-clip features); S.selIds is the whole selection, primary last; it counts only while that holds, so code that assigns S.sel directly never sees a stale set.
export function selectedIds() {
  if (!S.sel) return [];
  return S.selIds[S.selIds.length - 1] === S.sel ? S.selIds.filter(id => clipById(id)) : [S.sel];
}
export function setSelection(ids, primary = ids[ids.length - 1] ?? null) {
  const cur = selectedIds();
  S.selIds = primary ? [...ids.filter(id => id !== primary), primary] : []; S.sel = primary;
  if (cur.length === selectedIds().length && cur.every(id => S.selIds.includes(id)) && cur.includes(S.sel)) return;
  emit('select');
}
export function select(id) {
  const same = S.sel === id && selectedIds().length <= 1;
  S.selIds = id ? [id] : [];
  if (same) return;
  S.sel = id; emit('select');
}

// ---------- proyecto ----------
export function migrate(p) {
  p.fps = p.fps || 30; p.bg = p.bg || '#000000'; p.aspect = p.aspect || '9:16';
  p.tracks = p.tracks || []; p.clips = p.clips || [];
  p.captionStyle = p.captionStyle || (S.presets ? { ...S.presets.caption_default } : {});
  addMedia(p, projectAssetIds(p));   // media used by clips stays in the project's library even after its clips are deleted
  return p;
}
// The previous page sent a keepalive save as it closed. If this load beat it to the server, read again until it landed,
// otherwise the first save from this page would be refused as a conflict with the user's own last edit.
async function waitForLeaveSave(id, r) {
  let mark = null;
  try { mark = JSON.parse(localStorage.getItem(LEAVE_KEY) || 'null'); localStorage.removeItem(LEAVE_KEY); } catch (e) { /* unreadable marker: ignore */ }
  if (!mark || mark.pid !== id || !(Date.now() - mark.at < 15000)) return r;
  for (let i = 0; i < leaveWait.tries && r.revision <= mark.rev; i++) {
    await new Promise(res => setTimeout(res, leaveWait.ms));
    r = await api('/api/projects/' + id);
  }
  return r;
}
export async function openProject(id) {
  if (S.p && !S.conflict) await saveNow();
  let r = await api('/api/projects/' + id);
  r = await waitForLeaveSave(id, r);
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
// Ids of the tracks that hold at least one clip: take it before an edit, hand it to dropEmptiedTracks after.
export const tracksWithClips = p => new Set(p.clips.map(c => c.track));
// Removes the tracks that had clips `before` the edit and have none now, so one undo step covers the edit and the tracks.
// A track created empty (+ Pista) never had clips and stays. Returns how many tracks went away.
export function dropEmptiedTracks(before, p) {
  const now = tracksWithClips(p), n = p.tracks.length;
  p.tracks = p.tracks.filter(t => !before.has(t.id) || now.has(t.id));
  return n - p.tracks.length;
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
// Room a trim has on its track: it may grow left down to `lo` (end of the previous clip) and right up to `hi` (start of the next one).
export function trimBounds(c) {
  let lo = 0, hi = Infinity;
  for (const o of S.p.clips) {
    if (o.id === c.id || o.track !== c.track) continue;
    if (endOf(o) <= c.start + 1e-4) lo = Math.max(lo, endOf(o));
    else if (o.start >= endOf(c) - 1e-4) hi = Math.min(hi, o.start);
  }
  return { lo, hi };
}
export function trackEnd(trackId) { return Math.max(0, ...S.p.clips.filter(c => c.track === trackId).map(endOf)); }

// Places one clip of `asset` in project `p` (no undo step of its own): the shared path for adding media
// so the fit-to-canvas and free-slot rules stay identical everywhere.
// Default timeline length of a new clip of `asset` (images 5 s, looping stickers at least 3 s).
export function assetClipDur(asset, inS = 0) {
  const full = asset.kind === 'image' ? 5 : asset.loops ? Math.max(3, asset.duration_ms / 1000) : asset.duration_ms / 1000;
  return Math.max(.2, full - inS);
}
export function placeAssetClip(p, asset, { t, trackId, in: inS = 0, dur, speed = 1 } = {}) {
  const type = asset.kind === 'audio' ? 'audio' : asset.kind === 'image' ? 'image' : 'video';
  const d = dur || assetClipDur(asset, inS);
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
const slotFree = (p, trackId, s, d) => p.clips.every(o => o.track !== trackId || s + d <= o.start + 1e-4 || s >= endOf(o) - 1e-4);
// Track for media dropped at time `t`: the lane it was dropped on when that spot is free; otherwise the nearest track
// of the same kind with room at `t` (visual media looks upwards, audio downwards), else a new track (above / below).
export function dropTrack(p, kind, trackId, t, d) {
  const lane = p.tracks.findIndex(x => x.id === trackId && x.kind === kind);
  if (lane >= 0 && slotFree(p, trackId, t, d)) return p.tracks[lane];
  const same = p.tracks.map((x, i) => [x, i]).filter(([x]) => x.kind === kind);
  const ordered = lane < 0 ? same
    : kind === 'audio' ? same.filter(([, i]) => i > lane) : same.filter(([, i]) => i < lane).reverse();
  const hit = ordered.find(([x]) => slotFree(p, x.id, t, d));
  return hit ? hit[0] : addTrack(kind);
}
// Drag-and-drop from the library: the clip keeps the dropped time and never jumps to the end of an occupied track.
export function dropAssetClip(asset, { t, trackId } = {}) {
  let id;
  change(p => {
    const kind = asset.kind === 'audio' ? 'audio' : 'video';
    const start = Math.max(0, t || 0);
    const tr = dropTrack(p, kind, trackId, start, assetClipDur(asset));
    id = placeAssetClip(p, asset, { t: start, trackId: tr.id }).id;
  });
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
export function removeClips(ids, ripple = false) {
  const set = new Set(ids), gone = S.p.clips.filter(c => set.has(c.id));
  if (!gone.length) return;
  change(p => {
    const before = tracksWithClips(p);
    p.clips = p.clips.filter(x => !set.has(x.id));
    if (ripple) for (const c of [...gone].sort((a, b) => b.start - a.start)) for (const o of p.clips) if (o.track === c.track && o.start >= endOf(c) - 1e-4) o.start = Math.max(0, o.start - c.dur);
    dropEmptiedTracks(before, p);
  });
  if (S.sel && set.has(S.sel)) { S.sel = null; S.selIds = []; emit('select'); }
  else if (S.selIds.some(id => set.has(id))) { S.selIds = S.selIds.filter(id => !set.has(id)); emit('select'); }
}
export function removeClip(id, ripple = false) { removeClips([id], ripple); }
// Delete / "Eliminar": the whole multi-selection when `anchor` is part of it (clips on locked tracks stay), else just `anchor`.
export function removeSelection(anchor, ripple = false) {
  const ids = selectedIds();
  if (ids.length > 1 && ids.includes(anchor)) removeClips(ids.filter(id => !(trackById(clipById(id).track) || {}).locked), ripple);
  else removeClip(anchor, ripple);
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
    const out = [], before = tracksWithClips(p);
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
    dropEmptiedTracks(before, p);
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
