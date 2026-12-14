# ClipForge audit fixes — objective: repair confirmed findings from the static review.
# Branch: fix/clipforge-audit-fixes | Delivery: ask-on-risk | Runner: `cd backend && ../.venv/Scripts/python.exe -m pytest` and `node --test backend/tests/js` (both use throwaway storage).

## Specs

### S1 — Scope and evidence
The user asked: “bueno por mientras por que no vas trabajando con lo que claude en cotro vas solucioando los problemas”. Use the attached static review as input, fix its confirmed defects, and keep unverified risks separate. The user's current local projects and media are test data that can be rebuilt. Do not claim runtime behavior without reproducing it. Acceptance: each fix maps to a review finding, has a visible acceptance check, and leaves unrelated features unchanged; preserve safeguards needed by future users with real media/projects.

### S2 — H-01 preview volume automation
The report says the preview calls undefined `keyValue` while shared interpolation exists as `volumeAt` in `store.js`. Acceptance: clips with volume points preview without that exception; playback and seek continue to synchronize.

### S3 — H-02 shared media deletion
The report says deleting an asset can break other projects and silently omit it during export. Acceptance: deletion cannot silently invalidate other projects; missing media is reported instead of silently omitted.

### S4 — H-03 concurrent project saves
The report says two tabs can overwrite the same project without revision checks. Acceptance: stale writes are detected and surfaced; they do not silently replace newer project data.

### S5 — H-04 invalid project payloads
The report says empty/invalid project data and nonexistent project IDs are accepted. Acceptance: invalid payloads return a client error and preserve stored project data; unknown IDs return not found.

### S6 — H-05 partial exports
The report says failed exports leave unregistered partial MP4 files. Acceptance: failed or cancelled exports leave no final-looking partial output.

### S7 — H-06 cancellation
The report says long jobs cannot be cancelled. Acceptance: supported long jobs can be cancelled, report a terminal state, release the queue, and clean their temporary output.

### S8 — H-07 failed imports
The report says rejected imports can leave orphan files or incomplete asset rows. Acceptance: a failed import leaves no newly created orphan row/file; repaired recording names do not collide.

### S9 — H-08 retry records
The report says successful retries remain listed and can be run again. Acceptance: successful retry resolves the old entry and retained retry data is bounded/cleaned.

### S10 — H-09 media analysis failures
The report says FFmpeg failures can be mistaken for empty analysis and cached. Acceptance: failed analysis returns a visible error and does not poison the cache.

### S11 — H-10 transcription atomicity
The report says a failed transcription can leave partial segments with a stale completed flag. Acceptance: transcription state is committed atomically or restored on failure.

### S12 — H-11 FFmpeg diagnostics
The report says missing FFmpeg/ffprobe errors are unclear. Acceptance: setup and runtime errors identify the missing executable and a useful corrective action.

### S13 — H-12 installer Python detection
The report says `install.bat` can select global Python and report success incorrectly. Acceptance: the installer validates the chosen interpreter/environment and fails clearly on an incomplete install.

### S14 — H-13 export deletion confirmation
The report says deleting an exported video has no confirmation. Acceptance: destructive removal requires a clear confirmation or reversible trash action.

### S15 — H-14 FPS source of truth
The report says the project FPS control is ignored by export. Acceptance: project FPS is used by default and any export override is explicit.

### S16 — H-15 hook-word matching
The report says substring matches and ambiguous Spanish words reduce AI clip ranking quality. Acceptance: only intended whole-word signals affect ranking.

### S17 — H-16 media cache cleanup
The report says normal asset deletion leaves thumbnails/waveform caches. Acceptance: deleting an eligible asset also removes its owned cache files safely.

### S18 — H-17 close-time save
The report says `sendBeacon` is referenced but never called. Acceptance: the close-time save request is actually sent when needed, or the dead code is removed in favor of a proven recovery path.

### S19 — H-18 startup readiness and port errors
The report says the browser opens before the server is ready and fixed-port failure is unclear. Acceptance: the UI opens after readiness and port conflicts produce a useful message.

### S20 — H-19 waveform error handling
The report says error JSON is treated as waveform data. Acceptance: failed waveform requests render a stable unavailable state without repeated render exceptions.

### S21 — H-20 API input validation
The report says malformed values often become 500 responses. Acceptance: invalid client input receives a clear 4xx response without exposing exception details.

### S22 — H-21 transcription temporary cleanup
The report says temporary WAV files survive failed transcription. Acceptance: temporary audio is cleaned on success and failure.

### S23 — H-22 documentation accuracy
The report says README behavior/privacy claims and feature coverage are stale. Acceptance: documentation reflects current preview support, link clipping, model/component downloads, cookies, and media relinking.

### S24 — Unverified security and compatibility risks
The report lists risks that have not been reproduced, including local API exposure and remote yt-dlp components. Acceptance: investigate safely and keep them labeled unverified until evidence supports a fix; do not implement speculative changes as confirmed defects.

### S25 — Comprehensive project review
The user asked: “analiza el proyecto completamente analizalo pra que lo comprenda como funciona etc, quiero que encuentres errores, bug, cosas que no deben estar cosas que debería estructurase bien, cosas que no esten funcionanndo arreglarlo solucionarlo, tambienmira que todo este llendo bien, mira su interfaz si te parece que todo esta organizado como debe estar, busca averigua repositorios en github o etroas partes open source para que te de idea y no se puedas mejorar aun mas esta app este proyecto puedas evolucion agregar nuvas mecanicas o mojerar aunn mas lo que ya tiene investiga busca comprende cada cosa y mira si puedes mejorar el proyecto”. Acceptance: explain the architecture and main workflows, distinguish source-confirmed defects from unverified runtime behavior, inspect the interface structure, compare relevant open-source projects, and implement only improvements that can be safely verified within the available checks.

