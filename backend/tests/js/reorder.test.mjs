// Drag-to-reorder: dropping a clip over other clips inserts it at the nearest clip edge and shifts the rest.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canAppend, insertPoint, reorderDrop } from '../../app/static/js/reorder.js';

const clip = (id, start, dur, track = 'v1') => ({ id, start, dur, track });
const layout = clips => Object.fromEntries(clips.map(c => [c.id, [c.track, c.start]]));
// Three parts of one split video: A 0-5, B 5-11, C 11-20.
const parts = () => [clip('A', 0, 5), clip('B', 5, 6), clip('C', 11, 9)];

test('dropping the first part between the second and third swaps it with the second', () => {
  const clips = parts();
  clips[0].start = 7.5;                       // A dragged over the end of B (centre 10 > B's middle 8)
  assert.equal(reorderDrop(clips, 'A', { start: 0, track: 'v1' }), true);
  assert.deepEqual(layout(clips), { A: ['v1', 6], B: ['v1', 0], C: ['v1', 11] });
});

test('dropping the first part over the last one moves it to the end', () => {
  const clips = parts();
  clips[0].start = 17;                        // centre 19.5 > C's middle 15.5
  assert.equal(reorderDrop(clips, 'A', { start: 0, track: 'v1' }), true);
  assert.deepEqual(layout(clips), { A: ['v1', 15], B: ['v1', 0], C: ['v1', 6] });
});

test('dropping the last part over the first one moves it to the start', () => {
  const clips = parts();
  clips[2].start = 0;                         // centre 4.5 > A's middle 2.5, so it goes after A
  reorderDrop(clips, 'C', { start: 11, track: 'v1' });
  assert.deepEqual(layout(clips), { A: ['v1', 0], B: ['v1', 14], C: ['v1', 5] });
  // A short part dropped near the very start goes before A.
  const short = [clip('A', 0, 5), clip('B', 5, 6), clip('C', 11, 2)];
  short[2].start = 0.5;                       // centre 1.5 < 2.5
  reorderDrop(short, 'C', { start: 11, track: 'v1' });
  assert.deepEqual(layout(short), { A: ['v1', 2], B: ['v1', 7], C: ['v1', 0] });
});

test('the total length and the clips after the moved range do not change', () => {
  const clips = [...parts(), clip('D', 25, 4)];
  clips[0].start = 7.5;
  reorderDrop(clips, 'A', { start: 0, track: 'v1' });
  assert.equal(clips.find(c => c.id === 'C').start, 11);
  assert.equal(clips.find(c => c.id === 'D').start, 25);
});

test('a drop on a gap between clips is not a reorder and changes nothing', () => {
  const clips = [clip('A', 0, 5), clip('B', 5, 6), clip('C', 30, 9)];
  clips[0].start = 15;                        // A fits in the gap 11-30, mouse at 17
  assert.equal(reorderDrop(clips, 'A', { start: 0, track: 'v1' }, 17), false);
  assert.deepEqual(layout(clips), { A: ['v1', 15], B: ['v1', 5], C: ['v1', 30] });
});

test('clips on other tracks never move', () => {
  const clips = [...parts(), clip('T', 0, 4, 'txt'), clip('S', 6, 2, 'subs')];
  clips[0].start = 7.5;
  reorderDrop(clips, 'A', { start: 0, track: 'v1' });
  assert.equal(clips.find(c => c.id === 'T').start, 0);
  assert.equal(clips.find(c => c.id === 'S').start, 6);
});

test('a clip dropped onto another track is inserted there and leaves its old track as it was', () => {
  const clips = [clip('X', 0, 3, 'v2'), clip('Y', 10, 2, 'v2'), ...parts()];
  const x = clips[0]; x.track = 'v1'; x.start = 6;      // centre 7.5 < B's middle 8 → before B
  assert.equal(reorderDrop(clips, 'X', { start: 0, track: 'v2' }), true);
  assert.deepEqual(layout(clips), { X: ['v1', 5], Y: ['v2', 10], A: ['v1', 0], B: ['v1', 8], C: ['v1', 14] });
});

test('insertPoint shows where the drop will land, or null over empty space', () => {
  const others = parts().slice(1);            // B 5-11, C 11-20
  assert.equal(insertPoint(others, 7.5, 5), 11);
  assert.equal(insertPoint(others, 4, 5), 5);
  assert.equal(insertPoint(others, 1, 4), null);  // ends where B starts: touching is not overlapping
  assert.equal(insertPoint(others, 25, 5), null);
});

// The mouse decides: A 0-5, B 5-11 and a long last part C 11-40.
const long = () => [clip('A', 0, 5), clip('B', 5, 6), clip('C', 11, 29)];

test('a long last part dragged to the start goes first, even though its centre lies far away', () => {
  const clips = long();
  clips[2].start = 0;                         // clamped at 0; the mouse is at 1 s, over A's left half
  assert.equal(reorderDrop(clips, 'C', { start: 11, track: 'v1' }, 1), true);
  assert.deepEqual(layout(clips), { A: ['v1', 29], B: ['v1', 34], C: ['v1', 0] });
});

test('the first part dropped past the end of the track is appended at the end, with no gap', () => {
  const clips = long();
  clips[0].start = 45;
  assert.equal(reorderDrop(clips, 'A', { start: 0, track: 'v1' }, 47), true);
  assert.deepEqual(layout(clips), { A: ['v1', 35], B: ['v1', 0], C: ['v1', 6] });
});

test('a middle part dropped with the mouse over the first part goes to the start', () => {
  const clips = long();
  clips[1].start = 0;
  reorderDrop(clips, 'B', { start: 5, track: 'v1' }, 2);
  assert.deepEqual(layout(clips), { A: ['v1', 6], B: ['v1', 0], C: ['v1', 11] });
});

test('the last part moved right into empty space stays where it was dropped', () => {
  const clips = long();
  clips[2].start = 50;
  assert.equal(reorderDrop(clips, 'C', { start: 11, track: 'v1' }, 60), false);
  assert.equal(clips[2].start, 50);
});

test('a clip from another track dropped past the end is a free move, not an append', () => {
  const clips = [...long(), clip('X', 0, 3, 'v2')];
  const x = clips[3]; x.track = 'v1'; x.start = 50;
  assert.equal(reorderDrop(clips, 'X', { start: 0, track: 'v2' }, 51), false);
  assert.equal(canAppend(clips, 'X', { start: 0, track: 'v2' }), false);
});
