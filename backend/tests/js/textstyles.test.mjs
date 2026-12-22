// Text style catalogue (S6): legacy presets intact, categories, search and pack-font fallback.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TEXT_STYLES, TEXT_CATEGORIES, textBase, searchStyles, resolveStyle, familyFromFile, byId } from '../../app/static/js/textstyles.js';

const LEGACY = [
  ['simple', 'Simple', { content: 'Texto simple' }, .5], ['negrita', 'Negrita', { content: 'Negrita', font: 'Arial Black', size: .06 }, .5],
  ['titulo', 'Título', { content: 'TÍTULO', font: 'Arial Black', size: .085, upper: true, strokeW: .08 }, .3],
  ['subtitulo', 'Subtítulo', { content: 'Subtítulo', size: .036, bg: '#000000', bgOpacity: .6, strokeW: 0 }, .86],
  ['tercio', 'Tercio inferior', { content: 'Nombre Apellido', size: .04, bg: '#ff2e63', bgOpacity: .92, strokeW: 0 }, .82],
  ['cita', 'Cita', { content: '“Una gran frase”', font: 'Georgia', italic: true, bold: false, size: .05, strokeW: .03 }, .5],
  ['impacto', 'Impacto', { content: 'NO TE LO PIERDAS', font: 'Impact', size: .085, color: '#ffe14a', upper: true, strokeW: .1, anim: 'pop' }, .3],
  ['neon', 'Neón', { content: 'NEON NIGHTS', font: 'Segoe UI Black', size: .06, color: '#7df9ff', stroke: '#25003d', strokeW: .08, shadow: .06 }, .4],
  ['manuscrito', 'Manuscrito', { content: 'Con cariño', font: 'Segoe Print', italic: true, size: .055, strokeW: .05 }, .5],
  ['alerta', 'Alerta', { content: 'ATENCIÓN', font: 'Impact', size: .08, color: '#ff3b3b', upper: true, strokeW: .1, anim: 'pop' }, .25],
  ['caja-amarilla', 'Caja amarilla', { content: 'Leé esto', size: .05, color: '#111111', bg: '#ffd400', bgOpacity: 1, strokeW: 0 }, .5],
  ['pop', 'Pop', { content: 'Pop!', font: 'Comic Sans MS', size: .07, color: '#ff8a00', stroke: '#2b1055', strokeW: .12, anim: 'pop' }, .45],
];

test('the twelve original presets keep their ids, labels, values and order', () => {
  assert.deepEqual(TEXT_STYLES.slice(0, 12).map(s => s.id), LEGACY.map(l => l[0]));
  for (const [id, label, o, y] of LEGACY) {
    const s = byId(id);
    assert.equal(s.label, label); assert.equal(s.y, y);
    assert.deepEqual(s.style, textBase(o), id);
  }
});

test('about forty presets, unique ids and labels, every one in a known category', () => {
  assert.ok(TEXT_STYLES.length >= 40 && TEXT_STYLES.length <= 50, String(TEXT_STYLES.length));
  assert.equal(new Set(TEXT_STYLES.map(s => s.id)).size, TEXT_STYLES.length);
  assert.equal(new Set(TEXT_STYLES.map(s => s.label)).size, TEXT_STYLES.length);
  const cats = new Set(TEXT_CATEGORIES.map(c => c[0]));
  assert.ok(TEXT_STYLES.every(s => cats.has(s.cat)));
  assert.ok(TEXT_CATEGORIES.every(([id]) => TEXT_STYLES.some(s => s.cat === id)));
  assert.deepEqual(TEXT_CATEGORIES.map(c => c[1]).slice(0, 2), ['Básico', 'Títulos']);
});

test('search ignores case and accents and drops empty groups', () => {
  const all = searchStyles('');
  assert.equal(all.reduce((n, g) => n + g.items.length, 0), TEXT_STYLES.length);
  const g = searchStyles('NEON');
  assert.deepEqual(g.map(x => x.id), ['glow']);   // matches the category name too
  assert.ok(g[0].items.some(i => i.id === 'neon-rosa'));
  assert.deepEqual(searchStyles('rosa').flatMap(x => x.items).map(i => i.id), ['neon-rosa']);
  assert.deepEqual(searchStyles('zzzz'), []);
  assert.ok(searchStyles('titulo').flatMap(x => x.items).some(i => i.id === 'titulo'));
});

test('a pack font is used when installed and the system fallback otherwise', () => {
  const s = TEXT_STYLES.find(x => x.fallback);
  assert.ok(s && s.fallback !== s.style.font);
  const off = resolveStyle(s, new Set());
  assert.equal(off.style.font, s.fallback); assert.equal(off.missing, true);
  const on = resolveStyle(s, new Set([s.style.font]));
  assert.equal(on.style.font, s.style.font); assert.equal(on.missing, false);
  const plain = resolveStyle(byId('simple'), new Set());
  assert.equal(plain.missing, false); assert.equal(plain.style.font, 'Arial');
  assert.equal(s.style.font === 'Arial', false);
});

test('resolving never mutates the catalogue', () => {
  const s = TEXT_STYLES.find(x => x.fallback), before = JSON.stringify(s);
  resolveStyle(s, new Set()).style.content = 'x';
  assert.equal(JSON.stringify(s), before);
});

test('family names are derived from font file names', () => {
  assert.equal(familyFromFile('Anton-Regular.ttf'), 'Anton');
  assert.equal(familyFromFile('BebasNeue-Regular.ttf'), 'Bebas Neue');
  assert.equal(familyFromFile('Montserrat-ExtraBold.ttf'), 'Montserrat ExtraBold');
  assert.equal(familyFromFile('Poppins-Black.otf'), 'Poppins Black');
  assert.equal(familyFromFile('Montserrat-Bold.ttf'), 'Montserrat');
  assert.equal(familyFromFile('PermanentMarker-Regular.ttf'), 'Permanent Marker');
  assert.equal(familyFromFile('LuckiestGuy.ttf'), 'Luckiest Guy');
  assert.equal(familyFromFile('Bangers-Regular.ttf'), 'Bangers');
});

test('every pack font a preset names is one the fonts pack lists', () => {
  const listed = new Set(['Anton', 'Bebas Neue', 'Montserrat ExtraBold', 'Poppins Black', 'Bangers', 'Permanent Marker', 'Pacifico', 'Luckiest Guy']);
  for (const s of TEXT_STYLES.filter(x => x.fallback)) assert.ok(listed.has(s.style.font), s.id);
});
