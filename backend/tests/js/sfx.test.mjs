import test from 'node:test';
import assert from 'node:assert/strict';
import {
  SFX_NAMES,
  SFX_LABELS,
  SFX_GROUPS,
  buildSfxCatalog,
  sfxCategories,
  filterSfx,
  formatSfxDuration,
  sfxProgressRatio,
  sfxFor,
} from '../../app/static/js/sfx.js';

test('the library lists effects and meme reactions with labels', () => {
  assert.deepEqual(SFX_NAMES, ['whoosh', 'pop', 'click', 'swoosh', 'ding', 'impact', 'laser', 'static',
    'boing', 'fail', 'panic', 'crickets']);
  for (const n of SFX_NAMES) assert.ok(SFX_LABELS[n]);
});

test('animated texts suggest a pop, typewriter suggests a click, static texts nothing', () => {
  assert.equal(sfxFor({ type: 'text', text: { anim: 'bounce' } }), 'pop');
  assert.equal(sfxFor({ type: 'text', text: { anim: 'typewriter' } }), 'click');
  assert.equal(sfxFor({ type: 'text', text: { anim: 'none' } }), null);
  assert.equal(sfxFor({ type: 'text', text: {} }), null);
});

test('clips with an entrance transition suggest a whoosh', () => {
  assert.equal(sfxFor({ type: 'video', transIn: { type: 'slide', dur: .5 } }), 'whoosh');
  assert.equal(sfxFor({ type: 'image', transIn: { type: 'fade', dur: .5 } }), 'whoosh');
  assert.equal(sfxFor({ type: 'video' }), null);
  assert.equal(sfxFor({ type: 'audio', transIn: { type: 'fade', dur: .5 } }), null);
});

test('buildSfxCatalog merges API metadata, known groups, and existing sfx asset durations', () => {
  const catalog = buildSfxCatalog(
    [
      { name: 'whoosh', label: 'Whoosh' },
      { name: 'custom', label: 'Alarma', category: 'Alertas', duration_ms: 850 },
      { name: 'whoosh', label: 'Duplicate ignored' },
    ],
    SFX_GROUPS,
    [{ source_type: 'sfx', source_url: 'sfx:boing', duration_ms: 1000 }],
  );
  assert.equal(catalog.length, 13);
  assert.deepEqual(catalog[0], { name: 'whoosh', label: 'Whoosh', category: 'Efectos', durationSec: null });
  assert.deepEqual(catalog[1], { name: 'custom', label: 'Alarma', category: 'Alertas', durationSec: 0.85 });
  const boing = catalog.find(x => x.name === 'boing');
  assert.equal(boing.category, 'Reacciones de meme');
  assert.equal(boing.durationSec, 1);
});

test('sfxCategories counts Todos and each real category in order', () => {
  const catalog = buildSfxCatalog([], SFX_GROUPS, []);
  assert.deepEqual(sfxCategories(catalog), [
    { id: 'all', label: 'Todos', count: 12 },
    { id: 'Efectos', label: 'Efectos', count: 8 },
    { id: 'Reacciones de meme', label: 'Reacciones de meme', count: 4 },
  ]);
});

test('filterSfx matches category and accent-insensitive name, category, or id', () => {
  const catalog = buildSfxCatalog([], SFX_GROUPS, []);
  assert.equal(filterSfx(catalog, { category: 'Reacciones de meme' }).length, 4);
  assert.deepEqual(filterSfx(catalog, { query: 'panico' }).map(x => x.name), ['panic']);
  assert.deepEqual(filterSfx(catalog, { query: 'laser' }).map(x => x.name), ['laser']);
  assert.deepEqual(filterSfx(catalog, { query: 'reacciones' }).length, 4);
  assert.deepEqual(filterSfx(catalog, { category: 'Efectos', query: 'grillos' }), []);
  assert.deepEqual(filterSfx(catalog, { query: 'inexistente' }), []);
});

test('formatSfxDuration and sfxProgressRatio handle valid and missing values', () => {
  assert.equal(formatSfxDuration(null), '');
  assert.equal(formatSfxDuration(0), '');
  assert.equal(formatSfxDuration(-2), '');
  assert.equal(formatSfxDuration(0.6), '0.6 s');
  assert.equal(formatSfxDuration(1.0), '1 s');
  assert.equal(formatSfxDuration(1.52), '1.5 s');
  assert.equal(formatSfxDuration(65), '1:05');

  assert.equal(sfxProgressRatio(0.5, 0), 0);
  assert.equal(sfxProgressRatio(0.5, NaN), 0);
  assert.equal(sfxProgressRatio(-1, 2), 0);
  assert.equal(sfxProgressRatio(0.5, 2), 0.25);
  assert.equal(sfxProgressRatio(5, 2), 1);
});
