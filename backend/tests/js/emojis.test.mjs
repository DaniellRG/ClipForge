import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pickEmoji, planEmojis, prepareMap } from '../../app/static/js/emojis.js';

const map = prepareMap(JSON.parse(readFileSync(new URL('../../app/static/emoji/emoji.json', import.meta.url), 'utf8')));
const VEC = JSON.parse(readFileSync(new URL('../snapshots/emoji_vectors.json', import.meta.url), 'utf8'));

test('pickEmoji matches the shared vectors (same choice as the export)', () => {
  for (const [text, code] of VEC.pick) assert.equal(pickEmoji(text, map), code, text);
});

test('planEmojis keeps one emoji per phrase with a gap, like the export', () => {
  const caps = VEC.plan.captions.map(([start, text], i) => ({ id: 'c' + i, type: 'caption', track: 's', start, dur: .9,
    caption: { words: text.split(' ').map((w, j) => [w, j * .2, j * .2 + .2]) } }));
  const plan = planEmojis(caps, { emoji: true }, map, () => true);
  assert.deepEqual(VEC.plan.captions.map((_, i) => plan.get('c' + i) || null).filter(Boolean),
                   VEC.plan.expect.map(([, code]) => code));
  assert.equal(planEmojis(caps, { emoji: false }, map, () => true).size, 0);
  assert.equal(planEmojis(caps, { emoji: true }, map, () => false).size, 0);     // hidden track
});
