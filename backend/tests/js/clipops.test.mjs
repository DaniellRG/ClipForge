// Pure clip math behind the timeline context menu: no DOM, no store.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { insideClip, sourceTimeAt, trimLeft, trimRight, joinBlocker, canJoin, join, pasteClip, freezePlan, detachAudioClip, volumeAt } from '../../app/static/js/clipops.js';

const vid = (o = {}) => ({ id: 'a', type: 'video', track: 'v1', asset: 7, start: 10, dur: 6, in: 3, speed: 1, vol: 1, fadeIn: .5, fadeOut: .5, fit: 'fill', ...o });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

test('insideClip is strict at both edges', () => {
  const c = vid();
  assert.equal(insideClip(c, 12), true);
  assert.equal(insideClip(c, 10), false);
  assert.equal(insideClip(c, 16), false);
  assert.equal(insideClip(c, 10.02), false);
  assert.equal(insideClip(c, 20), false);
});

test('sourceTimeAt maps the timeline to the media with speed', () => {
  near(sourceTimeAt(vid({ speed: 2 }), 12), 3 + 2 * 2);
});

test('trimLeft moves the start and the in-point together', () => {
  const p = trimLeft(vid(), 12);
  assert.deepEqual([p.start, p.dur, p.in, p.fadeIn], [12, 4, 5, 0]);
});

test('trimLeft keeps the in-point consistent with speed', () => {
  const p = trimLeft(vid({ speed: 2, dur: 5 }), 12);
  near(p.in, 3 + 2 * 2); near(p.dur, 3);
});

test('trimLeft cuts the volume keys and keeps the value at the cut', () => {
  const p = trimLeft(vid({ volKeys: [[0, 0], [4, 1], [6, 0]] }), 12);   // cut after 2 s: value 0.5
  assert.deepEqual(p.volKeys, [[0, 0.5], [2, 1], [4, 0]]);
  near(volumeAt(p.volKeys, 0, 1), 0.5);
});

test('trimLeft on a clip without media leaves in untouched', () => {
  const p = trimLeft({ id: 't', type: 'text', start: 0, dur: 4 }, 1);
  assert.equal('in' in p, false);
  assert.deepEqual([p.start, p.dur], [1, 3]);
});

test('trimRight shortens the clip and keeps in and start', () => {
  const p = trimRight(vid(), 12);
  assert.deepEqual([p.dur, p.fadeOut], [2, 0]);
  assert.equal('start' in p, false); assert.equal('in' in p, false);
});

test('trimRight cuts the volume keys with an interpolated end key', () => {
  const p = trimRight(vid({ volKeys: [[0, 0], [4, 1], [6, 0]] }), 12);   // 2 s: value 0.5
  assert.deepEqual(p.volKeys, [[0, 0], [2, 0.5]]);
});

test('trims refuse when the playhead is not strictly inside the clip', () => {
  for (const t of [10, 16, 9, 17, 10.02]) {
    assert.equal(trimLeft(vid(), t), null); assert.equal(trimRight(vid(), t), null);
  }
});

test('trims refuse subtitles', () => {
  const cap = { id: 'c', type: 'caption', start: 0, dur: 4, caption: { words: [] } };
  assert.equal(trimLeft(cap, 2), null); assert.equal(trimRight(cap, 2), null);
});

const next = (o = {}) => vid({ id: 'b', start: 16, in: 9, fadeIn: 0, ...o });

test('canJoin accepts a continuation of the same media', () => {
  assert.equal(canJoin(vid(), next(), 30), true);
  assert.equal(joinBlocker(vid(), next({ start: 16.02 }), 30), null);     // gap under one frame
  assert.equal(canJoin(vid({ speed: 2 }), next({ speed: 2, in: 15 }), 30), true);
});

test('canJoin refuses different media, speed, track or type', () => {
  assert.equal(canJoin(vid(), next({ asset: 8 }), 30), false);
  assert.equal(canJoin(vid(), next({ speed: 2 }), 30), false);
  assert.equal(canJoin(vid(), next({ track: 'v2' }), 30), false);
  assert.equal(canJoin(vid(), next({ type: 'audio' }), 30), false);
  assert.equal(canJoin({ ...vid(), type: 'text' }, { ...next(), type: 'text' }, 30), false);
});

