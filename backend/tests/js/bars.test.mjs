// Waveform bars for the AI result cards. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { downsampleMax } from '../../app/static/js/bars.js';

test('long waveforms shrink to the requested bar count keeping each bucket peak', () => {
  const v = Array.from({ length: 1000 }, (_, i) => (i === 999 ? 90 : i % 10));
  const out = downsampleMax(v, 50);
  assert.equal(out.length, 50);
  assert.equal(out[49], 90);           // the very end of the video is still drawn
  assert.ok(out.slice(0, 49).every(x => x === 9));
});

test('short waveforms and bad input pass through unchanged', () => {
  assert.deepEqual(downsampleMax([1, 2, 3], 50), [1, 2, 3]);
  assert.deepEqual(downsampleMax(null, 50), []);
});
