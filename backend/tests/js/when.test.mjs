// Friendly dates shown in the projects, versions and exports lists. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseUtc, ago, dayLabel } from '../../app/static/js/when.js';

const now = new Date(2026, 11, 28, 18, 0, 0);          // local time
const db = d => d.toISOString().slice(0, 19).replace('T', ' ');   // how SQLite stores it (UTC)
const before = ms => db(new Date(now - ms));
const MIN = 60000, H = 60 * MIN;

test('database timestamps are read as UTC', () => {
  assert.equal(parseUtc('2026-12-28 17:40:17').toISOString(), '2026-12-28T17:40:17.000Z');
  assert.equal(parseUtc('basura'), null);
});

test('recent times read as minutes or hours ago', () => {
  assert.equal(ago(before(10 * 1000), now), 'hace un momento');
  assert.equal(ago(before(5 * MIN), now), 'hace 5 min');
  assert.equal(ago(before(3 * H), now), 'hace 3 h');
});

test('yesterday shows the time and older dates show the day', () => {
  assert.match(ago(before(24 * H), now), /^ayer, \d\d:\d\d/);
  assert.match(ago(before(10 * 24 * H), now), /2026/);
  assert.equal(ago('basura', now), 'basura');
});

test('day headings say Hoy, Ayer or the weekday', () => {
  assert.equal(dayLabel(before(MIN), now), 'Hoy');
  assert.equal(dayLabel(before(24 * H), now), 'Ayer');
  const older = dayLabel(before(3 * 24 * H), now);
  assert.match(older, /^[A-ZÁÉÍÓÚ]/);
  assert.match(older, /diciembre/);
});
