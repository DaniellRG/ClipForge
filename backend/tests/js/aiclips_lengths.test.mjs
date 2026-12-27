import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clipLengthsRequest } from '../../app/static/js/aiclips_lengths.js';

const row = (count, duration, unit = 'seconds') => ({ count, duration, unit });

test('a single row keeps the count/duration request', () => {
  assert.deepEqual(clipLengthsRequest([row('5', '45')]), { body: { count: 5, duration: 45 } });
});

test('several rows send one length each, converting minutes to seconds', () => {
  assert.deepEqual(clipLengthsRequest([row('2', '20'), row('1', '35'), row('1', '1', 'minutes')]), {
    body: { lengths: [{ count: 2, seconds: 20 }, { count: 1, seconds: 35 }, { count: 1, seconds: 60 }] },
  });
});

test('invalid rows report a message and no body', () => {
  const count = 'Elegí entre 1 y 20 sugerencias.';
  const duration = 'La duración debe estar entre 5 segundos y 30 minutos.';
  for (const [rows, error] of [
    [[row('0', '45')], count], [[row('1.5', '45')], count], [[row('21', '45')], count],
    [[row('15', '20'), row('6', '30')], count],
    [[row('1', '4')], duration], [[row('1', '45'), row('1', '31', 'minutes')], duration], [[row('1', '')], duration],
  ]) assert.deepEqual(clipLengthsRequest(rows), { error });
});
