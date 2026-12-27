import test from 'node:test';
import assert from 'node:assert/strict';
import { hotkeyFromEvent, resolutionOptions, formatElapsed, newRecording } from '../../app/static/js/recorder.js';

const ev = (key, code, mods = {}) => ({ key, code, ctrlKey: !!mods.ctrl, altKey: !!mods.alt, shiftKey: !!mods.shift, metaKey: !!mods.meta });

test('hotkey: modifiers in order Ctrl, Alt, Shift, Win plus a letter, digit or F key', () => {
  assert.equal(hotkeyFromEvent(ev('r', 'KeyR', { ctrl: true, alt: true })), 'Ctrl+Alt+R');
  assert.equal(hotkeyFromEvent(ev('R', 'KeyR', { meta: true, shift: true, alt: true, ctrl: true })), 'Ctrl+Alt+Shift+Win+R');
  assert.equal(hotkeyFromEvent(ev('!', 'Digit1', { ctrl: true, shift: true })), 'Ctrl+Shift+1');
  assert.equal(hotkeyFromEvent(ev('®', 'KeyR', { alt: true })), 'Alt+R');     // layouts that print symbols with Alt
  assert.equal(hotkeyFromEvent(ev('a', 'KeyQ', { ctrl: true })), 'Ctrl+A');   // the printed letter wins (AZERTY)
  assert.equal(hotkeyFromEvent(ev('F9', 'F9')), 'F9');
  assert.equal(hotkeyFromEvent(ev('F24', 'F24', { ctrl: true })), 'Ctrl+F24');
});

test('hotkey: rejects lone modifiers, bare letters and unsupported keys', () => {
  assert.equal(hotkeyFromEvent(ev('Control', 'ControlLeft', { ctrl: true })), null);
  assert.equal(hotkeyFromEvent(ev('r', 'KeyR')), null);                       // a bare letter would be swallowed everywhere
  assert.equal(hotkeyFromEvent(ev(' ', 'Space', { ctrl: true })), null);
  assert.equal(hotkeyFromEvent(ev('F25', 'F25')), null);
  assert.equal(hotkeyFromEvent(ev('Escape', 'Escape', { ctrl: true })), null);
});

test('resolution options: native plus the heights that fit the monitor', () => {
  const values = m => resolutionOptions(m).map(o => o.value);
  assert.deepEqual(values({ width: 1920, height: 1080 }), ['native', 1080, 720]);
  assert.deepEqual(values({ width: 3840, height: 2160 }), ['native', 2160, 1440, 1080, 720]);
  assert.deepEqual(values({ width: 1366, height: 768 }), ['native', 720]);
  assert.equal(resolutionOptions({ width: 2560, height: 1440 })[0].label, 'Nativa (2560×1440)');
  assert.deepEqual(resolutionOptions(null), [{ value: 'native', label: 'Nativa' }]);
});

test('elapsed time reads 00:42 and grows an hour field', () => {
  assert.equal(formatElapsed(0), '00:00');
  assert.equal(formatElapsed(42.9), '00:42');
  assert.equal(formatElapsed(61), '01:01');
  assert.equal(formatElapsed(3723), '1:02:03');
  assert.equal(formatElapsed(undefined), '00:00');
});

test('a finished recording is announced only when its seq grows after startup', () => {
  const last = { seq: 3, asset_id: 7, name: 'grabacion' };
  assert.deepEqual(newRecording(null, { last }), { seen: 3, fresh: null });   // already there at startup
  assert.deepEqual(newRecording(null, { last: null }), { seen: 0, fresh: null });
  assert.deepEqual(newRecording(0, { last: { ...last, seq: 1 } }).fresh.seq, 1);
  assert.deepEqual(newRecording(3, { last }), { seen: 3, fresh: null });
  assert.deepEqual(newRecording(2, { last }), { seen: 3, fresh: last });
  assert.deepEqual(newRecording(3, { last: null }), { seen: 0, fresh: null });  // the app restarted
});
