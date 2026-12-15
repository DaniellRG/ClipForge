import test from 'node:test';
import assert from 'node:assert/strict';
import { parseCues, splitPhrases, readingSeconds, evenWords, layoutPhrases, overlapsAny, maxChars, posY, sizeValue, activeSize, activePos, sampleStyle } from '../../app/static/js/subtitles.js';

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

// ---------- script splitting ----------
test('sentence punctuation ends a phrase and stays with it', () => {
  assert.deepEqual(splitPhrases('Hola a todos. Esto es una prueba!', 42), ['Hola a todos.', 'Esto es una prueba!']);
  assert.deepEqual(splitPhrases('¿Listo? Vamos… ya', 60), ['¿Listo?', 'Vamos…', 'ya']);
});
test('line breaks end a phrase, blank lines are ignored', () => {
  assert.deepEqual(splitPhrases('uno dos\r\n\r\n  tres cuatro  \nfin', 42), ['uno dos', 'tres cuatro', 'fin']);
});
test('a decimal point does not end a phrase', () => {
  assert.deepEqual(splitPhrases('Mide 3.5 metros. Ok', 42), ['Mide 3.5 metros.', 'Ok']);
});
test('long phrases are cut at word boundaries within the limit', () => {
  const text = 'uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho';
  const out = splitPhrases(text, 42);
  assert.ok(out.length > 1);
  for (const p of out) assert.ok(p.length <= 42, p);
  assert.equal(out.join(' '), text);
  const wide = splitPhrases(text, 60);
  assert.ok(wide.length < out.length);
  for (const p of wide) assert.ok(p.length <= 60, p);
  assert.equal(wide.join(' '), text);
});
test('a single word longer than the limit stays whole', () => {
  assert.deepEqual(splitPhrases('x'.repeat(50) + ' ab', 42), ['x'.repeat(50), 'ab']);
});
test('empty or whitespace-only text yields no phrases', () => {
  assert.deepEqual(splitPhrases('  \n \r\n', 42), []);
  assert.deepEqual(splitPhrases('', 42), []);
});
test('limits per aspect: 42 vertical, 60 horizontal', () => {
  assert.equal(maxChars(true), 42);
  assert.equal(maxChars(false), 60);
});

// ---------- timing ----------
test('reading time is chars / 15 clamped to 1.2..6 s', () => {
  near(readingSeconds('hola'), 1.2);
  near(readingSeconds('x'.repeat(30)), 2);
  near(readingSeconds('x'.repeat(300)), 6);
});
test('even word timings cover the clip and are contiguous', () => {
  const w = evenWords('uno dos tres', 3);
  assert.deepEqual(w, [['uno', 0, 1], ['dos', 1, 2], ['tres', 2, 3]]);
  assert.deepEqual(evenWords('  solo ', 1.5), [['solo', 0, 1.5]]);
  assert.deepEqual(evenWords('', 2), []);
});
test('phrases are laid out one after another from the start time', () => {
  const items = layoutPhrases(['x'.repeat(30), 'hola'], 10);
  assert.equal(items.length, 2);
  near(items[0].start, 10); near(items[0].dur, 2);
  near(items[1].start, 12); near(items[1].dur, 1.2);
  assert.equal(items[1].text, 'hola');
});
test('overlap detection against existing clips on a track', () => {
  const items = [{ start: 5, dur: 2 }, { start: 7, dur: 2 }];
  assert.equal(overlapsAny(items, [{ start: 0, dur: 5 }, { start: 9, dur: 3 }]), false);
  assert.equal(overlapsAny(items, [{ start: 8, dur: 3 }]), true);
  assert.equal(overlapsAny(items, []), false);
});

