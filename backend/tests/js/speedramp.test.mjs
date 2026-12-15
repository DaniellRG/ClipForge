// Speed ramps: presets, duration integral, time mapping, export segments, clamping, ramp-aware trim/split/cut, shared vectors.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  PRESETS, PRESET_IDS, PRESET_LABELS, RAMP_MIN, RAMP_MAX, cleanPoints, makeRamp, rampOf, timelineDuration, sourceTimeAt, speedAt,
  segments, sliceRamp, clipOffset, clipSpan, curvePath, addPoint, movePoint, removePoint,
} from '../../app/static/js/speedramp.js';
import { trimLeft, trimRight, sourceTimeAt as opsSourceTime, joinBlocker, detachAudioClip } from '../../app/static/js/clipops.js';

const vectors = JSON.parse(readFileSync(new URL('../snapshots/speed_ramp_vectors.json', import.meta.url), 'utf8'));
const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test('the presets are offered in the specified order with Spanish labels', () => {
  assert.deepEqual(PRESET_IDS, ['montage', 'hero', 'bullet', 'jump', 'flashIn', 'flashOut']);
  assert.deepEqual(PRESET_IDS.map(k => PRESET_LABELS[k]), ['Montaje', 'Héroe', 'Bala', 'Salto', 'Flash entrada', 'Flash salida']);
  assert.equal(PRESET_LABELS.custom, 'Personalizada');
  assert.equal(PRESET_LABELS.none, 'Ninguna');
});

test('every preset is a valid curve of 2 to 6 points inside the speed limits', () => {
  for (const id of PRESET_IDS) {
    const pts = PRESETS[id];
    assert.ok(pts.length >= 2 && pts.length <= 6, id);
    assert.equal(pts[0][0], 0); assert.equal(pts[pts.length - 1][0], 1);
    for (const [u, s] of pts) { assert.ok(u >= 0 && u <= 1); assert.ok(s >= RAMP_MIN && s <= RAMP_MAX); }
    assert.deepEqual(cleanPoints(pts), pts);
  }
});

test('hero and bullet slow down in the middle, flash presets start or end fast', () => {
  assert.ok(speedAt(0.5 * timelineDuration(10, PRESETS.hero), 10, PRESETS.hero) < 1);
  const bulletMid = Math.min(...PRESETS.bullet.map(p => p[1]));
  assert.ok(bulletMid <= .2);
  assert.ok(PRESETS.flashIn[0][1] > 1 && PRESETS.flashIn.at(-1)[1] === 1);
  assert.ok(PRESETS.flashOut[0][1] === 1 && PRESETS.flashOut.at(-1)[1] > 1);
});

test('duration integral: constant curves and a linear curve have closed forms', () => {
  near(timelineDuration(10, [[0, 2], [1, 2]]), 5);
  near(timelineDuration(10, [[0, .5], [1, .5]]), 20);
  near(timelineDuration(6, [[0, 1], [1, 3]]), 6 * Math.log(3) / 2);       // integral of du / (1 + 2u)
});

test('sourceTimeAt and speedAt invert the duration integral', () => {
  for (const id of PRESET_IDS) {
    const span = 7.5, total = timelineDuration(span, PRESETS[id]);
    near(sourceTimeAt(0, span, PRESETS[id]), 0); near(sourceTimeAt(total, span, PRESETS[id]), span, 1e-9);
    let prev = 0;
    for (let i = 1; i <= 40; i++) {
      const t = total * i / 40, s = sourceTimeAt(t, span, PRESETS[id]);
      assert.ok(s > prev); prev = s;
      // round trip: integrating the speed back over the timeline reaches the same source time
      const steps = 4000; let acc = 0;
      for (let k = 0; k < steps; k++) acc += speedAt((k + .5) * t / steps, span, PRESETS[id]) * t / steps;
      near(acc, s, 5e-3);
    }
  }
});

test('speedAt follows the curve and clamps outside the timeline', () => {
  const curve = [[0, 2], [1, 2]];
  near(speedAt(1, 10, curve), 2); near(speedAt(-3, 10, curve), 2); near(speedAt(99, 10, curve), 2);
  near(sourceTimeAt(-1, 10, curve), 0); near(sourceTimeAt(99, 10, curve), 10);
});

