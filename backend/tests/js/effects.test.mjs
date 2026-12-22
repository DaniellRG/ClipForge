import test from 'node:test';
import assert from 'node:assert/strict';
import { FILTERS, FILTER_CATEGORIES, VFX, VFX_CATEGORIES, VFX_TYPES, VFX_DEFAULT_AMOUNT, vfxSpec, vfxState, groupByCategory, normalizeText } from '../../app/static/js/effects.js';

test('filters: about 40 unique ids, every one in a known category, keeping the old looks', () => {
  assert.ok(FILTERS.length >= 40);
  assert.equal(new Set(FILTERS.map(f => f.id)).size, FILTERS.length);
  const cats = new Set(FILTER_CATEGORIES.map(c => c[0]));
  assert.deepEqual(FILTER_CATEGORIES.map(c => c[1]), ['Destacado', 'Retrato', 'Paisaje', 'Película', 'Retro', 'Blanco y negro', 'Frío', 'Cálido', 'Noche', 'Comida']);
  for (const f of FILTERS) assert.ok(cats.has(f.cat) && f.label && typeof f.fx === 'object', f.id);
  for (const id of ['none', 'vivid', 'warm', 'cool', 'bw', 'cine', 'dark', 'soft', 'pop']) assert.ok(FILTERS.some(f => f.id === id), id);
  assert.deepEqual(FILTERS.find(f => f.id === 'none').fx, {});
});

test('filters only use fx keys the renderer knows, with neutral-safe ranges', () => {
  const known = new Set(['bright', 'contrast', 'sat', 'warm', 'blur', 'gray', 'vignette', 'hue', 'gamma', 'sepia', 'sharpen', 'grain', 'tint', 'invert']);
  for (const f of FILTERS) for (const [k, v] of Object.entries(f.fx)) assert.ok(known.has(k) && Number.isFinite(v), `${f.id}.${k}`);
});

test('effects: at least 18 across Movimiento, Distorsión, Luz and Retro, each with a Spanish label', () => {
  assert.ok(VFX.length >= 18);
  assert.deepEqual(VFX_CATEGORIES.map(c => c[1]), ['Movimiento', 'Distorsión', 'Luz', 'Retro']);
  assert.deepEqual(VFX_TYPES, VFX.map(v => v.id));
  assert.equal(new Set(VFX_TYPES).size, VFX_TYPES.length);
  for (const v of VFX) assert.ok(VFX_CATEGORIES.some(c => c[0] === v.cat) && v.label && v.css.startsWith('vfx-'), v.id);
  assert.equal(VFX_DEFAULT_AMOUNT, 0.5);
});

test('vfxSpec validates the clip field and defaults / clamps the amount', () => {
  assert.equal(vfxSpec({}), null);
  assert.equal(vfxSpec({ vfx: { type: 'nope' } }), null);
  assert.equal(vfxSpec({ vfx: 'shake' }), null);
  assert.deepEqual(vfxSpec({ vfx: { type: 'shake' } }), { type: 'shake', amount: 0.5 });
  assert.deepEqual(vfxSpec({ vfx: { type: 'shake', amount: 7 } }), { type: 'shake', amount: 1 });
  assert.deepEqual(vfxSpec({ vfx: { type: 'shake', amount: 'x' } }), { type: 'shake', amount: 0.5 });
});

test('vfxState mirrors the renderer formulas', () => {
  const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} vs ${b}`);
  near(vfxState('pulse', .5, 0, 4).scale, 1);
  near(vfxState('pulse', .5, 0.5 / 1.2, 4).scale, 1.06);
  near(vfxState('zoomin', 1, 2, 4).scale, 1.15);
  near(vfxState('zoomin', 1, 9, 4).scale, 1.3);
  near(vfxState('zoomout', 1, 0, 4).scale, 1.3);
  const sh = vfxState('shake', .5, 1, 4);
  near(sh.scale, 1.05); near(sh.tx, .015 * Math.sin(37)); near(sh.ty, .01 * Math.cos(43));
  assert.ok(vfxState('blurpulse', .5, .1, 4).blur > 0 && vfxState('blurpulse', .5, .9, 4).blur === 0);
  assert.ok(vfxState('flash', .5, 1 / 3, 4).filter.includes('brightness('));
  assert.equal(vfxState('mirror', .5, 1, 4).scale, 1);
  for (const id of VFX_TYPES) { const s = vfxState(id, .5, 1.234, 4); assert.ok(Number.isFinite(s.scale) && Number.isFinite(s.tx) && Number.isFinite(s.ty) && Number.isFinite(s.blur) && typeof s.filter === 'string', id); }
});

test('search ignores case and accents; grouping keeps category order and drops empty groups', () => {
  assert.equal(normalizeText('  Distorsión '), 'distorsion');
  const all = groupByCategory(VFX, VFX_CATEGORIES, '');
  assert.deepEqual(all.map(g => g.label), ['Movimiento', 'Distorsión', 'Luz', 'Retro']);
  assert.equal(all.reduce((n, g) => n + g.items.length, 0), VFX.length);
  const hit = groupByCategory(VFX, VFX_CATEGORIES, 'TEMBLOR');
  assert.deepEqual(hit.map(g => g.label), ['Movimiento']);
  assert.deepEqual(hit[0].items.map(i => i.id), ['shake']);
  assert.deepEqual(groupByCategory(VFX, VFX_CATEGORIES, 'zzzz'), []);
  const f = groupByCategory(FILTERS, FILTER_CATEGORIES, 'sepia');
  assert.ok(f.length >= 1 && f.every(g => g.items.every(i => normalizeText(i.label).includes('sepia'))));
});
