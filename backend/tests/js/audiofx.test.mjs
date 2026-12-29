import test from 'node:test';
import assert from 'node:assert/strict';
import { dbToLinear, linearToDb, sliderToDb, dbToSlider, volToSlider, sliderToVol, formatDb, parseDb, fadeCurve, cleanAudio, hasRenderedAudioFx, effectUsesAmount, EFFECTS, MARKS, MAX_VOL } from '../../app/static/js/audiofx.js';

const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} !~ ${b}`);

test('0 dB is 1.0, -6 dB about 0.501, silence is -Infinity', () => {
  assert.equal(dbToLinear(0), 1); close(dbToLinear(-6), 0.501187, 1e-5); close(dbToLinear(6), 1.995262, 1e-5);
  assert.equal(dbToLinear(-Infinity), 0); assert.equal(linearToDb(0), -Infinity); assert.equal(linearToDb(1), 0);
});
test('slider scale hits every mark and is monotonic', () => {
  assert.equal(sliderToDb(0), -Infinity); assert.equal(sliderToDb(1), 6);
  for (const m of MARKS) close(sliderToDb(dbToSlider(m)), m, 1e-9);
  let last = -Infinity;
  for (let p = 0; p <= 1; p += .01) { const d = sliderToDb(p); assert.ok(d >= last); last = d; }
});
test('volume round-trips through the slider and never exceeds the maximum', () => {
  for (const v of [0.25, 0.5, 1, 1.5]) close(sliderToVol(volToSlider(v)), v, 1e-6);
  assert.equal(volToSlider(0), 0); assert.ok(sliderToVol(1) <= MAX_VOL);
});
test('formatDb', () => {
  assert.equal(formatDb(1), '0.0'); assert.equal(formatDb(0), '−∞'); assert.equal(formatDb(0.5011872), '−6.0'); assert.equal(formatDb(2), '+6.0');
});
test('parseDb accepts typed levels and rejects junk', () => {
  close(parseDb('-6'), 0.501187, 1e-5); close(parseDb('−6 dB'), 0.501187, 1e-5); close(parseDb('+3,5'), dbToLinear(3.5), 1e-9);
  assert.equal(parseDb('-inf'), 0); assert.equal(parseDb('0'), 1); assert.equal(parseDb('+20'), MAX_VOL);
  assert.equal(parseDb('abc'), null); assert.equal(parseDb(''), null); assert.equal(parseDb('1e3'), null);
});
test('fadeCurve ramps in and out linearly', () => {
  const pts = fadeCurve(4, 1, 2, 4);
  assert.deepEqual(pts.map(p => p[0]), [0, 1, 2, 3, 4]);
  assert.deepEqual(pts.map(p => p[1]), [0, 1, 1, 0.5, 0]);
  assert.ok(fadeCurve(4, 0, 0).every(p => p[1] === 1));
  assert.ok(fadeCurve(1, 5, 5).every(p => p[1] >= 0 && p[1] <= 1));
});
test('cleanAudio mirrors the server validation', () => {
  assert.deepEqual(cleanAudio(undefined), { pitchWithSpeed: false, normalize: false, denoise: false, voice: false, effect: 'none', amount: .5 });
  const a = cleanAudio({ normalize: 'yes', denoise: true, effect: 'flanger', amount: 9, voice: 1 });
  assert.equal(a.normalize, false); assert.equal(a.denoise, true); assert.equal(a.voice, false); assert.equal(a.effect, 'none'); assert.equal(a.amount, 1);
  assert.equal(cleanAudio({ amount: NaN }).amount, .5); assert.equal(cleanAudio({ effect: 'echo' }).effect, 'echo'); assert.equal(cleanAudio([]).effect, 'none');
});
test('effect catalog and rendered-fx flag', () => {
  assert.deepEqual(EFFECTS.map(e => e[0]), ['none', 'echo', 'reverb', 'phone', 'radio', 'deep', 'high', 'robot']);
  assert.ok(effectUsesAmount('echo')); assert.ok(!effectUsesAmount('phone')); assert.ok(!effectUsesAmount('zzz'));
  assert.ok(!hasRenderedAudioFx({})); assert.ok(!hasRenderedAudioFx({ audio: { pitchWithSpeed: true } })); assert.ok(hasRenderedAudioFx({ audio: { voice: true } }));
});

import { peakDb, meterFraction, meterColor, newMeter, stepMeter, METER_HOLD_MS } from '../../app/static/js/audiofx.js';
test('peakDb of a block', () => {
  assert.equal(peakDb([0, 0, 0]), -Infinity); close(peakDb([0, -0.5, 0.25]), -6.0206, 1e-3); close(peakDb(new Float32Array([1, -1])), 0, 1e-9);
});
test('meter scale runs 0 dB at the top to -60 dB at the bottom, green below -12, yellow to -6, red above', () => {
  assert.equal(meterFraction(0), 1); assert.equal(meterFraction(-60), 0); assert.equal(meterFraction(-Infinity), 0); close(meterFraction(-30), .5);
  assert.equal(meterColor(-20), 'green'); assert.equal(meterColor(-12), 'yellow'); assert.equal(meterColor(-6), 'yellow'); assert.equal(meterColor(-3), 'red');
});
test('meter attacks instantly, falls steadily, holds the peak for one second, and returns to idle', () => {
  const s = newMeter();
  stepMeter(s, -10, 1000); assert.equal(s.level, -10); assert.equal(s.peak, -10);
  stepMeter(s, -Infinity, 1100); assert.ok(s.level < -10 && s.level > -20); assert.equal(s.peak, -10);
  stepMeter(s, -Infinity, 1000 + METER_HOLD_MS - 1); assert.equal(s.peak, -10);
  stepMeter(s, -Infinity, 2500); assert.ok(s.peak < -10);
  stepMeter(s, -Infinity, 6000); assert.equal(s.level, -Infinity); assert.equal(s.peak, -Infinity);
});

import { voiceTargets, cleanVoicePatch, isVoiceClean } from '../../app/static/js/audiofx.js';

test('Limpiar voz works on the selected clip with sound, else on every video with sound', () => {
  const sound = c => c.sound;
  const clips = [{ id: 'v1', type: 'video', sound: true }, { id: 'v2', type: 'video', sound: false },
    { id: 'm', type: 'audio', sound: true }, { id: 'v3', type: 'video', sound: true, mute: true }, { id: 't', type: 'text' }];
  assert.deepEqual(voiceTargets(clips, 'm', sound).map(c => c.id), ['m']);           // a selected music/voice-over clip
  assert.deepEqual(voiceTargets(clips, 'v1', sound).map(c => c.id), ['v1']);
  assert.deepEqual(voiceTargets(clips, null, sound).map(c => c.id), ['v1']);         // no music, no silent or muted videos
  assert.deepEqual(voiceTargets(clips, 't', sound).map(c => c.id), ['v1']);          // a selected text falls back to all
  assert.deepEqual(voiceTargets(clips, 'v2', sound).map(c => c.id), ['v1']);
});

test('the cleanup turns on noise reduction, voice and loudness and keeps the other audio settings', () => {
  const a = cleanVoicePatch({ vol: .8, effect: 'echo', denoise: false });
  assert.deepEqual(a, { vol: .8, effect: 'echo', denoise: true, voice: true, normalize: true });
  assert.equal(isVoiceClean({ audio: a }), true);
  assert.equal(isVoiceClean({ audio: { denoise: true, voice: true } }), false);
  assert.equal(isVoiceClean({}), false);
});
