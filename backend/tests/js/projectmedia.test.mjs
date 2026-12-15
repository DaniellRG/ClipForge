import test from 'node:test';
import assert from 'node:assert/strict';
import { projectAssetIds, addMedia, keepMedia, newAssetIds } from '../../app/static/js/projectmedia.js';

test('a project owns the media in its list plus the media its clips use', () => {
  const p = { media: [3], clips: [{ asset: 5 }, { type: 'text' }, { asset: 3 }] };
  assert.deepEqual([...projectAssetIds(p)].sort(), [3, 5]);
});

test('an old project without a media list shows the media its clips use; a new one shows nothing', () => {
  assert.deepEqual([...projectAssetIds({ clips: [{ asset: 9 }] })], [9]);
  assert.deepEqual([...projectAssetIds({ clips: [] })], []);
  assert.deepEqual([...projectAssetIds(null)], []);
});

test('addMedia adds new ids once and reports whether anything changed', () => {
  const p = { clips: [] };
  assert.equal(addMedia(p, [4, 4, 7]), true);
  assert.deepEqual(p.media, [4, 7]);
  assert.equal(addMedia(p, [7]), false);
  assert.deepEqual(p.media, [4, 7]);
});

test('undo and redo keep media added after the restored state', () => {
  const restored = { media: [1], clips: [] };
  keepMedia({ media: [1, 2], clips: [] }, restored);
  assert.deepEqual(restored.media, [1, 2]);
  const old = { clips: [] };
  keepMedia({ media: [6] }, old);
  assert.deepEqual(old.media, [6]);
});

test('newAssetIds lists assets that appeared since the last load; the first load adds none', () => {
  assert.deepEqual(newAssetIds(null, [{ id: 1 }, { id: 2 }]), []);
  assert.deepEqual(newAssetIds(new Set([1, 2]), [{ id: 1 }, { id: 2 }, { id: 3 }]), [3]);
});