test('segments last at most 0.1 s of output and cover the source and the output exactly', () => {
  for (const id of PRESET_IDS) {
    const span = 5, total = timelineDuration(span, PRESETS[id]), segs = segments(span, PRESETS[id]);
    assert.ok(segs.length >= Math.ceil(total / .1 - 1e-9));
    near(segs[0].src0, 0, 1e-12); near(segs.at(-1).src1, span, 1e-9);
    near(segs[0].out0, 0, 1e-12); near(segs.at(-1).out1, total, 1e-9);
    for (let i = 0; i < segs.length; i++) {
      const s = segs[i];
      assert.ok(s.out1 - s.out0 <= .1 + 1e-9);
      near(s.speed, (s.src1 - s.src0) / (s.out1 - s.out0), 1e-9);
      assert.ok(s.speed >= RAMP_MIN - 1e-9 && s.speed <= RAMP_MAX + 1e-9);
      if (i) { near(s.src0, segs[i - 1].src1, 1e-12); near(s.out0, segs[i - 1].out1, 1e-12); }
    }
  }
});

test('segments accept a larger maxOut and never return an empty list', () => {
  assert.equal(segments(5, [[0, 1], [1, 1]], 100).length, 1);
  assert.ok(segments(5, [[0, 1], [1, 1]], .1).length >= 50);
  assert.equal(segments(0, [[0, 1], [1, 1]]).length, 0);
});

test('custom points are clamped to 0.1-10x, sorted, and limited to 2-6 points', () => {
  assert.deepEqual(cleanPoints([[1, 50], [0, .001]]), [[0, RAMP_MIN], [1, RAMP_MAX]]);
  assert.equal(cleanPoints([[0, 1]]), null);
  assert.equal(cleanPoints([[0, 1], [.1, 1], [.2, 1], [.3, 1], [.4, 1], [.5, 1], [1, 1]]), null);
  assert.equal(cleanPoints([[0, 'x'], [1, 1]]), null);
  assert.equal(cleanPoints('nope'), null);
  assert.deepEqual(cleanPoints([[0, 1], [.5, 3], [.5, 2], [1, 1]]), [[0, 1], [.5, 3], [1, 1]], 'a repeated position keeps the first point');
});

test('rampOf validates a clip ramp and ignores anything else', () => {
  assert.equal(rampOf({}), null);
  assert.equal(rampOf({ ramp: { preset: 'hero', points: PRESETS.hero } }), null, 'a span is required');
  assert.equal(rampOf({ ramp: { points: [[0, 1]], span: 5 } }), null);
  const r = rampOf({ ramp: { preset: 'hero', points: PRESETS.hero, span: 5 } });
  assert.deepEqual(r.points, PRESETS.hero); assert.equal(r.span, 5);
  assert.deepEqual(makeRamp('bullet', 4), { preset: 'bullet', points: PRESETS.bullet, span: 4 });
  assert.equal(makeRamp('none', 4), null);
  assert.equal(makeRamp('bogus', 4), null);
});

test('clipSpan and clipOffset use the constant speed without a ramp and the curve with one', () => {
  const plain = { in: 1, dur: 4, speed: 2 };
  near(clipSpan(plain), 8); near(clipOffset(plain, 1.5), 3);
  const ramp = makeRamp('hero', 6), total = timelineDuration(6, ramp.points);
  const c = { in: 1, dur: total, speed: 3, ramp };
  near(clipSpan(c), 6); near(clipOffset(c, 0), 0); near(clipOffset(c, total), 6, 1e-9);
  const last = speedAt(total, 6, ramp.points);
  near(clipOffset(c, total + 2), 6 + 2 * last, 1e-6);
});

test('sliceRamp keeps the source mapping consistent for a window of the timeline', () => {
  const ramp = makeRamp('bullet', 8), total = timelineDuration(8, ramp.points);
  const a = total * .3, b = total * .8, win = sliceRamp(ramp, a, b);
  near(win.srcStart, sourceTimeAt(a, 8, ramp.points), 1e-9);
  near(win.ramp.span, sourceTimeAt(b, 8, ramp.points) - sourceTimeAt(a, 8, ramp.points), 1e-9);
  near(timelineDuration(win.ramp.span, win.ramp.points), b - a, 1e-6);
  assert.equal(win.ramp.preset, 'custom');
  assert.ok(win.ramp.points.length >= 2 && win.ramp.points.length <= 6);
  for (const k of [.1, .35, .5, .9]) {
    const t = (b - a) * k;
    near(win.srcStart + sourceTimeAt(t, win.ramp.span, win.ramp.points), sourceTimeAt(a + t, 8, ramp.points), 1e-6);
  }
});

