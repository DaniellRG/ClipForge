// Emptied tracks are removed inside the same undo step as the edit that emptied them. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
globalThis.localStorage = { get length() { return store.size; }, key: i => [...store.keys()][i] ?? null, getItem: k => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) };
const el = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k in t ? t[k] : (t[k] = el())), apply: () => el() });
globalThis.document = el(); globalThis.window = el(); globalThis.ResizeObserver = class { observe() {} }; globalThis.requestAnimationFrame = () => 0;
globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({}) });

const M = await import('../../app/static/js/store.js');
const { S } = M;

function load(tracks, clips) {
  store.clear();
  S.p = { name: 'P', aspect: '9:16', fps: 30, tracks, clips, media: [] };
  S.undo = []; S.redo = []; S.sel = null; S.selIds = []; S.pid = null;
}
const v = id => ({ id, kind: 'video', name: id });
const c = (id, track, start, dur) => ({ id, track, type: 'video', asset: 1, start, dur, in: 0 });
const ids = () => S.p.tracks.map(t => t.id);

test('dropEmptiedTracks removes only tracks that had clips before and have none now', () => {
  load([v('v1'), v('v2'), v('v3')], [c('a', 'v1', 0, 2), c('b', 'v2', 0, 2)]);
  const before = M.tracksWithClips(S.p);
  S.p.clips = S.p.clips.filter(x => x.id !== 'a');
  assert.equal(M.dropEmptiedTracks(before, S.p), 1);
  assert.deepEqual(ids(), ['v2', 'v3']);   // v3 never had clips: a track created empty stays
});

test('removeClip drops the track it emptied in one undo step, and undo brings back track and clip', () => {
  load([v('v1'), v('v2')], [c('a', 'v1', 0, 2), c('b', 'v2', 0, 2)]);
  M.removeClip('a');
  assert.deepEqual(ids(), ['v2']);
  assert.equal(S.undo.length, 1);
  M.undo();
  assert.deepEqual(ids(), ['v1', 'v2']);
  assert.deepEqual(S.p.clips.map(x => x.id), ['a', 'b']);
});

test('removeClip keeps a track that still has clips and a track created empty', () => {
  load([v('v1'), v('v2')], [c('a', 'v1', 0, 2), c('b', 'v1', 2, 2)]);
  M.removeClip('a');
  assert.deepEqual(ids(), ['v1', 'v2']);
});

test('removeClips deletes several clips in one undo step and ripples per track', () => {
  load([v('v1'), v('v2')], [c('a', 'v1', 0, 2), c('b', 'v1', 2, 2), c('x', 'v1', 6, 1), c('m', 'v2', 0, 3)]);
  S.sel = 'a'; S.selIds = ['a', 'b'];
  M.removeClips(['a', 'b'], true);
  assert.deepEqual(S.p.clips.map(x => [x.id, x.start]), [['x', 2], ['m', 0]]);
  assert.equal(S.undo.length, 1);
  assert.equal(S.sel, null);
  assert.deepEqual(M.selectedIds(), []);
  M.undo();
  assert.deepEqual(S.p.clips.map(x => x.id).sort(), ['a', 'b', 'm', 'x']);
});

test('removeClips of every clip of a track removes that track with the delete', () => {
  load([v('v1'), v('v2')], [c('a', 'v1', 0, 2), c('b', 'v1', 2, 2), c('m', 'v2', 0, 3)]);
  M.removeClips(['a', 'b']);
  assert.deepEqual(ids(), ['v2']);
  M.undo();
  assert.deepEqual(ids(), ['v1', 'v2']);
});

test('cutRange that empties a track removes it in the same step', () => {
  load([v('v1'), v('v2')], [c('a', 'v1', 0, 2), c('m', 'v2', 0, 6)]);
  M.cutRange(0, 2);
  assert.deepEqual(ids(), ['v2']);
  assert.equal(S.undo.length, 1);
  M.undo();
  assert.deepEqual(ids(), ['v1', 'v2']);
});

test('clearTimeline keeps the tracks (the project is never left without any)', () => {
  load([v('v1'), v('v2')], [c('a', 'v1', 0, 2), c('m', 'v2', 0, 6)]);
  assert.equal(M.clearTimeline(), true);
  assert.deepEqual(ids(), ['v1', 'v2']);
});

test('select keeps selIds in step; selectedIds survives a direct write to S.sel', () => {
  load([v('v1')], [c('a', 'v1', 0, 2), c('b', 'v1', 2, 2)]);
  M.setSelection(['a', 'b'], 'b');
  assert.deepEqual(M.selectedIds(), ['a', 'b']);
  M.select('a');
  assert.deepEqual(M.selectedIds(), ['a']);
  M.setSelection(['a', 'b'], 'b');
  S.sel = 'a';                               // legacy code assigns S.sel directly: the stale set must not leak
  assert.deepEqual(M.selectedIds(), ['a']);
  M.select(null);
  assert.deepEqual(M.selectedIds(), []);
});
