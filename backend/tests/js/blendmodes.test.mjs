// Blend mode table: Spanish labels, the CSS mix-blend-mode mapping and FFmpeg blend names.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BLEND_MODES, BLEND_LABELS, BLEND_DEFAULT, blendOf, cssBlend, ffmpegBlend } from '../../app/static/js/blendmodes.js';

test('the eight modes are offered in the specified order with Spanish labels', () => {
  assert.deepEqual(BLEND_MODES, ['normal', 'screen', 'multiply', 'overlay', 'lighten', 'darken', 'difference', 'addition']);
  assert.deepEqual(BLEND_MODES.map(m => BLEND_LABELS[m]), ['Normal', 'Pantalla', 'Multiplicar', 'Superponer', 'Aclarar', 'Oscurecer', 'Diferencia', 'Suma']);
  assert.equal(BLEND_DEFAULT, 'normal');
});

test('CSS mix-blend-mode names match the export modes (addition is plus-lighter)', () => {
  assert.equal(cssBlend('screen'), 'screen');
  assert.equal(cssBlend('multiply'), 'multiply');
  assert.equal(cssBlend('overlay'), 'overlay');
  assert.equal(cssBlend('lighten'), 'lighten');
  assert.equal(cssBlend('darken'), 'darken');
  assert.equal(cssBlend('difference'), 'difference');
  assert.equal(cssBlend('addition'), 'plus-lighter');
});

test('normal, absent and unknown values keep the plain path', () => {
  for (const v of [undefined, null, '', 'normal', 'bogus', 42, {}]) {
    assert.equal(blendOf({ blend: v }), 'normal');
    assert.equal(cssBlend(v), 'normal');
    assert.equal(ffmpegBlend(v), null);
  }
  assert.equal(blendOf({}), 'normal');
  assert.equal(blendOf(null), 'normal');
});

test('FFmpeg blend names are the same ids for every non-normal mode', () => {
  for (const m of BLEND_MODES.filter(x => x !== 'normal')) assert.equal(ffmpegBlend(m), m);
  assert.equal(blendOf({ blend: 'screen' }), 'screen');
});