### S26 — Keep local tooling out of the repository
The user asked for “cosas que no deben estar” and better project structure. Acceptance: add ignore rules for local virtual environments, Python bytecode/cache, and agent-local `.atl` metadata without hiding application source or task documentation.

### S27 — Handoff execution plan for another AI
The user asked: “realizame un plann detallado de todo el programa de todo lo que has averiguado de todo lo que hay que realizarle de todo lo que hacer etc unn plan detalaldo para pasarcelo a otra IA y eo haga el trabajo de todo tu te encargaras de analizar y comprender todo y encotnrar coasa etc para mejorar la app y medaras plan detallados cada vez que te lo pida para pasarcelo a la otra IA y ella se encargara de hacer todo lo pesado todo todo”. Acceptance: give another AI an actionable, staged plan for understanding and improving the whole app, using the existing findings and exact acceptance criteria, including tests, safe execution limits, open-source ideas, and handoff evidence. Keep optional product ideas separate from bug fixes and label all unverified behavior.

### S28 — Full re-analysis, bug fixing and vulnerability review
The user asked (2026-12-12): “si claro, también realiza un plan detallado de todo lo encontrado y para solucionar todo de una buena ves annaliza el proeycto y comprendelo encuentra cosas que no cuadren errores bugs y arreglalos  mira que todo este bien revisa si tiene vulnerabilidades”. Acceptance: baseline commit, runnable test suite, fixes for confirmed defects with tests, a vulnerability review with fixes for demonstrated issues, and an updated detailed plan.

### S29 — New defects found in the 2026-12-12 review
Source-confirmed and now tested: (a) unauthenticated localhost API reachable from other web pages (multipart upload/relink, GET-triggered yt-dlp fetches) and via DNS rebinding; (b) project colours reach the FFmpeg filtergraph unescaped; (c) arbitrary Whisper model names accepted; (d) proxies of path imports and files of YouTube downloads leaked on asset deletion; (e) failed relink left the uploaded file; (f) a failed FFmpeg thumbnail/sprite could be cached as a broken image; (g) frontend autosaved every 60 s even when idle, overwriting other tabs; (h) one failed poll aborted job tracking; (i) Escape closed every stacked dialog.

#### Handoff plan (rewritten 2026-12-12 after verified fixes)

**Current state (evidence in Tasks and Log):** baseline commit `35de345`; fixes in `a1f8257` (backend), `c4660da` (frontend), `269d8f7` (installer/startup), plus docs. 47 pytest tests and 4 Node tests pass and run in seconds with isolated storage. H-01..H-22 are implemented; most are now behavior-verified by tests (see Tasks). What is NOT yet proven: real browser flows with real media, and the residual items below.

**System map:** `backend/app/main.py` Flask routes, request guard, startup (`run()`); `db.py` SQLite schema/migrations (`init_db`), `ex`/`ex_count`/`q`/`one`, atomic `replace_transcription`; `jobs.py` single-lock job queue with per-job cancel event, `claim_retry`; `ffmpeg_utils.py` tool discovery (`ffbin`/`require_tool`), cancellable `run_ffmpeg`; `ingest.py` import/proxy/relink/YouTube; `media.py` thumbnails/sprites/waveform/scenes with atomic cache writes; `ai.py` Whisper, Argos translation, clip scoring; `timeline_render.py` project JSON → FFmpeg filtergraph; `subs_ass.py` captions; `faces.py` OpenCV reframe. Frontend `static/js`: `store.js` state + save (revision, dirty flag, serialized), `api.js` fetch + job polling/cancel, `util.js` DOM helper `h()` (text-safe), modal, task cards; `dialogs.js`, `library.js`, `inspector.js`, `timeline.js`, `preview.js`, `actions.js`, `main.js`.

**Rules for whoever continues (human or AI):**
- Read this whole file first. Work on branch `fix/clipforge-audit-fixes`; one Conventional Commit per coherent unit; never push without the owner's OK.
- Test-first: write the failing test, see it fail, fix, see it pass, run both suites. Tests must use `backend/tests/conftest.py` (sets `CLIPFORGE_STORAGE` to a temp dir) — never the real `~/ClipForgeStudioData`.
- No network in tests (no YouTube, no model downloads, no winget). Fake subprocesses/FFmpeg as the existing tests do.
- Any change to the request guard, DB schema, job queue/saves, or installer is high risk: add tests for races/bypasses and get an independent review.

**Remaining work, in priority order:**

1. *Independent-verifier nits* — DONE (`b6285d0`, L52): raw Host header parsed strictly, integer-only revisions, cancel reaches silent FFmpeg and batch downloads, failed retry restores the old job.
2. *End-to-end in a real browser* — DONE (L48): `backend/tests/e2e/browser_flow.py`, 14/14 steps, two consecutive runs. Still not covered: YouTube flows (network), transcription/translation (model downloads), retry of a failed export through the UI (covered by API tests).
   - Media-card "+" and delete buttons appear only on hover (keyboard users cannot reach them) — part of item 4.
