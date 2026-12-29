import { test } from 'node:test';
import assert from 'node:assert/strict';
import { zoomKeys, ZOOM_LEVELS } from '../../app/static/js/autozoom.js';
import { valueAt } from '../../app/static/js/keyframes.js';

const clip = { in: 10, dur: 20, speed: 1, scale: 1 };

test('each strong moment punches in fast and eases back out', () => {
  const keys = zoomKeys([15, 22], clip, 'medio');
  const z = ZOOM_LEVELS.medio;
  assert.equal(valueAt(keys, 4.5), 1);                       // before the first moment: normal size
  assert.ok(Math.abs(valueAt(keys, 5) - z) < 1e-9);          // on the moment (source 15 = clip 5 s): zoomed
  assert.ok(Math.abs(valueAt(keys, 5.3) - z) < 1e-9);        // held for a beat
  assert.equal(valueAt(keys, 7), 1);                         // back to normal
  assert.ok(Math.abs(valueAt(keys, 12) - z) < 1e-9);         // second moment (source 22 = clip 12 s)
  assert.ok(keys.every(k => ['linear', 'smooth', 'in', 'out'].includes(k[2])));
});

test('intensity changes how far it zooms and the clip scale is the base', () => {
  assert.ok(ZOOM_LEVELS.suave < ZOOM_LEVELS.medio && ZOOM_LEVELS.medio < ZOOM_LEVELS.fuerte);
  const keys = zoomKeys([15], { ...clip, scale: 0.8 }, 'fuerte');
  assert.ok(Math.abs(valueAt(keys, 5) - 0.8 * ZOOM_LEVELS.fuerte) < 1e-9);
  assert.equal(valueAt(keys, 0), 0.8);
});

test('speed and the clip range are respected', () => {
  const fast = zoomKeys([20], { ...clip, speed: 2 }, 'medio');   // source 20 at 2x = clip 5 s
  assert.ok(Math.abs(valueAt(fast, 5) - ZOOM_LEVELS.medio) < 1e-9);
  assert.deepEqual(zoomKeys([5, 40], clip, 'medio'), []);        // outside the clip: nothing
  assert.ok(zoomKeys([29.9], clip, 'medio').every(k => k[0] <= clip.dur));
});

test('no moments gives no keys', () => {
  assert.deepEqual(zoomKeys([], clip, 'medio'), []);
});
