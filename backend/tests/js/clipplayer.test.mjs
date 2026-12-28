// Range player for AI clip previews: only the suggested stretch can be watched. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clampToRange, localTime, fmtRange } from '../../app/static/js/clipplayer.js';

test('seeking outside the clip snaps back inside it', () => {
  assert.equal(clampToRange(5, 40, 80), 40);
  assert.equal(clampToRange(120, 40, 80), 80);
  assert.equal(clampToRange(55, 40, 80), 55);
});

test('the time shown counts from the clip start, not the whole video', () => {
  assert.equal(localTime(45, 40, 80), 5);
  assert.equal(localTime(10, 40, 80), 0);
  assert.equal(localTime(300, 40, 80), 40);
  assert.equal(fmtRange(45, 40, 80), '0:05 / 0:40');
  assert.equal(fmtRange(100, 20, 100), '1:20 / 1:20');
});
