import test from 'node:test';
import assert from 'node:assert/strict';
import { SFX_NAMES, SFX_LABELS, sfxFor } from '../../app/static/js/sfx.js';

test('the library lists effects and meme reactions with labels', () => {
  assert.deepEqual(SFX_NAMES, ['whoosh', 'pop', 'click', 'swoosh', 'ding', 'impact', 'laser', 'static',
    'boing', 'fail', 'panic', 'crickets']);
  for (const n of SFX_NAMES) assert.ok(SFX_LABELS[n]);
});

test('animated texts suggest a pop, typewriter suggests a click, static texts nothing', () => {
  assert.equal(sfxFor({ type: 'text', text: { anim: 'bounce' } }), 'pop');
  assert.equal(sfxFor({ type: 'text', text: { anim: 'typewriter' } }), 'click');
  assert.equal(sfxFor({ type: 'text', text: { anim: 'none' } }), null);
  assert.equal(sfxFor({ type: 'text', text: {} }), null);
});

test('clips with an entrance transition suggest a whoosh', () => {
  assert.equal(sfxFor({ type: 'video', transIn: { type: 'slide', dur: .5 } }), 'whoosh');
  assert.equal(sfxFor({ type: 'image', transIn: { type: 'fade', dur: .5 } }), 'whoosh');
  assert.equal(sfxFor({ type: 'video' }), null);
  assert.equal(sfxFor({ type: 'audio', transIn: { type: 'fade', dur: .5 } }), null);
});
