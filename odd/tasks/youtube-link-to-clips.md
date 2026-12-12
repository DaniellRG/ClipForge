# YouTube Link to Editable Clips
Objective: Preserve the current YouTube download flow and add a link-preview workflow that downloads only manually marked or AI-selected video sections; AI may analyze temporary audio from the full source.
Branch: master (repository has no commits and project files are untracked); delivery: ask-on-risk; checks: static syntax/readback only, no tests unless requested.

## Specs

### Approaches
- **Selected — embedded preview plus range-only video downloads.** Keep the current full-download button and add a separate YouTube link workflow. The embedded player supports manual time selection without downloading video. Manual creation downloads only the chosen video ranges. AI creation temporarily downloads audio for full-length transcription, ranks moments using the requested clip count and duration, then downloads only the selected video ranges. Resulting clips become normal editable local media; temporary audio is removed after processing.
- **Timestamp-only links.** Save clip start/end times and share timestamped YouTube links. This avoids local media processing but cannot produce editable/exportable MP4 clips, so it does not meet the request.
- **Download first into the library.** Reuse the current importer and run the existing AI workflow. This is simpler but does not provide the requested preview-before-source-processing mode.

### Intent and boundaries
- Goals: keep existing YouTube downloads unchanged; preview a pasted YouTube link; select multiple ranges manually; optionally discover suggested ranges with the existing AI; let the user configure AI clip count and duration; edit and export resulting clips with the current editor, adding subtitles later if desired.
- Non-goals: replace the existing YouTube importer; add Twitch or Kick support (the user deferred that topic); fetch or export content the user does not own or have permission to use.
- Constraint: the embedded player does not expose media bytes to ClipForge. Use yt-dlp time-range downloads for manual and AI video clips. Full-length AI ranking uses temporary audio only; don't download the full source video for clipping.
- Existing AI transcription and ranking code is keyed to registered asset IDs. Reuse its ranking logic with a hidden temporary audio asset; do not copy subtitles/transcripts to output clips unless the user asks later.

### S1 — Keep the current download option
User request: “vamos a dejarlo tal cual como esta en el programa que se pueda descargar etc, lo que vas hacer es agregar la nueva función, osea lo que te quiero decir es tener tanto poder descargarlo, como tambie no descargarlo y poder sacar los clic directamente. dime se puede ?”
Acceptance: the current YouTube import still previews metadata, downloads the selected quality, registers the complete source in the library, and remains available alongside the new entry point.

### S2 — Preview a YouTube link and manually choose multiple clips
User request: “osea en tonces si se puede hacer? que yo coja el enlace del video lo pegue en mi aplicacion me salga el video completo directamente hay alado sin descargarlo ni nada, pueda coger los clic que quiero sacar los varios clic puedo elegirlo yo manaualmente en que punto quiero los clic”
Acceptance: the new workflow embeds the linked video in a dark, readable link form, lets the user set start/end from playback time, supports multiple validated ranges, and downloads only the selected video ranges after the user creates clips. The user may explicitly select a supported local browser session for YouTube clip extraction; no browser is selected by default. Player loading, readiness, and YouTube embed errors are visible in the dialog.

### S3 — AI suggestions and normal clip editing
User request: “y que tambien este la IA para que saque los mejores clic le coloca los subtitulos etc, del video una vez optenido los clic los tengo los puedo editar como quiera le puedo podner os subtutitulos despues etc normaente asi como esta mi programa se puede hacer ?”
User clarification: “osea la IA no tiene la necesidad de hacer los subtitulos hay tan solo que los clic que ella elija los descargue que me deje los mejores moentos y yo ya editando ya se coloca los subtitulos si la persona habla etc.”
Acceptance: AI analyzes temporary full-length audio to find moments, with configurable clip count and requested duration; it downloads only the resulting video ranges and creates normal library assets. It does not create or attach subtitles. Manual and AI clips can be added to the timeline and edited normally.

