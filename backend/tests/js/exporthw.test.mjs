// Whether the export dialog ticks "Usar la placa de video". Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { useHardware } from '../../app/static/js/exportname.js';

const nvenc = { id: 'h264', hardware: 'NVIDIA' }, soft = { id: 'h264', hardware: null };

test('a working hardware encoder is used when the user never chose', () => {
  assert.equal(useHardware(nvenc, undefined), true);
});

test('the user choice is kept', () => {
  assert.equal(useHardware(nvenc, false), false);
  assert.equal(useHardware(nvenc, true), true);
});

test('never hardware when this codec has no working hardware encoder', () => {
  assert.equal(useHardware(soft, true), false);
  assert.equal(useHardware(undefined, undefined), false);
});

test('encoder preference preserves explicit choices and defaults to auto', async () => {
  const { encoderMode } = await import('../../app/static/js/exportname.js');
  assert.equal(encoderMode({}), 'auto');
  assert.equal(encoderMode({ hw: false }), 'cpu');
  assert.equal(encoderMode({ hw: true }), 'gpu');
  assert.equal(encoderMode({ hw: false, encoderMode: 'auto' }), 'auto');
});
