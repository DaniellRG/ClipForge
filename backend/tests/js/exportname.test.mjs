// Default file name offered by the export dialog. Run: node --test backend/tests/js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { defaultExportName } from '../../app/static/js/exportname.js';

const assets = [{ id: 1, name: 'Por el cual yo más adelante si me.mp4' }, { id: 2, name: 'musica.mp3' }, { id: 3, name: 'intro.mov' }];

test('uses the name of the media in the first video clip, without its extension', () => {
  const p = { name: 'Proyecto 3', clips: [
    { type: 'audio', asset: 2, start: 0 }, { type: 'video', asset: 3, start: 5 }, { type: 'video', asset: 1, start: 0 }] };
  assert.equal(defaultExportName(p, assets), 'Por el cual yo más adelante si me');
});

test('falls back to the project name when there is no video clip', () => {
  assert.equal(defaultExportName({ name: 'Mi proyecto', clips: [{ type: 'text', start: 0 }] }, assets), 'Mi proyecto');
});

test('falls back to "video" when there is nothing to name it after', () => {
  assert.equal(defaultExportName({ clips: [] }, []), 'video');
});
