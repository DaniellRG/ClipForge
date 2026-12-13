// Pure computation of the timeline ranges removed by "Quitar silencios" (S32).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { silenceCuts, totalCut } from '../../app/static/js/silence.js';

const near = (got, want) => assert.deepEqual(got.map(r => r.map(x => +x.toFixed(3))), want);

test('silences inside the clip map to timeline time with padding', () => {
  const clip = { start: 10, dur: 20, in: 5 };
  near(silenceCuts(clip, [[7, 9], [15, 16]], { pad: 0.1 }), [[12.1, 13.9], [20.1, 20.9]]);
});

test('clip speed compresses the timeline ranges', () => {
  const clip = { start: 0, dur: 5, in: 0, speed: 2 };
  near(silenceCuts(clip, [[2, 4]], { pad: 0 }), [[1, 2]]);
});

test('silences are clipped to the part of the media the clip uses', () => {
  const clip = { start: 0, dur: 10, in: 5 };
  // starts before the clip, ends after it, and one fully outside
  near(silenceCuts(clip, [[3, 6], [14, 20], [30, 31]], { pad: 0 }), [[0, 1], [9, 10]]);
});

test('ranges shorter than the minimum after padding are dropped', () => {
  const clip = { start: 0, dur: 10, in: 0 };
  near(silenceCuts(clip, [[1, 1.3], [4, 5]], { pad: 0.12, minLen: 0.15 }), [[4.12, 4.88]]);
});

test('default padding is 0.12 s and the total adds every range', () => {
  const cuts = silenceCuts({ start: 0, dur: 10, in: 0 }, [[1, 2], [5, 6]]);
  near(cuts, [[1.12, 1.88], [5.12, 5.88]]);
  assert.equal(+totalCut(cuts).toFixed(2), 1.52);
});
