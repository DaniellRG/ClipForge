// Repeated-take detection over transcript segments (creator-tools S1).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { findRetakes, takeCuts } from '../../app/static/js/retakes.js';

const seg = (s, e, text) => ({ start_ms: s * 1000, end_ms: e * 1000, text });
const spans = takes => takes.map(t => [t.start, t.end]);

test('a false start followed by the full phrase is a discarded take up to the next segment', () => {
  const takes = findRetakes([seg(0, 1.2, 'Hola, soy'), seg(1.5, 4, 'Hola, soy Daniel y hoy te muestro algo'), seg(4.2, 6, 'Empecemos.')]);
  assert.deepEqual(spans(takes), [[0, 1.5]]);
  assert.equal(takes[0].text, 'Hola, soy');
  assert.equal(takes[0].keptText, 'Hola, soy Daniel y hoy te muestro algo');
});

test('case, accents and punctuation do not hide a repetition', () => {
  assert.deepEqual(spans(findRetakes([seg(0, 2, 'Esto es MUY importánte.'), seg(2.5, 4.5, 'esto es muy importante')])), [[0, 2.5]]);
});

test('the same words in another order count as a retake (Jaccard ≥ 70 %)', () => {
  assert.deepEqual(spans(findRetakes([seg(0, 3, 'vamos a ver hoy tres herramientas gratis'), seg(3.2, 6, 'hoy vamos a ver tres herramientas gratis')])), [[0, 3.2]]);
});

test('three attempts keep only the last one', () => {
  const takes = findRetakes([seg(0, 1, 'te cuento un truco'), seg(1.2, 2, 'te cuento un'), seg(2.4, 4, 'te cuento un truco muy bueno')]);
  assert.deepEqual(spans(takes), [[0, 1.2], [1.2, 2.4]]);
});

test('repeats more than 30 s apart, single words and unrelated phrases are not takes', () => {
  assert.deepEqual(findRetakes([seg(0, 2, 'suscribite al canal'), seg(40, 42, 'suscribite al canal')]), []);
  assert.deepEqual(findRetakes([seg(0, 0.5, 'bueno'), seg(1, 1.5, 'bueno')]), []);
  assert.deepEqual(findRetakes([seg(0, 2, 'primero abrí la carpeta'), seg(2.2, 4, 'después elegí el estilo')]), []);
  assert.deepEqual(findRetakes([]), []);
});

test('take cuts map to timeline time inside the clip, with speed', () => {
  const takes = [{ start: 2, end: 4 }, { start: 30, end: 31 }];
  const near = r => r.map(x => x.map(v => +v.toFixed(3)));
  assert.deepEqual(near(takeCuts({ start: 10, dur: 10, in: 1 }, takes)), [[11, 13]]);
  assert.deepEqual(near(takeCuts({ start: 0, dur: 5, in: 0, speed: 2 }, takes)), [[1, 2]]);
});

// Verifier findings (L6).
test('phrases that only share a common two-word opening are not takes', () => {
  assert.deepEqual(findRetakes([seg(0, 2, 'Vamos a ver'), seg(2.5, 5, 'Vamos a hacer el primer paso')]), []);
  assert.deepEqual(findRetakes([seg(0, 2, 'Y luego pasamos'), seg(5, 8, 'Y luego vamos al final')]), []);
});

test('an overlapping next segment does not leave the end of the discarded take', () => {
  assert.deepEqual(spans(findRetakes([seg(0, 5, 'hola soy daniel'), seg(2, 4, 'otra cosa'), seg(6, 8, 'hola soy daniel')])), [[0, 5]]);
});
