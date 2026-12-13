// Minimum distance between scene cuts (S33).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spaceCuts } from '../../app/static/js/scenes.js';

test('cuts closer than the minimum to the previous kept cut are dropped', () => {
  assert.deepEqual(spaceCuts([1, 1.4, 2.2, 5, 5.5, 9], 1), [1, 2.2, 5, 9]);
});

test('input order does not matter and duplicates collapse', () => {
  assert.deepEqual(spaceCuts([5, 1, 5, 3], 1), [1, 3, 5]);
});

test('a cut closer than the minimum to the start of the media is dropped', () => {
  assert.deepEqual(spaceCuts([0.4, 2], 1), [2]);
});

test('zero distance keeps every distinct cut', () => {
  assert.deepEqual(spaceCuts([0.2, 0.3, 0.3], 0), [0.2, 0.3]);
});
