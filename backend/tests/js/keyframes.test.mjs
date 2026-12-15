// Pure keyframe math: easing, interpolation, editing helpers and slicing for split/trim.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ease, valueAt, findKey, setKey, removeKey, setEase, prevKey, nextKey, sliceKeys, sliceKf, scaleKfTime, hasKf } from '../../app/static/js/keyframes.js';

const vectors = JSON.parse(readFileSync(new URL('../snapshots/keyframe_vectors.json', import.meta.url), 'utf8'));
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test('shared easing vectors', () => { for (const v of vectors.ease) near(ease(v.kind, v.p), v.expect); });
test('shared valueAt vectors', () => { for (const v of vectors.valueAt) near(valueAt(v.keys, v.t, v.fallback), v.expect); });

test('setKey inserts sorted keys and updates one inside the tolerance without moving it', () => {
  let keys = setKey([], 2, .8, 'smooth');
  keys = setKey(keys, 0, .2);
  assert.deepEqual(keys, [[0, .2, 'linear'], [2, .8, 'smooth']]);
  keys = setKey(keys, 2.02, .5);                       // within TOL of the key at 2: update, keep its time and its ease
  assert.deepEqual(keys, [[0, .2, 'linear'], [2, .5, 'smooth']]);
  keys = setKey(keys, 2.02, .6, 'out');
  assert.deepEqual(keys[1], [2, .6, 'out']);
});

test('setKey does not mutate its input', () => {
  const keys = [[0, 1, 'linear']];
  setKey(keys, 1, 2); setKey(keys, 0, 5);
  assert.deepEqual(keys, [[0, 1, 'linear']]);
});

test('findKey and removeKey use the tolerance; setEase only touches the matching key', () => {
  const keys = [[0, 1, 'linear'], [1, 2, 'linear']];
  assert.equal(findKey(keys, 1.02), 1);
  assert.equal(findKey(keys, .5), -1);
  assert.deepEqual(removeKey(keys, .99), [[0, 1, 'linear']]);
  assert.deepEqual(removeKey(keys, .5), keys);
  assert.deepEqual(setEase(keys, 1, 'in'), [[0, 1, 'linear'], [1, 2, 'in']]);
});

test('prevKey and nextKey skip the key under the playhead', () => {
  const keys = [[0, 1, 'linear'], [1, 2, 'linear'], [3, 3, 'linear']];
  assert.deepEqual(prevKey(keys, 1), [0, 1, 'linear']);
  assert.deepEqual(nextKey(keys, 1), [3, 3, 'linear']);
  assert.equal(prevKey(keys, 0), null);
  assert.equal(nextKey(keys, 3.01), null);
  assert.deepEqual(nextKey(keys, .5), [1, 2, 'linear']);
});

test('sliceKeys keeps the value at both cut edges for a linear list', () => {
  const keys = [[0, 0, 'linear'], [2, 10, 'linear'], [4, 0, 'linear']];
  assert.deepEqual(sliceKeys(keys, 1, 3), [[0, 5, 'linear'], [1, 10, 'linear'], [2, 5, 'linear']]);
  assert.deepEqual(sliceKeys(keys, 0, 2), [[0, 0, 'linear'], [2, 10, 'linear']]);
  for (const [a, b] of [[1, 3], [0, 2], [2, 4], [.5, 3.5]]) {
    const out = sliceKeys(keys, a, b);
    for (let t = 0; t <= b - a; t += .25) near(valueAt(out, t, -1), valueAt(keys, a + t), 1e-9);
  }
});

test('sliceKeys past the last key holds the value and needs no end key', () => {
  const keys = [[0, 0, 'linear'], [2, 10, 'linear']];
  assert.deepEqual(sliceKeys(keys, 1, 6), [[0, 5, 'linear'], [1, 10, 'linear']]);
  assert.deepEqual(sliceKeys(keys, 3, 6), [[0, 10, 'linear']]);
  assert.deepEqual(sliceKeys([], 0, 1), []);
});

test('sliceKeys rebuilds a cut eased segment from linear pieces that follow the curve', () => {
  const keys = [[0, 0, 'in'], [2, 10, 'linear']];
  const out = sliceKeys(keys, 0, 1);
  assert.equal(out.length, 7);
  assert.ok(out.every(k => k[2] === 'linear'));
  for (let i = 0; i <= 6; i++) near(out[i][1], valueAt(keys, i / 6), 1e-9);
  near(valueAt(out, 1, -1), 2.5);
  for (let t = 0; t <= 1; t += .05) assert.ok(Math.abs(valueAt(out, t) - valueAt(keys, t)) < .1);
  // a segment that is kept whole keeps its ease
  const whole = sliceKeys([[0, 0, 'smooth'], [2, 10, 'out'], [4, 0, 'linear']], 0, 3);
  assert.equal(whole[0][2], 'smooth');
});

test('sliceKf slices every keyed property and returns null when nothing is keyed', () => {
  const kf = { x: [[0, .2, 'linear'], [2, .8, 'linear']], y: [], opacity: [[1, 1, 'linear'], [3, 0, 'linear']] };
  const out = sliceKf(kf, 1, 2);
  assert.deepEqual(Object.keys(out).sort(), ['opacity', 'x']);
  near(valueAt(out.x, 0, -1), .5);
  assert.equal(sliceKf({ x: [] }, 0, 1), null);
  assert.equal(sliceKf(null, 0, 1), null);
});

test('scaleKfTime stretches the key times; hasKf detects any keyed property', () => {
  assert.deepEqual(scaleKfTime({ x: [[1, .5, 'in']] }, 2), { x: [[2, .5, 'in']] });
  assert.equal(hasKf({ kf: { x: [[0, 1]] } }), true);
  assert.equal(hasKf({ kf: { x: [] } }), false);
  assert.equal(hasKf({}), false);
});