test('sliceRamp of the whole timeline keeps the preset, and a window that is too short gives nothing', () => {
  const ramp = makeRamp('hero', 5), total = timelineDuration(5, ramp.points);
  const full = sliceRamp(ramp, 0, total);
  assert.equal(full.ramp.preset, 'hero'); near(full.srcStart, 0); near(full.ramp.span, 5, 1e-9);
  assert.equal(sliceRamp(ramp, 1, 1), null);
});

test('trimLeft and trimRight of a ramped clip keep every source time where it was', () => {
  const ramp = makeRamp('hero', 6), total = timelineDuration(6, ramp.points);
  const c = { id: 'a', type: 'video', start: 10, in: 2, dur: total, speed: 1, ramp };
  const t = 10 + total * .4, expectIn = 2 + sourceTimeAt(total * .4, 6, ramp.points);
  const left = trimLeft(c, t);
  near(left.in, expectIn, 1e-9); near(left.dur, total * .6, 1e-9);
  const moved = { ...c, ...left };
  for (const k of [.2, .5, .9]) near(opsSourceTime(moved, moved.start + moved.dur * k), opsSourceTime(c, c.start + (t - c.start) + moved.dur * k), 1e-6);
  const right = trimRight(c, t);
  near(right.dur, total * .4, 1e-9);
  const cut = { ...c, ...right };
  near(clipSpan(cut), sourceTimeAt(total * .4, 6, ramp.points), 1e-9);
  near(opsSourceTime(cut, cut.start + cut.dur * .5), opsSourceTime(c, cut.start + cut.dur * .5), 1e-6);
});

test('clips without a ramp trim exactly as before', () => {
  const c = { id: 'a', type: 'video', start: 0, in: 1, dur: 10, speed: 2 };
  assert.deepEqual(trimLeft(c, 4), { start: 4, dur: 6, fadeIn: 0, in: 9 });
  assert.deepEqual(trimRight(c, 4), { dur: 4, fadeOut: 0 });
});

test('ramped clips cannot be joined and the detached audio keeps the ramp', () => {
  const ramp = makeRamp('hero', 3), total = timelineDuration(3, ramp.points);
  const a = { id: 'a', type: 'video', track: 't', asset: 1, start: 0, in: 0, dur: total, speed: 1, ramp }, b = { ...a, id: 'b', start: total, in: 3 };
  assert.match(joinBlocker(a, b), /rampa/i);
  const { audio } = detachAudioClip({ ...a, type: 'video' }, { trackId: 'ta', id: 'x' });
  assert.deepEqual(audio.ramp, ramp);
  assert.notEqual(audio.ramp, ramp);
});

test('curvePath draws the points inside the box and the editor helpers keep 2-6 valid points', () => {
  const d = curvePath([[0, 1], [1, 10]], 100, 50);
  assert.match(d, /^M0\.0,/); assert.ok(d.includes('L100.0,'));
  let pts = [[0, 1], [1, 1]];
  pts = addPoint(pts, .5, 3); assert.deepEqual(pts, [[0, 1], [.5, 3], [1, 1]]);
  pts = movePoint(pts, 1, .6, 20); assert.deepEqual(pts, [[0, 1], [.6, RAMP_MAX], [1, 1]]);
  pts = movePoint(pts, 0, .3, 2); assert.deepEqual(pts[0], [0, 2], 'end points keep their position');
  pts = movePoint(pts, 1, 5, 2); assert.ok(pts[1][0] < 1, 'an inner point stays between its neighbours');
  assert.deepEqual(removePoint(pts, 0), pts, 'end points cannot be removed');
  assert.equal(removePoint(pts, 1).length, 2);
  assert.deepEqual(removePoint([[0, 1], [1, 1]], 0), [[0, 1], [1, 1]], 'the minimum is 2 points');
  let many = [[0, 1], [1, 1]];
  for (let i = 1; i <= 8; i++) many = addPoint(many, i / 10, 2);
  assert.equal(many.length, 6, 'the sixth point is the last one');
});

