// Link allow-list for "Clips desde enlace". Mirrors backend/app/ingest.py normalize_clip_url; the server is the authority.
// Preview of Twitch/Kick VODs uses the vendored hls.js 1.7.5 (Apache-2.0): /vendor/hls.light.min.js, loaded on demand.

export const PLATFORM_NAMES = { youtube: 'YouTube', twitch: 'Twitch', kick: 'Kick' };
export const HLS_LIBRARY_URL = '/vendor/hls.light.min.js';

const YOUTUBE_HOSTS = ['youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtube-nocookie.com'];
const TWITCH_HOSTS = ['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'];
const KICK_HOSTS = ['kick.com', 'www.kick.com'];
const KICK_PATH = /^\/([A-Za-z0-9_-]{1,40})\/videos\/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\/?$/;

export function youtubeVideoId(raw) {
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase().replace(/^www\./, '');
    let id = null;
    if (host === 'youtu.be') id = u.pathname.split('/').filter(Boolean)[0];
    else if (YOUTUBE_HOSTS.includes(host)) {
      id = u.searchParams.get('v') || u.pathname.match(/^\/(?:embed|shorts|live)\/([\w-]{11})/)?.[1];
    }
    return id && /^[\w-]{11}$/.test(id) ? id : null;
  } catch { return null; }
}

/** @returns {{platform: 'youtube'|'twitch'|'kick', id: string}|null} */
export function detectClipLink(raw) {
  if (typeof raw !== 'string' || raw.length > 2048) return null;
  let u;
  try { u = new URL(raw.trim()); } catch { return null; }
  if (u.protocol !== 'https:' || u.port || u.username || u.password) return null;
  const host = u.hostname.toLowerCase();
  if (TWITCH_HOSTS.includes(host)) {
    const m = u.pathname.match(/^\/videos\/(\d{1,20})\/?$/);
    return m ? { platform: 'twitch', id: m[1] } : null;
  }
  if (KICK_HOSTS.includes(host)) {
    const m = u.pathname.match(KICK_PATH);
    return m ? { platform: 'kick', id: m[2].toLowerCase() } : null;
  }
  const id = youtubeVideoId(raw);
  return id ? { platform: 'youtube', id } : null;
}
