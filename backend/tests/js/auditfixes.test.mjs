// Audit fixes (2026-12): trim limits, debounced recovery draft, leave-save race, no-op undo steps, preview memoisation.
// Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
let draftWrites = 0;
globalThis.localStorage = { get length() { return store.size; }, key: i => [...store.keys()][i] ?? null, getItem: k => store.get(k) ?? null,
  setItem: (k, v) => { if (String(k).startsWith('cfs.project-recovery.')) draftWrites++; store.set(k, String(v)); }, removeItem: k => store.delete(k) };
const el = () => new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k in t ? t[k] : (t[k] = el())),
  apply: () => el(),
});
globalThis.document = el();
globalThis.window = el();
globalThis.ResizeObserver = class { observe() {} };
globalThis.requestAnimationFrame = () => 0;

let server, calls;
globalThis.fetch = async (path, opt = {}) => {
  calls.push({ path, method: opt.method || 'GET', body: opt.body && JSON.parse(opt.body) });
  const [status, data] = server(path, opt);
  return { ok: status < 400, status, json: async () => data };
};

const M = await import('../../app/static/js/store.js');
const { S, openProject, saveNow, change, freeStart, snapshot } = M;

const project = () => ({ name: 'P', aspect: '9:16', fps: 30, tracks: [{ id: 'v1', kind: 'video', name: 'V' }], clips: [] });
async function open(p = project(), rev = 3) {
  store.clear();                                   // a leftover draft would make openProject wait for the "Recuperar" dialog
  calls = [];
  server = () => [200, { id: 1, name: 'P', data: p, revision: rev }];
  await openProject(1);
  calls = [];
}
const clip = (id, start, dur) => ({ id, track: 'v1', type: 'video', asset: 1, start, dur, in: 0 });

test('trimBounds: a trim may grow only up to the neighbouring clip edges', async () => {
  const p = project(); p.clips = [clip('a', 0, 3), clip('b', 4, 3), clip('c', 9, 2)];
  await open(p);
  assert.deepEqual(M.trimBounds(S.p.clips[1]), { lo: 3, hi: 9 });
  assert.deepEqual(M.trimBounds(S.p.clips[0]), { lo: 0, hi: 4 });
  assert.deepEqual(M.trimBounds(S.p.clips[2]), { lo: 7, hi: Infinity });
});

test('trimBounds ignores clips of other tracks', async () => {
  const p = project(); p.tracks.push({ id: 'v2', kind: 'video', name: 'V2' });
  p.clips = [clip('a', 0, 3), { ...clip('x', 3, 3), track: 'v2' }];
  await open(p);
  assert.deepEqual(M.trimBounds(S.p.clips[0]), { lo: 0, hi: Infinity });
});

test('freeStart still moves a dropped clip to the nearest free slot', async () => {
  const p = project(); p.clips = [clip('a', 0, 3), clip('b', 3, 3)];
  await open(p);
  assert.equal(freeStart('v1', 1, 2), 6);          // overlaps both: nearest free slot is after b
  assert.equal(freeStart('v1', 7, 2), 7);          // already free
});

test('clearTimeline removes clips once, preserves tracks and media, and undo restores the clips', async () => {
  const p = project();
  p.tracks.push({ id: 'a1', kind: 'audio', name: 'A' });
  p.media = [1, 2];
  p.clips = [clip('a', 0, 4), { id: 'b', track: 'a1', type: 'audio', asset: 2, start: 0, dur: 8 }];
  await open(p);
  M.select('a'); S.t = 3;
  const undoBefore = S.undo.length;

  assert.equal(M.clearTimeline(), true);
  assert.deepEqual(S.p.clips, []);
  assert.deepEqual(S.p.media, [1, 2]);
  assert.equal(S.p.tracks.length, 2);
  assert.equal(S.sel, null);
  assert.equal(S.t, 0);
  assert.equal(S.undo.length, undoBefore + 1);

  M.undo();
  assert.deepEqual(S.p.clips.map(c => c.id), ['a', 'b']);
  assert.deepEqual(S.p.media, [1, 2]);
  M.redo();
  assert.deepEqual(S.p.clips, []);
});

test('clearTimeline on an empty timeline does not create an undo step', async () => {
  await open();
  const undoBefore = S.undo.length;
  assert.equal(M.clearTimeline(), false);
  assert.equal(S.undo.length, undoBefore);
});

