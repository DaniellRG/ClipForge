// Pure range-bar math. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  MIN_CLIP, clampTime, xToTime, timeToFrac, dragHandle, nearestHandle, stepTime,
  segmentAt, validateRange, defaultSelection, nextSelection, rulerTicks,
} from '../../app/static/js/rangebar.js';

test('xToTime maps a pixel offset onto the duration and clamps outside the bar', () => {
  assert.equal(xToTime(0, 200, 100), 0);
  assert.equal(xToTime(100, 200, 100), 50);
  assert.equal(xToTime(-30, 200, 100), 0);
  assert.equal(xToTime(900, 200, 100), 100);
  assert.equal(xToTime(10, 0, 100), 0);
});

test('timeToFrac is the inverse of xToTime and stays in 0..1', () => {
  assert.equal(timeToFrac(25, 100), 0.25);
  assert.equal(timeToFrac(-5, 100), 0);
  assert.equal(timeToFrac(500, 100), 1);
  assert.equal(timeToFrac(5, 0), 0);
});

test('clampTime keeps a time inside 0..duration', () => {
  assert.equal(clampTime(-1, 10), 0);
  assert.equal(clampTime(11, 10), 10);
  assert.equal(clampTime(4.5, 10), 4.5);
  assert.equal(clampTime(Number.NaN, 10), 0);
});

test('dragHandle moves one end and keeps the minimum length', () => {
  assert.deepEqual(dragHandle('start', 5, { start: 0, end: 30 }, 60), { start: 5, end: 30 });
  assert.deepEqual(dragHandle('end', 20, { start: 0, end: 30 }, 60), { start: 0, end: 20 });
  assert.deepEqual(dragHandle('start', 29.9, { start: 0, end: 30 }, 60), { start: 30 - MIN_CLIP, end: 30 });
  assert.deepEqual(dragHandle('end', 0.1, { start: 0, end: 30 }, 60), { start: 0, end: MIN_CLIP });
});

test('dragHandle never leaves the video bounds', () => {
  assert.deepEqual(dragHandle('start', -4, { start: 2, end: 8 }, 60), { start: 0, end: 8 });
  assert.deepEqual(dragHandle('end', 99, { start: 2, end: 8 }, 60), { start: 2, end: 60 });
});

test('nearestHandle picks the closer end and the outer one beyond the range', () => {
  const sel = { start: 10, end: 30 };
  assert.equal(nearestHandle(12, sel), 'start');
  assert.equal(nearestHandle(28, sel), 'end');
  assert.equal(nearestHandle(2, sel), 'start');
  assert.equal(nearestHandle(50, sel), 'end');
  assert.equal(nearestHandle(20, sel), 'start');
});

test('stepTime moves 1 s, or 0.1 s with shift, and rounds away float noise', () => {
  assert.equal(stepTime(5, 1, false, 60), 6);
  assert.equal(stepTime(5, -1, false, 60), 4);
  assert.equal(stepTime(5.3, 1, true, 60), 5.4);
  assert.equal(stepTime(0.2, -1, true, 60), 0.1);
  assert.equal(stepTime(0.5, -1, false, 60), 0);
  assert.equal(stepTime(59.5, 1, false, 60), 60);
});

test('segmentAt returns the added range under a time, or -1', () => {
  const ranges = [{ start: 0, end: 5 }, { start: 10, end: 20 }];
  assert.equal(segmentAt(2, ranges), 0);
  assert.equal(segmentAt(15, ranges), 1);
  assert.equal(segmentAt(7, ranges), -1);
  assert.equal(segmentAt(20, ranges), 1);
  assert.equal(segmentAt(3, []), -1);
});

test('validateRange accepts a good range and names each failure', () => {
  assert.equal(validateRange({ start: 1, end: 5 }, 60), null);
  assert.equal(validateRange({ start: 5, end: 5 }, 60), 'order');
  assert.equal(validateRange({ start: 6, end: 5 }, 60), 'order');
  assert.equal(validateRange({ start: 1, end: 1.4 }, 60), 'short');
  assert.equal(validateRange({ start: 1, end: 1.5 }, 60), null);
  assert.equal(validateRange({ start: -1, end: 5 }, 60), 'bounds');
  assert.equal(validateRange({ start: 50, end: 61 }, 60), 'bounds');
  assert.equal(validateRange({ start: Number.NaN, end: 5 }, 60), 'order');
});

test('defaultSelection is 0 to min(30 s, duration)', () => {
  assert.deepEqual(defaultSelection(120), { start: 0, end: 30 });
  assert.deepEqual(defaultSelection(12), { start: 0, end: 12 });
});

test('nextSelection starts right after the added clip and keeps its length', () => {
  assert.deepEqual(nextSelection({ start: 0, end: 10 }, 60), { start: 10, end: 20 });
  assert.deepEqual(nextSelection({ start: 40, end: 58 }, 60), { start: 58, end: 60 });
});

test('nextSelection falls back to the tail when no room is left after the clip', () => {
  assert.deepEqual(nextSelection({ start: 50, end: 60 }, 60), { start: 50, end: 60 });
  assert.deepEqual(nextSelection({ start: 0, end: 60 }, 60), { start: 0, end: 60 });
});

test('rulerTicks picks a round step with at most six intervals and never passes the end', () => {
  assert.deepEqual(rulerTicks(3), [0, 1, 2, 3]);
  assert.deepEqual(rulerTicks(137), [0, 30, 60, 90, 120]);
  assert.deepEqual(rulerTicks(3600), [0, 600, 1200, 1800, 2400, 3000, 3600]);
  assert.ok(rulerTicks(4 * 3600).length <= 7);
  assert.deepEqual(rulerTicks(0), [0]);
});
