// Pure multi-selection logic. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { marqueeHits, toggleId, selectableIds, clampGroupDelta } from '../../app/static/js/selection.js';

const lanes = [{ id: 'v1', top: 0, height: 100 }, { id: 'a1', top: 100, height: 40 }];
const clips = [
  { id: 'a', track: 'v1', start: 0, dur: 2 }, { id: 'b', track: 'v1', start: 2, dur: 2 },
  { id: 'c', track: 'v1', start: 4, dur: 2 }, { id: 'm', track: 'a1', start: 1, dur: 4 },
];

test('marqueeHits selects the clips a time x lane box touches', () => {
  assert.deepEqual(marqueeHits({ t0: 1, t1: 5, y0: 10, y1: 50 }, clips, lanes).sort(), ['a', 'b', 'c']);
  assert.deepEqual(marqueeHits({ t0: 1, t1: 5, y0: 10, y1: 120 }, clips, lanes).sort(), ['a', 'b', 'c', 'm']);
});

test('marqueeHits accepts a box dragged right-to-left and bottom-to-top', () => {
  assert.deepEqual(marqueeHits({ t0: 3, t1: 2.5, y0: 50, y1: 10 }, clips, lanes), ['b']);
});

test('marqueeHits ignores clips that only share an edge, and empty boxes', () => {
  assert.deepEqual(marqueeHits({ t0: 2, t1: 4, y0: 10, y1: 50 }, clips, lanes), ['b']);
  assert.deepEqual(marqueeHits({ t0: 3, t1: 3, y0: 10, y1: 50 }, clips, lanes), []);
  assert.deepEqual(marqueeHits({ t0: 0, t1: 9, y0: 200, y1: 300 }, clips, lanes), []);
});

test('marqueeHits skips clips whose lane is not listed (locked lanes are left out by the caller)', () => {
  assert.deepEqual(marqueeHits({ t0: 0, t1: 9, y0: 0, y1: 140 }, clips, [lanes[1]]), ['m']);
});

test('toggleId adds a clip and makes it primary, removes it and falls back to the last remaining', () => {
  assert.deepEqual(toggleId(['a'], 'a', 'b'), { ids: ['a', 'b'], primary: 'b' });
  assert.deepEqual(toggleId(['a', 'b'], 'b', 'b'), { ids: ['a'], primary: 'a' });
  assert.deepEqual(toggleId(['a', 'b'], 'b', 'a'), { ids: ['b'], primary: 'b' });
  assert.deepEqual(toggleId(['a'], 'a', 'a'), { ids: [], primary: null });
  assert.deepEqual(toggleId([], null, 'c'), { ids: ['c'], primary: 'c' });
});

test('selectableIds lists every clip on unlocked tracks', () => {
  const tracks = [{ id: 'v1' }, { id: 'a1', locked: true }];
  assert.deepEqual(selectableIds(clips, tracks), ['a', 'b', 'c']);
});

test('clampGroupDelta stops the earliest clip at 0 and leaves other deltas alone', () => {
  assert.equal(clampGroupDelta([2, 5], -3), -2);
  assert.equal(clampGroupDelta([2, 5], -1), -1);
  assert.equal(clampGroupDelta([2, 5], 4), 4);
  assert.equal(clampGroupDelta([], -1), -1);
});
