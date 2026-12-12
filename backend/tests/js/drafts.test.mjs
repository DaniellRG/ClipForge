// Recovery drafts are kept per tab, so two tabs on one project never overwrite or delete each other's copy.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { draftKey, writeDraft, readOwnDraft, newestDraft, removeDrafts, pruneDrafts } = await import('../../app/static/js/drafts.js');

function memoryStorage() {
  const m = new Map();
  return {
    get length() { return m.size; },
    key: i => [...m.keys()][i] ?? null,
    getItem: k => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: k => m.delete(k),
    keys: () => [...m.keys()],
  };
}

test('two tabs on the same project keep separate drafts', () => {
  const st = memoryStorage();
  writeDraft(st, 7, 'tabA', { name: 'A' }, 100);
  writeDraft(st, 7, 'tabB', { name: 'B' }, 200);
  assert.notEqual(draftKey(7, 'tabA'), draftKey(7, 'tabB'));
  assert.deepEqual(readOwnDraft(st, 7, 'tabA').data, { name: 'A' });
  assert.deepEqual(readOwnDraft(st, 7, 'tabB').data, { name: 'B' });
});

test('opening a project offers the newest draft of any tab, ignoring other projects', () => {
  const st = memoryStorage();
  writeDraft(st, 7, 'tabA', { name: 'old' }, 100);
  writeDraft(st, 7, 'tabB', { name: 'new' }, 300);
  writeDraft(st, 70, 'tabC', { name: 'other project' }, 900);
  assert.deepEqual(newestDraft(st, 7).data, { name: 'new' });
  assert.equal(newestDraft(st, 8), null);
});

test('a legacy shared draft is still found and corrupt drafts are skipped', () => {
  const st = memoryStorage();
  st.setItem('cfs.project-recovery.7', JSON.stringify({ revision: 3, data: { name: 'legacy' } }));
  st.setItem(draftKey(7, 'bad'), '{not json');
  assert.deepEqual(newestDraft(st, 7).data, { name: 'legacy' });
});

test('removing one tab draft leaves the other tab untouched', () => {
  const st = memoryStorage();
  writeDraft(st, 7, 'tabA', { name: 'A' }, 100);
  writeDraft(st, 7, 'tabB', { name: 'B' }, 200);
  removeDrafts(st, 7, { only: 'tabA' });
  assert.equal(readOwnDraft(st, 7, 'tabA'), null);
  assert.deepEqual(readOwnDraft(st, 7, 'tabB').data, { name: 'B' });
  removeDrafts(st, 7);
  assert.equal(newestDraft(st, 7), null);
});

test('drafts older than the limit are pruned, other keys are kept', () => {
  const st = memoryStorage();
  const day = 86400000;
  writeDraft(st, 7, 'old', { name: 'old' }, 0);
  writeDraft(st, 7, 'fresh', { name: 'fresh' }, 40 * day);
  st.setItem('cfs.settings', '{}');
  pruneDrafts(st, 41 * day, 30 * day);
  assert.deepEqual(st.keys().sort(), [draftKey(7, 'fresh'), 'cfs.settings'].sort());
});
