import test from 'node:test';
import assert from 'node:assert/strict';
import { pacingPlan, PACING_DEFAULTS } from '../../app/static/js/pacing.js';

const clip = (start, dur, scale = 1) => ({ type: 'video', start, dur, scale });
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

test('defaults: a cut every 3 s, 15% punch-in, hook on', () => {
  assert.deepEqual(PACING_DEFAULTS, { every: 3, zoom: 1.15, hook: true });
});

test('without hook: cuts every N seconds and alternates normal / zoomed segments', () => {
  const plan = pacingPlan(clip(10, 11), { every: 3, zoom: 1.2, hook: false });
  assert.deepEqual(plan.cuts, [13, 16, 19]);
  plan.scales.forEach((s, i) => near(s, i % 2 ? 1.2 : 1));
  assert.equal(plan.scales.length, 4);
});

test('a tail shorter than half the interval is merged into the last segment', () => {
  const plan = pacingPlan(clip(0, 9.4), { every: 3, zoom: 1.15, hook: false });
  assert.deepEqual(plan.cuts, [3, 6]);
  assert.equal(plan.scales.length, 3);
});

test('hook: the first segment is short (at most 1.5 s) and starts zoomed in', () => {
  const plan = pacingPlan(clip(0, 10), { every: 3, zoom: 1.15, hook: true });
  assert.deepEqual(plan.cuts, [1.5, 4.5, 7.5]);
  plan.scales.forEach((s, i) => near(s, i % 2 ? 1 : 1.15));
});

test('zoom multiplies the clip own scale', () => {
  const plan = pacingPlan(clip(0, 7, 1.1), { every: 3, zoom: 1.2, hook: false });
  near(plan.scales[0], 1.1); near(plan.scales[1], 1.32);
});

test('out-of-range options are clamped; a clip too short gets no cuts', () => {
  const plan = pacingPlan(clip(0, 30), { every: 0.1, zoom: 9, hook: false });
  near(plan.cuts[0], 1); near(plan.scales[1], 1.5);
  assert.deepEqual(pacingPlan(clip(0, 2), { every: 3, hook: false }).cuts, []);
  assert.deepEqual(pacingPlan(clip(0, 30), { every: 'x', zoom: null }).cuts.slice(0, 2), [1.5, 4.5]);
});

test('hook still applies to a clip too short for a second cut, if at least 0.5 s remains after it', () => {
  const plan = pacingPlan(clip(0, 3), { every: 3, zoom: 1.2, hook: true });
  assert.deepEqual(plan.cuts, [1.5]);
  near(plan.scales[0], 1.2); near(plan.scales[1], 1);
  assert.deepEqual(pacingPlan(clip(0, 1.9), { every: 3, hook: true }).cuts, []);
});
