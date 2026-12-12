# ClipForge audit fixes — objective: repair confirmed findings from the static review.
# Branch: fix/clipforge-audit-fixes | Delivery: ask-on-risk | Runner: none present; use focused checks and document unavailable runtime checks.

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

#### Handoff plan

**Objective:** Finish the existing ClipForge Studio audit repairs, prove behavior with focused tests and safe local runtime checks, improve the editor only where a concrete usability or reliability issue is found, and return a verified implementation report.

**Prompt to the receiving AI:** “Read all of `odd/tasks/clipforge-audit-fixes.md` before editing. Follow S27’s handoff plan in order and use S2-S24 as the acceptance criteria for each existing finding. First reconcile the current workspace and findings against the actual source; preserve all untracked work. Implement and verify the safe, authorized repairs task by task. Follow the stated sandbox, model, test, data-preservation, and delivery constraints. Keep optional improvements separate, and report evidence and blockers instead of claiming unrun behavior.”

**System map for the executor:** This is a local desktop-oriented editor served in the browser. `backend/app/main.py` owns Flask routes and app startup; `db.py` owns SQLite schema and transactions; `jobs.py` runs long work on daemon threads behind one process-local lock; `ingest.py`, `media.py`, `ffmpeg_utils.py`, `ai.py`, `faces.py`, `subs_ass.py`, and `timeline_render.py` implement importing, analysis, AI, captions, and rendering. `config.py` places app data outside the repository by default. `static/index.html` declares the four-panel editor (library, inspector, preview, timeline); ten plain JavaScript modules under `static/js/` handle state, API calls, panels, preview, commands, and timeline; `static/css/app.css` defines the visual layout. `install.bat`, `run.bat`, `run.sh`, and the two requirements files define local setup. Read the current source and README before changing any behavior; this map is an entry point, not proof that runtime behavior works.

**Execution rules:**
- Work in the existing `fix/clipforge-audit-fixes` workspace. It has no commits and application files are currently untracked; preserve all existing files and changes, and establish a safe snapshot before editing. Do not reset, clean, or replace the workspace.
- Read this entire task document before implementation. Treat S1-S27 as scope and use the acceptance text under S2-S24 for each H-01..H-22 finding. Do not silently expand those requirements.
- Use test-first for each behavior with a meaningful deterministic test: write the failing test, observe RED, implement the smallest fix, observe GREEN, and run the relevant suite. Create the smallest useful test setup if absent, isolated from normal installs where practical.
- Test HTTP responses, SQLite rollback/concurrency, filesystem cleanup, subprocess failures, and UI flows using isolated temporary storage and synthetic media. Do not touch personal media or the default user data directory. If the required OS-enforced sandbox is unavailable, do source review and safe static checks only, mark behavior proof blocked, and give the exact safe validation needed; do not claim an unrun test passed.
- Project instructions prohibit target-code execution without network isolation, an allowlisted empty environment, read-only source exposure, scratch-only writes, and resource limits. Never download models/components, contact YouTube, read browser cookies, use real credentials, or run against a shared/live app as part of tests.
- Run each focused test and applicable suite once per task; include sibling behavior when shared helpers/routes change. Compare sibling command/API behavior before and after when a shared parser/helper changes. Keep generated media, databases, caches, and temporary test state outside the repository.
- Do not push or publish. For implementation commits, follow this repository's ODD work-unit rules only after establishing a safe, reviewable baseline; because the current repository has no commits and its application files are untracked, never sweep the entire existing project into a commit as a shortcut. If a safe scoped baseline cannot be established, report that delivery blocker. Do not install system packages or delete user data. Report failed, skipped, and blocked checks with their exact reason.
- If delegating bounded work, use the same available model `gpt-6-luna` (high reasoning for read-only mapping); do not request unavailable `gpt-6.1-luna` or `gpt-6.1-sol`. Keep shared-file ownership explicit and do not delegate independent verification unless required by the repository's high-risk rule and the verifier is actually available.

**Phase 1 — Establish baseline and test map**
1. Read this task document, README, requirements, startup scripts, and backend/frontend modules in the system map. Check Git state before writing; preserve the untracked workspace and `.gitignore`.
2. Record Python/Node versions, installed dependencies, FFmpeg/ffprobe availability using non-mutating checks, and whether a compliant sandbox/test browser exists. Do not install anything during reconnaissance.
3. Inventory tests and map endpoints/jobs/UI actions to owning modules. Create a ledger for H-01..H-22 with `implemented-static`, `behavior-verified`, `partial`, `pending`, or `needs-validation`; S2-S24 are the acceptance source. Existing checkpoint: 14 findings have implementation changes; H-07, H-10, H-20 are partial; H-03, H-06, H-08, H-12, H-18 and S24/T23 are pending. Reconcile against current files before relying on those counts.
4. Add the smallest useful automated test setup if absent and prove it runs without touching real app data or downloading dependencies. Record the runner and fixtures.

