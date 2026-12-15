import test from 'node:test';
import assert from 'node:assert/strict';
import { clipBeatTimes, beatSnapTargets, thinMarks, setBeats, beatsFor, clearBeats } from '../../app/static/js/beats.js';

const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} !~ ${b}`);

test('beats inside the clip range are mapped to timeline time', () => {
  const clip = { start: 10, in: 2, dur: 4, speed: 1 };
  const t = clipBeatTimes([0.5, 1.9, 2, 3, 4.5, 6, 6.1], clip);
  assert.equal(t.length, 4); [10, 11, 12.5, 14].forEach((v, i) => close(t[i], v));
});
test('speed compresses or stretches the marks and widens the source range', () => {
  const fast = { start: 0, in: 0, dur: 2, speed: 2 };           // plays source 0..4 in 2 s
  const t = clipBeatTimes([0, 1, 2, 3, 4, 5], fast);
  assert.equal(t.length, 5); [0, .5, 1, 1.5, 2].forEach((v, i) => close(t[i], v));
  const slow = { start: 1, in: 1, dur: 4, speed: 0.5 };         // plays source 1..3 in 4 s
  const s = clipBeatTimes([0.5, 1, 2, 3, 3.5], slow);
  assert.equal(s.length, 3); [1, 3, 5].forEach((v, i) => close(s[i], v));
});
test('bad input gives no marks and never throws', () => {
  assert.deepEqual(clipBeatTimes(null, { start: 0, in: 0, dur: 1 }), []);
  assert.deepEqual(clipBeatTimes([1, 'x', NaN, null], { start: 0, in: 0, dur: 5 }).length, 1);
  assert.deepEqual(clipBeatTimes([1], null), []);
  assert.equal(clipBeatTimes([1], { start: 0, in: 0, dur: 3, speed: 'fast' }).length, 1);
});
test('only clips with the Ritmo toggle on (and loaded beats) add snap points, never the dragged clip', () => {
  clearBeats();
  setBeats(1, { bpm: 120, beats: [0, 0.5, 1] });
  const clips = [{ id: 'a', asset: 1, start: 4, in: 0, dur: 1, speed: 1, beats: true }, { id: 'b', asset: 1, start: 20, in: 0, dur: 1, speed: 1 },
    { id: 'c', asset: 2, start: 30, in: 0, dur: 1, speed: 1, beats: true }, { id: 'd', asset: 1, start: 50, in: 0, dur: 1, speed: 1, beats: 'yes' }];
  assert.deepEqual(beatSnapTargets(clips, 'zzz').map(x => +x.toFixed(3)), [4, 4.5, 5]);
  assert.deepEqual(beatSnapTargets(clips, 'a'), []);
  assert.ok(beatsFor(1) && !beatsFor(2));
});
test('thinMarks keeps a minimum gap', () => {
  assert.deepEqual(thinMarks([0, 0.1, 0.2, 0.6, 0.7, 1.3], 0.5), [0, 0.6, 1.3]);
});
