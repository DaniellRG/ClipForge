// Pure helper tests for Vincular metadata validation and timezone scheduling. Run: node --test backend/tests/js/vincular.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  utf8ByteLength,
  validatePublishDraft,
  formatJobDue,
  zonedLocalToIso,
} from '../../app/static/js/vincular_logic.js';

test('utf8ByteLength counts multibyte characters accurately', () => {
  assert.equal(utf8ByteLength('hello'), 5);
  assert.equal(utf8ByteLength('☃'.repeat(2000)), 6000);
});

test('validatePublishDraft enforces YouTube title, byte limit, and angle brackets', () => {
  const yt = ['youtube:yt-1'];
  assert.ok(validatePublishDraft({ title: 'Bad <title>', description: '', destinations: yt }).length > 0);
  assert.ok(validatePublishDraft({ title: 'Ok', description: 'a > b', destinations: yt }).length > 0);
  assert.ok(validatePublishDraft({ title: 'Ok', description: '☃'.repeat(2000), destinations: yt }).length > 0);
  assert.ok(validatePublishDraft({ title: 'Line1\nLine2', description: '', destinations: yt }).length > 0);
  assert.deepEqual(validatePublishDraft({ title: 'Valid', description: 'Line 1\nLine 2', destinations: yt }), []);
});

test('validatePublishDraft allows angle brackets for Facebook-only destinations', () => {
  assert.deepEqual(
    validatePublishDraft({ title: 'Info <1>', description: 'Line 1\nLine 2', destinations: ['facebook:fb-1'] }),
    [],
  );
});

test('zonedLocalToIso converts a wall-clock time in an explicit IANA timezone to UTC ISO', () => {
  // 2035-07-01 10:00 in America/New_York (EDT, UTC-4) is 2035-07-01T14:00:00.000Z.
  const iso = zonedLocalToIso('2035-07-01T10:00', 'America/New_York');
  assert.equal(iso, '2035-07-01T14:00:00.000Z');
  // 2035-01-15 10:00 in America/New_York (EST, UTC-5) is 2035-01-15T15:00:00.000Z.
  assert.equal(zonedLocalToIso('2035-01-15T10:00', 'America/New_York'), '2035-01-15T15:00:00.000Z');
  assert.equal(zonedLocalToIso('invalid', 'UTC'), null);
});

test('formatJobDue renders in the job saved timezone when available', () => {
  const due = Date.parse('2035-07-01T14:00:00Z') / 1000;
  const text = formatJobDue({ due, time_zone: 'America/New_York' });
  assert.match(text, /America\/New_York/);
  assert.match(text, /10:00/);
});
