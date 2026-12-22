// Pure transition math for clip-to-clip transitions (S6).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { previousClip, transitionFor, outgoingFor, transitionState, clampDuration, eligibleClips, transitionMap } from '../../app/static/js/transitions.js';

const clip = (id, start, dur, o = {}) => ({ id, track: 'v1', type: 'video', start, dur, ...o });

test('a clip pairs with the previous one only when they touch within one frame', () => {
  const clips = [clip('a', 0, 4), clip('b', 4.02, 3), clip('c', 8, 2), clip('d', 10, 2)];
  assert.equal(previousClip(clips, clips[1], 30).id, 'a');       // 0.02 s gap < 1/30
  assert.equal(previousClip(clips, clips[2], 30), null);         // 1 s gap
  assert.equal(previousClip(clips, clips[3], 30).id, 'c');
  assert.equal(previousClip(clips, clips[0], 30), null);
});

test('clips on other tracks or non-visual clips never pair', () => {
  const clips = [clip('a', 0, 4, { track: 'v2' }), clip('b', 4, 3), clip('t', 0, 4, { type: 'text' }), clip('m', 4, 2, { type: 'audio' })];
  assert.equal(previousClip(clips, clips[1], 30), null);
  assert.equal(previousClip(clips, clips[3], 30), null);
});

test('duration is clamped to 0.2-2 s and to half of either clip', () => {
  const a = clip('a', 0, 10), b = clip('b', 10, 10);
  assert.equal(clampDuration(0.05, a, b), 0.2);
  assert.equal(clampDuration(9, a, b), 2);
  assert.equal(clampDuration(undefined, a, b), 0.5);
  assert.equal(clampDuration(NaN, a, b), 0.5);
  assert.equal(clampDuration(1, clip('s', 0, 1), b), 0.5);       // half of the short clip
  assert.equal(clampDuration(1, a, clip('s', 10, 0.04)), null);  // too short to be useful
});

test('transitionFor ignores unknown types and missing previous clips', () => {
  const clips = [clip('a', 0, 4), clip('b', 4, 4, { transIn: { type: 'fade', dur: 1 } }), clip('c', 8, 4, { transIn: { type: 'bogus', dur: 1 } })];
  const t = transitionFor(clips, clips[1], 30);
  assert.deepEqual([t.type, t.dur, t.prev.id], ['fade', 1, 'a']);
  assert.equal(transitionFor(clips, clips[2], 30), null);
  assert.equal(transitionFor(clips, clips[0], 30), null);
  const o = outgoingFor(clips, clips[0], 30);
  assert.deepEqual([o.type, o.dur, o.next.id], ['fade', 1, 'b']);
  assert.equal(outgoingFor(clips, clips[1], 30), null);          // c's transition is invalid
});

test('progress per type', () => {
  const at = (type, e) => transitionState(type, 1, e);
  assert.deepEqual(at('fade', 0.25).incoming.opacity, 0.25);
  assert.equal(at('fade', 0.25).outgoing.opacity, 1);
  assert.deepEqual([at('black', 0.25).outgoing.opacity, at('black', 0.25).incoming.opacity], [0.5, 0]);
  assert.deepEqual([at('black', 0.75).outgoing.opacity, at('black', 0.75).incoming.opacity], [0, 0.5]);
  assert.equal(at('slide', 0).incoming.dx, 1);
  assert.equal(at('slide', 0.25).incoming.dx, 0.75);
  assert.equal(at('slide', 1).incoming.dx, 0);
  assert.equal(at('wipe', 0.4).incoming.reveal, 0.4);
  const z = at('zoom', 0);
  assert.deepEqual([z.incoming.opacity, +z.incoming.scale.toFixed(2)], [0, 1.3]);
  assert.deepEqual([at('zoom', 1).incoming.opacity, at('zoom', 1).incoming.scale], [1, 1]);
  assert.equal(at('fade', 5).incoming.opacity, 1);               // clamps after the end
});

test('eligibleClips lists the clips with a valid previous clip on that track', () => {
  const clips = [clip('a', 0, 4), clip('b', 4, 4), clip('c', 9, 4), clip('x', 0, 5, { track: 'v2' })];
  assert.deepEqual(eligibleClips(clips, 'v1', 30).map(c => c.id), ['b']);
});

test('transitionMap agrees with transitionFor / outgoingFor', () => {
  const clips = [clip('a', 0, 4), clip('b', 4, 4, { transIn: { type: 'wipe', dur: 3 } }), clip('c', 9, 4, { transIn: { type: 'fade' } })];
  const { incoming, outgoing } = transitionMap(clips, 30);
  assert.deepEqual([...incoming.keys()], ['b']);
  assert.equal(incoming.get('b').dur, 2);                        // clamped to 2 s
  assert.equal(incoming.get('b').dur, transitionFor(clips, clips[1], 30).dur);
  assert.equal(outgoing.get('a').next.id, 'b');
});

