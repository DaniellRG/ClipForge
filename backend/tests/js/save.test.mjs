// Frontend save/poll behaviour with stubbed browser globals. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
globalThis.localStorage = { get length() { return store.size; }, key: i => [...store.keys()][i] ?? null, getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) };
// Permissive DOM stub: any property read returns another stub, any call returns a stub.
const el = () => new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k in t ? t[k] : (t[k] = el())),
  apply: () => el(),
});
globalThis.document = el();

let server, calls;
globalThis.fetch = async (path, opt = {}) => {
  calls.push({ path, method: opt.method, body: opt.body && JSON.parse(opt.body) });
  const [status, data] = server(path, opt);
  return { ok: status < 400, status, json: async () => data };
};

const S_mod = await import('../../app/static/js/store.js');
const { S, openProject, saveNow, change } = S_mod;
const { pollJob } = await import('../../app/static/js/api.js');

const project = { name: 'P', aspect: '9:16', fps: 30, tracks: [], clips: [] };

async function open(rev = 3) {
  calls = [];
  server = path => [200, { id: 1, name: 'P', data: project, revision: rev }];
  await openProject(1);
  calls = [];
}

test('idle tab does not save (no stale overwrite from the 60 s interval)', async () => {
  await open();
  assert.equal(await saveNow(), true);
  assert.equal(calls.length, 0);
});

test('save sends the loaded revision and adopts the new one', async () => {
  await open(3);
  server = () => [200, { ok: true, revision: 4 }];
  change(p => { p.name = 'edited'; });
  assert.equal(await saveNow(), true);
  assert.deepEqual(calls.map(c => [c.method, c.body.revision]), [['PUT', 3]]);
  assert.equal(S.rev, 4);
});

test('409 conflict stops autosave instead of retrying an overwrite', async () => {
  await open(3);
  server = () => [409, { error: 'otra pestaña', conflict: true, revision: 9 }];
  change(p => { p.name = 'stale'; });
  assert.equal(await saveNow(), false);
  assert.equal(S.conflict, true);
  calls = [];
  change(p => { p.name = 'stale again'; });
  assert.equal(await saveNow(), false);
  assert.equal(calls.length, 0, 'no further PUT while in conflict');
});

test('pollJob survives one network error and reports cancellation', async () => {
  let n = 0;
  globalThis.fetch = async () => {
    n++;
    if (n === 1) throw new Error('offline');
    return { ok: true, status: 200, json: async () => ({ status: n < 3 ? 'running' : 'cancelled' }) };
  };
  await assert.rejects(pollJob(7), e => e.cancelled === true);
  assert.equal(n, 3);
});
