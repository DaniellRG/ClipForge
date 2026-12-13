// Cut list export/import (S34): pure formatting and parsing.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { toCSV, toEDL, parseCutList, matchAssets, timecode } from '../../app/static/js/cutlist.js';

const assets = [
  { id: 1, name: 'Entrevista.mp4', kind: 'video' },
  { id: 2, name: '=SUM(A1).mp4', kind: 'video' },
  { id: 3, name: 'Música, final.mp3', kind: 'audio' },
];
const project = {
  name: 'Demo', fps: 30,
  tracks: [{ id: 'v1', kind: 'video', name: 'Video 1' }, { id: 'a1', kind: 'audio', name: 'Audio 1' }, { id: 't1', kind: 'text', name: 'Texto 1' }],
  clips: [
    { id: 'b', track: 'v1', type: 'video', asset: 2, start: 5, dur: 2, in: 10, speed: 2 },
    { id: 'a', track: 'v1', type: 'video', asset: 1, start: 0, dur: 5, in: 1.5 },
    { id: 'm', track: 'a1', type: 'audio', asset: 3, start: 0, dur: 7, in: 0 },
    { id: 't', track: 't1', type: 'text', start: 0, dur: 3 },
  ],
};

test('CSV lists media clips by start, escapes names and neutralises formulas', () => {
  assert.equal(toCSV(project, assets),
    'track,kind,source,in,out,start,speed\r\n' +
    'Video 1,video,Entrevista.mp4,1.5,6.5,0,1\r\n' +
    'Audio 1,audio,"Música, final.mp3",0,7,0,1\r\n' +
    "Video 1,video,'=SUM(A1).mp4,10,14,5,2\r\n");
});

test('timecode uses whole frames at the project rate', () => {
  assert.equal(timecode(0, 30), '00:00:00:00');
  assert.equal(timecode(3661.5, 30), '01:01:01:15');
  assert.equal(timecode(1 / 25, 25), '00:00:00:01');
});

test('EDL has one CMX3600 event per media clip with its source name', () => {
  const edl = toEDL(project, assets).split('\r\n');
  assert.equal(edl[0], 'TITLE: Demo');
  assert.equal(edl[1], 'FCM: NON-DROP FRAME');
  assert.equal(edl[3], '001  AX       V     C        00:00:01:15 00:00:06:15 00:00:00:00 00:00:05:00');
  assert.equal(edl[4], '* FROM CLIP NAME: Entrevista.mp4');
  assert.equal(edl[6], '002  AX       A     C        00:00:00:00 00:00:07:00 00:00:00:00 00:00:07:00');
});

test('exported CSV and EDL parse back to the same cuts', () => {
  const csv = parseCutList(toCSV(project, assets), 'cortes.csv');
  assert.deepEqual(csv.map(r => [r.track, r.kind, r.source, r.in, r.out, r.start, r.speed]), [
    ['Video 1', 'video', 'Entrevista.mp4', 1.5, 6.5, 0, 1],
    ['Audio 1', 'audio', 'Música, final.mp3', 0, 7, 0, 1],
    ['Video 1', 'video', '=SUM(A1).mp4', 10, 14, 5, 2],
  ]);
  const edl = parseCutList(toEDL(project, assets), 'cortes.edl', 30);
  assert.deepEqual(edl.map(r => [r.kind, r.source, r.in, r.out, r.start]), [
    ['video', 'Entrevista.mp4', 1.5, 6.5, 0], ['audio', 'Música, final.mp3', 0, 7, 0], ['video', '=SUM(A1).mp4', 10, 12, 5],
  ]);
});

test('semicolon CSV with decimal commas (spreadsheet in Spanish) is accepted; optional columns default', () => {
  const rows = parseCutList('source;in;out;start\r\nEntrevista.mp4;1,5;3;0\r\n', 'x.csv');
  assert.deepEqual(rows, [{ track: null, kind: 'video', source: 'Entrevista.mp4', in: 1.5, out: 3, start: 0, speed: 1 }]);
});

