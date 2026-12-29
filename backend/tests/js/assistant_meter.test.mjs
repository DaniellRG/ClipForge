import test from 'node:test';
import assert from 'node:assert/strict';
import { tokenMeter, contextWindow } from '../../app/static/js/assistant_logic.js';

test('tokenMeter fills with the conversation and turns red near the limit', () => {
  const low = tokenMeter({ used: 3717, spent: 11734, window: 1000000 });
  assert.equal(low.level, 'ok');
  assert.equal(low.pct, 0.4);
  assert.equal(low.label, 'La conversación usa 3.717 de 1.000.000 tokens (0,4 %). En total este chat gastó 11.734 tokens.');
  assert.equal(tokenMeter({ used: 6000, spent: 6000, window: 8192 }).level, 'warn');
  const full = tokenMeter({ used: 8000, spent: 9000, window: 8192 });
  assert.equal(full.level, 'full');
  assert.match(full.label, /Limpiá la conversación/);
  assert.equal(tokenMeter({ used: 9000, spent: 9000, window: 8192 }).pct, 100);
});

test('tokenMeter is red when the provider says the limit was reached and says it resets', () => {
  const m = tokenMeter({ used: 100, spent: 100, window: 1000000, limited: true });
  assert.equal(m.level, 'full');
  assert.match(m.label, /se reinicia solo/);
});

test('contextWindow uses the listed size, else a cautious default per provider', () => {
  assert.equal(contextWindow('openrouter', 'a/b', { context: { 'a/b': 131072 } }), 131072);
  assert.equal(contextWindow('gemini', 'models/gemini-2.5-flash', null), 1000000);
  assert.equal(contextWindow('ollama', 'llama3', { models: ['llama3'] }), 8192);
});