### S4 — Temporary source lifecycle
User confirmation: “ok si ya mas adeloante veremos, pero por ahora si , asi dale realiza un plan detallado primero todo una vez realizado ese pan continuas” (in response to the proposed temporary-source interpretation).
User confirmation: “ok dale” (approval of temporary full-length audio analysis after clarification).
Acceptance: manual clipping downloads only requested video ranges. AI clipping may retrieve full-length audio but not the full source video; temporary audio is job-scoped and cleaned on success or failure. When explicitly selected, the user's browser session is used only for this clipping workflow and is not copied into app settings, logs, or a cookie file. The full-video importer remains unchanged. Only resulting selected clips remain as local editable assets. Interrupted temporary jobs are cleaned on next startup.

### S5 — Preserve the existing editor and export behavior
Acceptance: generated clips reuse the current timeline asset model, subtitle editing, reframing, project save, and export paths. Existing import/download workflows and other media behavior remain unchanged.

### S6 — Keep completed AI clips when a later range fails
User request: “arregla los demas despues hablaremos de windows y el ejecutable etc, primero solucionar el error que se produjo con la IA”
Acceptance: AI extraction of multiple selected ranges uses one YouTube metadata extraction for the batch. If a later range fails, completed ranges are still registered as editable clips and reported as a partial result; if none complete, show the useful failure. Starting another AI attempt clears stale output rows from an earlier manual or AI run.

## Tasks
- T1 — S1-S2; route: inline; status: complete; added a separate YouTube link preview dialog with embedded playback, manual multi-range selection, validation, clear actions, readable dark URL field, and player status/error feedback; fixed a missing `uid` import exposed at runtime; static JS syntax check passed; commit: none (no repository base commit).
- T2 — S2-S4; route: inline; status: complete; manual and AI video retrieval use only requested time ranges; AI ranking uses temporary audio-only media and cleans it up; static syntax/readback passed; manual end-to-end download remains unverified; Risk: item 6 (new media retrieval lifecycle has no automated coverage); commit: none (no repository base commit).
- T3 — S3-S5; route: inline; status: complete; configure AI clip count/duration, download only ranked ranges, materialize ordinary library assets without auto-transcripts; static syntax/readback passed; manual end-to-end download remains unverified; Risk: item 6 (new clip materialization path has no automated coverage); commit: none (no repository base commit).
- T4 — S1-S5; route: inline; status: complete; updated in-app help and completed static syntax/readback checks; no automated tests were added or run, as requested; commit: none (no repository base commit).
- T5 — S2-S4; route: inline; status: partial; added an explicit browser selector and passed the selected browser to yt-dlp only for temporary audio and selected-range downloads; selection defaults to no session and cookies are not persisted/exported; Risk: item 2 (authenticated browser session); static verification and independent review passed structurally, but live cookie extraction/download remains unverified; native RDD cannot proceed until intended untracked files are selected; commit: none (no repository base commit).
- T6 — S6; route: inline; status: partial; AI multi-clip jobs use one yt-dlp metadata extraction and preserve validated ranges already downloaded if a later range fails; the UI clears stale output and reports partial results; static syntax and filename mapping checks passed and the independent verifier found no structural blocker; live YouTube behavior remains unverified; Risk: item 2 (reuses selected browser session during batched YouTube extraction); commit: none (no repository base commit).

## Log

### L1 — User request (2026-12-11)
“ok si ya mas adeloante veremos, pero por ahora si , asi dale realiza un plan detallado primero todo una vez realizado ese pan continuas”

### L2 — Code map and accepted design
The current YouTube flow is in `backend/app/static/js/dialogs.js` and uses `/api/youtube/info` plus `/api/assets/import-youtube`; `ingest.yt_download()` downloads then calls `register_asset()`. The AI pipeline stores transcription words, segments, and clip suggestions by asset ID in SQLite. Timeline projects and FFmpeg rendering also depend on registered assets. The new path therefore needs a temporary analysis context and persistent clip outputs; it cannot simply delete the original asset after creating a project that still references it.

Plan is accepted for implementation per the user's instruction to continue after completing it. User chose to keep the current download option and add the separate preview/temporary-processing path. At plan acceptance no source code had been changed.

### L3 — T1 started
Implement the new preview entry point and manual range selection beside the unchanged download path.