import { TRANSITION_TYPES as TT, TRANSITIONS, TRANSITION_CATEGORIES, TRANSITION_LABELS, transitionState as tState, clipCss } from '../../app/static/js/transitions.js';
import { groupByCategory } from '../../app/static/js/effects.js';

test('catalogue: 19 types in 8 categories, the original five first, every id has a label', () => {
  assert.deepEqual(TT.slice(0, 5), ['fade', 'black', 'slide', 'wipe', 'zoom']);
  assert.ok(TT.length >= 16);
  assert.deepEqual(TRANSITION_CATEGORIES.map(c => c[1]), ['Básico', 'Deslizar', 'Luz', 'Cámara', 'Desenfocar', 'Falla', 'Distorsión', 'Máscara']);
  for (const t of TRANSITIONS) assert.ok(TRANSITION_CATEGORIES.some(c => c[0] === t.cat) && TRANSITION_LABELS[t.id] === t.label, t.id);
  assert.deepEqual(TT, TRANSITIONS.map(t => t.id));
});

test('transition search and grouping', () => {
  const g = groupByCategory(TRANSITIONS, TRANSITION_CATEGORIES, '');
  assert.deepEqual(g.map(x => x.label), TRANSITION_CATEGORIES.map(c => c[1]));
  assert.deepEqual(groupByCategory(TRANSITIONS, TRANSITION_CATEGORIES, 'circulo').map(x => x.items.map(i => i.id)), [['iris']]);
});

test('new type states match the renderer', () => {
  const st = (t, p) => tState(t, 1, p);
  assert.equal(st('slideright', .25).incoming.dx, -.75);
  assert.equal(st('slideup', .25).incoming.dy, .75);
  assert.equal(st('slidedown', .25).incoming.dy, -.75);
  assert.deepEqual([st('push', .25).incoming.dx, st('push', .25).outgoing.dx], [.75, -.25]);
  assert.deepEqual([st('flash', .25).outgoing.white, st('flash', .25).incoming.opacity], [.5, 0]);
  assert.deepEqual([st('flash', .75).incoming.white, st('flash', .75).incoming.opacity], [.5, 1]);
  assert.equal(+st('zoomout', 0).incoming.scale.toFixed(2), .7);
  assert.equal(st('twirl', .5).incoming.rot, 45);
  assert.deepEqual([st('blur', .1).incoming.blur, st('blur', .1).outgoing.blur], [.04, .008]);
  assert.deepEqual([st('blur', .9).incoming.blur, st('blur', .9).outgoing.blur], [.008, .04]);
  assert.deepEqual([st('pixelize', .1).outgoing.pixel, st('pixelize', .6).incoming.pixel, st('pixelize', .1).incoming.opacity], [.012, .07, 0]);
  assert.deepEqual([st('glitch', .2).outgoing.glitch, st('glitch', .2).incoming.opacity, st('glitch', .7).incoming.glitch], [true, 0, true]);
  assert.deepEqual(st('wipev', .25).incoming.clip, { kind: 'inset', t: 0, r: 0, b: 75, l: 0 });
  assert.deepEqual(st('wipel', .25).incoming.clip, { kind: 'inset', t: 0, r: 0, b: 0, l: 75 });
  assert.equal(st('iris', 1).incoming.clip.kind, 'circle');
  assert.ok(Math.abs(st('iris', .5).incoming.clip.r - 35.355) < .01);
  assert.equal(st('wipediag', .25).incoming.clip.kind, 'polygon');
});

test('existing types keep their old state shape values', () => {
  const s = tState('wipe', 1, .5);
  assert.deepEqual([s.incoming.reveal, s.incoming.opacity, s.incoming.dx, s.incoming.scale, s.outgoing.opacity], [.5, 1, 0, 1, 1]);
  assert.equal(tState('slide', 1, .25).incoming.dx, .75);
});

test('clipCss turns a clip shape into a CSS clip-path', () => {
  assert.equal(clipCss(null), 'none');
  assert.equal(clipCss({ kind: 'inset', t: 0, r: 0, b: 75, l: 0 }), 'inset(0% 0% 75% 0%)');
  assert.equal(clipCss({ kind: 'circle', r: 35.36 }), 'circle(35.36% at 50% 50%)');
  assert.equal(clipCss({ kind: 'polygon', points: [[0, 0], [50, 0], [0, 50]] }), 'polygon(0% 0%,50% 0%,0% 50%)');
});