// ---------- SRT / VTT ----------
test('parses SRT with CRLF, BOM, numbers, comma milliseconds and multi-line text', () => {
  const srt = '﻿1\r\n00:00:01,500 --> 00:00:03,000\r\nHola\r\nmundo\r\n\r\n2\r\n00:01:00,000 --> 01:00:00,250\r\nSegundo\r\n';
  assert.deepEqual(parseCues(srt), [{ start: 1.5, end: 3, text: 'Hola mundo' }, { start: 60, end: 3600.25, text: 'Segundo' }]);
});
test('parses SRT with LF and dot milliseconds, without cue numbers', () => {
  assert.deepEqual(parseCues('00:00:01.000 --> 00:00:02.500\nsolo\n'), [{ start: 1, end: 2.5, text: 'solo' }]);
});
test('parses WebVTT: header, identifiers, short timestamps, settings, NOTE blocks', () => {
  const vtt = 'WEBVTT - demo\n\nNOTE esto es un comentario\n\nintro\n00:01.000 --> 00:02.000 align:start position:0%\nHola\n\n00:00:03.000 --> 00:00:04.000\nChau\n';
  assert.deepEqual(parseCues(vtt), [{ start: 1, end: 2, text: 'Hola' }, { start: 3, end: 4, text: 'Chau' }]);
});
test('strips tags like <i>, <c.x> and {\\an8}', () => {
  const cues = parseCues('1\n00:00:01,000 --> 00:00:02,000\n{\\an8}<i>Hola</i> <c.yellow>amigo</c>\n');
  assert.deepEqual(cues, [{ start: 1, end: 2, text: 'Hola amigo' }]);
});
test('ignores malformed cues and keeps the valid ones', () => {
  const srt = '1\n00:00:01,000 --> nonsense\nmalo\n\n2\n00:00:05,000 --> 00:00:04,000\nreversed\n\n3\n00:00:06,000 --> 00:00:07,000\n\n\n4\n00:00:08,000 --> 00:00:09,000\nbueno\n\nrandom text without timing\n';
  assert.deepEqual(parseCues(srt), [{ start: 8, end: 9, text: 'bueno' }]);
});
test('a file with no valid cues yields an empty list', () => {
  assert.deepEqual(parseCues('hola\n\nmundo'), []);
  assert.deepEqual(parseCues(''), []);
});
test('cues come back sorted by start time', () => {
  const out = parseCues('1\n00:00:05,000 --> 00:00:06,000\nb\n\n2\n00:00:01,000 --> 00:00:02,000\na\n');
  assert.deepEqual(out.map(c => c.text), ['a', 'b']);
});

// ---------- position and size ----------
test('position y table depends on the aspect', () => {
  assert.equal(posY('bottom', true), .74); assert.equal(posY('bottom', false), .85);
  assert.equal(posY('middle', true), .5); assert.equal(posY('middle', false), .5);
  assert.equal(posY('top', true), .18); assert.equal(posY('top', false), .18);
  assert.equal(posY(undefined, true), .74); assert.equal(posY('weird', false), .85);
});
test('size table depends on the aspect', () => {
  assert.equal(sizeValue('small', true), .035); assert.equal(sizeValue('medium', true), .045); assert.equal(sizeValue('large', true), .06);
  assert.equal(sizeValue('small', false), .045); assert.equal(sizeValue('medium', false), .06); assert.equal(sizeValue('large', false), .075);
});
test('active size matches a preset, defaults to medium, and is null for custom values', () => {
  assert.equal(activeSize(.06, true), 'large');
  assert.equal(activeSize(.06, false), 'medium');
  assert.equal(activeSize(undefined, true), 'medium');
  assert.equal(activeSize(.052, true), null);
  assert.equal(activeSize(.0451, true), 'medium');
});
test('active position follows the caption clips, or the stored choice when there are none', () => {
  assert.equal(activePos([], true, undefined), 'bottom');
  assert.equal(activePos([], true, 'top'), 'top');
  assert.equal(activePos([.18, .18], true, undefined), 'top');
  assert.equal(activePos([.74, .74], true, 'top'), 'bottom');
  assert.equal(activePos([.85], false, undefined), 'bottom');
  assert.equal(activePos([.74], false, undefined), null);
  assert.equal(activePos([.18, .5], true, undefined), null);
});

// ---------- preset sample ----------
test('sample style reflects font, colours, outline and box of a preset', () => {
  const s = sampleStyle({ font: 'Impact', base: '#ffffff', hl: '#ffe14a', out: '#000000', ow: .1, upper: true, box: true });
  assert.equal(s.fontFamily, '"Impact",Arial');
  assert.equal(s.color, '#ffffff');
  assert.ok(s.WebkitTextStroke.includes('#000000'));
  assert.equal(s.textTransform, 'uppercase');
  assert.ok(s.background && s.background !== 'transparent');
  const plain = sampleStyle({ font: 'Arial', base: '#fff', out: '#000', ow: 0 });
  assert.equal(plain.background, 'transparent');
  assert.equal(plain.WebkitTextStroke, '0');
  assert.equal(plain.textTransform, 'none');
});