test('recovery draft is written at most a few times during a burst of edits, and once at the end', async () => {
  await open();
  draftWrites = 0;
  for (let i = 0; i < 80; i++) change(p => { p.name = 'edit ' + i; }, { snap: false });
  assert.ok(draftWrites <= 1, `${draftWrites} draft writes during the burst`);
  M.flushRecoveryDraft();
  const draftKey = [...store.keys()].find(k => k.startsWith('cfs.project-recovery.1.'));
  assert.equal(JSON.parse(store.get(draftKey)).data.name, 'edit 79');
  await new Promise(r => setTimeout(r, 450));      // the trailing timer must not add a stale write after the flush
  assert.ok(draftWrites <= 3);
  server = () => [200, { ok: true, revision: 4 }];
  await saveNow();
});

test('recovery draft reaches storage by itself shortly after an edit', async () => {
  await open();
  draftWrites = 0;
  change(p => { p.name = 'lone edit'; });
  await new Promise(r => setTimeout(r, 600));
  assert.ok(draftWrites >= 1);
  server = () => [200, { ok: true, revision: 4 }];
  await saveNow();
});

test('leaving the page records the pending keepalive save; the next load waits for it to land', async () => {
  await open(project(), 3);
  change(p => { p.name = 'edited before leaving'; });
  M.flushOnLeave();
  assert.deepEqual(Object.keys(JSON.parse(store.get('cfs.leave-save'))).sort(), ['at', 'pid', 'rev']);
  M.leaveWait.ms = 5;
  let gets = 0;
  calls = [];
  const saved = JSON.parse(JSON.stringify(S.p));   // what the keepalive request carried
  server = () => { gets++; return [200, { id: 1, name: 'P', data: gets < 3 ? project() : saved, revision: gets < 3 ? 3 : 4 }]; };
  await openProject(1);
  assert.equal(S.rev, 4, 'the page adopts the revision the keepalive save produced');
  assert.equal(gets, 3);
  assert.equal(store.get('cfs.leave-save'), undefined);
  assert.equal(S.conflict, false);
});

test('a stale leave marker does not delay loading', async () => {
  store.clear();
  store.set('cfs.leave-save', JSON.stringify({ pid: 1, rev: 3, at: Date.now() - 60000 }));
  let gets = 0;
  server = () => { gets++; return [200, { id: 1, name: 'P', data: project(), revision: 3 }]; };
  await openProject(1);
  assert.equal(gets, 1);
  assert.equal(store.get('cfs.leave-save'), undefined);
});

test('a project opened without a leave marker is fetched once', async () => {
  store.clear();
  let gets = 0;
  server = () => { gets++; return [200, { id: 1, name: 'P', data: project(), revision: 7 }]; };
  await openProject(1);
  assert.equal(gets, 1);
  assert.equal(S.rev, 7);
});

test('dropUnchangedSnapshot removes the undo step of a drag that changed nothing, and keeps a real one', async () => {
  await open();
  const before = S.undo.length;
  snapshot();
  M.dropUnchangedSnapshot();
  assert.equal(S.undo.length, before);
  snapshot();
  S.p.name = 'really changed';
  M.dropUnchangedSnapshot();
  assert.equal(S.undo.length, before + 1);
});

test('preview render builds the caption word key once per project version, not every frame', async () => {
  const p = project();
  p.tracks.push({ id: 't1', kind: 'text', name: 'T' });
  p.clips = [{ id: 'cap', track: 't1', type: 'caption', start: 0, dur: 5, caption: { words: [['hola', 0, 1], ['mundo', 1, 2]] } }];
  await open(p);
  const { render } = await import('../../app/static/js/preview.js');
  S.t = 1;
  const words = S.p.clips[0].caption.words;
  const real = JSON.stringify;
  let keyed = 0;
  JSON.stringify = (v, ...rest) => { if (v === words) keyed++; return real(v, ...rest); };
  try {
    render(); render(); render();
    assert.equal(keyed, 1);
    M.emit('project', { src: 'test' });
    render();
    assert.equal(keyed, 2, 'a project change rebuilds the key');
  } finally { JSON.stringify = real; }
});

test('a save cancels the pending draft write, so no stale draft appears after it', async () => {
  await open();
  draftWrites = 0;
  server = () => [200, { ok: true, revision: 4 }];
  change(p => { p.name = 'saved right away'; });
  await saveNow();
  await new Promise(r => setTimeout(r, 500));
  assert.equal(draftWrites, 0);
  assert.equal([...store.keys()].some(k => k.startsWith('cfs.project-recovery.')), false);
});

test('a failed save keeps the recovery draft current', async () => {
  await open();
  server = () => [500, { error: 'boom' }];
  change(p => { p.name = 'unsaved'; });
  assert.equal(await saveNow(), false);
  const key = [...store.keys()].find(k => k.startsWith('cfs.project-recovery.'));
  assert.equal(JSON.parse(store.get(key)).data.name, 'unsaved');
  server = () => [200, { ok: true, revision: 5 }];
  await saveNow();
});
