import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { WELCOME, WHATS_NEW, tourFor, doneState, cmpVersion } from '../../app/static/js/tour_steps.js';

test('cmpVersion orders dotted versions numerically', () => {
  assert.ok(cmpVersion('1.0.10', '1.0.9') > 0);
  assert.ok(cmpVersion('1.0.25', '1.0.25') === 0);
  assert.ok(cmpVersion('1.0.3', '1.1') < 0);
});

test('a first-time user gets the welcome tour', () => {
  const t = tourFor(null, false, '1.0.26');
  assert.equal(t.kind, 'welcome');
  assert.deepEqual(t.steps, WELCOME);
});

test('after finishing or skipping, nothing shows until a feature release', () => {
  const state = doneState('1.0.26');
  assert.deepEqual(state, { welcome: true, seen: '1.0.26' });
  assert.equal(tourFor(state, true, '1.0.26'), null);
});

test('an update shows the news of every feature release since the last one seen', () => {
  const t = tourFor({ welcome: true, seen: '1.0.23' }, true, '1.0.26');
  assert.equal(t.kind, 'new');
  assert.deepEqual(t.steps, [...WHATS_NEW['1.0.24'], ...WHATS_NEW['1.0.25'], ...WHATS_NEW['1.0.26']]);
  assert.equal(tourFor({ welcome: true, seen: '1.0.25' }, true, '1.0.26').steps.length, WHATS_NEW['1.0.26'].length);
});

test('a maintenance release has no news, so nothing shows', () => {
  assert.equal(WHATS_NEW['1.0.27'], undefined);
  assert.equal(tourFor({ welcome: true, seen: '1.0.26' }, true, '1.0.27'), null);
});

test('someone who used the app before the tour existed sees only the news, not the welcome', () => {
  const t = tourFor(null, '1.0.25', '1.0.26');
  assert.equal(t.kind, 'new');
  assert.deepEqual(t.steps, WHATS_NEW['1.0.26']);
});

test('every step has a title, a short text and a target that exists in the page', () => {
  const html = readFileSync(new URL('../../app/static/index.html', import.meta.url), 'utf8');
  const lib = readFileSync(new URL('../../app/static/js/library.js', import.meta.url), 'utf8');
  for (const s of [...WELCOME, ...Object.values(WHATS_NEW).flat()]) {
    assert.ok(s.title && s.text && s.text.length <= 260, s.title);
    if (!s.target) continue;
    const id = s.target.match(/^#([a-z-]+)/), tab = s.target.match(/data-tab="([a-z]+)"/);
    if (id) assert.ok(html.includes(`id="${id[1]}"`), s.target);
    if (tab) assert.ok(lib.includes(`['${tab[1]}',`), s.target);
  }
});
