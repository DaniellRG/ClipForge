import test from 'node:test';
import assert from 'node:assert/strict';
import { toolTurn, toolResult, runMemory, addCost, costLabel, MAX_ROUNDS } from '../../app/static/js/assistant_logic.js';
import { TOOLS } from '../../app/static/js/agent_schema.js';

test('toolTurn keeps the calls and Claude raw blocks for the next round', () => {
  const out = { reply: 'Lo corto.', raw: [{ type: 'text', text: 'Lo corto.' }, { type: 'tool_use', id: 'tu_1', name: 'split_clip', input: { clip_id: 'a', at: 2 } }],
    tool_calls: [{ id: 'tu_1', name: 'split_clip', args: { clip_id: 'a', at: 2 } }] };
  const { turn, calls } = toolTurn(out, 0);
  assert.deepEqual(turn, { role: 'assistant', content: 'Lo corto.', tool_calls: [{ id: 'tu_1', name: 'split_clip', args: { clip_id: 'a', at: 2 } }], raw: out.raw });
  assert.deepEqual(calls, [{ id: 'tu_1', name: 'split_clip', args: { clip_id: 'a', at: 2 }, bad_args: false }]);
});

test('toolTurn replaces ids and names the server would reject and drops raw then', () => {
  const out = { reply: '', raw: [{ type: 'tool_use' }], tool_calls: [
    { id: 'x'.repeat(200), name: 'Bad Name!', args: [1] }, { id: 'ok', name: 'set_speed', args: {}, bad_args: true }] };
  const { turn, calls } = toolTurn(out, 3);
  assert.deepEqual(turn.tool_calls, [{ id: 'call_3_0', name: 'unknown_tool', args: {} }, { id: 'ok', name: 'set_speed', args: {} }]);
  assert.equal(turn.raw, undefined);
  assert.equal(calls[1].bad_args, true);
  assert.equal(toolTurn({ tool_calls: Array.from({ length: 30 }, (_, i) => ({ id: 'c' + i, name: 'split_clip', args: {} })) }, 0).calls.length, 20);
});

test('toolResult answers a call with its JSON result', () => {
  assert.deepEqual(toolResult({ id: 'c1', name: 'split_clip' }, { ok: true, summary: 'Corté.' }),
    { role: 'tool', tool_call_id: 'c1', name: 'split_clip', content: '{"ok":true,"summary":"Corté."}' });
  assert.equal(toolResult({ id: 'c', name: 'x_y' }, { ok: true, data: 'z'.repeat(30000) }).content.length, 20000);
});

test('runMemory keeps the reply and what changed for later turns', () => {
  assert.equal(runMemory('Listo.', []), 'Listo.');
  assert.equal(runMemory('Listo.', ['Corté el Clip 1 en 0:02.', 'Puse subtítulos.']),
    'Listo.\n\n[Cambios que hice en el proyecto: Corté el Clip 1 en 0:02. · Puse subtítulos.]');
  assert.equal(runMemory('', ['Corté.']), '[Cambios que hice en el proyecto: Corté.]');
});

test('addCost adds tokens and prices of every round', () => {
  let total = null;
  total = addCost(total, { usage: { input: 10, output: 5 }, cost: .001, free: false, private: false });
  total = addCost(total, { usage: { input: 20, output: 1 }, cost: .002, free: false, private: false });
  assert.deepEqual(total.usage, { input: 30, output: 6 });
  assert.ok(Math.abs(total.cost - .003) < 1e-9);
  assert.match(costLabel(total), /US\$ 0\.0030 · 36 tokens/);
  const unknown = addCost(addCost(null, { usage: {}, cost: .1 }), { usage: {}, cost: null });
  assert.equal(unknown.cost, null);
  assert.equal(addCost(addCost(null, { usage: {}, free: true, private: true }), { usage: {}, free: true, private: true }).free, true);
});

test('the agent can look at the project and has a round limit', () => {
  const t = TOOLS.find(x => x.name === 'get_project');
  assert.ok(t, 'get_project');
  assert.deepEqual(t.parameters.required, []);
  assert.equal(MAX_ROUNDS, 15);
});
