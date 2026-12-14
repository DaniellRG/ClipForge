// Pure text-animation math shared (by timing) with the ASS export.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { textAnimState, typewriterStep } from '../../app/static/js/textanim.js';

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test('none, pop and fade keep their previous values', () => {
  assert.deepEqual(textAnimState('none', .1, 5, 'Hola'), { scale: 1, opacity: 1, dy: 0, blur: 0, visibleChars: null });
  near(textAnimState('pop', 0, 5, 'x').scale, .7);
  near(textAnimState('pop', .08, 5, 'x').scale, .85);
  near(textAnimState('pop', .5, 5, 'x').scale, 1);
  near(textAnimState('fade', .125, 5, 'x').opacity, .5);
  near(textAnimState('fade', 2, .125, 'x').opacity, .5);
  near(textAnimState('fade', 2, 3, 'x').opacity, 1);
});

test('bounce overshoots then settles by 0.4 s', () => {
  near(textAnimState('bounce', 0, 5, 'x').scale, .5);
  const peak = textAnimState('bounce', .24, 5, 'x').scale;
  assert.ok(peak > 1.05, `peak ${peak}`);
  near(textAnimState('bounce', .4, 5, 'x').scale, 1);
  near(textAnimState('bounce', 3, 5, 'x').scale, 1);
});

test('slide rises into place, eased (not linear)', () => {
  const s0 = textAnimState('slide', 0, 5, 'x');
  assert.ok(s0.dy > 0 && s0.opacity < .01);
  const mid = textAnimState('slide', .2, 5, 'x');
  assert.ok(mid.dy < s0.dy / 2, 'ease-out covers more than half the distance by half time');
  const end = textAnimState('slide', .4, 5, 'x');
  near(end.dy, 0); near(end.opacity, 1);
});

test('zoom scales down from large, eased', () => {
  assert.ok(textAnimState('zoom', 0, 5, 'x').scale > 1.9);
  const mid = textAnimState('zoom', .2, 5, 'x').scale;
  assert.ok(mid < 1.5, `mid ${mid}`);
  near(textAnimState('zoom', .4, 5, 'x').scale, 1);
});

test('blur unblurs while fading in', () => {
  const a = textAnimState('blur', 0, 5, 'x');
  assert.ok(a.blur > 0 && a.opacity < .01);
  const b = textAnimState('blur', .4, 5, 'x');
  near(b.blur, 0); near(b.opacity, 1);
});

test('typewriter reveals ~0.05 s per character, capped by min(1.5 s, half the clip)', () => {
  near(typewriterStep(10, 20), .05);
  near(typewriterStep(100, 20), 1.5 / 100);
  near(typewriterStep(100, 2), 1 / 100);
  assert.equal(textAnimState('typewriter', 0, 10, 'Hola').visibleChars, 1);
  assert.equal(textAnimState('typewriter', .11, 10, 'Hola').visibleChars, 3);
  assert.equal(textAnimState('typewriter', 5, 5, 'Hola').visibleChars, 4);
  // newlines are not counted as characters
  assert.equal(textAnimState('typewriter', 5, 5, 'a\nb').visibleChars, 2);
});
