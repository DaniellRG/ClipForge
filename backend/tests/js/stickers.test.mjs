import { test } from 'node:test';
import assert from 'node:assert/strict';

const { formatSize, giphySearchUrl, packState, packMeta, canLoadMore, validKeyFormat, GIPHY_SIGNUP_URL } =
  await import('../../app/static/js/stickers.js');

test('formatSize uses Spanish decimals and sane units', () => {
  assert.equal(formatSize(0), '0 KB');
  assert.equal(formatSize(512), '1 KB');
  assert.equal(formatSize(150 * 1024), '150 KB');
  assert.equal(formatSize(1.5 * 1024 * 1024), '1,5 MB');
  assert.equal(formatSize(42 * 1024 * 1024), '42 MB');
  assert.equal(formatSize(2.25 * 1024 ** 3), '2,3 GB');
  assert.equal(formatSize('pending'), '');
  assert.equal(formatSize(null), '');
  assert.equal(formatSize(-5), '');
});

test('giphySearchUrl encodes the query and defaults type/offset', () => {
  assert.equal(giphySearchUrl({ q: 'gato feliz' }), '/api/giphy/search?q=gato%20feliz&type=gifs&offset=0');
  assert.equal(giphySearchUrl({ q: 'a&b=c', type: 'stickers', offset: 24 }), '/api/giphy/search?q=a%26b%3Dc&type=stickers&offset=24');
  assert.equal(giphySearchUrl({ q: 'x', type: 'bad', offset: -3 }), '/api/giphy/search?q=x&type=gifs&offset=0');
  assert.equal(giphySearchUrl({ q: '  hola  ' }), '/api/giphy/search?q=hola&type=gifs&offset=0');
});

test('packState tells installed, downloadable and unavailable packs apart', () => {
  assert.equal(packState({ installed: true, available: true }), 'installed');
  assert.equal(packState({ installed: true, available: false }), 'installed');
  assert.equal(packState({ installed: false, available: true }), 'downloadable');
  assert.equal(packState({ installed: false, available: false }), 'unavailable');
  assert.equal(packState({}), 'unavailable');
});

test('packMeta joins size, licence and attribution, skipping what is missing', () => {
  assert.equal(packMeta({ size_bytes: 3 * 1024 * 1024, license: 'CC BY-SA 4.0', attribution: 'OpenMoji' }), '3 MB · CC BY-SA 4.0 · OpenMoji');
  assert.equal(packMeta({ size_bytes: 'pending', license: 'OFL' }), 'OFL');
  assert.equal(packMeta({}), '');
});

test('canLoadMore only when GIPHY reports more results beyond the loaded ones', () => {
  assert.equal(canLoadMore({ results: new Array(24), next_offset: 24, total: 50 }), true);
  assert.equal(canLoadMore({ results: new Array(24), next_offset: 24, total: 24 }), false);
  assert.equal(canLoadMore({ results: [], next_offset: 0, total: 50 }), false);
  assert.equal(canLoadMore(null), false);
});

test('validKeyFormat mirrors the server rule', () => {
  assert.equal(validKeyFormat('AbCdEfGh1234567890AbCdEfGh123456'), true);
  assert.equal(validKeyFormat(' AbCdEfGh1234567890AbCdEfGh123456 '), true);
  assert.equal(validKeyFormat('short'), false);
  assert.equal(validKeyFormat('has space 1234567890123456789012'), false);
  assert.equal(validKeyFormat(''), false);
});

test('the GIPHY signup link points to the developer portal', () => {
  assert.equal(GIPHY_SIGNUP_URL, 'https://developers.giphy.com/');
});