test('canJoin refuses a gap, an overlap or a jump in the media', () => {
  assert.equal(canJoin(vid(), next({ start: 17 }), 30), false);
  assert.equal(canJoin(vid(), next({ start: 15 }), 30), false);
  assert.equal(canJoin(vid(), next({ in: 12 }), 30), false);
  assert.equal(canJoin(vid(), null, 30), false);
});

test('canJoin refuses different look or sound settings, and a transition', () => {
  assert.equal(canJoin(vid(), next({ fit: 'fit' }), 30), false);
  assert.equal(canJoin(vid(), next({ vol: .5 }), 30), false);
  assert.equal(canJoin(vid(), next({ transIn: { kind: 'fade', dur: .5 } }), 30), false);
  assert.match(joinBlocker(vid(), next({ asset: 8 }), 30), /mismo medio/);
});

test('join produces the merged clip patch', () => {
  const p = join(vid(), next({ fadeOut: 1 }));
  assert.deepEqual([p.dur, p.fadeOut], [12, 1]);
  assert.equal('volKeys' in p, false);
});

test('join of two halves of a split with volume keys merges them back', () => {
  const a = vid({ volKeys: [[0, 0], [6, .5]] }), b = next({ volKeys: [[0, .5], [6, 1]] });
  assert.deepEqual(join(a, b).volKeys, [[0, 0], [6, .5], [12, 1]]);
});

test('join builds flat keys for the half without any', () => {
  const p = join(vid({ vol: .5, volKeys: [[0, .5], [6, 1]] }), next({ vol: 1 }));
  assert.deepEqual(p.volKeys, [[0, .5], [6, 1], [12, 1]]);
});

test('join refuses clips that cannot be joined', () => {
  assert.equal(join(vid(), next({ asset: 8 })), null);
});

test('pasteClip copies at the playhead on the target track with a new id', () => {
  const src = vid({ transIn: { kind: 'fade', dur: .5 }, volKeys: [[0, 1]] });
  const c = pasteClip(src, { t: 40, trackId: 'v9', id: 'zz' });
  assert.deepEqual([c.id, c.start, c.track, c.dur, c.in, c.asset], ['zz', 40, 'v9', 6, 3, 7]);
  assert.equal('transIn' in c, false);
  assert.equal(src.id, 'a'); assert.equal(src.start, 10); assert.ok(src.transIn);
  c.volKeys[0][1] = 0; assert.equal(src.volKeys[0][1], 1);                 // deep copy
});

test('freezePlan inserts the still at the playhead and lists the clips to push', () => {
  const others = [{ id: 'x', start: 5, dur: 2 }, { id: 'y', start: 16, dur: 2 }, { id: 'z', start: 30, dur: 1 }];
  const plan = freezePlan(vid(), others, 12, 2);
  assert.deepEqual(plan, { t: 12, hold: 2, sourceT: 5, shiftIds: ['y', 'z'] });
});

test('freezePlan refuses outside the clip and ignores non-positive holds', () => {
  assert.equal(freezePlan(vid(), [], 10, 2), null);
  assert.equal(freezePlan(vid(), [], 12, 0), null);
});

test('detachAudioClip copies the range and speed to a new audio clip, muting the video', () => {
  const v = vid({ speed: 1.5, vol: .8, volKeys: [[0, .8]], fadeIn: .2, fadeOut: .3 });
  const { audio, videoPatch } = detachAudioClip(v, { trackId: 'a1', id: 'au' });
  assert.deepEqual([audio.id, audio.type, audio.track, audio.asset, audio.start, audio.dur, audio.in, audio.speed, audio.vol],
    ['au', 'audio', 'a1', 7, 10, 6, 3, 1.5, .8]);
  assert.deepEqual(audio.volKeys, [[0, .8]]);
  assert.deepEqual([audio.fadeIn, audio.fadeOut], [.2, .3]);
  assert.deepEqual(videoPatch, { mute: true });
  assert.equal('fit' in audio, false);
});

test('detachAudioClip only applies to video clips', () => {
  assert.equal(detachAudioClip({ type: 'audio' }, { trackId: 'a1', id: 'q' }), null);
});
