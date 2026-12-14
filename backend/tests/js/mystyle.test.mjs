// "Mi estilo": capture, apply and file format (creator-tools S2).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { captureStyle, applyStyle, styleFile, parseStyleFile } from '../../app/static/js/mystyle.js';

const project = () => ({
  aspect: '9:16', captionStyle: { font: 'Arial', base: '#ffffff', size: .045 },
  clips: [
    { id: 'v', type: 'video' },
    { id: 't1', type: 'text', text: { content: 'Hola', font: 'Arial', size: .05, color: '#ffffff', anim: 'none', bold: false } },
    { id: 't2', type: 'text', text: { content: 'TÍTULO', font: 'Impact', size: .09, color: '#ff0000', anim: 'pop', bold: true } },
  ],
});

test('capture takes format, caption style, the selected text look (without content) and silence settings', () => {
  const p = project();
  const data = captureStyle(p, 't2', { silence: { noise_db: -40, min_dur: .8, pad: .1 } });
  assert.deepEqual(data, {
    aspect: '9:16', captionStyle: { font: 'Arial', base: '#ffffff', size: .045 },
    text: { font: 'Impact', size: .09, color: '#ff0000', anim: 'pop', bold: true },
    silence: { noise_db: -40, min_dur: .8, pad: .1 },
  });
  assert.notEqual(data.captionStyle, p.captionStyle);
});

test('capture without a selected text uses the first text clip, then the saved text default', () => {
  assert.equal(captureStyle(project(), 'v', {}).text.font, 'Arial');
  const noText = { aspect: '16:9', captionStyle: {}, clips: [] };
  assert.deepEqual(captureStyle(noText, null, { textStyle: { font: 'Georgia' } }).text, { font: 'Georgia' });
  assert.equal('text' in captureStyle(noText, null, {}), false);
  assert.equal('silence' in captureStyle(noText, null, {}), false);
});

test('apply sets format and captions and restyles every text without touching content or size', () => {
  const p = project();
  const n = applyStyle(p, { aspect: '16:9', captionStyle: { font: 'Impact', base: '#ffe14a' },
    text: { font: 'Georgia', color: '#00ff00', size: .2, anim: 'fade' } });
  assert.equal(n, 2);
  assert.equal(p.aspect, '16:9');
  assert.deepEqual(p.captionStyle, { font: 'Impact', base: '#ffe14a', size: .045 });
  assert.deepEqual(p.clips[1].text, { content: 'Hola', font: 'Georgia', size: .05, color: '#00ff00', anim: 'fade', bold: false });
  assert.equal(p.clips[2].text.content, 'TÍTULO');
  assert.equal(p.clips[2].text.size, .09);
});

test('a partial style only changes what it contains', () => {
  const p = project();
  assert.equal(applyStyle(p, { aspect: '1:1' }), 0);
  assert.equal(p.aspect, '1:1');
  assert.deepEqual(p.captionStyle, project().captionStyle);
  assert.deepEqual(p.clips, project().clips);
});

test('style files round-trip and foreign or broken files are rejected', () => {
  const data = { aspect: '9:16' };
  assert.deepEqual(parseStyleFile(styleFile('Reels', data)), { name: 'Reels', data });
  for (const bad of ['{', '[]', '{"name":"x","data":{}}', '{"clipforge_style":2,"name":"x","data":{}}', '{"clipforge_style":1,"name":"","data":{}}', '{"clipforge_style":1,"name":"x","data":[]}'])
    assert.throws(() => parseStyleFile(bad), { message: 'Ese archivo no es un estilo de ClipForge válido.' }, bad);
  assert.throws(() => parseStyleFile('x'.repeat(70000)), { message: 'Ese archivo no es un estilo de ClipForge válido.' });
});