### L4 — T2 started
Use unique temporary workspaces for source downloads and reuse the current transcription/scoring pipeline through a hidden temporary asset record, then materialize only the selected outputs as persistent library media.

### L5 — T3 started
Create ordinary library assets only for selected clips; copy word-level transcript timestamps into AI-generated clip assets so the current subtitle workflow remains available after deleting the full source.

### L6 — T4 started
Update the in-app help to describe both YouTube paths and perform final static syntax and documentation readback checks; do not run or add tests.

### L7 — Implementation and static verification complete (2026-12-11)
Added “Clips desde enlace” beside the unchanged YouTube downloader. The new flow embeds the link for preview and manual time marking, then downloads only into a per-job temporary folder when local clips or AI suggestions are requested. AI transcription and ranking reuse a hidden temporary asset record; generated clip files become ordinary library assets, and their cropped word/segment timestamps remain available to existing subtitle tools. Temporary sources and transcription audio are removed on success/failure or next startup. A cleanup edge was fixed so a failed proxy generation after asset registration cannot leave a broken library entry. The current YouTube download endpoint and importer remain unchanged.

Verification: `node --check` passed for `dialogs.js` and `library.js`; Python AST parsing passed for `main.py` and `ingest.py`; code and plan were read back. No test files or test runner were found in the repository, and automated tests were not run. Manual YouTube/FFmpeg end-to-end execution remains unverified. Repository has no commit history and the project tree is untracked, so no work-unit commit was created.

Native review status: receipt-driven development is enabled by default. Assessment could not continue because the repository has no tracked baseline and the worktree contains a large untracked inventory (including the local `.venv`). The native status requires an explicit selection of intended untracked paths before it can offer a review START; no selection or review consent was inferred. The status response was too large to relay losslessly in chat, so review remains pending.

