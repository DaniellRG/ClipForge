# Notifications, shortcuts, fullscreen preview, more effects and editor polish

Objective: the user's nine-part improvement request (fullscreen preview, notification bell, more downloadable effects, keyboard shortcuts, AI/speed research, modern clip dialog, more shapes, whole-app review, settings). Branch `feat/notifications-shortcuts-polish`; delivery `ask-on-risk`; runners: `backend/.venv` pytest, `node --test backend/tests/js/`, `backend/tests/e2e/browser_flow.py`.

## Specs

- **S1 Fullscreen preview.** "quiero que tenga un icono que se pueda poner pantalla completa para ver bien como va ala edición de video etc."
- **S2 Notification bell.** "colocar unn icono de una campanita para notificar actualizaciones cambios que se realizaron etc o tambien cuando la persona este exportando videos o la IA esta haciendo los subtitulos o la IA esta sacando los clip y si la persona esta haciendo otra cosa le salga una notificacion que ya terminno o que suene un sonidito que ya se completo si em entiende cosas asi tambienque tenga una obsion de borrar todas las notificaciones y tambien de silenciar el sonido por que de pronto aya personas que le fastidie el sonido cuando termina algo."
- **S3 More downloadable effects.** "busca por internet paginas repositorio github videos en lo que sea por hay pack de efectos que se lo podemos colcar al programa por ejemplo como esta pagina https://es.videezy.com/video-gratis/efectos y muschas mas hay ... descargale lo un pack o algo ... y haces lo mismo como con los otros efectos le pones u icono de descarga para cuando esa persona quiera utilizar ese efecto lo descarga"
  - Constraint (standing): only content whose licence allows redistribution inside the app's packs (CC0 / public domain or similar). Never copy CapCut/Submagic assets.
- **S4 Keyboard shortcuts.** "los comandos que pueda hacer con los atajos del teclado cada cosa colocaque su atajo para que la gete pueda tambien utilizar los atajos de comando para hacer edicion clip lo que sea."
- **S5 AI and speed research.** "ivesitga paginas, repositorios, videos o lo que sea donde puedas encotrar mejorar de IA para editor de videos, para las ecenas, para los videos, para el prorgama en si, cosas que no tenga este programa, agregar cosas nuevas, o mejorar cosas, etc ... que sea mas rapido en extrar los clip tanto como los de la IA como uno ahciendo manualmente etc."
  - Constraint (standing): large downloads (voice separation ~2 GB, local LLM ~1 GB) are only offered, never installed without asking.
- **S6 Modern clip-from-link dialog.** "no se si se pueda mejorar esto pero mas moderno [dialog] si no lo dejas tal cual"
- **S7 More shapes.** "agregarle mas formas mas cosas etc"
- **S8 Whole-app review.** "mira todo el programa mira como se ve este mira que mas necesita, mira si necesita optimizacion para que sea mas rapido, mira si necesita mejoras, arreglar cositas, mejorar apartados etc"
- **S9 Settings.** "en la parte de ajuste no se si sea necesario agregar mas cosas de ajustes o dejarlo tal cual tu decides"

## Tasks

- [x] T1 S3,S5 research — delegated (broad web research) — L2, L3
- [x] T2 map — delegated explorer — L4
- [x] T3 S1 fullscreen preview button (Shift+F) — inline — 60ee85f
- [x] T4 S4 central shortcut registry (keydown, palette, Help) — inline — 60ee85f
- [x] T5 S2,S9 notification bell + settings — delegated writer W4 (parallel units) — 83fba73
- [x] T6 S7 more shapes (kinds + export) — delegated writer W1 (parallel units) — 3e5b954
- [x] T7 S6 modernized clip dialog — inline after T5 — 670d491
- [x] T9 S3 packs-3: 22 procedural overlay effects (zips built, not yet published) — delegated writer W3 (parallel units) — 5ffa5f8
- [x] T10 S5,S8 faster link clips (A6,A2,A5 + parallel manual sections; A1 reverted) — delegated writer W2 (parallel units) — f4dc480
- [x] T11 S8 debounce resize re-render — inline — 949e7b7

## Log

