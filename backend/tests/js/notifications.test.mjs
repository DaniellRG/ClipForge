import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_NOTIFS, addNotif, unreadCount, markAllRead, clearAll, relativeTime, shouldPlaySound,
  isTrivialJob, jobNotif, diffJobs, JOB_LABEL, updateNotif, versionChange,
} from '../../app/static/js/notifications.js';

const n = (key, extra = {}) => ({ key, title: 't' + key, kind: 'ok', ...extra });

test('addNotif puts the newest first and stamps id, time and unread', () => {
  const l = addNotif(addNotif([], n('a'), 1000), n('b'), 2000);
  assert.deepEqual(l.map(x => x.key), ['b', 'a']);
  assert.equal(l[0].ts, 2000);
  assert.equal(l[0].read, false);
  assert.ok(l[0].id);
});

test('addNotif ignores a repeated key (no double notifications)', () => {
  const l1 = addNotif([], n('job:1'), 1);
  const l2 = addNotif(l1, n('job:1'), 2);
  assert.equal(l2.length, 1);
  assert.equal(l2, l1);
});

test('addNotif keeps at most MAX_NOTIFS (50), dropping the oldest', () => {
  assert.equal(MAX_NOTIFS, 50);
  let l = [];
  for (let i = 0; i < 60; i++) l = addNotif(l, n('k' + i), i);
  assert.equal(l.length, 50);
  assert.equal(l[0].key, 'k59');
  assert.equal(l[49].key, 'k10');
});

test('unreadCount, markAllRead and clearAll', () => {
  let l = addNotif(addNotif([], n('a'), 1), n('b'), 2);
  assert.equal(unreadCount(l), 2);
  l = markAllRead(l);
  assert.equal(unreadCount(l), 0);
  assert.equal(l.length, 2);
  assert.deepEqual(clearAll(l), []);
});

test('relativeTime formats in Spanish', () => {
  const now = 10_000_000_000;
  assert.equal(relativeTime(now - 5_000, now), 'ahora');
  assert.equal(relativeTime(now - 60_000, now), 'hace 1 min');
  assert.equal(relativeTime(now - 2 * 60_000, now), 'hace 2 min');
  assert.equal(relativeTime(now - 3 * 3600_000, now), 'hace 3 h');
  assert.equal(relativeTime(now - 2 * 86400_000, now), 'hace 2 d');
  assert.equal(relativeTime(now + 5000, now), 'ahora');
});

test('shouldPlaySound respects the mute flag (default on)', () => {
  assert.equal(shouldPlaySound({}), true);
  assert.equal(shouldPlaySound({ notifSound: true }), true);
  assert.equal(shouldPlaySound({ notifSound: false }), false);
  assert.equal(shouldPlaySound(null), true);
});

test('isTrivialJob skips internal jobs only', () => {
  for (const t of ['preview', 'language', 'update', 'audio-range']) assert.equal(isTrivialJob(t), true, t);
  for (const t of ['export', 'transcribe', 'aiclips', 'aibatch', 'youtube']) assert.equal(isTrivialJob(t), false, t);
});

test('jobNotif maps done/failed to Spanish titles and actions', () => {
  const ok = jobNotif({ id: 'j1', type: 'export', status: 'done' });
  assert.equal(ok.key, 'job:j1');
  assert.equal(ok.kind, 'ok');
  assert.match(ok.title, /Exportación/);
  assert.equal(ok.action, 'downloads');
  const bad = jobNotif({ id: 'j2', type: 'transcribe', status: 'failed', error: 'boom' });
  assert.equal(bad.kind, 'err');
  assert.match(bad.title, /Transcripción/);
  assert.match(bad.text, /boom/);
  assert.equal(bad.action, 'jobs');
  assert.equal(JOB_LABEL.export, 'Exportación');
});

test('jobNotif returns null for trivial, cancelled and still-running jobs', () => {
  assert.equal(jobNotif({ id: '1', type: 'preview', status: 'done' }), null);
  assert.equal(jobNotif({ id: '2', type: 'export', status: 'cancelled' }), null);
  assert.equal(jobNotif({ id: '3', type: 'export', status: 'running' }), null);
});

test('diffJobs reports active to finished transitions once, and seeds silently', () => {
  const first = diffJobs(null, [{ id: 'a', type: 'export', status: 'running' }, { id: 'b', type: 'export', status: 'done' }]);
  assert.deepEqual(first.finished, []);
  const second = diffJobs(first.next, [{ id: 'a', type: 'export', status: 'done' }, { id: 'b', type: 'export', status: 'done' }]);
  assert.deepEqual(second.finished.map(j => j.id), ['a']);
  const third = diffJobs(second.next, [{ id: 'a', type: 'export', status: 'done' }]);
  assert.deepEqual(third.finished, []);
});

test('updateNotif is keyed per version; versionChange detects the first launch after an update', () => {
  const u = updateNotif({ available: true, version: '1.2.0', notes: 'x' });
  assert.equal(u.key, 'update:1.2.0');
  assert.equal(u.action, 'update-notes');
  assert.equal(updateNotif({ available: false }), null);
  assert.equal(versionChange(null, '1.0.0'), null);
  assert.equal(versionChange('1.0.0', '1.0.0'), null);
  const v = versionChange('1.0.0', '1.0.1');
  assert.equal(v.key, 'whatsnew:1.0.1');
  assert.match(v.title, /Novedades de la versión 1\.0\.1/);
});

test('every job type the backend starts has a Spanish name or is a silent internal job', async () => {
  const { readdirSync, readFileSync } = await import('node:fs');
  const dir = new URL('../../app/', import.meta.url);
  const types = new Set();
  for (const f of readdirSync(dir).filter(f => f.endsWith('.py'))) {
    for (const m of readFileSync(new URL(f, dir), 'utf8').matchAll(/start_job\("([a-z-]+)"/g)) types.add(m[1]);
  }
  assert.ok(types.has('track') && types.has('listen'), [...types].join(','));
  const unnamed = [...types].filter(t => !JOB_LABEL[t] && !isTrivialJob(t));
  assert.deepEqual(unnamed, []);
  assert.equal(JOB_LABEL.track, 'Seguir a un sujeto');
  assert.equal(JOB_LABEL.listen, 'Escuchar el clip');
});