### L9 — User-reported YouTube preview issues (2026-12-11)
“bueno hay que mjorar unos apartados, primero que todo [Image #1] pegue el enlace pero no se ve como la casilla donde se coloca es enblanco y las letras del enlace son blancos pues se funden y no se nota que esta el enlace hay aqui que la casiila donde se coloca el enlace lo puedes colocar en negro para haga contraste con los enlaces que son blancos, otra cosa mira hay en esa imagen se cargo el video pero no sale en vista privia grande si ves no sale en vista previa”

### L10 — Fixed URL field contrast and preview feedback
The URL input now uses a black background with light text. The embedded iframe is created directly before attaching the YouTube IFrame API, with an explicit referrer policy so the video can load independently of the time-control API. The dialog reports loading, ready, timeout, and YouTube player errors, with an “Abrir en YouTube” link when embedding is unavailable. `node --check backend/app/static/js/dialogs.js` passed. No end-to-end browser check was run; the exact screenshot video may still be unembeddable if its owner disables embedding.

### L11 — User-reported player runtime error (2026-12-11)
“[Image #1] nada aun sigue sin mostrar la vista previa”

### L12 — Fixed the runtime error (2026-12-11)
The screenshot showed `uid is not defined`. `dialogs.js` used `uid()` to assign the iframe ID but had not imported it from `util.js`; imported the existing helper. `node --check backend/app/static/js/dialogs.js` passes. The runtime exception occurred before the YouTube iframe could be created; reload the app and try the link again.

### L13 — User clarification: only download chosen clips (2026-12-11)
“osea lo que busco es colocar el enlace me sale el video conn su vista previa elijo las parte que quiero sacar clic de ese video cuantas veces quiera tengo mis clic y hay como ya tengo mis clic ya descargo mis clic y los puedo editar y etc asi se hace el procedimiento normal si me entiendes es lo que quiero, tambien si me da flojera sacar los clic manuamente en tonces le digo a la IA que ella saque los mejores clic y pueda tambien colocar de cuatos minutos o segundos quiero que saque los los clic y cuantos clic quiero”

### L14 — User clarified subtitles and approved temporary AI audio (2026-12-11)
“osea la IA no tiene la necesidad de hacer los subtitulos hay tan solo que los clic que ella elija los descargue que me deje los mejores moentos y yo ya editando ya se coloca los subtitulos si la persona habla etc.” The assistant explained that finding moments throughout a long video needs source audio or platform-provided transcript and asked whether temporary full-length audio was acceptable. User answered: “ok dale”.

### L15 — Range-only video implementation started (2026-12-11)
Replace the existing full-video yt-dlp path in manual clipping with `download_ranges` for only the marked sections. For AI, fetch audio-only temporarily, use existing Whisper and ranking pipeline with user-configurable count and duration, then use `download_ranges` for the selected video sections. Output clips are ordinary assets without pre-attached subtitles/transcript. Full-video YouTube import button remains unchanged.

### L16 — Range-only clipping implementation verified (2026-12-11)
Manual creation reads metadata and downloads only selected ranges. AI creation downloads audio-only to a job-scoped temporary directory, transcribes/ranks with the requested count and duration, downloads only the resulting video ranges, and deletes the temporary analysis asset/audio on completion or failure. Output clips are registered as ordinary editable media without copied transcripts or generated subtitles. The existing full-video importer was not changed. Python AST parsing and `node --check backend/app/static/js/dialogs.js` passed; no tests or end-to-end YouTube/FFmpeg run were performed per instruction. Native RDD remains unavailable because project contents are untracked and there is no tracked baseline.

### L17 — User authorized browser-session support (2026-12-11)
User replied “si dale” to: “¿Me autorizás a agregar el uso de cookies del navegador que elijas para autenticar las solicitudes a YouTube y descargar solo los tramos seleccionados?” Context: yt-dlp reported YouTube's “Sign in to confirm you're not a bot” response. Design decision: add an explicit browser selector to the link-clipping dialog, default it to no browser, and apply it only to temporary audio and selected-range downloads; do not save/export cookies and do not change the existing full-video importer. yt-dlp 2026.12.06 documents `cookiesfrombrowser` as `(browser,)` in its Python API and supports Chrome, Edge, Firefox, Brave, Opera, Vivaldi, Chromium, Whale, and Safari.

### L18 — Browser-session support implemented; runtime and native review pending (2026-12-11)
Added a browser selector (Chrome, Edge, Firefox, Brave, Opera, Vivaldi, Chromium, Whale), defaulting to “Sin sesión.” Both clipping endpoints validate against an allowlist and pass `cookiesfrombrowser=(browser,)` only to temporary audio and selected-range download helpers. The full-video importer remains unchanged. YouTube's bot-check error now suggests selecting the signed-in browser. Python AST parsing and `node --check` passed. Independent verifier found S1, S2, S3, and S5 structurally met; S4 partial because live session extraction and all runtime secret exposure paths were not exercised. No browser cookies were accessed and no live download was run. Native review STATUS now requires explicit intended-untracked selection; its eligible inventory exceeded 1.5 MB including `.venv` and was truncated by the terminal output, so the complete prompt could not be relayed safely and no review START was run.

### L19 — User narrowed work to the AI extraction failure (2026-12-11)
User request: “arregla los demas despues hablaremos de windows y el ejecutable etc, primero solucionar el error que se produjo con la IA”. Defer Windows packaging and cross-PC compatibility. Inspection found the AI path requested each range with a fresh yt-dlp extraction and registered none until all downloads completed; a later failure discarded earlier temporary clips. Implement AI-only batched range extraction and return successfully downloaded clips with a partial warning.

### L20 — AI multi-clip extraction hardened; live check pending (2026-12-11)
AI now requests all selected sections through one yt-dlp extraction using uniquely numbered section output files. It validates and registers completed output files even when a later section fails, returns a warning for partial batches, and clears stale output rows at the start of another AI attempt. The manual clipping path keeps its existing per-range behavior. Python AST parsing passed for `main.py` and `ingest.py`; `node --check` passed for `dialogs.js`; yt-dlp filename formatting check printed `clip_005.mp4`. Independent verifier confirmed the section-to-file mapping structurally and found no code blocker; runtime behavior remains unverified because no YouTube request or browser session was used. Native review assessment remains blocked by the repository's untracked inventory and missing baseline commit.