- **L1** (2026-12-22, user, verbatim): "ok listo, buenos hay varias cosas que quiero mejorar en esta parte [Image #1] quiero que tenga un icono que se pueda poner pantalla completa para ver bien como va ala edición de video etc. aca arriba [Image #2] colocar unn icono de una campanita para notificar actualizaciones cambios que se realizaron etc o tambien cuando la persona este exportando videos o la IA esta haciendo los subtitulos o la IA esta sacando los clip y si la persona esta haciendo otra cosa le salga una notificacion que ya terminno o que suene un sonidito que ya se completo si em entiende cosas asi tambienque tenga una obsion de borrar todas las notificaciones y tambien de silenciar el sonido por que de pronto aya personas que le fastidie el sonido cuando termina algo. bien otra cosa a mejorar busca por internet paginas repositorio github videos en lo que sea por hay pack de efectos que se lo podemos colcar al programa por ejemplo como esta pagina https://es.videezy.com/video-gratis/efectos y muschas mas hay y videos con pack de efectos y cosas etc descargale lo un pack o algo o no se se lo colocas al programa y haces lo mismo como con los otros efectos le pones u icono de descarga para cuando esa persona quiera utilizar ese efecto lo descarga otra cosa a mejorar los comandos que pueda hacer con los atajos del teclado cada cosa colocaque su atajo para que la gete pueda tambien utilizar los atajos de comando para hacer edicion clip lo que sea. otra cosa ivesitga paginas, repositorios, videos o lo que sea donde puedas encotrar mejorar de IA para editor de videos, para las ecenas, para los videos, para el prorgama en si, cosas que no tenga este programa, agregar cosas nuevas, o mejorar cosas, etc investiga analiza busca comprede para este programa pueda ser mucho mejor y evolucionar, que sea mas rapido en extrar los clip tanto como los de la IA como uno ahciendo manualmente etc. no se si se pueda mejorar esto pero mas moderno [Image #3] si no lo dejas tal cual tambien [Image #4] agregarle mas formas mas cosas etc mira todo el programa [Image #5] mira como se ve este mira que mas necesita, mira si necesita optimizacion para que sea mas rapido, mira si necesita mejoras, arreglar cositas, mejorar apartados etc, en la parte de ajuste [Image #6] no se si sea necesario agregar mas cosas de ajustes o dejarlo tal cual tu decides investiga te dejo todo acargo"
  - Images: #1 preview player with transport bar (no fullscreen button); #2 top bar (Trabajos, Descargas, Ajustes, Ayuda, IA, Exportar); #3 "Crear clips desde un enlace" dialog; #4 Formas panel with 6 shapes; #5 whole editor; #6 Ajustes dialog (transcription model, audio language, install status).
- **L2** (2026-12-22, research T1/S3): Videezy, Pexels, Pixabay, Coverr and Sonniss forbid or restrict standalone redistribution, so their clips are not re-hosted in our packs. Mixkit is unclear. The CC0 assets verified for redistribution are Kenney.nl (particle and smoke sprites, interface sounds) plus per-item CC0 files on OpenGameArt and Freesound. Decision: new effect packs are generated by us with FFmpeg, optionally from Kenney CC0 sprites, with LICENSE.txt per pack. The notification chime is synthesized or taken from Kenney CC0.
- **L3** (2026-12-22, research T1/S5). Where the time goes in the AI-from-link flow (`_youtube_ai_job`, main.py:1081):
  - three yt-dlp extractions per run;
  - full-audio download of the whole video;
  - whisper over the full duration;
  - section downloads with `force_keyframes_at_cuts=True`, which re-encode and run one after another.
  Chosen for T10:
  - A1 keyframe cuts for clip downloads (exact trim at export);
  - A6 smallest audio format for analysis;
  - A2 YouTube "most replayed" heatmap as a ranking prior when present;
  - A5 reuse one extraction where cheap.
  Later or optional:
  - batched whisper (needs a CPU benchmark);
  - filler-word cut, auto-zoom, keyword highlight;
  - rembg and pyannote, only as offered downloads.
