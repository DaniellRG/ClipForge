// AI actions that await a job must apply their result to the CURRENT project, even after undo/redo.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
globalThis.localStorage = { get length() { return store.size; }, key: i => [...store.keys()][i] ?? null, getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) };
const el = () => new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k in t ? t[k] : (t[k] = el())),
  apply: () => el(),
});
globalThis.document = el();
globalThis.window = el();
globalThis.requestAnimationFrame = () => 0;

let onReframePost = () => {};
globalThis.fetch = async (path, opt = {}) => {
  const reply = data => ({ ok: true, status: 200, json: async () => data });
  if (path.startsWith('/api/projects/')) return reply({ id: 1, name: 'P', revision: 0, data: project });
  if (path.endsWith('/reframe')) { onReframePost(); return reply({ job_id: 5 }); }
  if (path === '/api/jobs/5') return reply({ status: 'done', result: { keys: [[0, 0.4]], persons: 1 } });
  return reply({ ok: true, revision: 1 });
};

const project = { name: 'P', aspect: '9:16', fps: 30, tracks: [{ id: 'v1', kind: 'video' }],
  clips: [{ id: 'c1', track: 'v1', type: 'video', asset: 1, start: 0, dur: 5, in: 0 }] };

const storeMod = await import('../../app/static/js/store.js');
const { reframe } = await import('../../app/static/js/actions.js');
const { S, openProject, change, undo, clipById } = storeMod;

test('reframe result lands on the current clip after an undo during the job', async () => {
  await openProject(1);
  S.assets = [{ id: 1, kind: 'video', has_audio: 1 }];
  change(p => { p.name = 'renamed'; });      // something to undo
  onReframePost = () => undo();              // user presses Ctrl+Z while the job runs
  await reframe('follow', clipById('c1'));
  assert.deepEqual(clipById('c1').keys, [[0, 0.4]]);
  assert.equal(clipById('c1').fit, 'fill');
});

test('reframe does nothing if the clip was deleted meanwhile', async () => {
  await openProject(1);
  S.assets = [{ id: 1, kind: 'video', has_audio: 1 }];
  const before = S.undo.length;
  onReframePost = () => change(p => { p.clips = []; });
  await reframe('follow', clipById('c1'));
  assert.equal(S.p.clips.length, 0);
  assert.equal(S.undo.length, before + 1, 'no extra undo entry for a lost clip');
});

test('a cut list where nothing fits leaves no empty undo step', async () => {
  const { importCutList } = await import('../../app/static/js/actions.js');
  await openProject(1);
  S.assets = [{ id: 1, name: 'a.mp4', kind: 'video', duration_ms: 2000 }];
  const before = S.undo.length, clips = S.p.clips.length;
  await importCutList({ name: 'c.csv', size: 40, text: async () => 'source,in,out,start\na.mp4,5,8,0\n' });
  assert.equal(S.undo.length, before);
  assert.equal(S.p.clips.length, clips);
});
