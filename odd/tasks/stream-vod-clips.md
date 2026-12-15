# ClipForge Studio — clips from Twitch and Kick VODs
Objective: extend “Clips desde enlace” (YouTube only) to Twitch and Kick recorded broadcasts (VODs), with an in-app preview to mark ranges, manual and AI clips. Branch: `feat/stream-vod-clips` from `a08fd2e` (local only, user chose no remote). Delivery: local commits. Runners: pytest (`cd backend && ../.venv/Scripts/python.exe -m pytest -q`), `node --test backend/tests/js`, E2E `backend/tests/e2e/browser_flow.py`.

## Specs
### S1 — Twitch and Kick links in “Clips desde enlace”
User (L1): “quiero tambien sacar clic de twitch y kick como se hace en yotube … poder coger tambien el link de arriba colocarlo en mi programa y que me cargue la previa vista y asi sacar los clic de twitch como tambien de kick para poder aporvechar al maximo este boton de clic desde enlace, aprovechar ese boton para sacar clic de diferentes lugares”.
Acceptance: the same dialog accepts YouTube, Twitch VOD (`https://www.twitch.tv/videos/<digits>`, also `m.twitch.tv`, `twitch.tv`) and Kick VOD (`https://kick.com/<channel>/videos/<uuid>`) links; anything else is rejected with a clear message (strict allow-list + canonical URL, never a raw URL to yt-dlp). Titles, labels, errors and the dialog name the detected platform instead of “YouTube”. YouTube behaviour is unchanged.

### S2 — Preview and marking for Twitch/Kick
“que me cargue la previa vista”: the dialog plays the VOD (lowest HLS quality) inside the app and “Marcar inicio/fin” reads its current time, like YouTube. Measured 2026-12-14: Twitch/Kick VODs are HLS (`m3u8_native`, 160p–1080p60); Kick playlists send `Access-Control-Allow-Origin: *`, Twitch CDN sends none, so the browser cannot fetch Twitch directly → the local server proxies the preview playlist and its segments behind an opaque token (only the host/base path resolved by yt-dlp for that VOD; no client-supplied URLs; size/time limits; tokens expire). Edge has no native HLS → vendored `hls.js` (Apache-2.0) under `static/vendor/`.

### S3 — Clips from the marked ranges and AI suggestions
Manual ranges download only those ranges (yt-dlp `download_ranges`, as YouTube). AI suggestions work too; assumption: Kick has no audio-only stream, so AI fetches the lowest-quality stream of the whole VOD (Twitch uses `Audio_Only`); the dialog warns that AI on long broadcasts downloads the whole audio/lowest quality first.

## Tasks
- T1 — S1–S3 — delegated writer (trigger: long-session context backstop; one unit, backend + frontend depend on each other) — implemented (`af77322` vendor hls.js 1.7.5, `aa3c82d` feature). RED: new pytest 38 fail + 34 errors on old code → GREEN: pytest 260, Node 75, E2E 36/36. Risk: items 2 (fetch proxy) and 5 (vendored lib) → independent verifier: S1–S3 PASS, no blocker; 3 should-fix fixed (L5).

## Log
### L1 — 2026-12-14 user request (verbatim)
“faltan varias cosas 1. quiero colocar una cosa [Image #1] quiero tambien sacar clic de twitch y kick como se hace en yotube [Image #2] tu sabes que hay videos ya grabados de los creadores de poder coger tambien el link de arriba colocarlo en mi programa y que me cargue la previa vista y asi sacar los clic de twitch como tambien de kick para poder aporvechar al maximo este boton [Image #3] de clic desde enlace, aprovechar ese boton para sacar clic de diferentes lugares”. Images: the Medios panel, a Kick channel's “Emisiones recientes / Todos los videos”, and the “Clips desde enlace” button.

### L2 — mapping
Explorer map: dialog `dialogs.js:279-545` (`youtubeVideoId`, `youtubePlayerApi`, `loadPreview`, ranges, `createManualClips`, `analyzeVideo`); routes `main.py:451-532`; `ingest.py` `normalize_youtube_url` (allow-list), `_yt_opts`, `yt_download_audio_temp` (`ba`), `yt_download_ranges` (+batch); tests fake yt-dlp with `_FakeYDL` in `tests/test_residuals.py:90-136`; no CSP. Pre-existing weakness noted: `/api/youtube/info` and `/api/assets/import-youtube` pass unvalidated URLs to yt-dlp (out of scope unless touched).

### L3 — 2026-12-14 user clarification (verbatim)
“bueno me exprece mal, la cuestion es utilizar el boton el que ya te dije aprovecharlo al máximo que pueda colcor los enlaces de videso ya grabados ya terminados de twich y de kick esos videos ya terminados hacer lo mismo como se hace en youtube, si me entiendes colocar el enlace que me salga la vista previa, sacar los clic de esos videos entraerlo y listo seguir trabajando normalmente como hemos estado haciendo”. Confirms S1–S3 as written; no extra item.

### L4 — writer delivery
Deviation accepted pending verification: Kick playlists reference segments by absolute URLs on another host/path (`stream.kick.com/.../hls/160p30/0.ts`), so the proxy resolves references against the playlist and allows https/443/no userinfo on host suffixes `.cloudfront.net .ttvnw.net .twitch.tv .kick.com .live-video.net`; same-directory names stay, others become opaque `x<N>.<ext>` per token; only names seen in a fetched playlist are served; no redirects; caps 2 MB/20 MB, 20 s, 6 h, 50 tokens. Live check (throwaway storage): Kick and Twitch info 200, playlists rewritten (1738 / 1773 segments), segments 200 `video/mp2t`; bad names 404; real 5 s Kick range downloaded in 9 s (ffprobe 5.000 s, h264 1080p + aac). Writer scratch removed by the parent. Not exercised: Safari native HLS fallback.

### L5 — independent verifier (items 2 and 5)
S1 S2 S3 PASS, no blockers. Hostile-playlist probes through the real route (loopback/metadata IPs, file://, http, lookalike suffixes, userinfo, ports, trailing dots, hostile EXT-X-MAP/KEY) were dropped; client names/tokens never trigger a fetch; redirects truly disabled (real socket 302); streaming size cap enforced; vendored hls.js byte-identical to npm 1.7.5 (Apache-2.0). Fixed with tests (RED 3 fail → GREEN): `http.client` errors (InvalidURL, IncompleteRead, BadStatusLine) now give 502 instead of 500; reads use `read1` so a host trickling bytes cannot hold a request far past the 60 s deadline; playlist references with spaces/control characters are dropped. Live re-check after the fix: real Kick and Twitch playlists fetched (327 KB / 42 KB). Notes accepted: YouTube URLs with explicit port/userinfo are now rejected (stricter); extension-less nested playlists would be served as opaque bytes (no SSRF); pre-existing unvalidated `/api/youtube/info` and `/api/assets/import-youtube` remain out of scope. pytest 263. Verifier scratch removed.