**Phase 2 — Verify existing repairs**
1. Cover H-01/H-14/H-15/H-17/H-19 in focused JS tests: volume automation preview/seek; project FPS as export default with explicit override; Unicode whole-word hook matching and substring negatives; local recovery draft on close/reload; malformed/failed waveform response becomes stable unavailable state.
2. Cover H-02/H-04/H-05/H-07/H-09/H-10/H-11/H-16/H-20/H-21 through Flask, SQLite, filesystem and subprocess fakes: referenced-media deletion guard and missing-media export error; invalid project body and unknown ID; no published partial export; failed import cleanup without deleting external sources; failed analysis does not cache; transcription rollback preserves old data; missing executable gives actionable error; owned cache cleanup; malformed input returns 4xx without traceback disclosure; temporary WAV cleanup on both outcomes.
3. Cover H-13/H-22 structurally and in a browser when available: export deletion confirmation/error display; README accurately describes current features, downloads, network, and cookie handling.
4. Assert full observable effects (response/exit code, saved rows, files, and UI state), not only function return. Keep unrun runtime cases partial.

**Phase 3 — Prevent lost project edits (H-03, high risk: persisted data/concurrency)**
1. Add an isolated stale-client test: save revision A, save newer B, then submit A; B stays intact and stale client receives a conflict response.
2. Choose a backward-compatible revision strategy from current data shape (for example, a revision column plus conditional update); define existing-database migration/default behavior before coding. Keep API and browser save state synchronized and display a recoverable conflict message.
3. Verify simultaneous requests on a temporary SQLite database, old-schema migration, normal sequential saves, and new-project saves. Run required independent verification for the named data/concurrency risk if available.

**Phase 4 — Cancel long jobs and make retries coherent (H-06, H-08; high risk: async ordering)**
1. Define job terminal states and cancellation semantics: queued/running, repeated requests, completion race, queue release, shutdown.
2. Add a per-job cancellation signal through existing progress callbacks and supported long operations/FFmpeg process ownership. Stop only owned processes and temporary outputs.
3. Test cancel-before-start/during/after completion, next job proceeds, no partial final export, and successful retry retires old retry entry exactly once; repeated retry cannot launch duplicates. Bound retained retry data and document its retention rule.
4. Run required independent concurrency verification if available; otherwise leave the affected items partial.

**Phase 5 — Reliable Windows install/startup (H-12, H-18; high risk: installer/environment)**
1. Make `install.bat` use `.venv` interpreter/pip via script-relative paths, check every required install exit code (including AI install), verify imports and FFmpeg, and print success only when required steps succeed. Preserve clear Spanish guidance.
2. Make `run.bat` start the server, poll loopback health with a bounded timeout, open browser only after readiness, and explain port/startup failures. Do not silently switch ports without communicating the selected URL.
3. Validate using fake executables or disposable Windows environment, never unattended winget installation. Cover missing Python, venv/pip failure, missing FFmpeg, occupied port, slow startup, crash, and ready path. Require independent high-risk verification if available.

**Phase 6 — Input validation, errors, import/export boundaries**
1. Finish H-20 endpoint matrix: malformed JSON, missing/null fields, wrong types, non-finite numbers, integer boundaries, unknown IDs, valid legacy payloads. Return stable 4xx errors; keep unexpected exceptions server-side.
2. Verify H-04/H-07 preserve valid API behavior and H-02/H-05 fail safely without damaging source media or publishing incomplete exports.
3. Inspect `get_job()` and polling: `jobs.py` stores `str(e)` in the error field. Establish with isolated evidence whether responses reveal local paths/secrets; call it a confirmed disclosure only if a concrete boundary/result is demonstrated. Otherwise record the missing fact, not a vulnerability claim.

**Phase 7 — Interface, accessibility, responsive behavior**
1. Inspect every screen/dialog at desktop and narrow widths, including empty/loading/error/selection/long-media states. Use synthetic content only.
2. Check keyboard-only editing/dialog operation, focus order/visibility, button names, labels, dialog semantics, contrast, zoom/reflow, and reduced motion. Add one regression test per concrete defect and fix in its owning component.
3. CSS currently has one `max-width:1200px` breakpoint and markup has few ARIA labels. Treat redesign as a design decision: propose bounded changes and tradeoffs before substantially changing layout.
4. Fix evidenced usability/accessibility defects; do not add panels or mechanics just because another editor has them.

