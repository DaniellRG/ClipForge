import test from 'node:test';
import assert from 'node:assert/strict';
import { modelOptions, pickModel } from '../../app/static/js/assistant_logic.js';

const list = { models: ['a/paid', 'b/free:free', 'c/also-free'], free: ['b/free:free', 'c/also-free'], suggested: 'b/free:free' };

test('modelOptions lists every model and marks the free ones', () => {
  assert.deepEqual(modelOptions(list, false), [
    { value: 'a/paid', label: 'a/paid' }, { value: 'b/free:free', label: 'b/free:free · Gratis' }, { value: 'c/also-free', label: 'c/also-free · Gratis' }]);
});

test('modelOptions can show only the free models', () => {
  assert.deepEqual(modelOptions(list, true).map(o => o.value), ['b/free:free', 'c/also-free']);
  assert.deepEqual(modelOptions({ models: ['x'], free: [] }, true), []);
});

test('pickModel keeps a listed model and replaces one the provider does not list', () => {
  assert.equal(pickModel('a/paid', list), 'a/paid');
  assert.equal(pickModel('models/antigravity-preview-05-2026', list), 'b/free:free');
  assert.equal(pickModel('', list), 'b/free:free');
  assert.equal(pickModel('x', { models: [], free: [], suggested: '' }), 'x');
});
