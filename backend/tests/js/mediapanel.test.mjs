// Pure rules of the Medios panel: categories, counts, filter fallback, search, sort and waveform bars.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { categoryOf, countByCategory, effectiveFilter, visibleCategories, filterAssets, normalizeText, searchAssets, sortAssets, visibleAssets, peakBars, showSearch, SEARCH_MIN } from '../../app/static/js/mediapanel.js';

const A = (id, name, kind, extra = {}) => ({ id, name, kind, source_type: 'upload', duration_ms: 1000, ...extra });
const sample = [
  A(1, 'Zeta.mp4', 'video', { duration_ms: 5000 }), A(2, 'álamo.mp3', 'audio', { duration_ms: 90000 }), A(3, 'Foto.png', 'image', { duration_ms: 0 }),
  A(4, 'Voz.wav', 'audio', { source_type: 'tts', duration_ms: 3000 }), A(5, 'Golpe.wav', 'audio', { source_type: 'sfx', duration_ms: 800 }), A(6, 'Beta.mp4', 'video', { source_type: 'youtube', duration_ms: 20000 }),
];

test('category: tts and sfx are Generados, everything else follows its kind', () => {
  assert.equal(categoryOf(sample[0]), 'video');
  assert.equal(categoryOf(sample[1]), 'audio');
  assert.equal(categoryOf(sample[2]), 'image');
  assert.equal(categoryOf(sample[3]), 'generated');
  assert.equal(categoryOf(sample[4]), 'generated');
  assert.equal(categoryOf(sample[5]), 'video');
});

test('counts per category over the given assets, with Todos as the total', () => {
  assert.deepEqual(countByCategory(sample), { all: 6, video: 2, audio: 1, image: 1, generated: 2 });
  assert.deepEqual(countByCategory([]), { all: 0, video: 0, audio: 0, image: 0, generated: 0 });
});

test('empty categories are hidden except Todos', () => {
  assert.deepEqual(visibleCategories(countByCategory(sample)), ['all', 'video', 'audio', 'image', 'generated']);
  assert.deepEqual(visibleCategories(countByCategory([sample[0], sample[1]])), ['all', 'video', 'audio']);
  assert.deepEqual(visibleCategories(countByCategory([])), ['all']);
});

test('the chosen filter falls back to Todos when its category is empty or unknown', () => {
  const counts = countByCategory([sample[0], sample[1]]);
  assert.equal(effectiveFilter('audio', counts), 'audio');
  assert.equal(effectiveFilter('image', counts), 'all');
  assert.equal(effectiveFilter('bogus', counts), 'all');
  assert.equal(effectiveFilter(undefined, counts), 'all');
});

test('filterAssets keeps only the category; Todos keeps everything', () => {
  assert.deepEqual(filterAssets(sample, 'generated').map(a => a.id), [4, 5]);
  assert.deepEqual(filterAssets(sample, 'video').map(a => a.id), [1, 6]);
  assert.equal(filterAssets(sample, 'all').length, 6);
});

test('search ignores case and accents and trims the query', () => {
  assert.equal(normalizeText('  ÁLamo '), 'alamo');
  assert.deepEqual(searchAssets(sample, 'ALAMO').map(a => a.id), [2]);
  assert.deepEqual(searchAssets(sample, 'álamo').map(a => a.id), [2]);
  assert.deepEqual(searchAssets(sample, 'MP4').map(a => a.id), [1, 6]);
  assert.equal(searchAssets(sample, '   ').length, 6);
  assert.equal(searchAssets(sample, 'zzz').length, 0);
});

test('sort orders: recent = id desc, oldest = id asc, name A-Z (es), duration desc', () => {
  assert.deepEqual(sortAssets(sample, 'recent').map(a => a.id), [6, 5, 4, 3, 2, 1]);
  assert.deepEqual(sortAssets(sample, 'oldest').map(a => a.id), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(sortAssets(sample, 'name').map(a => a.name), ['álamo.mp3', 'Beta.mp4', 'Foto.png', 'Golpe.wav', 'Voz.wav', 'Zeta.mp4']);
  assert.deepEqual(sortAssets(sample, 'duration').map(a => a.id), [2, 6, 1, 4, 5, 3]);
  assert.deepEqual(sortAssets(sample, 'bogus').map(a => a.id), [6, 5, 4, 3, 2, 1]);
});

test('sorting never mutates its input', () => {
  const copy = sample.map(a => a.id);
  sortAssets(sample, 'name');
  assert.deepEqual(sample.map(a => a.id), copy);
});

test('visibleAssets combines filter, search and sort', () => {
  assert.deepEqual(visibleAssets(sample, { filter: 'video', sort: 'name', query: '' }).map(a => a.id), [6, 1]);
  assert.deepEqual(visibleAssets(sample, { filter: 'audio', sort: 'recent', query: 'alamo' }).map(a => a.id), [2]);
  assert.deepEqual(visibleAssets(sample, { filter: 'image', sort: 'recent', query: 'beta' }), []);
});

test('the search field appears only above six media', () => {
  assert.equal(SEARCH_MIN, 6);
  assert.equal(showSearch(6), false);
  assert.equal(showSearch(7), true);
});

test('peakBars downsamples to n bars taking the max of each group, scaled 0..1', () => {
  assert.deepEqual(peakBars([0, 50, 99, 20], 2), [50 / 99, 1]);
  assert.deepEqual(peakBars([10, 20, 30, 40], 4).map(v => Math.round(v * 100)), [10, 20, 30, 40]);
  assert.equal(peakBars([5, 5, 5], 6).length, 6);   // fewer peaks than bars: stretches instead of leaving gaps
  assert.deepEqual(peakBars([], 8), []);
  assert.deepEqual(peakBars(null, 8), []);
  assert.deepEqual(peakBars([150, -4], 2), [1, 0]); // clamped
});

test('category: reversed and stabilized copies (processed) are Generados, whatever their kind', () => {
  assert.equal(categoryOf({ id: 9, kind: 'video', source_type: 'processed' }), 'generated');
  assert.equal(categoryOf({ id: 10, kind: 'audio', source_type: 'processed' }), 'generated');
  assert.deepEqual(countByCategory([{ id: 9, kind: 'video', source_type: 'processed' }, { id: 1, kind: 'video', source_type: 'upload' }]), { all: 2, video: 1, audio: 0, image: 0, generated: 1 });
});