3. *Frontend residuals* — DONE (`00ad490`, `abe4da5`): reframe after undo, stage click, ruler scrub, SRT blob URL, AI tab fetch; recovery drafts per tab (Node test `drafts.test.mjs`); pending edits sent on `pagehide` with keepalive (E2E). Not reproducible, left as is: `actions.js` split-layout change after `cropDialog`; `removeSilences` cuts by time on the current project.
4. *Accessibility* — DONE (`00ad490`, `abe4da5`, `cacc45a`): labels, card buttons, switches, command bar, dialog focus; timeline clips and transcript rows focusable with Enter/Space; Space on a focused control no longer toggles playback; muted/dim colours raised to WCAG contrast; layout checked by screenshots at 1440/1024/800 px — top bar collapses to labelled icons, columns shrink with minimums, player controls wrap.
5. *Backend residuals* — DONE (`b6285d0`): `peaks/scenes/silences` cancellable via `run_capture`; failed/cancelled YouTube download removes its partial files; damaged projects listed with `damaged: true`. Accepted: job `error` text may include local paths (local user only).
6. *Security register (S24) — status after review:* cross-site requests and DNS rebinding were real for an unauthenticated localhost API → fixed and tested. Accepted/by design, documented in README: yt-dlp may download the EJS component from GitHub; browser cookies are read only when the user picks a browser; "import by path" reads any local file the local user names; uploads have no size cap (local use). Binding: `run()` always listens on 127.0.0.1 and no flag or environment variable changes it (checked `main.py`, `run.bat`, `run.sh`), so a LAN bind needs a code change.
7. *Optional product ideas (only after 1-6):* autosave snapshots/restore (Kdenlive), configurable scene detection (PySceneDetect), EDL/CSV/OTIO import/export (LosslessCut), automatic silence editing (auto-editor), a jobs panel listing queued/running/failed jobs with cancel/retry. Each needs its own short spec and tests.

**Completion definition:** items 1-4 done with tests, item 2 executed and recorded with evidence, every H-01..H-22 marked behavior-verified or with the exact missing check.

### S30 — Product idea: jobs panel
User choice (L54): “Panel de trabajos (Recommended) — Lista de trabajos en cola/corriendo/fallidos con cancelar y reintentar.” Acceptance: `GET /api/jobs` lists recent jobs newest first with status, progress, error and a `retryable` flag, never internal payloads, `limit` 1–200 validated; a top-bar button with an active-job badge and a palette entry open a panel that cancels queued/running jobs and retries retryable ones; existing `/api/jobs/<id>` and `/api/jobs/retryable` unchanged.

### S31 — Product idea: project versions (snapshots)
User approved the recommendation (L56: “ok”) — “**snapshots del proyecto con restaurar**”. Acceptance: on save, the previous version is kept automatically at most every 5 minutes (last 30 kept); named versions can be saved (last 50 kept); restore requires the open revision (409 if stale) and first keeps the replaced state as “Antes de restaurar”; snapshots belong to one project and are deleted with it; the save compare-and-set and legacy PUT without revision keep working; a Versions dialog is reachable from the palette and the Projects dialog.

### S32 — Product idea: silence removal with preview
User approved (L59: “si calro”) the plan item “**quitar silencios automáticamente, con vista previa antes de cortar**”. Acceptance: `POST /api/assets/<id>/silences` runs as a cancellable background job (visible in the jobs panel) returning `{"silences": [[start, end], ...]}`; `noise_db` must be between -90 and 0 and `min_dur` between 0.1 and 10 (clear Spanish error otherwise); assets without audio are rejected; the cut computation is a pure, tested function (clip speed, clip bounds, padding, too-short ranges); a dialog lets the user set noise level, minimum duration and padding, analyse, review the ranges (checkbox per range, total seconds, marks on the timeline ruler, click to listen) and apply the checked ones in a single undo step.

### S33 — Product idea: configurable scene detection
User approved phase 2 (L61: “si claro”) of the plan item “**detección de escenas configurable**”: a sensitivity control (threshold 0.1–0.9) and a minimum distance between cuts in the Scenes panel, and the list of cuts can be reviewed before splitting the clip. Acceptance: `POST /api/assets/<id>/scenes` rejects a threshold outside 0.1–0.9 with “El umbral debe estar entre 0,1 y 0,9.” and passes the threshold to FFmpeg; the minimum-distance filter is a pure tested function; each detected cut has a checkbox and only checked cuts are split, in one undo step.

### S34 — Product idea: cut list export/import (EDL/CSV)
User approved phase 3 (L63: “ok dale”) of the plan item “**importar y exportar la lista de cortes en EDL o CSV**”. Acceptance: the timeline's media clips export as CSV (`track,kind,source,in,out,start,speed`, seconds, spreadsheet-formula-safe names) and as a CMX3600 EDL at the project frame rate, both as downloads; a CSV (comma or semicolon with decimal comma) or EDL file imports by matching `source` to library media by name (never used as a path), appended after the current end of the timeline in one undo step; missing media are reported and skipped; malformed files are rejected whole with the line number (size ≤ 1 MB, ≤ 2000 cuts, finite non-negative times, out > in, speed 0.1–16). Parsing and formatting are pure tested functions; assumption: EDL ignores clip speed (no M2 events).

## Tasks

Status legend: *verified* = covered by an automated test that failed before and passes now (or exercised against the real server); *static* = code reviewed only.

