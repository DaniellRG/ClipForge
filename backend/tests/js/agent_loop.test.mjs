import test from 'node:test';
import assert from 'node:assert/strict';
import { toolTurn, toolResult, runMemory, addCost, costLabel, MAX_ROUNDS, clipTranscript, timesInClip } from '../../app/static/js/assistant_logic.js';
import { TOOLS, READ_TOOLS } from '../../app/static/js/agent_schema.js';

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

test('clipTranscript keeps the phrases inside the clip, in timeline seconds', () => {
  const clip = { start: 10, dur: 5, in: 20, speed: 2 };   // source 20..30 → timeline 10..15
  const segs = [{ start_ms: 10000, end_ms: 15000, text: 'antes' }, { start_ms: 19000, end_ms: 22000, text: ' empieza ' },
    { start_ms: 24000, end_ms: 26000, text: 'medio' }, { start_ms: 29000, end_ms: 40000, text: 'final' }, { start_ms: 25000, end_ms: 25500, text: '  ' }];
  assert.deepEqual(clipTranscript(clip, segs).segments, [
    { start: 10, end: 11, text: 'empieza' }, { start: 12, end: 13, text: 'medio' }, { start: 14.5, end: 15, text: 'final' }]);
  const long = Array.from({ length: 2000 }, (_, i) => ({ start_ms: 20000 + i, end_ms: 20001 + i, text: 'x'.repeat(50) }));
  const out = clipTranscript(clip, long);
  assert.equal(out.truncated, true);
  assert.ok(JSON.stringify(out).length < 16000);
});

test('timesInClip maps source seconds into the clip and drops the rest', () => {
  assert.deepEqual(timesInClip({ start: 10, dur: 5, in: 20, speed: 2 }, [5, 20, 24.5, 31]), [10, 12.25]);
});

test('the agent can inspect and build clips, and read tools are marked', () => {
  for (const name of ['read_transcript', 'find_scenes', 'find_strong_moments', 'find_best_clips', 'add_clip']) {
    assert.ok(TOOLS.find(t => t.name === name), name);
  }
  assert.deepEqual([...READ_TOOLS].sort(), ['find_best_clips', 'find_scenes', 'find_strong_moments', 'get_project', 'read_transcript']);
});
