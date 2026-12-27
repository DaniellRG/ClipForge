// Edge auto-scroll speed shared by the playhead drag and clip drags. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { edgeScrollSpeed } from '../../app/static/js/autoscroll.js';

test('no scroll while the pointer is away from both edges', () => {
  assert.equal(edgeScrollSpeed(500, 100, 1000), 0);
});

test('near the right edge it scrolls right, faster the closer it gets, capped', () => {
  const a = edgeScrollSpeed(960, 100, 1000), b = edgeScrollSpeed(990, 100, 1000);
  assert.ok(a > 0 && b > a);
  assert.equal(edgeScrollSpeed(5000, 100, 1000), 45);
});

test('near the left edge it scrolls left, capped', () => {
  assert.ok(edgeScrollSpeed(130, 100, 1000) < 0);
  assert.equal(edgeScrollSpeed(-5000, 100, 1000), -45);
});