- T1 — S2 — inline — verified (static + `volumeAt` now shared by preview and timeline, `c4660da`); browser playback pending.
- T2 — S3 — inline — verified: `test_asset_used_by_project_cannot_be_deleted`, `test_export_with_missing_asset_fails_clearly`.
- T3 — S4 — inline — verified (`a1f8257`, `c4660da`): revision column + compare-and-set PUT (`test_projects.py`), frontend sends revision, stops on 409 (`tests/js/save.test.mjs`), real-server smoke 200→409.
- T4 — S5 — inline — verified: `test_invalid_payload_is_rejected_and_data_preserved`, `test_unknown_project_is_not_found`, `test_create_with_invalid_data_is_rejected`.
- T5 — S6 — inline — verified: `test_failed_export_leaves_no_output`.
- T6 — S7 — inline — verified (`a1f8257`, `c4660da`, `b6285d0`): queued/running cancel, queue released, FFmpeg child killed, silent FFmpeg and analysis commands cancellable (`test_residuals.py`).
- T7 — S8 — inline — verified: upload/path/relink failure cleanup tests.
- T8 — S9 — inline — verified (`a1f8257`): retry claims old job once (409 on repeat), retry data cleared on success and at startup.
- T9 — S10 — inline — verified: waveform and thumbnail failures are not cached.
- T10 — S11 — inline — verified: `test_transcription_replace_rolls_back_for_missing_asset`.
- T11 — S12 — inline — verified: `test_missing_ffmpeg_gives_actionable_error`.
- T12 — S13 — inline — verified (`269d8f7`): installer run in a scratch dir — missing Python → error exit 1; incomplete base install → error exit 1; AI missing → warning exit 2; never prints "Listo" on failure. Full success path on a clean PC not run.
- T13 — S14 — inline — static (confirmation dialog); browser pending.
- T14 — S15 — inline — static; browser pending.
- T15 — S16 — inline — verified: parametrized `test_hook_words_match_whole_words_only`.
- T16 — S17 — inline — verified: cache/proxy removal tests.
- T17 — S18 — inline — verified (`abe4da5`): per-tab drafts (Node) and `pagehide` keepalive save (E2E step "an edit made just before leaving the page is saved").
- T18 — S19 — inline — verified (`269d8f7`): `test_startup.py` + run.bat against an occupied port.
- T19 — S20 — inline — static; browser pending.
- T20 — S21 — inline — verified: malformed JSON, non-finite sprite numbers, rename type, model/language validation.
- T21 — S22 — inline — static (try/finally).
- T22 — S23 — inline — complete; README updated again for cancel, conflicts, ports, security, tests.
- T23 — S24 — inline — complete: cross-site/DNS-rebinding fixed and tested; remaining items classified in handoff item 6.
- T24 — S25 — delegated read-only frontend audit + inline backend review — complete for this pass; residuals listed in handoff items 3-5.
- T25 — S26 — inline — complete.
- T26 — S27 — inline — complete; plan rewritten 2026-12-12.
- T27 — S28 — inline — verified (`a1f8257`): request guard (`test_security.py`), hex-only filter colours, Whisper model allow-list.
- T28 — S29 — inline — verified: app-owned proxies/YouTube downloads deleted with their asset; failed relink upload removed; atomic thumbnail/sprite/waveform caches.
- T29 — S28 — delegated independent verifier — complete: no blockers; 2 should-fix findings fixed with tests (L46).
- T30 — S28 — inline — verified (`b6285d0`): verifier nits and backend residuals, `test_residuals.py`; 10 consecutive full runs pass.
- T32 — S30 — inline — verified (`edd9ed8`): `test_jobs_panel.py` (3 RED → GREEN, 1 regression guard); E2E step "jobs panel lists past jobs and cancels a running export"; 67 pytest, 11 Node, 21/21 E2E.
- T33 — S31 — inline — verified (`d853686`): `test_snapshots.py` (10 tests, 9 RED → GREEN, includes 4 concurrent saves with one winner), 5 consecutive full runs (77 pytest); E2E step "a saved version can be restored and the replaced state is kept" (22/22). Risk: item 4 → independent verifier: PASS WITH SHOULD-FIX, all fixed (L58).
- T34 — S32 — inline — verified: `test_silences.py` (8 tests, 7 RED → GREEN; non-numeric guard already passed), `tests/js/silence.test.mjs` (5, RED module missing → GREEN); E2E step "silence removal previews the ranges and applies only the checked ones in one undo step" (23/23); 89 pytest, 16 Node. Risk: none (the endpoint's only consumer is the bundled frontend, changed in the same commit; `ai.py` calls `ffmpeg_utils.silences` directly and is unchanged).
- T37 — S33 — inline — verified: `test_scenes.py` (5 tests, 4 RED → GREEN; pass-through guard already passed), `tests/js/scenes.test.mjs` (4, RED module missing → GREEN); E2E step "scene detection honours the minimum distance and splits only the checked cuts in one undo step" (24/24); 94 pytest, 20 Node. Risk: none (threshold range only narrows inputs the bundled UI never sent).
- T38 — S34 — inline — verified (`2590381` + fixes commit): `tests/js/cutlist.test.mjs` (9 tests, RED module missing → GREEN); E2E step "cut list exports CSV and EDL and imports back after the timeline end in one undo step" (25/25, 3 runs); 94 pytest, 29 Node. Risk: item 3 (shared `addAssetClip` refactored into `placeAssetClip`, used by every add-media path) + untrusted file parsing → independent verifier: no blocker; 3 should-fix + 2 nits fixed with tests (L65).
- T31 — S25 — inline — verified (`abe4da5`, `cacc45a`): per-tab drafts, keyboard clips/transcript, contrast, narrow layout; E2E 20/20.

## Log

### L1 — Original request
“bueno por mientras por que no vas trabajando con lo que claude en cotro vas solucioando los problemas”

### L2 — Initial state and first fix
The attached review reports H-01 through H-22 as confirmed by static inspection, with additional risks and proposals. The repository has no commits yet and all project files are untracked, so no prior tracked baseline is available. Created branch `fix/clipforge-audit-fixes`. Fixed H-01 by exporting the existing `volumeAt` helper and importing/using it in the preview. `node --check` passed for both changed JS files; no browser-level test runner is present. High-risk findings involving stored project data will be handled with explicit care and their own checks.

### L3 — T15 started
H-15 is a bounded ranking bug: hook terms are currently matched as arbitrary substrings, causing words such as “ojo” to match inside “rojo”. Planned fix: use Unicode-aware whole-word/phrase boundaries while preserving the existing configured terms.

### L4 — T15 completed
Added a Unicode-aware boundary regex built from the existing hook list. A focused stdlib check derived that list from `ai.py` and passed positive cases (`ojo`, `wait`, `por qué pasó`) and negative substring cases (`rojo`, `nonstop`, `secretario`). No project Python test suite exists; no model or FFmpeg runtime was invoked.

### L5 — T16 started
The cache files are deterministic and asset-scoped: `thumbs/a<ID>.jpg`, `cache/peaks_<ID>.json`, and `cache/sprite_v4_<ID>_*.jpg`. The YouTube clip discard path already removes these three forms; normal asset deletion does not.

### L6 — T16 completed
Added `_clear_asset_cache(aid)` and reused it in both normal asset deletion and YouTube clip discard. It removes only the three known asset-scoped cache forms and tolerates filesystem cleanup errors. Python AST parsing passed; runtime deletion behavior was not executed because the project has no test harness and this cleanup touches local user storage.

### L7 — T14 started
The inspector stores FPS on the active project, but the export dialog initializes its FPS only from global settings. The renderer already accepts the dialog FPS, so use the active project's FPS as the dialog default while retaining the explicit export selector.

### L8 — T14 completed
Export dialog now initializes its selector from the active project's FPS (with the existing global preference as fallback); the user can still override it for that export. `node --check` passed for `dialogs.js`.

### L9 — T19 started
`loadPeaks` currently parses all responses as successful data; error JSON can omit `peaks`, which later makes `drawWave` throw during animation-frame rendering. Validate HTTP status and response shape, then cache a stable empty result on failure.

### L10 — T19 completed
`loadPeaks` now rejects non-2xx responses and malformed waveform payloads, caches the established empty-waveform shape on failure, and rerenders to clear the loading state. `node --check` passed for `timeline.js`; browser/API failure behavior was not exercised.

### L11 — T5 started
Exports currently render directly to the final `.mp4` path and register only after success, so failures can leave an unregistered file. Render to a unique temporary MP4 in the export directory, atomically rename it only after successful completion, and remove it on exceptions.

### L12 — T5 completed
Exports now render to a uniquely named partial MP4 in the destination directory, publish it only after render completion, remove it if rendering or DB registration fails, and choose a suffix if the timestamp-based final name already exists. Python AST parsing passed; FFmpeg/SQLite failure injection remains pending.

### L13 — T21 started
Transcription writes `audio_<asset-id>.wav` and only removes it on the success path. Put the extraction/model/transcription flow under `try/finally` so the temporary file is removed after any failure.

### L14 — T21 completed
Wrapped transcription processing in `try/finally`; the temporary WAV is removed whether extraction, model loading, database writes, or transcription succeeds or raises. Python AST parsing passed; no Whisper/FFmpeg runtime was run.

### L15 — T22 started
README's “nothing is uploaded anywhere” claim is too broad, and its preview compatibility note is stale. The app processes edits locally but the link flow contacts YouTube and first-use model/runtime components may be downloaded. Add accurate privacy/network notes and short descriptions of the implemented YouTube clips, chroma key, and media relinking flows.

### L16 — T22 completed
Updated the local-processing/network statement; documented YouTube link-to-clips, green-screen removal, media relinking, Whisper/Argos model downloads, optional yt-dlp EJS downloads and browser-session cookies; corrected the obsolete `object-view-box` statement. Structural readback remains the applicable check for this documentation-only change.

### L17 — T17 started
`touch()` writes the recovery draft synchronously to `localStorage` before scheduling the delayed server save, while the `beforeunload` listener only references `navigator.sendBeacon` and sends nothing. Remove the dead listener and retain the actual recovery-draft path.

### L18 — T17 completed
Removed the no-op `beforeunload` listener; synchronous recovery-draft writing remains in `scheduleSave()` before the delayed server save. `node --check` passed for `main.js`; no browser-close scenario was run.

### L19 — Verification and continuation state
Final static checks passed: Node syntax checks for `store.js`, `preview.js`, `dialogs.js`, `timeline.js`, and `main.js`; Python AST parsing for `ai.py` and `main.py`. No project test suite exists, and no browser, FFmpeg, Whisper, YouTube, database-failure, or other-PC runtime checks were run. Nine findings are complete: H-01, H-05, H-14, H-15, H-16, H-17, H-19, H-21, H-22. The remaining work includes data deletion/overwrite, concurrency, persisted transcription/retry state, API behavior, installer/runtime startup, and unverified risks. These items require independent verification under repo instructions; the configured verifier model `gpt-6.1-sol` is unavailable in this runtime (only `gpt-6-luna` and `gpt-5.6-luna` are offered). The workspace had no initial Git commit and its project files remain untracked, so changes are uncommitted and there is no tracked baseline.

### L20 — User clarification
“yo no tengo ningun proyecto esos que estan hay son todos de prueba haciendo prueba para ver si funcionaba cada cosa asi que no te preocupes”
Current projects and media are rebuildable test data, so proceed with authorized persistence/media fixes; retain product safeguards for future users. The required independent verifier is still needed for changes that affect concurrency or installation behavior.

### L21 — T2 started
Prevent deletion of any asset referenced by a saved project, with a clear 409 message naming affected projects. Also make export fail visibly when a clip references an asset row that no longer exists instead of silently skipping that clip.

### L22 — T2 completed
Asset deletion now scans saved project JSON and refuses removal with HTTP 409 and the affected project names; malformed project data also blocks deletion safely. The library surfaces that response as a toast. Export now fails with an actionable error for missing asset rows or missing source files rather than silently omitting the clip. Node syntax check passed for `library.js`; Python AST parsing passed for `main.py` and `timeline_render.py`. Integration behavior remains untested.

### L23 — T4 started
Validate the project PUT body before writing: require a JSON object whose `data` is an object with `tracks` and `clips` arrays, and return 404 for an unknown project ID. Keep valid saves unchanged.

### L24 — T4 completed
Project PUT now rejects non-object JSON, missing/invalid `data`, missing track/clip arrays, and non-text names with 400; it returns 404 for nonexistent project IDs and preserves the existing valid-save shape. Python AST parsing passed. The Flask endpoint was not executed against the local database.

### L25 — T7 started
`register_asset` inserts the asset row before proxy generation, and the upload route saves an app-owned copy before the job begins. On failure, remove only app-owned import/proxy/repair outputs and any row created by this attempt; never delete a user-selected external source path. Give generated recording repairs unique names to prevent collisions.

### L26 — T7 implementation and pending proof
`register_asset` now cleans app-owned uploaded inputs, generated repair files, proxy files, and any row inserted by the failed attempt; external `path` sources are preserved. Repair filenames include a random suffix. Python AST parsing passed. Runtime failure injection and differential checks across upload/path/YouTube callers were not run, so this task remains partial.

### L27 — T13 started
Add a confirmation before removing an exported video, and handle deletion errors visibly. Keep the existing deletion endpoint and storage behavior.

### L28 — T13 completed
The exported-video delete control now asks for confirmation with the filename and irreversibility stated, and surfaces API errors through a toast. `node --check` passed for `dialogs.js`; the UI interaction was not run in a browser.

### L29 — T9 started
Make waveform, scene, and silence analysis raise an actionable error when FFmpeg exits unsuccessfully. In particular, `peaks()` must raise before writing its cache so a transient media/process failure cannot be cached as an empty waveform.

### L30 — T9 completed
Added one FFmpeg result checker and used it in peaks, scenes, and silence detection. Failed peak analysis now raises before cache creation; scene jobs and silence analysis surface the error to their existing UI handlers. Python AST parsing passed for both modules; FFmpeg failures were not injected.

### L31 — T11 started
Add a shared required-tool resolver for FFmpeg/ffprobe operations so a missing executable raises an actionable setup error instead of passing `None` to `subprocess.run`. Keep `check_tools()` as a non-throwing status probe for the UI.

### L32 — T11 completed
Added `require_tool()` and used it for ffprobe probing, FFmpeg rendering/silence/waveform/scene operations. Missing binaries now produce a direct installation/PATH hint, while `check_tools()` remains a status probe. Python AST parsing passed; missing-tool runtime behavior was not simulated.

### L33 — T20 started
Add common request-body/numeric validation for the endpoints cited by H-20, return clear 400 responses for malformed client input, and stop returning raw unexpected exception strings to clients while retaining server traceback logging.

### L34 — T20 implementation and pending proof
Added common JSON-object, finite-number, and integer validators with a dedicated 400 handler. Applied them to path/YouTube imports, captions, silence/scene analysis, reframe, hook ranges, and AI clip parameters/edits. Unexpected server exceptions now return a generic 500 message while the traceback remains in the local console. Python AST parsing passed; no Flask test client was run, so valid/invalid HTTP responses remain unverified.

### L35 — T10 started
Consume the Whisper generator and build segment/word rows before touching existing transcription data. Then delete and replace segments, words, and the transcribed marker in one SQLite transaction so an extraction/model/generator failure preserves the prior transcript.

### L36 — T10 implementation and pending proof
Transcription now accumulates generated rows before writes and calls `replace_transcription`, which deletes/inserts segment and word rows and updates the asset marker inside one `BEGIN IMMEDIATE` transaction with rollback on errors. A missing asset aborts the transaction. Python AST parsing passed for `ai.py` and `db.py`; database rollback/failure behavior was not executed, so the task remains partial.

### L37 — Current checkpoint
Final syntax checks passed for six changed JS modules (`store.js`, `preview.js`, `dialogs.js`, `timeline.js`, `main.js`, `library.js`) and seven Python modules (`main.py`, `timeline_render.py`, `ai.py`, `ingest.py`, `media.py`, `ffmpeg_utils.py`, `db.py`). A repository search confirmed the undefined `keyValue()` call is gone. No application, Flask client, browser, FFmpeg, Whisper, or SQLite failure-injection test was run. Status: 14 findings implemented with static checks; H-07, H-10, and H-20 remain partial pending behavior tests; H-03, H-06, H-08, H-12, H-18 and T23 remain pending. The independent verifier model required for concurrency/runtime-environment changes is unavailable (`gpt-6.1-sol`); no commits exist and this branch still has no tracked baseline.

### L38 — Comprehensive review requested
The user requested a complete project explanation, defect and structure review, interface assessment, open-source research, and fixes for problems that can be established. A read-only explorer mapped Flask/SQLite/media processing and the editor UI. Static review confirmed pending project revision checks, cancellation, retry cleanup, installer failure handling, and startup readiness issues; runtime behavior was not exercised. Open-source comparisons: LosslessCut for segment/project workflows, PySceneDetect for configurable scene analysis, auto-editor for automatic silence editing, and Kdenlive for project autosave/backup and asset management. JavaScript and Python syntax checks passed (10 JS modules and 13 Python modules). No test suite was found. Existing worktree has no commits and all project files are untracked.

### L39 — T25 started
Added a narrow `.gitignore` for local virtual environments, bytecode, agent-local `.atl` metadata, local environment files/logs, and project-local app data. Checking the rules against the existing workspace before closing this task.

### L40 — T25 completed
Confirmed `.venv`, `.atl`, `.env`, and log files match the intended ignore rules; `backend/app/main.py` and `odd/tasks/clipforge-audit-fixes.md` remain visible to Git. No application code or user media is ignored by the new rules.

### L41 — Detailed AI handoff plan
Added S27 and T26 with a ten-phase implementation handoff for another AI: baseline/test map; verification of existing fixes; project concurrency; cancellable jobs/retries; Windows install/startup; API/import/export validation; UI/accessibility; bounded security review; optional roadmap informed by LosslessCut, PySceneDetect, auto-editor, and Kdenlive; and evidence-based closeout. The plan incorporates sandbox, model availability, no-commit/publish, and no-unverified-claims constraints. No source code or runtime tests were run for this planning task.

### L42 — User request (2026-12-12)
“si claro, también realiza un plan detallado de todo lo encontrado y para solucionar todo de una buena ves annaliza el proeycto y comprendelo encuentra cosas que no cuadren errores bugs y arreglalos  mira que todo este bien revisa si tiene vulnerabilidades”

### L43 — Baseline and test harness
Created baseline commit `35de345` (repo-local git identity set because none existed). Installed pytest into `.venv` (`requirements-dev.txt`). Added `backend/tests` with isolated storage. First run: 21 tests passed (proving H-02, H-04, H-05, H-07, H-09, H-10, H-11, H-15, H-20 at runtime for the first time) and 18 failed on the new findings (RED).

### L44 — Fixes
Backend `a1f8257`: request guard, revisions, job cancel, retry claim, input validation, ownership-based file cleanup, atomic caches. Frontend `c4660da`: serialized dirty-only saves with revision and 409 handling, cancel buttons, resilient polling, modal fixes; Node tests failed on the previous frontend (RED, checked against `git archive HEAD`) and pass now. Setup `269d8f7`: installer validated, readiness-based browser opening, port conflict message. Full suites: 47 pytest + 4 Node passed (3 consecutive pytest runs stable). Real waitress server smoke on port 8765 with temp storage: same-origin requests 200, stale PUT 409, cross-site upload 403, rebinding Host 403.

### L45 — Risk
Risk: items 1 (projects.revision migration), 2 (request guard), 4 (job cancel/save concurrency), 5 (installer). Independent verifier launched on `35de345..269d8f7`.

### L46 — Independent verification
Verifier (read-only, scratch dirs only) re-ran both suites (47 + 4 pass) and probed: Host/Origin/Sec-Fetch-Site bypass attempts all 403; migration idempotent on a baseline-schema DB; 8 concurrent retries → one 200; 8 concurrent PUTs with the same revision → one 200. Verdict: no blockers. Should-fix confirmed and now fixed with RED→GREEN tests: (1) importing `app.main` ran job recovery, so a second run.bat marked the running instance's jobs as interrupted → recovery moved to `db.recover_interrupted_jobs()` called by `run()` only after the port check; (2) a job cancelled while queued skipped its cleanup, leaking the relink/upload file → `start_job(cleanup=...)` runs on failure and cancellation. Ctrl+S now explains the conflict state. Suites: 51 pytest + 4 Node pass. Installer verified by reading plus the scratch runs in L44; full clean-PC success path not run.

### L47 — User request (2026-12-12)
“si claro dale” — run the end-to-end browser check.

### L48 — Browser end-to-end
No in-app browser tool in this session, so used Playwright (Python, added to requirements-dev) driving the installed Microsoft Edge headless; server started on port 8770 with throwaway CLIPFORGE_STORAGE and a 40 s synthetic FFmpeg clip. 14/14 steps passed in two consecutive runs: load, import via the real file input, add to timeline + autosave, reload, two-tab conflict (stale tab refused, dialog shown, reload shows newer data), real 720p export listed, 4K export cancelled leaving no partial file, refusal to delete an in-use asset, relink after the source disappears, no page exceptions, only expected HTTP errors (deliberate 409, 404 media while missing). A `GET /null` seen during development came from the test's own `wait_for_function(... && window.fetch)` (Playwright invoked the returned function), proven with a CDP initiator trace — not an app bug. Observations: importing also auto-adds the clip to the timeline; media-card buttons are hover-only.

### L49 — User request (2026-12-12)
“ok dale” — continue with frontend residuals and accessibility.

### L50 — Frontend residuals and accessibility
RED first: Node test showed reframe writing into the orphaned clip after undo (keys undefined) and an extra undo entry for a deleted clip. Fixed in `00ad490` with E2E steps for the browser-only behaviour (18/18 steps, two consecutive runs). The E2E caught two mistakes of mine during the work: a missing `labelFor` import in `inspector.js` (page crashed on load; `node --check` cannot see it) and hiding card buttons with `display:none`, which makes them unfocusable so `:focus-within` never fired (switched to opacity). Also found an intermittent pytest failure (1 in ~15 runs): jobs published `failed` before running cleanup from `76cfe7d` → cleanup now runs first (`eec89ce`), 25 consecutive runs pass. Suites: 51 pytest, 6 Node, 18 E2E steps.

### L51 — User request (2026-12-12)
“sigue con los pendientes una ves terminado y no quede dnada dpor arreglar o solucionar etc puedras continuar con las nuevas ideas”

### L52 — Backend residuals
Adding a cancel watchdog that killed the process made the suite hang in 5 of 8 runs: `for line in proc.stdout` waited for EOF, which never came, because the venv launcher's child process kept the pipe open after the launcher was killed. The fix reads FFmpeg output on a daemon thread and checks cancellation every 200 ms; `run_capture` uses `communicate(timeout=0.2)` and never waits for EOF after a kill. 10 consecutive full runs pass (63 tests). Committed `b6285d0`.

### L53 — Frontend pending items and layout
RED: the Node draft test failed (no module) and the two new E2E steps failed on the old frontend (Space started playback and did not select the clip; an edit made just before leaving was lost). GREEN in `abe4da5`. Contrast measured: `--dim` 2.4–2.9:1 and `--muted` on panel3 4.38:1 → raised to 3.3+ and 4.85+. Screenshots at 1024 and 800 px showed Export and Settings off-screen and the inspector squeezed to 54 px → fixed in `cacc45a`. Suites: 63 pytest, 11 Node, 20 E2E steps. Handoff items 1–6 closed; next is item 7 (product ideas).

### L54 — User choice (2026-12-12)
Asked which new idea to start; answer: “Panel de trabajos (Recommended) — Lista de trabajos en cola/corriendo/fallidos con cancelar y reintentar. Usa la API que ya existe; riesgo bajo y mejora mucho el día a día.”

### L55 — Jobs panel
Delivered in `edd9ed8`. Remaining product ideas (handoff item 7): project snapshots/restore, automatic silence editing with preview, EDL/CSV import/export, configurable scene detection.

### L56 — User request (2026-12-12)
“ok” — approves starting with project snapshots/restore.

### L57 — Project versions
Saves now run in one `BEGIN IMMEDIATE` transaction (`db.save_project`) so reading the previous version, snapshotting it and the compare-and-set update cannot interleave with another writer. An unchanged save is detected by comparing parsed JSON (string comparison failed the RED test because the client re-serialises). Committed `d853686`.

### L58 — Verifier findings fixed
Independent verifier (12 concurrent PUTs → one 200, eleven 409, one snapshot; ownership, pruning scope and request guard confirmed) returned PASS WITH SHOULD-FIX. Fixed with regression tests: a lock timeout on `BEGIN IMMEDIATE` was masked by a failing `ROLLBACK`; restore copies shared the automatic pool (own limit of 10 now); clip counts computed in SQL instead of parsing every snapshot; project + snapshot delete in one transaction; restore button guarded against double use; dialog states the retention limits. 81 pytest (3 runs), 11 Node, 22/22 E2E.

### L59 — 2026-12-12 user
“realiza un plan detallado de todo lo que planeas hacer” → plan given (phase 1 silences S32, phase 2 scenes S33, phase 3 EDL/CSV S34). User: “si calro”. Starting T34.

### L60 — Silence removal with preview
`/silences` is now a `silences` job (cancellable, listed in the jobs panel) with ranges validated (-90..0 dB, 0.1..10 s) and no-audio assets rejected before any job starts. Cut math moved to the pure `static/js/silence.js`; the dialog keeps the detected ranges in media time and recomputes timeline cuts against the clip as it is when applied, so an edit while the dialog is open cannot shift the cuts. Ruler marks use a separate `marks` event so previewing does not mark the project dirty. E2E media now has silent gaps at 10–12 s and 25–27 s. Old-code RED of the E2E step not run (the old action had no dialog, so the step cannot pass on it).

### L61 — 2026-12-12 user
After the phase 1 report (“¿Sigo con la fase 2, la detección de escenas configurable?”) the user answered “si claro”. Starting T37.

### L62 — Configurable scene detection
Threshold now 0.1–0.9 (0 or 1 made FFmpeg flag every frame or none). Minimum distance is the pure `static/js/scenes.js` `spaceCuts`, applied client-side so changing it needs no new detection. Unchecked cuts are kept per time in the panel state and reset on a new detection. E2E media now has a full-frame red box 20–30 s to give two real cuts.
Intermittent E2E failure seen 2 of the first 4 runs on the pre-existing step "project survives reload" (`None` clips after reload, run aborted later); not reproduced in the next 8 runs. Cause not confirmed; the step now reports any open dialog (suspected: a "Recuperar cambios" prompt from the pagehide draft racing the keepalive PUT). Left open as a follow-up.

### L63 — 2026-12-13 user
After the phase 2 report (“¿Sigo con la fase 3, importar y exportar la lista de cortes en EDL o CSV?”) the user answered “ok dale”. Starting T38 (export + import in one task: they share the format code).

### L64 — Cut list export/import
Export/parse live in the pure `static/js/cutlist.js`; no backend change, imported names are only compared with library names. `addAssetClip` now delegates to `placeAssetClip(p, asset, opts)` so the import places many clips with the same fit/free-slot rules in one `change()`. CSV export prefixes `= + - @` names with `'` (spreadsheet formula injection) and the parser strips it back. Old verifier scratch `/tmp/tmp.27y3zJdeev` (one probe.py) removed.

### L65 — Cut list verifier findings fixed
Independent verifier (sonnet): S34 PASS on every item except limits; `placeAssetClip` refactor behaviour-identical for all 8 `addAssetClip` callers; no blocker. Fixed: times capped at 24 h (a row could place a clip ~3000 years out; images had `full = Infinity`); EDL frame field ≥ fps rejected; an import where nothing fits no longer pushes an empty undo step (Node test RED on old code → GREEN); unknown media duration treated as outside; EDL detection uses the extension or first line only. Left as accepted nits: row kind yields to asset kind, reel name used when FROM CLIP NAME is missing, `-0`/`.5` rejected, trimmed names, drop-frame read as non-drop. Verifier scratch `/tmp/tmp.YXcQXJ7fQS` removed. 94 pytest, 33 Node, 25/25 E2E.

### L66 — 2026-12-14 cause of the intermittent "project survives reload" failure (L62)
Found while adding a creator-tools E2E step, where it became deterministic: the server stores project JSON with sorted keys, clips created in the editor keep their own key order, and `openProject` compared the recovery draft with the server copy as JSON text — identical content looked different, so a spurious "Recuperar cambios" prompt blocked loading after any pagehide flush that kept the draft. Fixed with `drafts.sameProjectData` (key-order-independent compare) on branch `feat/creator-tools`; Node test RED → GREEN, E2E 27/27 twice.
