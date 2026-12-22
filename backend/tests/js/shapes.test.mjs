import { test } from 'node:test';
import assert from 'node:assert/strict';

const { SHAPE_KINDS, SHAPE_GROUPS, SHAPE_PRESETS, kindOf, hasStroke, strokePx, shapeCss, tileSize, starPoints, heartPoints, bubblePoints } =
  await import('../../app/static/js/shapes.js');

test('kindOf defaults to rect for old or unknown shapes', () => {
  assert.equal(kindOf({ w: .5, h: .1, color: '#fff' }), 'rect');
  assert.equal(kindOf(undefined), 'rect');
  assert.equal(kindOf({ kind: 'nope' }), 'rect');
  assert.equal(kindOf({ kind: 'star' }), 'star');
});

test('every kind has a Spanish label and a known group', () => {
  assert.ok(SHAPE_KINDS.length >= 12);
  for (const k of SHAPE_KINDS) { assert.ok(k.id && k.label); }
  for (const id of ['rect', 'rounded', 'pill', 'ellipse', 'triangle', 'diamond', 'star', 'heart', 'ring', 'outline', 'arrow', 'bubble'])
    assert.ok(SHAPE_KINDS.some(k => k.id === id), id);
});

test('presets: 20+, grouped as the panel shows them, all with valid kinds and ids', () => {
  assert.deepEqual(SHAPE_GROUPS, ['Básicas', 'Contornos', 'Flechas y llamadas', 'Barras y fondos']);
  assert.ok(SHAPE_PRESETS.length >= 20);
  const ids = new Set();
  for (const p of SHAPE_PRESETS) {
    assert.ok(!ids.has(p.id), p.id); ids.add(p.id);
    assert.ok(SHAPE_GROUPS.includes(p.group), p.id);
    assert.ok(SHAPE_KINDS.some(k => k.id === p.kind), p.id);
    assert.ok(p.w > 0 && p.w <= 1 && p.h > 0 && p.h <= 1 && p.name && /^#[0-9a-f]{6}$/i.test(p.color));
  }
  for (const g of SHAPE_GROUPS) assert.ok(SHAPE_PRESETS.some(p => p.group === g), g);
});

test('the six original rectangle presets are kept', () => {
  for (const n of ['Barra', 'Cuadro', 'Franja', 'Línea', 'Marco blanco', 'Barra naranja'])
    assert.equal(SHAPE_PRESETS.find(p => p.name === n)?.kind, 'rect', n);
});

test('rect css is just the colour (old projects render as before)', () => {
  assert.deepEqual(shapeCss({ w: .5, h: .1, color: '#ff0000' }, 200, 100), { background: '#ff0000', borderRadius: '', border: '', clipPath: '', boxSizing: 'border-box' });
});

test('rounded, pill and ellipse use border-radius in pixels or percent', () => {
  assert.equal(shapeCss({ kind: 'rounded', color: '#fff' }, 200, 100).borderRadius, '25px');
  assert.equal(shapeCss({ kind: 'pill', color: '#fff' }, 200, 100).borderRadius, '50px');
  assert.equal(shapeCss({ kind: 'ellipse', color: '#fff' }, 200, 100).borderRadius, '50%');
});

test('ring and outline are transparent with a border of the stroke width', () => {
  assert.ok(hasStroke('ring') && hasStroke('outline') && !hasStroke('star'));
  const r = shapeCss({ kind: 'ring', color: '#00ff00', stroke: .1 }, 200, 100);
  assert.equal(r.background, 'transparent'); assert.equal(r.border, '10px solid #00ff00'); assert.equal(r.borderRadius, '50%');
  assert.equal(strokePx({ stroke: .1 }, 200, 100), 10);
  assert.equal(strokePx({}, 200, 100), 12);
  assert.equal(strokePx({ stroke: 5 }, 200, 100), 50);
});

test('polygon kinds clip with percent points', () => {
  for (const k of ['triangle', 'diamond', 'star', 'heart', 'arrow', 'bubble']) {
    const css = shapeCss({ kind: k, color: '#fff' }, 200, 100);
    assert.match(css.clipPath, /^polygon\(([\d.]+% [\d.]+%,? ?)+\)$/, k);
  }
  assert.equal(shapeCss({ kind: 'diamond' }, 10, 10).clipPath, 'polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%)');
});

test('star has ten points inside the box and the top point at the top centre', () => {
  const pts = starPoints();
  assert.equal(pts.length, 10);
  for (const [x, y] of pts) { assert.ok(x >= -1e-9 && x <= 1 + 1e-9 && y >= -1e-9 && y <= 1 + 1e-9); }
  assert.ok(Math.abs(pts[0][0] - .5) < 1e-9 && Math.abs(pts[0][1]) < 1e-9);
});

test('heart outline spans the box, has a cleft at the top centre and a bottom tip', () => {
  const pts = heartPoints();
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  assert.ok(Math.min(...xs) < .01 && Math.max(...xs) > .99 && Math.min(...ys) < .01 && Math.max(...ys) > .99);
  const tip = pts.reduce((a, p) => (p[1] > a[1] ? p : a));
  assert.ok(Math.abs(tip[0] - .5) < .02);
});

test('bubble polygon covers the body and ends in a tail at the bottom', () => {
  const pts = bubblePoints(200, 100);
  assert.ok(Math.max(...pts.map(p => p[1])) > .99);
  assert.ok(pts.every(p => p[0] >= 0 && p[0] <= 1 && p[1] >= 0 && p[1] <= 1));
});

test('tileSize fits a preset into the tile keeping the canvas ratio', () => {
  const t = tileSize({ w: 1, h: .14 }, 64, 40);
  assert.ok(t.w <= 64 && t.h <= 40 && t.h >= 3 && t.w >= 3);
  const sq = tileSize({ w: .3, h: .3 * 9 / 16 }, 64, 40);
  assert.ok(Math.abs(sq.w - sq.h) <= 1);
});

test('square presets keep equal sides on every project aspect', async () => {
  const { SHAPE_PRESETS, presetSize } = await import('../../app/static/js/shapes.js');
  const circle = SHAPE_PRESETS.find(p => p.id === 'circulo');
  assert.equal(circle.square, true);
  for (const [aw, ah] of [[9, 16], [16, 9], [1, 1], [4, 5]]) {
    const { w, h } = presetSize(circle, aw, ah);
    assert.ok(Math.abs(w * aw - h * ah) < 1e-3, `${aw}:${ah}`);          // pixel width == pixel height
  }
  const bar = SHAPE_PRESETS.find(p => p.id === 'franja');
  assert.deepEqual(presetSize(bar, 16, 9), { w: bar.w, h: bar.h });       // bars keep their fractions
});
