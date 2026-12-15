// Pure clip-animation math: every preset, the half-clip clamp, and the combination with keyframes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { IN_TYPES, LOOP_TYPES, entranceState, animOffsets, animDur, motionAt, hasMotion, hasAnim, setAnimSlot, splitAnim } from '../../app/static/js/clipanim.js';

const vectors = JSON.parse(readFileSync(new URL('../snapshots/keyframe_vectors.json', import.meta.url), 'utf8'));
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test('shared motion vectors', () => {
  for (const v of vectors.motion) {
    const m = motionAt(v.clip, v.rel);
    for (const k of Object.keys(v.expect)) near(m[k], v.expect[k]);
  }
});

test('every entrance preset starts away from the rest state and ends at the identity', () => {
  for (const type of IN_TYPES.filter(t => t !== 'none')) {
    const end = entranceState(type, 1), start = entranceState(type, 0);
    assert.deepEqual(end, { dx: 0, dy: 0, scale: 1, rot: 0, opacity: 1 }, type);
    assert.notDeepEqual(start, end, type);
  }
  assert.deepEqual(entranceState('none', 0), { dx: 0, dy: 0, scale: 1, rot: 0, opacity: 1 });
});

test('the preset directions: slide from the left starts left of the rest position, from above starts above', () => {
  assert.ok(entranceState('left', 0).dx < 0);
  assert.ok(entranceState('right', 0).dx > 0);
  assert.ok(entranceState('up', 0).dy < 0);
  assert.ok(entranceState('down', 0).dy > 0);
  assert.ok(entranceState('zoomin', 0).scale < 1);
  assert.ok(entranceState('zoomout', 0).scale > 1);
  assert.ok(entranceState('pop', .5).scale > 1);
});

test('the exit mirrors the entrance: it plays the same motion backwards towards the clip end', () => {
  const dur = 4;
  for (const type of IN_TYPES.filter(t => t !== 'none')) {
    const a = animOffsets({ in: { type, dur: 1 } }, .3, dur), b = animOffsets({ out: { type, dur: 1 } }, dur - .3, dur);
    for (const k of Object.keys(a)) near(a[k], b[k]);
  }
});

test('entrance and exit never exceed half of the clip each', () => {
  near(animDur(3, 1), .5);
  near(animDur(.5, 10), .5);
  near(animDur(99, 100), 3);
  near(animDur(0, 10), .1);
  near(animDur('x', 10), .5);
  // a 1 s clip with a 3 s entrance and exit: they meet in the middle and never overlap
  const anim = { in: { type: 'fade', dur: 3 }, out: { type: 'fade', dur: 3 } };
  near(animOffsets(anim, .25, 1).opacity, animOffsets({ in: { type: 'fade', dur: .5 } }, .25, 1).opacity);
  near(animOffsets(anim, .5, 1).opacity, 1);
  near(animOffsets(anim, 0, 1).opacity, 0);
  near(animOffsets(anim, 1, 1).opacity, 0);
});

test('loops are periodic in the speed and stay bounded', () => {
  for (const type of LOOP_TYPES.filter(t => t !== 'none')) {
    const a = animOffsets({ loop: { type, speed: 2 } }, .1, 10), b = animOffsets({ loop: { type, speed: 2 } }, .6, 10);
    for (const k of Object.keys(a)) near(a[k], b[k], 1e-9);
    for (let t = 0; t < 3; t += .07) {
      const o = animOffsets({ loop: { type } }, t, 10);
      assert.ok(Math.abs(o.dx) <= .02 && Math.abs(o.dy) <= .02 && Math.abs(o.rot) <= 5 + 1e-9 && o.scale > .9 && o.scale < 1.1, type);
    }
  }
  assert.deepEqual(animOffsets({ loop: { type: 'none' } }, 1, 5), { dx: 0, dy: 0, scale: 1, rot: 0, opacity: 1 });
});

test('invalid anim data is ignored', () => {
  const rest = { dx: 0, dy: 0, scale: 1, rot: 0, opacity: 1 };
  for (const anim of [null, undefined, 'x', 5, { in: 'fade' }, { in: { type: 'nope', dur: 1 } }, { loop: { type: 'pulse', speed: NaN } && null }])
    assert.deepEqual(animOffsets(anim, .2, 4), rest);
  assert.ok(Number.isFinite(animOffsets({ loop: { type: 'pulse', speed: NaN } }, .2, 4).scale));
});

test('motionAt without keys or animation returns the static values', () => {
  const m = motionAt({ dur: 3, x: .3, y: .6, scale: 1.2, rot: 15, opacity: .7 }, 1);
  assert.deepEqual(m, { x: .3, y: .6, scale: 1.2, rot: 15, opacity: .7 });
});

test('hasAnim / hasMotion / setAnimSlot / splitAnim', () => {
  assert.equal(hasAnim({ anim: { in: { type: 'none' } } }), false);
  assert.equal(hasAnim({ anim: { in: { type: 'fade', dur: 1 } } }), true);
  assert.equal(hasMotion({ kf: { x: [[0, .5]] } }), true);
  assert.equal(hasMotion({ x: .5 }), false);
  assert.deepEqual(setAnimSlot(null, 'in', { type: 'pop', dur: .5 }), { in: { type: 'pop', dur: .5 } });
  assert.equal(setAnimSlot({ in: { type: 'pop', dur: .5 } }, 'in', { type: 'none' }), null);
  const [l, r] = splitAnim({ in: { type: 'fade', dur: 1 }, out: { type: 'fade', dur: 1 }, loop: { type: 'pulse', speed: 1 } });
  assert.deepEqual(Object.keys(l).sort(), ['in', 'loop']);
  assert.deepEqual(Object.keys(r).sort(), ['loop', 'out']);
});

import { baseValue, setMotionProp, visualState } from '../../app/static/js/clipanim.js';
import { valueAt } from '../../app/static/js/keyframes.js';

test('setMotionProp edits the static field without keys, and the key under the playhead (or a new one) with keys', () => {
  const c = { dur: 4, x: .5, y: .5, scale: 1, kf: null };
  setMotionProp(c, 'scale', 2, 1);
  assert.equal(c.scale, 2);
  assert.equal(c.kf, null);
  c.kf = { scale: [[0, 1, 'linear']] };
  setMotionProp(c, 'scale', 3, .01);                         // on the key: updated in place
  assert.deepEqual(c.kf.scale, [[0, 3, 'linear']]);
  setMotionProp(c, 'scale', 1.5, 2);                         // elsewhere: a second key is added
  assert.deepEqual(c.kf.scale, [[0, 3, 'linear'], [2, 1.5, 'linear']]);
  assert.equal(c.scale, 2);                                  // the static field is left alone once keyed
});

test('baseValue ignores the animation; visualState returns the static fields when the clip has no motion', () => {
  const c = { dur: 4, x: .3, y: .4, scale: 1, rot: 0, opacity: 1, anim: { loop: { type: 'float', speed: 1 } }, kf: { x: [[0, .2, 'linear'], [2, .6, 'linear']] } };
  near(baseValue(c, 'x', 1), .4);
  near(baseValue(c, 'y', 1), .4);
  assert.deepEqual(visualState({ x: .1, y: .9, scale: 0, rot: 7, opacity: .5 }, 1), { x: .1, y: .9, scale: 1, rot: 7, opacity: .5 });
  assert.ok(visualState(c, .25).y > .4);
  near(valueAt(c.kf.x, 1), .4);
});