- **L4** (2026-12-22, map T2): preview transport `index.html:35-45` (`#tp-guides` bottom right); shortcuts `main.js:80-106` + `CLIP_SHORTCUTS actions.js:653`; Help hardcoded `dialogs.js:276-282`; jobs `api.js pollJob/runJob`, badge poll `dialogs.js:156`; bus `store.js:10`; shapes are `drawbox` rectangles (`timeline_render.py:790`); settings `dialogs.js:263` (localStorage `cfs.settings`); window resize re-renders the timeline undebounced (`main.js:74`). Routing: four parallel writers with disjoint surfaces (W1 shapes, W2 link-clip speed, W3 packs-3, W4 notifications+settings); parent owns git and does T3/T4/T7/T11.
- **L5** (2026-12-22). Writer results:
  - **W2 speed:** A1 keyframe cuts were reverted inline, because AI clips would start up to a GOP (around 8 s) early. Every section stays frame-exact.
  - **W1 shapes:** square presets were made aspect-aware (`presetSize`), so circles stay round in 16:9.
  - **W4 bell:** ignored job types are preview, language, update, audio-range, proxy, thumbnail and waveform.
  - **Shortcuts:** `shortcuts.js` holds about 60 combos and is used by the keydown dispatcher, the palette and Help.
  - **Checks:** node 338 pass; e2e 143 PASS with 0 FAIL, including the bell, shortcuts and fullscreen steps; link-dialog screenshot reviewed.
  - **Pending:** T9 packs-3 (W3 running), a feature-end independent verifier for T10 (Risk item 6: the yt-dlp info-reuse path has no real-network test), docs and CHANGELOG.
- **L6** (2026-12-22). Results:
  - **W3:** 22 packs-3 effects, deterministic rebuild; previews contact sheet reviewed. The zips sit in %TEMP%/tmp.CKMxc8Y5wI/final until published.
  - **Verifier for T10 (Risk item 6):** S8 PASS, S5 blocker B1. AI section downloads reused an info dict extracted before a transcription that can outlast signed media URLs.
  - **Fix 21c6561:** fresh extraction before the sections, deep-copied info per worker. Regression tests: `test_ai_job_reuses_info_for_audio_and_refreshes_it_before_sections` (RED→GREEN) and `test_manual_ranges_cancel_reaches_the_worker_threads`. Recheck: B1 PASS.
  - **Checks:** pytest 983 passed (mutex deselected), node 338 pass, e2e 143 PASS.
  - **Docs:** CHANGELOG 058fff8.
  - **Next:** user decision to publish packs-3 and release 1.0.8.
- **L7** (2026-12-22, user, verbatim): "si dale, publica la 1.0.8 y pasala a main". Publication:
  - **packs-3:** published as prerelease, not latest. All 22 zips match the catalog. A real download of overlay-llamas and overlay-relampago through packs.download into temp storage passed.
  - **main:** fast-forwarded to f6db65b and pushed with tags v1.0.8 and linux-v1.0.8.
  - **Windows:** https://github.com/DaniellRG/ClipForge/releases/tag/v1.0.8 (stable, latest). Setup is 107,065,427 B, sha256 51727214d5c7aeef6c69453279cc0769ebc604985d904612660dea295abc7376, matching the GitHub digest.
  - **Linux:** the linux-v1.0.8 workflow succeeded. ClipForgeStudio_1.0.8_amd64.deb is 356,170,462 B, sha256 4fb678647825b3a8e65d67dfbfbb79055f5a4f9da96c4980de7e131425a8da73, with a .sha256 sidecar.
  - **Updater:** run against the live release list, it picks 1.0.8 on both platforms.
  - **Not done:** the installed exe was not opened, and the Linux app was not run on a desktop.
- **L8** (2026-12-22, user, verbatim): "mira estoy trando de ahcer clip con la IA y mira [Image #1] otra cosa a mejorar en la barra de adentro [Image #2] tan solo deja el pega el enlace ya ya no pongas mas nada vamos a mejorar esta parte [Image #3] mejor mas moderno mas intuitivo o no se tu decides". AI link jobs 118-120 failed at progress 0 with HTTP 400. 8d54463 reverted the 1.0.8 info reuse and the narrow audio selector to the 1.0.7 per-download extraction. Parallel sections and the heatmap were kept. Could not reproduce locally (YouTube bot check without the user's session). f865818 redesigned the range bar and shortened the placeholder. Checks: pytest 983 passed, node 339, e2e 143/143.
- **L9** (2026-12-22, user, verbatim): "si dale, publica la 1.0.9 y pasala a main". Published from b0738e2:
  - **Windows v1.0.9 (latest):** setup 107,053,627 B, sha256 42dd6495de5b2fc076d1c3cf3af995dcf8436198fbeadfd403a24eea4dfd4976.
  - **Linux linux-v1.0.9 (prerelease):** deb 356,149,592 B, sha256 799147d9ff56e83b2553d689e841e3c604df5198d067f68a815e83a36c503e2e.
  - **Updater:** run against the live releases, it picks 1.0.9 on both platforms.
  - **Not done:** the installed app was not smoke-tested.
