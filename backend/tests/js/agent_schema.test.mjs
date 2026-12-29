import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { TOOLS, validateCall, MAX_CALLS_PER_RUN } from '../../app/static/js/agent_schema.js';
import { FILTERS, VFX_TYPES } from '../../app/static/js/effects.js';
import { TEXT_STYLES } from '../../app/static/js/textstyles.js';
import { SFX_NAMES } from '../../app/static/js/sfx.js';

const read = path => readFileSync(new URL(`../../app/${path}`, import.meta.url), 'utf8');
const tool = name => TOOLS.find(t => t.name === name);
const prop = (name, key) => tool(name).parameters.properties[key];

const NAMES = ['split_clip', 'delete_range', 'remove_silences', 'remove_retakes', 'add_captions', 'set_caption_style', 'add_text',
  'add_voiceover', 'add_sound_effect', 'auto_zoom', 'reframe_follow_speaker', 'clean_voice', 'set_filter', 'set_effect', 'set_speed',
  'set_fades', 'set_volume', 'set_aspect', 'set_layout', 'auto_pace', 'select_clip', 'get_project', 'read_transcript', 'find_scenes', 'find_strong_moments', 'find_best_clips', 'add_clip'];

test('the catalog holds exactly the edit tools and the inspection tools', () => {
  assert.deepEqual(TOOLS.map(t => t.name).sort(), [...NAMES].sort());
  assert.equal(MAX_CALLS_PER_RUN, 40);
});

test('every tool has a valid name, a description and a closed object schema', () => {
  for (const t of TOOLS) {
    assert.match(t.name, /^[a-z][a-z0-9_]{1,40}$/);
    assert.ok(t.description.length > 10, t.name);
    assert.equal(t.parameters.type, 'object', t.name);
    assert.equal(t.parameters.additionalProperties, false, t.name);
    for (const key of t.parameters.required) assert.ok(key in t.parameters.properties, `${t.name}.${key}`);
  }
});

test('ids match the source lists', () => {
  const presets = read('ai.py').split('CAPTION_PRESETS = {')[1].split('\n}')[0];
  const presetIds = [...presets.matchAll(/^\s*"([a-z_0-9]+)":/gm)].map(m => m[1]);
  const aspects = read('static/js/store.js').match(/ASPECTS = \{(.*)\};/)[1];
  assert.deepEqual([...prop('set_caption_style', 'preset').enum].sort(), presetIds.sort());
  assert.deepEqual(prop('set_aspect', 'aspect').enum, [...aspects.matchAll(/'(\d+:\d+)':/g)].map(m => m[1]));
  assert.deepEqual(prop('add_text', 'style').enum, TEXT_STYLES.map(s => s.id));
  assert.deepEqual(prop('set_filter', 'filter').enum, FILTERS.map(f => f.id));
  assert.deepEqual(prop('set_effect', 'effect').enum, VFX_TYPES);
  assert.deepEqual(prop('add_sound_effect', 'name').enum, SFX_NAMES);
});

const rejected = (name, args, pattern) => {
  const r = validateCall(name, args);
  assert.equal(r.ok, false, `${name} ${JSON.stringify(args)}`);
  assert.match(r.error, pattern);
};

test('rejects an unknown tool', () => {
  rejected('export_video', {}, /herramienta/);
  rejected('toString', {}, /herramienta/);
});

test('rejects a missing required argument or a non-object', () => {
  rejected('split_clip', { clip_id: 'a' }, /Falta.*at/);
  rejected('split_clip', undefined, /Falta/);
  rejected('split_clip', { clip_id: '  ', at: 1 }, /Falta.*clip_id/);
  rejected('split_clip', [1], /objeto/);
});

test('rejects a wrong type', () => {
  rejected('split_clip', { clip_id: 'a', at: '3' }, /número/);
  rejected('split_clip', { clip_id: 'a', at: NaN }, /número/);
  rejected('split_clip', { clip_id: 7, at: 3 }, /texto/);
  rejected('set_volume', { clip_id: 'a', mute: 'yes' }, /verdadero/);
});

test('rejects a value outside an enum', () => {
  rejected('auto_zoom', { clip_id: 'a', intensity: 'extremo' }, /suave, medio, fuerte/);
});

test('clamps numbers to the documented ranges', () => {
  assert.equal(validateCall('set_speed', { clip_id: 'a', speed: 90 }).args.speed, 4);
  assert.equal(validateCall('set_speed', { clip_id: 'a', speed: 0 }).args.speed, .25);
  assert.equal(validateCall('split_clip', { clip_id: 'a', at: -5 }).args.at, 0);
  assert.deepEqual(validateCall('set_fades', { clip_id: 'a', fade_in: 9, fade_out: -1 }).args, { clip_id: 'a', fade_in: 2, fade_out: 0 });
});

test('drops unknown keys', () => {
  assert.deepEqual(validateCall('select_clip', { clip_id: 'a', path: 'C:/x' }), { ok: true, args: { clip_id: 'a' } });
});

test('limits the length of text arguments', () => {
  const voice = n => validateCall('add_voiceover', { text: 'a'.repeat(n), at: 0 });
  const text = n => validateCall('add_text', { text: 'a'.repeat(n), at: 0, duration: 2, style: 'simple' });
  assert.equal(voice(5000).ok, true);
  assert.equal(voice(5001).ok, false);
  assert.equal(text(200).ok, true);
  assert.equal(text(201).ok, false);
  rejected('select_clip', { clip_id: 'a', note: 'a'.repeat(20001) }, /20000/);
});

test('checks the rules that involve two arguments', () => {
  rejected('delete_range', { clip_id: 'a', from: 4, to: 4 }, /mayor/);
  rejected('set_volume', { clip_id: 'a' }, /volume.*mute/);
  rejected('set_caption_style', {}, /preset.*emojis/);
  assert.equal(validateCall('set_caption_style', { emojis: false }).ok, true);
  assert.equal(validateCall('clean_voice', {}).ok, true);
});
