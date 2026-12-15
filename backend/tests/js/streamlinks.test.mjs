import test from 'node:test';
import assert from 'node:assert/strict';
import { detectClipLink, youtubeVideoId, PLATFORM_NAMES } from '../../app/static/js/streamlinks.js';

const UUID = '01a27180-f718-7fd0-af55-388b2084cb6d';

test('youtube ids are detected exactly as before', () => {
  const id = 'aaaaaaaaaaa';
  for (const raw of [`https://www.youtube.com/watch?v=${id}`, `https://youtu.be/${id}?t=3`, `https://m.youtube.com/watch?v=${id}&list=x`,
    `https://music.youtube.com/watch?v=${id}`, `https://www.youtube.com/shorts/${id}`, `https://www.youtube.com/embed/${id}`,
    `https://www.youtube.com/live/${id}`, `  https://youtube.com/watch?v=${id}  `, `https://www.youtube-nocookie.com/embed/${id}`]) {
    assert.equal(youtubeVideoId(raw), id, raw);
    assert.deepEqual(detectClipLink(raw), { platform: 'youtube', id }, raw);
  }
  for (const raw of ['http://www.youtube.com/watch?v=aaaaaaaaaaa', 'https://www.youtube.com/watch?v=short', 'https://evil.com/watch?v=aaaaaaaaaaa',
    'https://www.youtube.com/', 'not a url', '']) {
    assert.equal(youtubeVideoId(raw), null, raw);
    assert.equal(detectClipLink(raw), null, raw);
  }
});

test('twitch VODs are detected on every accepted host', () => {
  for (const raw of ['https://www.twitch.tv/videos/2902677372', 'https://twitch.tv/videos/2902677372?t=1h2m', 'https://m.twitch.tv/videos/2902677372/',
    ' https://WWW.Twitch.tv/videos/2902677372 ']) {
    assert.deepEqual(detectClipLink(raw), { platform: 'twitch', id: '2902677372' }, raw);
  }
});

test('kick VODs are detected and the id is lowercased', () => {
  assert.deepEqual(detectClipLink(`https://kick.com/elwaton3d/videos/${UUID}`), { platform: 'kick', id: UUID });
  assert.deepEqual(detectClipLink(`https://www.kick.com/El_Waton-3d/videos/${UUID.toUpperCase()}?x=1#t`), { platform: 'kick', id: UUID });
});

test('lookalikes and other pages are rejected', () => {
  for (const raw of ['https://twitch.tv.evil.com/videos/123', 'https://evil.com/twitch.tv/videos/123', 'http://www.twitch.tv/videos/123',
    'https://twitch.tv/somechannel', 'https://www.twitch.tv/somechannel/clip/Slug', 'https://clips.twitch.tv/Slug', 'https://www.twitch.tv/videos/abc',
    'https://www.twitch.tv/videos/', 'https://www.twitch.tv/videos/1/extra', 'https://user:pw@www.twitch.tv/videos/1', 'https://www.twitch.tv:8443/videos/1',
    'https://kick.com/x/videos/not-a-uuid', `https://kick.com/x/clips/${UUID}`, `https://kick.com/x/y/videos/${UUID}`,
    `https://kick.com/${'a'.repeat(41)}/videos/${UUID}`, `https://kick.com.evil.com/x/videos/${UUID}`, `https://kick.com/x/videos/${UUID}%0A`,
    'javascript:alert(1)', 'file:///etc/passwd', 'https://example.com/video.mp4', 'https://www.twitch.tv/videos/1?' + 'a'.repeat(2100), null, undefined, 42]) {
    assert.equal(detectClipLink(raw), null, String(raw));
  }
});

test('platform names are the user-facing labels', () => {
  assert.deepEqual(PLATFORM_NAMES, { youtube: 'YouTube', twitch: 'Twitch', kick: 'Kick' });
});
