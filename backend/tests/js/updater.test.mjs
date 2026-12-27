import test from 'node:test';
import assert from 'node:assert/strict';
import { groupNotes, cleanInline, formatMB, isDismissed, dismiss, manualCheckMessage } from '../../app/static/js/updater.js';

const NOTES = `Esta versión mejora mucho.

## Mejorado
- Exportación **más rápida**
- La [línea de tiempo](https://example.com) responde mejor

## Corregido
- Se perdía el clip al recortar

### Arreglado:
* Error 500 al abrir un archivo borrado
1. Vista previa en blanco

sha256: ${'a'.repeat(64)}`;

test('groupNotes puts Corregido, Arreglado and Mejorado first, in that order', () => {
  const g = groupNotes(NOTES);
  assert.deepEqual(g.sections.map(s => s.title), ['Corregido', 'Arreglado', 'Mejorado']);
  assert.deepEqual(g.sections[0].items, ['Se perdía el clip al recortar']);
  assert.deepEqual(g.sections[1].items, ['Error 500 al abrir un archivo borrado', 'Vista previa en blanco']);
  assert.deepEqual(g.sections[2].items, ['Exportación más rápida', 'La línea de tiempo responde mejor']);
  assert.deepEqual(g.intro, ['Esta versión mejora mucho.']);
});

test('groupNotes never shows the published hash line', () => {
  assert.ok(!JSON.stringify(groupNotes(NOTES)).includes('sha256'));
});

test('groupNotes accepts bold and plain headings, any case or accent', () => {
  const g = groupNotes('**Mejorado**\n- a\n\ncorregido:\n- b\n\n## ARREGLADO\n- c');
  assert.deepEqual(g.sections.map(s => [s.title, s.items]), [['Corregido', ['b']], ['Arreglado', ['c']], ['Mejorado', ['a']]]);
});

test('groupNotes keeps unknown headings after the known ones and drops empty sections', () => {
  const g = groupNotes('## Novedades\n- x\n## Mejorado\n- y\n## Corregido\n');
  assert.deepEqual(g.sections.map(s => s.title), ['Mejorado', 'Novedades']);
});

test('groupNotes without headings keeps everything as intro; empty input is empty', () => {
  assert.deepEqual(groupNotes('- uno\n- dos'), { intro: ['uno', 'dos'], sections: [] });
  assert.deepEqual(groupNotes(''), { intro: [], sections: [] });
  assert.deepEqual(groupNotes(null), { intro: [], sections: [] });
});

test('cleanInline leaves only text: markup and HTML never survive', () => {
  assert.equal(cleanInline('<img src=x onerror=alert(1)>hola'), 'hola');
  assert.equal(cleanInline('**negrita** y `código` y [enlace](http://x)'), 'negrita y código y enlace');
  assert.equal(cleanInline('<script>alert(1)</script>'), 'alert(1)');
});

test('formatMB', () => {
  assert.equal(formatMB(0), '');
  assert.equal(formatMB(5 * 1048576), '5.0 MB');
  assert.equal(formatMB(128 * 1048576), '128 MB');
});

test('a dismissed version is remembered, another version is not', () => {
  assert.equal(isDismissed('1.2.0'), false);
  dismiss('1.2.0');
  assert.equal(isDismissed('1.2.0'), true);
  assert.equal(isDismissed('1.3.0'), false);
});

test('a manual check that is up to date says so, with the version', () => {
  assert.deepEqual(manualCheckMessage({ available: false, current: '1.0.13' }),
    { title: 'Tenés la última versión', text: 'ClipForge Studio 1.0.13 está al día.' });
});

test('a manual check that cannot reach the server says it could not check', () => {
  const m = manualCheckMessage({ available: false, reason: 'unreachable', current: '1.0.12' });
  assert.equal(m.title, 'No se pudo buscar actualizaciones');
  assert.match(m.text, /conexión/);
});

test('a manual check in a development copy explains there is no updater', () => {
  assert.equal(manualCheckMessage({ available: false, reason: 'dev', current: '1.0.13' }).title, 'Actualizaciones desactivadas');
});

test('no message when an update is available or the request failed', () => {
  assert.equal(manualCheckMessage({ available: true, version: '9.9.9' }), null);
  assert.equal(manualCheckMessage(null).title, 'No se pudo buscar actualizaciones');
});
