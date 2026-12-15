import test from 'node:test';
import assert from 'node:assert/strict';
import { formatClock, parseClock } from '../../app/static/js/timefmt.js';

test('formatClock matches the player clock', () => {
  assert.equal(formatClock(0), '0:00');
  assert.equal(formatClock(26 * 60 + 52.9), '26:52');
  assert.equal(formatClock(2 * 3600 + 25 * 60 + 45.4), '2:25:45');
  assert.equal(formatClock(3600), '1:00:00');
  assert.equal(formatClock(3599.99), '59:59');
  assert.equal(formatClock(13 * 3600 + 5 * 60 + 19), '13:05:19');
  assert.equal(formatClock(5909.07), '1:38:29');
  assert.equal(formatClock(-4), '0:00');
  assert.equal(formatClock(null), '0:00');
});

test('parseClock accepts clock and plain seconds', () => {
  assert.equal(parseClock('27:22'), 27 * 60 + 22);
  assert.equal(parseClock('1:38:29'), 5909);
  assert.equal(parseClock('1:38:29.5'), 5909.5);
  assert.equal(parseClock('95'), 95);
  assert.equal(parseClock('95.5'), 95.5);
  assert.equal(parseClock('95,5'), 95.5);
  assert.equal(parseClock('  0:03  '), 3);
  assert.equal(parseClock('0:03,25'), 3.25);
  assert.equal(parseClock('0'), 0);
});

test('parseClock rejects invalid input', () => {
  for (const bad of ['', '   ', 'abc', '1:75', '-3', '1::2', '1:2:3:4', '1:', ':30', '1.5:20', '1:38:29.5.1', null, undefined]) {
    assert.equal(parseClock(bad), null, JSON.stringify(bad));
  }
});

test('parseClock round trips formatClock for whole seconds', () => {
  for (const t of [0, 59, 60, 1612, 5909, 8745]) assert.equal(parseClock(formatClock(t)), t);
});
