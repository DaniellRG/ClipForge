// Pure media-library selection logic. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clickSelect, marqueeCards, mergeHits, selectAll, pruneSelection } from '../../app/static/js/mediaselect.js';

const order = [1, 2, 3, 4, 5];
const none = { ids: [], anchor: null };

test('a plain click selects only that media', () => {
  assert.deepEqual(clickSelect({ ids: [1, 2], anchor: 1 }, 4, order), { ids: [4], anchor: 4 });
});

test('Ctrl+click toggles one media and keeps the rest', () => {
  const added = clickSelect({ ids: [1], anchor: 1 }, 3, order, { toggle: true });
  assert.deepEqual(added, { ids: [1, 3], anchor: 3 });
  assert.deepEqual(clickSelect(added, 1, order, { toggle: true }).ids, [3]);
});

test('Shift+click selects the range from the anchor in display order', () => {
  const shown = [5, 4, 3, 2, 1];
  assert.deepEqual(clickSelect({ ids: [4], anchor: 4 }, 2, shown, { range: true }), { ids: [4, 3, 2], anchor: 4 });
  assert.deepEqual(clickSelect({ ids: [2], anchor: 2 }, 4, shown, { range: true }).ids, [4, 3, 2]);
  assert.deepEqual(clickSelect(none, 3, shown, { range: true }), { ids: [3], anchor: 3 });
});

test('the marquee hits every card it touches, dragged in any direction', () => {
  const cards = [
    { id: 1, left: 0, top: 0, right: 100, bottom: 80 }, { id: 2, left: 108, top: 0, right: 208, bottom: 80 },
    { id: 3, left: 0, top: 88, right: 100, bottom: 168 },
  ];
  assert.deepEqual(marqueeCards({ x0: 150, y0: 100, x1: 50, y1: 40 }, cards), [1, 2, 3]);
  assert.deepEqual(marqueeCards({ x0: 102, y0: 0, x1: 106, y1: 200 }, cards), []);   // inside the gap
});

test('a Ctrl/Shift marquee adds to the selection, a plain one replaces it', () => {
  assert.deepEqual(mergeHits([1, 2], [2, 3], true), [1, 2, 3]);
  assert.deepEqual(mergeHits([1, 2], [3], false), [3]);
});

test('select all takes every media in display order', () => {
  assert.deepEqual(selectAll([3, 1, 2]), { ids: [3, 1, 2], anchor: 3 });
});

test('media that are no longer shown leave the selection', () => {
  assert.deepEqual(pruneSelection({ ids: [1, 9, 2], anchor: 9 }, order), { ids: [1, 2], anchor: null });
});
