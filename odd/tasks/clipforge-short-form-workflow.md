# ClipForge Studio: short-form workflow and reliability

Objective: connect the existing long-video tools into a safer, reusable short-form workflow.
Branch: `master` (working tree currently contains untracked project files); delivery strategy: local changes, no commits.
Test runner: none identified in the bounded repository inventory; do not add or run tests unless the user asks.
Risk: item 1 (additive SQLite job/profile schema) and item 4 (asynchronous interrupted-job recovery and retries). Native review is pending: RDD assessment returned high risk, but review START could not fit the selected untracked candidate within its evidence budget; no review authority was created.

## Specs

### S1 — Long video to ready clips

User request: “Video largo → clips listos: revisar sugerencias, ajustar inicio y final, reencuadrar, corregir subtítulos y exportar varios clips.”

Scope: use the existing AI clip suggestions as the review queue; let the user adjust each suggestion's start/end, choose a reframe, generate/edit captions in the resulting project, and export a selected batch with shared output settings. Keep the existing single-clip edit and batch-export paths working.

Acceptance: suggested ranges can be edited and persisted; the user can preview/edit an individual suggestion and export multiple selected suggestions; invalid/out-of-media ranges are rejected; reframe and caption choices are applied to the created clip projects.

Checks: inspect changed code and run available non-test static checks only if useful; do not add or run tests unless requested.

### S2 — Reusable styles

User request: “Estilos reutilizables: guardar diseños de subtítulos, colores y marca, y aplicarlos a todos los clips de una tanda.”

Scope: save named caption-style profiles based on the existing caption controls, including text/highlight/outline colors, supported positioning/typography, and an optional text wordmark; list, update, and delete them; apply one chosen profile consistently to every clip project produced by a batch. Keep built-in styles available and preserve per-project styles.

Assumption: profiles are local to this ClipForge installation and survive app restarts, using the existing local SQLite database; the brand mark is text-only (no uploaded logo asset or cloud sync).

Acceptance: a named profile can be saved and selected later; batch export uses the selected subtitle design, colors, and optional text wordmark for every clip; profiles can be overwritten by name or deleted; old projects and built-in presets remain readable.

Checks: inspect profile validation, persistence, and batch-option flow; do not add or run tests unless requested.

### S3 — Audio automation

User request: “Audio más fino: además del volumen general, agregar puntos para subir o bajar el volumen en distintos momentos y reducir la música cuando alguien habla.”

Scope: add draggable volume automation points on audio clips, retain the existing clip-wide volume control as the base level, and add optional ducking for designated music clips against speech-bearing video/audio clips. Keep audio fades and clip mute behavior intact.

Assumption: ducking is opt-in per music clip, with conservative configurable reduction/attack/release defaults; no speech classification is inferred for arbitrary music-only media.

Acceptance: keyframes persist in project JSON and render through FFmpeg; ducking affects only marked music clips and restores level between speech regions; legacy clips without automation render as before.

Checks: inspect project migration and generated FFmpeg filters for valid timing and compatibility; do not add or run tests unless requested.

### S4 — Recovery and retry

User request: “Más seguridad al editar: recuperar proyectos tras un cierre inesperado, relocalizar medios y retomar exportaciones fallidas.”

Scope: add a local crash-recovery draft for edits not yet acknowledged by the server; detect missing source files and provide relink; retain enough failed-export input to offer retry after restart. Never overwrite a project or bind a replacement file without a clear user action.

Assumption: a single-project export retries from the beginning with the same snapshot/options; a failed batch resumes at its first unfinished clip, and that clip renders from the beginning. FFmpeg output itself is not resumed mid-file because partial MP4 output is not a reliable checkpoint.

Acceptance: a recoverable newer draft is offered on project reopen; a missing asset can be pointed to a replacement file without changing its identity; interrupted/failed export attempts are visible and can be retried with the stored snapshot/options; a batch retry skips clips that already exported; successful exports remain intact.

Checks: inspect crash/restart state transitions, media path updates, and export retry inputs; do not add or run tests unless requested.

## Tasks

- T1 — S1; route: inline; status: complete; evidence: AI suggestion range controls, server-side validation, subtitle opt-out propagation; JavaScript syntax and Python AST checks passed; commit: none.
- T2 — S2; route: inline; status: complete; evidence: local SQLite profile storage, save/select/delete UI, batch style and optional wordmark propagation; JS/Python syntax checks passed; commit: none.
- T3 — S3; route: inline; status: complete; evidence: draggable timeline volume points, preview/render automation, split/trim/speed preservation, optional sidechain ducking; JS/Python syntax checks passed; commit: none.
- T4 — S4; route: inline; status: complete; evidence: local recovery drafts, explicit restore prompt, asset relink preserving IDs, startup interrupted-job recovery, retryable single and batch exports; JS/Python syntax checks passed; no FFmpeg/UI integration test; commit: none.

