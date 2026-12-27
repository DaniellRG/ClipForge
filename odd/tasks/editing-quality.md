# Editing quality: timeline autoscroll, multi-select media, export names, AI multi-duration clips
Branch: feat/editing-quality · Delivery: ask-on-risk · Runners: pytest (backend), node --test (tests/js), e2e tests/e2e/browser_flow.py

## Specs
- **S1** Autoscroll while dragging: "si ves que yo arrastro un clip de un video hacia la derecha pero no se arrastra automáticamente a donde quiero llevarlo a la derecha o hacer lo mismo del lado contrario que quiero arrastrar el video asi y automáticamente se arrastre al otro lado". When a clip is dragged (moved or trimmed) near the timeline's right or left edge, the timeline scrolls in that direction and the clip follows.
- **S2** Multi-select in Medios: "que pueda seleccionar los videos [...] por si quiero eliminar todos los videos que tengo o algunos etc que con el maus arraste y sellecione los videos". Covers:
  - selecting several media with a rubber-band drag, Ctrl/Shift click and select all;
  - deleting the selection with a confirmation.
- **S3** Export file names: "que se guarde con los nombre que uno le ponga". The exported file is named after a name the user controls:
  - an editable field in the export dialog;
  - prefilled with the name of the main video clip's media (the name the clip was created with), else the project name;
  - no "_<pid>_1080p_<timestamp>" suffix, and " (2)" etc. on collisions.
- **S4** AI clips with several lengths: "que uno le peuda indicar a la IA tambien que quiero que coja de un video varios tiempo de clip por ejemplo quiero que saque clip de 20 segundos de 35 segundos otro de 40 segundos otro de 1 minuto". In "Sugerencias con IA" (clips from a link) the user can list several lengths, each with how many clips, and the AI picks the best moments for each length.
- **S5** Question: "donde se guarda los videos que se hacen". Answered in chat (ClipForgeStudioData\imports for recordings and links, \exports for exports). No change needed.

## Tasks
- [x] T1 S1 timeline autoscroll on clip drag/trim. Route: inline. Commit 0239f18. RED: autoscroll.test.mjs failed before the module existed. Real Edge drag: the scroll reaches 87→4495 px in 1.5 s, the clip lands at 81 s, then scrolls back left to 0, with one undo step per drag.
- [x] T2 S2 library multi-select and delete. Route: delegated writer (parallel units with disjoint surfaces; it owns the e2e file). Commit cadfcce. RED: mediaselect.test.mjs failed with ERR_MODULE_NOT_FOUND; then 7/7 passed and the e2e passed 158/158.
- [x] T3 S4 AI multi-duration clips (link dialog and backend). Route: delegated writer (parallel). Commit e9c5408. RED: 15 failed, 1 passed (the old request). Then 16 passed. Compact rows checked in Edge. The asset AI panel was left unchanged.
- [x] T4 S3 export file name. Route: inline after T3 (shared files). RED: 7 failed, 2 passed (baseline); batch test RED 1 failed. GREEN: 10 passed. Edge: typed "Mi clip final" produced exports/Mi clip final.mp4.

## Log
- **L1** (2026-12-27, user, verbatim): "ya le funcionó a mi amigo la actualización, otra cosa donde se guarda los videos que se hacen, se que se colocan en el programa, pero se guardan en otra parte? otra cosa hay que mejorar unas cosas, @"C:\Users\danie\Videos\Captures\ClipForge Studio 2026-12-27 15-46-05.mp4"  como esto si ves que yo arrastro un clip de un video hacia la derecha pero no se arrastra automáticamente a donde quiero llevarlo a la derecha o hacer lo mismo del lado contrario que quiero arrastrar el video asi y automáticamente se arrastre al otro lado si me entiendes como muestra el video, dime si me entienndes otra cosa a mejorar que pueda seleccionar los videos [Image #1] por si quiero eliminar todos los videos que tengo o algunos etc  que con el maus arraste y sellecione los videos etc si me enteindes otra cosa a mejorar  los videso cuando le colo un titulo o se crean con unn titulo [Image #2]  pero cuando los experto salen con otro nombre y todos los videos que hago salen con ese mismo nombre mira no sale con el nombre que yo les coloque [Image #3] [Image #4]  si ves no se guardan con los nnombre que le coloque o con los nombre que se hacen si no que con otro y todos se llaman iaguales arregla eso que se guarde con los nombre que uno le ponga otra cosa que quiero mejorar [Image #5] en este aprtado [Image #6] que uno le peuda indicar a la IA tambien que quiero que coja de un video varios tiempo de clip por ejemplo quiero que saque clip de 20 segundos de 35 segundos otro de 40 segundos otro de 1 minuto de osea si me entiendes que tegna ese apartado donde yo le pueda indicar que quiero que saque las mejores momentos del video pero de varia de tiempo que yo le indique de cuanto de cada cosa si me entiendes"
- **L2** Discovery:
  - timeline.js:145-156 autoscrolls only for the playhead/ruler drag, not for clip drags.
  - main.py:1360 names exports `{safe(project name)}_{pid}_{res}p_{time}.mp4`, so every export of one project shares the project name.
  - The link AI job takes a single count plus duration.
- **L3** T2 follow-up found by the writer, not fixed: `GET /api/assets/<id>/peaks` can return 500 on Windows with `PermissionError [WinError 5]` when it replaces `peaks_<id>.json`. This is likely two concurrent first requests (the timeline waveform and the library card). It is a pre-existing bug.
- **L4** Closing checks:
  - pytest: 1075 passed, 1 deselected (the named-mutex test).
  - node: 361 passed.
  - e2e: 158/158.
  - Changes made while closing:
    - AI clips exported in a batch are now named after each clip's title. This was the same root cause as S3.
    - The length rows were compacted to one line, "[n] × [dur] [seg|min] ✕", after an Edge screenshot showed them stacked.
  - Known gaps:
    - S4 was not run against a real YouTube analysis; it is covered by mocks only.
    - The peaks race from L3 is still open.
- **L5** Native review (4 lenses, lineage review-e24b590182dba591) of the 4 commits:
  - It found R4-001 (CRITICAL): two overlapping exports with the same name could pick the same file.
  - Corrected in 63871fd: `export_names.reserve` claims the name by creating it exclusively, and a failed export deletes its placeholder. Tests 48 passed.
  - Validator approved. Acknowledged, authority burned.
  - Advisory WARNING and SUGGESTION findings are non-blocking follow-ups.
