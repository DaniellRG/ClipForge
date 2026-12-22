# Editor library: link range bar, filters vs effects, transitions, downloadable packs, GIPHY

Branch `fix/youtube-session-preview` (T1) then `feat/editor-library`. Delivery: ask-on-risk. Runners: `.venv/Scripts/python.exe -m pytest` (from `backend/`), `node --test tests/js/*.mjs`, e2e `tests/e2e/browser_flow.py`.
UI strings stay in Spanish (existing product language); code, comments, docs in English.

## Specs

- **S1** YouTube link preview must work again when a browser session is chosen: "No pude cargar la vista previa: No pude leer ese link: ERROR: [youtube] YLdyTj5K5Cs: Sign in to confirm you're not a bot." / "mira que pasa si antes funcionaba arregla eso". The preview, the manual-clips info probe and the downloads use the chosen browser; the bot-check error shows the friendly hint.
- **S2** Clips-from-link dialog: "ya nno quiero que esten esos botones de marcar inicie y marcar final ya no quiero eso vamos a colocar algo mas intuitivo". A bar in the app's accent colour over/under the preview timeline with a handle at each end that the user drags ("en un extremo poder arrastrar de derecha a izquierda y e la otro lado de la linea pueda hacer lo mismo") to choose the clip, then adds it; added clips are visible on the bar and still editable/removable. "Marcar inicio" / "Marcar final y agregar" are removed.
- **S3** "estos no son efectos, esos que ves hay son filtros asi que corrige eso": the current "Efectos" tab (Original, Vivo, Cálido, Frío, Blanco y negro, Cine, Oscuro, Suave, Pop) becomes **Filtros**, with more filters. A new **Efectos** tab holds real video effects (motion/distortion/light/retro kinds: e.g. shake, glitch, zoom pulse, flash, VHS/grain, blur, mirror, pixelate), previewed in the editor and rendered by FFmpeg.
- **S4** More transitions than fade/black/slide/wipe/zoom, previewed and rendered consistently.
- **S5** Downloadable packs: "todo y cada cosita tenga su boton de descarga al lado para que la gente que quiera utilizarlo lo descargue y ya y asi tambien no se hace pesado la aplicacion". Own packs with free licences (OpenMoji stickers, Google Fonts OFL fonts, …) hosted on GitHub Releases, listed in a catalog, each with a download button, sha256-verified, installed under the storage folder, removable. Decision (2026-12-21, user): "Packs propios + GIPHY".
- **S6** Text styles and subtitle styles: many more presets (images 3-5, 10-12 show the kind: Karaoke, Highlighter Box, Grow, Bounce, neon, outline, 3D…), using downloadable fonts when installed.
- **S7** Stickers and GIFs: a Stickers panel with downloadable sticker packs and a GIPHY search (GIFs + stickers) that needs the user's own free GIPHY key, stored server-side and never sent back to the page; "Powered by GIPHY" attribution. Animated GIF/WebP play and render animated on the timeline.

Assumption: effects/filters/transitions implemented in code weigh only kilobytes, so they ship built in; download buttons go on content with real weight (fonts, stickers, GIFs). To be confirmed with the user.

## Tasks

- [x] T1 S1 inline — commit f516f99 (RED 4 → GREEN 79; suite 689 + JS 260)
- [ ] T2 S2 delegated writer A (parallel units) — range bar
- [ ] T3 S3,S4 delegated writer B (parallel units) — filters/effects/transitions
- [ ] T4 S5,S7 backend delegated writer C (parallel units) — packs catalog/download, GIPHY proxy, GIF assets
- [ ] T5 S6 — fonts in render/preview, text + caption presets (after T4)
- [ ] T6 S5,S7 UI wiring — Stickers panel in library tabs, GIF render, pack content build (after T3/T4)
- [ ] T7 S5 — publish packs release (needs user decision)

## Log

- **L1** (2026-12-21, user, verbatim): "mira   que pasa si antes funcionaba arregla eso, 
otra cosa a la que quiero mejorar esta parte   ya nno quiero que esten esos botones de marcar inicie y marcar final ya no quiero eso vamos a colocar algo mas intuitivo 
en la misma linea de del video pueda sacar los clip hay mismo osea no se si poder otra linea de colcoar azul o amarila o colcor de la palicacion una linea encima de la liena de video en un extremo poder arrastrar de derecha a izquierda y e la otro lado de la linea pueda hacer lo mismo de deracha a izquierda pueda sacar los clip mas facil solametne seleccionado desde la misma linea de tiempo los clip nno se si me enntiedes.
mira lo que tiene esta pagina no se si puedas colocarle   y hay muchos mas  esto tambien    este es otra pagina  

sobre todo esto hay que mejorar   estos no son efectos, esos que ves hay son filtros asi que corrige eso 

mira este ejemplo de todo lo que posee un editor de video   uan cantidad de cosas      los efectos    transiciones  mira  los filtros    osea tantas cosas me gustaria que pudiera tener todo mi editor de  video todo lo tenga todo cada cosa todo y cada cosita   tenga su boton de descarga al lado para que la gente que quiera utilizarlo lo descargue y ya y asi tambien no se hace pesado la aplicacion 
mira todo lo que tienes que hacer mejoras, arregar cosas, agregar mas cosas etc" (20 screenshots: link dialog error, Submagic-like caption styles, CapCut-like text/sticker/effect galleries, ClipForge "Efectos" panel).
- **L2** Root cause S1: `ingest.yt_clip_info`/`yt_info` never passed `cookiesfrombrowser`; the frontend never sent the browser. Fixed; session select moved above the preview; preview auto-retries on browser change. Not tested against live YouTube (would read the user's browser cookies).
- **L3** User decision: library source = "Packs propios + GIPHY (Recommended)". Do not copy CapCut/Submagic assets.
- **L4** Route: T2/T3/T4 are independent units with disjoint surfaces, each several files → parallel writers (Writer trigger a). Shared files (`library.js` TABS, `timeline_render.py` GIF input, `index.html`) are owned as listed in each prompt; parent wires the seams in T6.
