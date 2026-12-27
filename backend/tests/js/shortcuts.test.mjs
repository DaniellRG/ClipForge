import test from 'node:test';
import assert from 'node:assert/strict';
import { SHORTCUTS, GROUPS, comboOf, findShortcut, keyLabel, prettyCombo, helpRows, setRecordShortcut } from '../../app/static/js/shortcuts.js';

const ev = (key, mods = {}) => ({ key, code: mods.code || '', ctrlKey: !!mods.ctrl, metaKey: !!mods.meta, altKey: !!mods.alt, shiftKey: !!mods.shift });

test('combos are canonical: modifiers first, letters upper-case, named keys', () => {
  assert.equal(comboOf(ev('z', { ctrl: true })), 'Ctrl+Z');
  assert.equal(comboOf(ev('Z', { ctrl: true, shift: true })), 'Ctrl+Shift+Z');
  assert.equal(comboOf(ev('z', { meta: true })), 'Ctrl+Z');                 // Cmd on a Mac keyboard
  assert.equal(comboOf(ev(' ')), 'Space');
  assert.equal(comboOf(ev('+', { shift: true })), '+');                     // Shift is how "+" is typed
  assert.equal(comboOf(ev('?', { shift: true })), 'Shift+?');
  assert.equal(comboOf(ev('¡', { alt: true, code: 'Digit1' })), 'Alt+1');   // layout-independent panel keys
  assert.equal(comboOf(ev('F', { shift: true })), 'Shift+F');
});

test('every existing shortcut keeps working', () => {
  const id = (key, mods) => (findShortcut(ev(key, mods)) || {}).id;
  assert.equal(id('s', { ctrl: true }), 'save');
  assert.equal(id('k', { ctrl: true }), 'palette');
  assert.equal(id('z', { ctrl: true }), 'undo');
  assert.equal(id('Z', { ctrl: true, shift: true }), 'redo');
  assert.equal(id('y', { ctrl: true }), 'redo');
  assert.equal(id('a', { ctrl: true }), 'selectAll');
  assert.equal(id('d', { ctrl: true }), 'clip:duplicate');
  assert.equal(id('c', { ctrl: true }), 'clip:copy');
  assert.equal(id('v', { ctrl: true }), 'clip:paste');
  assert.equal(id('b', { ctrl: true }), 'split');
  assert.equal(id('s'), 'split');
  assert.equal(id('q'), 'clip:trimLeft');
  assert.equal(id('w'), 'clip:trimRight');
  assert.equal(id('f'), 'clip:freeze');
  assert.equal(id('m'), 'clip:mute');
  assert.equal(id(' '), 'play');
  assert.equal(id('Delete'), 'delete');
  assert.equal(id('Backspace', { shift: true }), 'rippleDelete');
  assert.equal(id('ArrowLeft'), 'frameBack');
  assert.equal(id('ArrowRight', { shift: true }), 'secFwd');
  assert.equal(id('Home'), 'start');
  assert.equal(id('End'), 'end');
  assert.equal(id('+'), 'zoomIn');
  assert.equal(id('='), 'zoomIn');
  assert.equal(id('-'), 'zoomOut');
  assert.equal(id('Escape'), 'deselect');
});

test('new shortcuts: fullscreen, panels, export, edit points', () => {
  const id = (key, mods) => (findShortcut(ev(key, mods)) || {}).id;
  assert.equal(id('F', { shift: true }), 'fullscreen');
  assert.equal(id('f'), 'clip:freeze');                                   // plain F is still freeze
  assert.equal(id('1', { alt: true, code: 'Digit1' }), 'tab:media');
  assert.equal(id('0', { alt: true, code: 'Digit0' }), 'tab:tpl');
  assert.equal(id('e', { ctrl: true }), 'export');
  assert.equal(id('ArrowUp'), 'prevEdit');
  assert.equal(id('F1'), 'help');
  assert.equal(id('x'), undefined);
});

test('inside a text field only save and palette fire', () => {
  assert.equal(findShortcut(ev('s', { ctrl: true }), { typing: true }).id, 'save');
  assert.equal(findShortcut(ev('k', { ctrl: true }), { typing: true }).id, 'palette');
  assert.equal(findShortcut(ev('s'), { typing: true }), null);
  assert.equal(findShortcut(ev('z', { ctrl: true }), { typing: true }), null);  // the field's own undo
});

test('ids and combos are unique and every shortcut has a known group', () => {
  assert.equal(new Set(SHORTCUTS.map(s => s.id)).size, SHORTCUTS.length);
  for (const s of SHORTCUTS) assert.ok(GROUPS.includes(s.group), s.id);
});

test('labels for tooltips and the Help dialog', () => {
  assert.equal(prettyCombo('Space'), 'Espacio');
  assert.equal(prettyCombo('Shift+ArrowLeft'), 'Shift+←');
  assert.equal(prettyCombo('+'), '+');
  assert.equal(keyLabel('undo'), 'Ctrl+Z');
  assert.equal(keyLabel('nope'), '');
  const rows = helpRows();
  assert.deepEqual(rows.map(r => r.group), GROUPS);
  assert.ok(rows.every(r => r.items.length > 0));
  assert.deepEqual(rows.find(r => r.group === 'Edición').items.find(i => i.label === 'Rehacer').keys, ['Ctrl+Shift+Z', 'Ctrl+Y']);
});

test('recording row: shown in Help, dispatched in the page only when asked to', () => {
  const press = () => findShortcut(ev('r', { ctrl: true, alt: true }), { typing: true });
  const keys = () => helpRows().find(r => r.group === 'Grabación').items[0].keys;
  assert.equal(press(), null);                       // Windows: the backend owns the global hotkey
  assert.deepEqual(keys(), ['Ctrl+Alt+R']);
  setRecordShortcut('Ctrl+Shift+F9', false);
  assert.deepEqual(keys(), ['Ctrl+Shift+F9']);
  assert.equal(findShortcut(ev('F9', { ctrl: true, shift: true })), null);
  setRecordShortcut('Ctrl+Alt+R', true);             // browser fallback: the page handles it
  assert.equal(press().id, 'record');
  setRecordShortcut('Ctrl+S', true);                 // never steals an existing shortcut
  assert.equal(findShortcut(ev('s', { ctrl: true })).id, 'save');
  assert.equal(press(), null);
  setRecordShortcut('Ctrl+Alt+R', false);
});