**Phase 8 — Security and operational review (S24/T23)**
1. Trace bind address, CORS/routes, file-path inputs, upload limits, errors, cookie handoff, yt-dlp EJS/runtime downloads, subprocess arguments, and path authorization.
2. Separate source facts from deployment assumptions. Loopback default alone is not a vulnerability. Cookie use and remote component downloads require accurate disclosure and safe fixtures, never real browser profiles or external calls.
3. Produce a concise risk register with evidence, affected principal/resource, missing environment fact, severity only for reproduced issues, and safe validation. Fix only demonstrated issues.

**Phase 9 — Optional product improvements, after bug fixes**
1. Compare requirements and licenses before adopting dependencies or code; use open-source projects as design references.
2. Backlog candidates: autosave snapshots/restore (Kdenlive: https://github.com/KDE/documentation-docs-kdenlive-org/blob/master/project_and_asset_management.rst); optional configurable/adaptive scene detection (PySceneDetect: https://github.com/Breakthrough/PySceneDetect); EDL/CSV/OTIO time-range import/export (LosslessCut: https://github.com/mifi/lossless-cut); automatic silence editing concepts (auto-editor: https://github.com/WyattBlue/auto-editor); clear job queue/cancel/retry/partial-result states; responsive keyboard-accessible project bin/timeline.
3. Rank by user value and cost. Give each new mechanic a separate short spec, acceptance criteria, and tests. Preserve local-first behavior and disclose network actions in UI/docs.

**Phase 10 — Closeout**
1. Run the full applicable suite once, static checks, and smoke flow with synthetic media: launch → import → edit → save/reopen → preview → export → cancel/fail/retry → delete/relink. Report sandbox/dependency blockers honestly.
2. Review every item against S2-S27. Report status/evidence, exact commands/results, files touched, migrations, UI steps/screenshots, remaining risks, and skipped/blocked checks.
3. Update this logbook and its Engram mirror at each task transition. Leave workspace intact; no publish/push is implied.

**Recommended order:** phases 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8; phase 9 only after repair work; phase 10 last. If isolation or verifier capability blocks a high-risk item, record it and continue independent safe work.

**Completion definition:** every H-01..H-22 item is behavior-verified against its acceptance criteria or explicitly marked blocked/needs-validation with the missing capability and safe next check. No confirmed failure is omitted, and no optional idea is represented as implemented.

## Tasks

- T1 — S2 — inline — complete; fixed shared preview interpolation; checks: Node syntax checks passed for `store.js` and `preview.js`; browser behavior pending.
- T2 — S3 — inline — complete; Node and Python syntax checks passed; runtime export/delete scenarios remain untested.
- T3 — S4 — inline — pending.
- T4 — S5 — inline — complete; Python AST syntax check passed; Flask endpoint behavior remains untested.
- T5 — S6 — inline — complete; Python AST syntax check passed; FFmpeg failure path remains unexecuted.
- T6 — S7 — inline — pending.
- T7 — S8 — inline — partial; cleanup changes are in place and AST parsing passed, but import failure/runtime paths are unverified.
- T8 — S9 — inline — pending.
- T9 — S10 — inline — complete; Python AST checks passed; FFmpeg failure handling untested at runtime.
- T10 — S11 — inline — partial; atomic replacement is implemented and AST checks passed, but rollback behavior has not been exercised.
- T11 — S12 — inline — complete; Python AST checks passed; missing-tool execution not simulated.
- T12 — S13 — inline — pending.
- T13 — S14 — inline — complete; JS syntax check passed.
- T14 — S15 — inline — complete; export dialog JS syntax check passed.
- T15 — S16 — inline — complete; whole-word regex check passed for positive and substring-negative cases.
- T16 — S17 — inline — complete; AST syntax check passed and both normal deletion and YouTube discard call the shared cache cleanup.
- T17 — S18 — inline — complete; JS syntax check passed and actual draft persistence path confirmed.
- T18 — S19 — inline — pending.
- T19 — S20 — inline — complete; `node --check` passed for `timeline.js`.
- T20 — S21 — inline — partial; syntax/source checks passed, but Flask request-response cases are untested.
- T21 — S22 — inline — complete; Python AST syntax check passed.
- T22 — S23 — inline — complete; README reviewed against current UI and code references.
- T23 — S24 — inline — pending.
- T24 — S25 — delegated read-only map + inline research — partial; architecture/UI map, six pending-task source traces, OSS comparisons, and syntax parsing completed; no app runtime or browser behavior executed, so the overall review and behavior proof remain incomplete.
- T25 — S26 — inline — complete; `git check-ignore` confirmed local env/agent/cache files are ignored while source and task documentation remain visible.
- T26 — S27 — inline plan authoring — complete; detailed phased handoff plan added in S27 and checked against current findings, architecture, and execution constraints.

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