test('shared vectors', () => {
  for (const v of vectors.duration) near(timelineDuration(v.span, v.points), v.expect);
  for (const v of vectors.sourceTimeAt) near(sourceTimeAt(v.t, v.span, v.points), v.expect);
  for (const v of vectors.speedAt) near(speedAt(v.t, v.span, v.points), v.expect);
  for (const v of vectors.segments) {
    const segs = segments(v.span, v.points, v.maxOut);
    assert.equal(segs.length, v.expect.length);
    segs.forEach((s, i) => { for (const k of ['src0', 'src1', 'out0', 'out1', 'speed']) near(s[k], v.expect[i][k], 1e-6); });
  }
});

// ---------- reverse / stabilize: repointing a clip at a derived copy, and restoring it ----------
import { derivePatch, restorePatch, derivedKind } from '../../app/static/js/clipops.js';

test('derivePatch points the clip at the copy from 0 and remembers the original range', () => {
  const c = { id: 'a', asset: 3, in: 4, dur: 6, speed: 2, start: 10 };
  const p = derivePatch(c, 9, 'reverse', 4, 16);
  assert.deepEqual(p, { asset: 9, in: 0, derivedFrom: { asset: 3, in: 4, span: 12, kind: 'reverse' } });
  assert.equal(derivedKind({ ...c, ...p }), 'reverse');
  assert.equal(derivedKind(c), null);
});

test('restorePatch of a reversed clip maps the window back through the mirror', () => {
  const orig = { id: 'a', asset: 3, in: 4, dur: 6, speed: 2, start: 10 };
  const rev = { ...orig, ...derivePatch(orig, 9, 'reverse', 4, 16) };
  assert.deepEqual(restorePatch(rev), { asset: 3, in: 4, derivedFrom: null });
  const trimmed = { ...rev, in: 3, dur: 3 };                       // trimmed 3 source seconds off the start of the reversed copy, 6 s of source left
  const p = restorePatch(trimmed);
  assert.equal(p.asset, 3);
  near(p.in, 4 + 12 - 3 - 6, 1e-9);                                 // the window [3, 9] of the copy is [16-9, 16-3] of the original
});

test('restorePatch of a stabilized clip shifts by the original in point and chains back', () => {
  const orig = { id: 'a', asset: 3, in: 4, dur: 6, speed: 1 };
  const stab = { ...orig, ...derivePatch(orig, 9, 'stabilize', 4, 10) };
  const rev = { ...stab, ...derivePatch(stab, 12, 'reverse', 0, 6) };
  assert.equal(derivedKind(rev), 'reverse');
  assert.equal(rev.derivedFrom.prev.kind, 'stabilize');
  const back = { ...rev, ...restorePatch(rev) };
  assert.equal(back.asset, 9); assert.equal(back.derivedFrom.kind, 'stabilize');
  const origin = { ...back, ...restorePatch(back) };
  assert.equal(origin.asset, 3); near(origin.in, 4, 1e-9); assert.equal(origin.derivedFrom, null);
  assert.equal(restorePatch(orig), null);
});

test('reframe keys follow the source time through derive and restore', () => {
  const c = { id: 'a', asset: 3, in: 2, dur: 4, speed: 1, keys: [[2, .3], [4, .5], [6, .7]] };
  const rev = { ...c, ...derivePatch(c, 9, 'reverse', 2, 6) };
  assert.deepEqual(rev.keys, [[0, .7], [2, .5], [4, .3]]);
  const back = restorePatch(rev);
  assert.deepEqual(back.keys, [[2, .3], [4, .5], [6, .7]]);
});

test('derivePatch keeps a ramp untouched', () => {
  const ramp = makeRamp('hero', 4), c = { id: 'a', asset: 3, in: 0, dur: timelineDuration(4, ramp.points), speed: 1, ramp };
  assert.equal(derivePatch(c, 9, 'stabilize', 0, 4).ramp, undefined);
});
