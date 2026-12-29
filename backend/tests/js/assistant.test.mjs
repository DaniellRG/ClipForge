import test from 'node:test';
import assert from 'node:assert/strict';
import { chatClips, costLabel, privacyLine, QUICK_PROMPTS, trimHistory } from '../../app/static/js/assistant_logic.js';

const v = (id, start, asset, over = {}) => ({ id, type: 'video', start, dur: 4, in: 2, speed: 1, asset, ...over });

test('chatClips sends only the selected video clip when there is one', () => {
  const clips = [v('a', 10, 1), v('b', 0, 2, { speed: 2 }), { id: 't', type: 'text', start: 0, dur: 2 }];
  assert.deepEqual(chatClips(clips, 'b'), [{ asset_id: 2, start: 2, end: 10, name: 'Clip 1' }]);
});

test('chatClips sends every video clip in timeline order when nothing is selected', () => {
  const clips = [v('a', 10, 1), v('b', 0, 2), { id: 'i', type: 'image', start: 0, dur: 2, asset: 3 }];
  const out = chatClips(clips, null);
  assert.deepEqual(out.map(c => [c.asset_id, c.name]), [[2, 'Clip 1'], [1, 'Clip 2']]);
  assert.deepEqual(chatClips(clips, 't-missing').length, 2);
  assert.equal(chatClips(Array.from({ length: 20 }, (_, i) => v('c' + i, i, i + 1)), null).length, 12);
});

test('costLabel shows the price, free or only the tokens', () => {
  assert.equal(costLabel({ cost: 0.0123, free: false, usage: { input: 1000, output: 200 } }), '≈ US$ 0.0123 · 1200 tokens');
  assert.equal(costLabel({ cost: 0.00001, free: false, usage: { input: 10, output: 5 } }), '≈ US$ 0.0001 o menos · 15 tokens');
  assert.equal(costLabel({ cost: 0, free: true, usage: { input: 10, output: 5 } }), 'Gratis, en tu PC · 15 tokens');
  assert.equal(costLabel({ cost: null, free: false, usage: { input: 10, output: 5 } }), '15 tokens (el precio depende del modelo)');
});

test('privacyLine tells what leaves the computer', () => {
  assert.match(privacyLine({ private: true, label: 'Ollama' }), /no sale nada de tu PC/);
  assert.match(privacyLine({ private: false, label: 'Claude' }), /Claude/);
  assert.match(privacyLine({ private: false, label: 'Claude' }), /transcripciones/);
});

test('quick prompts cover the plan', () => {
  assert.deepEqual(QUICK_PROMPTS.map(p => p.label), ['Ideas de títulos', 'Ganchos', '¿Qué corto?', '¿Qué clip conviene más?']);
  assert.ok(QUICK_PROMPTS.every(p => p.text.length > 10));
});

test('trimHistory keeps the newest turns and starts with the user', () => {
  const msgs = Array.from({ length: 50 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'm' + i }));
  const out = trimHistory(msgs, 40);
  assert.ok(out.length <= 40 && out[0].role === 'user' && out.at(-1).content === 'm49');
});
