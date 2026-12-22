import test from 'node:test';
import assert from 'node:assert/strict';
import { OVERLAY_CATEGORIES, overlayTileState, groupOverlays, overlayTarget, overlayTrackFor, overlayVideoItem, overlaySizeText, OVERLAY_TRACK_NAME } from '../../app/static/js/overlays.js';

const pack = (id, category, over = {}) => ({ id, kind: 'overlay', label: id.replace('overlay-', ''), category, size_bytes: 2 * 1048576, available: true, installed: false, ...over });

test('tile state: not installed packs offer the download icon, installed ones apply, unpublished ones wait', () => {
  assert.equal(overlayTileState(pack('overlay-a', 'Luz')), 'downloadable');
  assert.equal(overlayTileState(pack('overlay-a', 'Luz', { installed: true })), 'installed');
  assert.equal(overlayTileState(pack('overlay-a', 'Luz', { available: false })), 'unavailable');
  assert.equal(overlayTileState(null), 'unavailable');
});

test('grouping follows the category order, searches by label without accents and keeps unknown categories last', () => {
  const list = [pack('overlay-nieve', 'Clima', { label: 'Nieve' }), pack('overlay-bokeh', 'Luz', { label: 'Destellos bokeh' }),
    pack('overlay-lluvia', 'Clima', { label: 'Lluvia' }), pack('overlay-x', 'Rara', { label: 'Partículas raras' })];
  assert.deepEqual(OVERLAY_CATEGORIES.map(c => c[0]), ['Clima', 'Luz', 'Retro', 'Partículas', 'Falla', 'Otros']);
  const groups = groupOverlays(list, '');
  assert.deepEqual(groups.map(g => [g.id, g.items.map(i => i.id)]), [['Clima', ['overlay-nieve', 'overlay-lluvia']], ['Luz', ['overlay-bokeh']], ['Otros', ['overlay-x']]]);
  assert.deepEqual(groupOverlays(list, 'PARTICULAS').map(g => g.items.map(i => i.id)), [['overlay-x']]);
  assert.deepEqual(groupOverlays(list, 'zzz'), []);
});

test('target range: the selected visual clip, else five seconds at the playhead', () => {
  const sel = { id: 'c', type: 'video', track: 'v1', start: 2, dur: 6.5 };
  assert.deepEqual(overlayTarget(sel, 4), { start: 2, dur: 6.5, aboveTrack: 'v1' });
  assert.deepEqual(overlayTarget(null, 4.25), { start: 4.25, dur: 5, aboveTrack: null });
  assert.deepEqual(overlayTarget({ type: 'audio', track: 'a1', start: 1, dur: 3 }, 7), { start: 7, dur: 5, aboveTrack: null });
});

test('track choice: nearest free video track above the clip, otherwise null (a new track is created)', () => {
  const tracks = [{ id: 't', kind: 'text' }, { id: 'v3', kind: 'video' }, { id: 'v2', kind: 'video' }, { id: 'v1', kind: 'video' }, { id: 'a1', kind: 'audio' }];
  const clips = [{ id: 'x', track: 'v1', start: 0, dur: 10 }, { id: 'y', track: 'v2', start: 0, dur: 3 }];
  assert.equal(overlayTrackFor(tracks, clips, 'v1', 4, 4), 'v2');            // v2 is free from 3 s on
  assert.equal(overlayTrackFor(tracks, clips, 'v1', 1, 4), 'v3');            // v2 busy, the next one above is free
  assert.equal(overlayTrackFor(tracks, [...clips, { id: 'z', track: 'v3', start: 0, dur: 9 }], 'v1', 1, 4), null);
  assert.equal(overlayTrackFor(tracks, clips, 'v3', 1, 4), null);            // nothing above the topmost video track
  assert.equal(overlayTrackFor(tracks, clips, null, 5, 5), 'v3');            // no selection: the topmost video track when free
  assert.equal(OVERLAY_TRACK_NAME, 'Superposición');
});

test('the installed pack item to import is its mp4; size text is human readable', () => {
  assert.equal(overlayVideoItem(pack('overlay-a', 'Luz', { installed: true, items: [{ name: 'a.jpg' }, { name: 'a.mp4' }] })), 'a.mp4');
  assert.equal(overlayVideoItem(pack('overlay-a', 'Luz')), null);
  assert.equal(overlaySizeText(pack('overlay-a', 'Luz')), '2 MB');
  assert.equal(overlaySizeText(pack('overlay-a', 'Luz', { size_bytes: null })), '');
});