test('EDL record times start at zero even when the list starts at 01:00:00:00', () => {
  const text = 'TITLE: X\nFCM: NON-DROP FRAME\n\n001  AX V C 00:00:02:00 00:00:04:00 01:00:00:00 01:00:02:00\n* FROM CLIP NAME: Entrevista.mp4\n' +
    '002  AX V C 00:00:10:00 00:00:11:00 01:00:02:00 01:00:03:00\n';
  assert.deepEqual(parseCutList(text, 'x.edl', 25).map(r => [r.source, r.in, r.out, r.start]),
    [['Entrevista.mp4', 2, 4, 0], ['AX', 10, 11, 2]]);
});

test('malformed files are rejected whole with the line number', () => {
  const bad = [
    ['source,in,out,start\nA,1,0.5,0\n', 'Línea 2: la salida debe ser mayor que la entrada.'],
    ['source,in,out,start\nA,-1,2,0\n', 'Línea 2: los tiempos deben ser números de 0 o más.'],
    ['source,in,out,start\nA,x,2,0\n', 'Línea 2: los tiempos deben ser números de 0 o más.'],
    ['source,in,out,start,speed\nA,0,2,0,50\n', 'Línea 2: la velocidad debe estar entre 0,1 y 16.'],
    ['source,in,out,start\n,0,2,0\n', 'Línea 2: falta el nombre del medio.'],
    ['name,from,to\nA,0,2\n', 'El CSV necesita las columnas source, in, out y start.'],
    ['hola\n', 'No reconozco el formato. Usá un CSV o una EDL CMX3600.'],
    ['TITLE: X\n001  AX V C 00:00:02:00 00:00:01:00 00:00:00:00 00:00:01:00\n', 'Línea 2: la salida debe ser mayor que la entrada.'],
  ];
  for (const [text, msg] of bad) assert.throws(() => parseCutList(text, 'f.csv'), { message: msg }, text);
});

test('size and cut count limits', () => {
  assert.throws(() => parseCutList('x'.repeat(1_000_001), 'f.csv'), { message: 'El archivo es demasiado grande (máximo 1 MB).' });
  const many = 'source,in,out,start\n' + 'A,0,1,0\n'.repeat(2001);
  assert.throws(() => parseCutList(many, 'f.csv'), { message: 'La lista tiene más de 2000 cortes.' });
  assert.throws(() => parseCutList('source,in,out,start\n', 'f.csv'), { message: 'La lista no tiene cortes.' });
});

test('sources match library media by exact name, then ignoring case; the rest are reported', () => {
  const rows = parseCutList('source,in,out,start\nentrevista.MP4,0,1,0\nfalta.mov,0,1,1\nfalta.mov,0,1,2\n../../etc/passwd,0,1,3\n', 'f.csv');
  const { placed, missing } = matchAssets(rows, assets);
  assert.deepEqual(placed.map(p => p.asset.id), [1]);
  assert.deepEqual(missing, ['falta.mov', '../../etc/passwd']);
});

// Verifier findings (L65).
test('times above 24 hours are rejected', () => {
  const msg = 'Línea 2: los tiempos no pueden superar 24 horas.';
  assert.throws(() => parseCutList('track,kind,source,in,out,start,speed\n,video,a.mp4,0,5,99999999999,1', 'f.csv'), { message: msg });
  assert.throws(() => parseCutList('track,kind,source,in,out,start,speed\n,image,a.png,0,1' + '0'.repeat(300) + ',0,1', 'f.csv'), { message: msg });
});

test('an EDL frame field at or above the frame rate is rejected', () => {
  assert.throws(() => parseCutList('TITLE: x\n001  AX       V     C        00:00:01:29 00:00:03:00 00:00:00:00 00:00:02:00\n* FROM CLIP NAME: a', 'x.edl', 25),
    { message: 'Línea 2: el timecode tiene un cuadro fuera de rango para 25 fps.' });
});

test('a CSV whose track is named "TITLE: ..." is still read as CSV', () => {
  const rows = parseCutList('track,source,in,out,start\nTITLE: intro,a.mp4,0,1,0\n', 'f.csv');
  assert.deepEqual(rows.map(r => [r.track, r.source]), [['TITLE: intro', 'a.mp4']]);
});
