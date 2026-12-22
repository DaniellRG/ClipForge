// Dropping media on an occupied spot keeps the dropped time on another track (S1). Run: node --test backend/tests/js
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
const tr = (id, kind) => ({ id, kind, name: id });
const c = (id, track, start, dur, type = 'video') => ({ id, track, type, asset: 1, start, dur, in: 0 });
const video = { id: 7, kind: 'video', width: 1080, height: 1920, duration_ms: 6000 };
const audio = { id: 8, kind: 'audio', duration_ms: 4000 };
const dropped = () => S.p.clips[S.p.clips.length - 1];

test('a video dropped over the main video stays at the dropped time on a new track above it, in one undo step', () => {
  load([tr('v1', 'video'), tr('a1', 'audio')], [c('main', 'v1', 0, 130)]);
  M.dropAssetClip(video, { t: 2, trackId: 'v1' });
  const d = dropped(), idx = S.p.tracks.findIndex(t => t.id === d.track);
  assert.equal(d.start, 2);
  assert.notEqual(d.track, 'v1');
  assert.ok(idx < S.p.tracks.findIndex(t => t.id === 'v1'), 'new track sits above the main video');
  assert.equal(S.p.tracks[idx].kind, 'video');
  assert.equal(S.undo.length, 1);
  M.undo();
  assert.deepEqual(S.p.tracks.map(t => t.id), ['v1', 'a1']);
  assert.equal(S.p.clips.length, 1);
});

test('a free video track above is reused before creating another one', () => {
  load([tr('v2', 'video'), tr('v1', 'video')], [c('main', 'v1', 0, 130), c('late', 'v2', 50, 5)]);
  M.dropAssetClip(video, { t: 2, trackId: 'v1' });
  assert.equal(dropped().track, 'v2');
  assert.equal(dropped().start, 2);
  assert.equal(S.p.tracks.length, 2);
});

test('an audio dropped over occupied audio goes to a track below at the dropped time', () => {
  load([tr('v1', 'video'), tr('a1', 'audio')], [c('m', 'a1', 0, 60, 'audio')]);
  M.dropAssetClip(audio, { t: 3, trackId: 'a1' });
  const d = dropped();
  assert.equal(d.start, 3);
  assert.ok(S.p.tracks.findIndex(t => t.id === d.track) > S.p.tracks.findIndex(t => t.id === 'a1'));
});

test('a drop on a free spot stays on the same track (previous behaviour)', () => {
  load([tr('v1', 'video')], [c('main', 'v1', 0, 10)]);
  M.dropAssetClip(video, { t: 20, trackId: 'v1' });
  assert.equal(dropped().track, 'v1');
  assert.equal(dropped().start, 20);
});

test('an audio dropped on a video lane uses an audio track at the dropped time', () => {
  load([tr('v1', 'video'), tr('a1', 'audio')], [c('main', 'v1', 0, 130)]);
  M.dropAssetClip(audio, { t: 4, trackId: 'v1' });
  assert.equal(dropped().track, 'a1');
  assert.equal(dropped().start, 4);
});

test('addAssetClip without a drop still appends after the track content (previous behaviour)', () => {
  load([tr('v1', 'video')], [c('main', 'v1', 0, 10)]);
  M.addAssetClip(video, {});
  assert.equal(dropped().track, 'v1');
  assert.equal(dropped().start, 10);
});