## Log

### L1 — User request (2026-12-10)

“bien me interesa implementarle esto 4 Video largo → clips listos: revisar sugerencias, ajustar inicio y final, reencuadrar, corregir subtítulos y exportar varios clips. Premiere ya permite armar cortes desde la transcripción; [Adobe explica ese flujo](https://helpx.adobe.com/premiere/desktop/edit-projects/edit-video-using-text-based-editing/overview-of-text-based-editing.html).

Estilos reutilizables: guardar diseños de [subtítulos](https://www.capcut.com/help/how-to-recognise-subtitles), colores y marca, y aplicarlos a todos los clips de una tanda. CapCut también combina subtítulos editables y [reencuadre](https://www.capcut.com/tools/auto-reframe) automático en su flujo para redes (subtítulos, reencuadre).

Audio más fino: además del volumen general, agregar puntos para subir o bajar el volumen en distintos momentos y reducir la música cuando alguien habla. DaVinci Resolve ofrece ese ajuste con puntos sobre la línea de volumen ([Fairlight](https://www.blackmagicdesign.com/products/davinciresolve/fairlight)).

Más seguridad al editar: recuperar proyectos tras un cierre inesperado, relocalizar medios y retomar exportaciones fallidas.

realiza un plan detallado de cada uno de cada cosa que vas hacer una vez realziado el plan comienzas a trabajar”

### L2 — Initial code map and plan

The app already has AI clip suggestions, range edits in the API, per-clip edit projects, automatic reframe, editable captions, and batch export. The implementation should connect those paths instead of rebuilding them. Caption styles are currently built-in and project-scoped; volume is a scalar plus fades; project save is debounced to SQLite; jobs/exports persist but failed jobs do not retain retry input. Existing assets point to local file paths. The source tree is untracked on `master`, so preserve its state and do not commit.

T1 started. The suggestions API already accepts start/end updates, while the current review UI only allows changing titles; use that existing endpoint and keep its stored AI score/reasons tied to the original suggestion.

T1 complete. Added start/end inputs to each suggestion and persisted changes through the existing PATCH route with media-duration validation. “Editar clip” opens the existing caption-editing project flow; choosing “Sin subtítulos” now correctly suppresses caption generation for both edit projects and batch exports. `node --check backend/app/static/js/library.js` and Python AST parsing for `backend/app/main.py` passed. No test suite was run or added.

T2 started. Reusable subtitle profiles will be persisted locally in SQLite so they remain available after app restarts and can be selected for batch export.

T2 complete. Added named SQLite caption-style profiles with validation and overwrite-by-name behavior, a save action in the subtitle inspector, profile selection/deletion in the AI batch panel, and propagation to generated clip projects. Profiles can include an optional text wordmark with color; no image-logo upload was added. `node --check` passed for `inspector.js` and `library.js`; Python AST parsing passed for `main.py` and `db.py`. No tests were run or added.

T3 started. Audio automation will remain clip-local so trims and timeline moves preserve keyframe meaning; music ducking will be opt-in on a music clip and use speech-bearing audio elsewhere in the project as its sidechain source.

T3 complete. Added clip-local volume keyframes, draggable timeline handles and an envelope, playhead insertion, audio preview and FFmpeg rendering. Trim, split, cut, and speed operations rebase keyframes. Music clips can opt into FFmpeg sidechain compression using other audio clips as the reference. `node --check` passed for timeline/store/preview/inspector JS, and Python AST parsing passed for timeline_render.py. FFmpeg rendering was not run.

T4 started. Autosave recovery will be a local project draft offered explicitly on reopen; relinking will preserve the existing asset identity, and failed exports will retry the saved snapshot from the beginning.

T4 complete. Project changes now write a browser-local recovery draft immediately and offer restoration when the server copy differs. Missing media is flagged in the library and can be relinked by uploading a same-kind replacement; the asset ID and projects remain, clips longer than the replacement are rejected, and transcript/AI suggestions are cleared because they no longer match. On startup, queued/running jobs become interrupted. Export jobs store retry snapshots/options; single exports retry from their saved snapshot, and batches checkpoint completed clips so retries resume at the first unfinished clip. Syntax checks passed for all modified JS/Python files. No live FFmpeg render or browser interaction was run, and no tests were added or run.

Final verification note: node --check passed for all modified JavaScript modules and Python AST parsing passed for all modified Python modules. No test suite was found or run. The native RDD candidate is high_risk; the initial complete selected scope exceeded the provider context budget. A smaller 13-file scope also exceeded the budget, so no review authority or approval was created. The checkout has no commits and its project files are untracked, so the provider's requested smaller committed slices are not available without first creating a repository baseline.
