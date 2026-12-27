# Screen recorder (native Windows capture, global hotkey, REC indicator)
Branch: feat/screen-recorder · Delivery: ask-on-risk · Runners: pytest (backend), node --test (tests/js), e2e tests/e2e/browser_flow.py
Platform decision (user, 2026-12-27): full version on Windows; Linux/other keep a limited browser-based recorder.

## Specs
- **S1** Recording options: "que uno pueda escoger la resolución a la que quiera grabar cuantos fps, etc". Resolution (native or a lower height), FPS (30/60/120), monitor, microphone, system audio and video encoder (GPU when available) are all configurable and remembered.
- **S2** Hotkey: "agregar un comando para grabar la pantalla un atajo en el teclado". On Windows it is a global hotkey that starts or stops recording even when another app or game has focus. It is configurable; the default is Ctrl+Alt+R.
- **S3** Placement: "vamos a sacarlo de aqui de esta lista [Importar menu] EL GRABAR y lo pasamos aca [top bar]". "Grabar…" leaves the Importar menu, and a record button goes into the top bar.
- **S4** Button look: "un icono no se de una cámara o de un un circulo en rojito de cámara parpadeando y cuando grabe se coloque en verde o no se algo asi". Idle shows a red record dot with a soft blink. While recording, the button is green with the elapsed time.
- **S5** Proof it is recording: "si yo estoy en un juego y quiero grabar el momento precio el atajo el comando y me tiene que salir un indicativo de que esta grabando para yo asegurarme de que si esta fusionando y después uno detenerlo".
  - On Windows, a topmost, click-through, non-activating "● REC mm:ss" overlay shows while recording. It is excluded from the capture.
  - A short sound plays at start and at stop.
  - The same hotkey stops the recording.
  - Assumption: exclusive-fullscreen games cannot show overlays (OS limit), so there the sound is the confirmation.
- **S6** Result: when recording stops, the video becomes a library asset (Medios) and a notification says it was saved.

## Tasks
- [x] T1 S1,S2,S5,S6: backend recorder module.
  - Contents: FFmpeg ddagrab capture with gdigrab fallback, WASAPI loopback via soundcard, mic via dshow, encoder probe, global hotkey, Win32 overlay, sounds, API, tests.
  - Route: delegated writer A (parallel units, disjoint surfaces).
- [x] T2 S1,S3,S4,S6: frontend.
  - Contents: top-bar record button, recorder dialog, hotkey field, status polling, removing it from the Importar menu, browser fallback, tests.
  - Route: delegated writer B (parallel).
- [x] T3 all: integration.
  - Contents: e2e, a real short recording on this machine, CHANGELOG and docs.
  - Route: inline.

## Log
- **L1** (2026-12-27, user, verbatim): "bueno vamos a mejorar la aplicación, vamos a mejorar el apartado de grabar pantalla que uno pueda escoger la resolución a la que quiera grabar cuantos fps,  etc, vamos tambien agregar un comando para grabar la pantalla un atajo en el teclado si me entiendes vamos a mejorar ese apartado vamos a sacarlo de aqui de esta lista [Image #1]  EL GRABAR y lo pasamos aca [Image #2]  un icono no se de una cámara o de un un circulo en rojito de cámara parpadeando y cuando grabe se coloque en verde o no se algo asi, pero tambien otra cosa por ejemplo tambien me tiene indicar algo que de verdad esta grabando por ejemplo si yo estoy en un juego y quiero grabar el momento precio el atajo el comando y me tiene que salir un indicativo de que esta grabando para yo asegurarme de que si esta fusionando y después uno detenerlo si me entiendes a lo que quiero llegar"
- **L2** (2026-12-27, user answer): "Windows (Recommended)". The full version targets Windows.
- **L3** Discovery:
  - The current recorder (dialogs.js openRecord) uses getDisplayMedia, which needs a user gesture and the OS picker, so it cannot be hotkey-driven.
  - The system FFmpeg (Gyan 9.1 via winget) has ddagrab, gfxcapture, gdigrab and dshow.
  - soundcard 0.4.6 (BSD-3) lists WASAPI loopback devices here.
- **L4** (2026-12-27) Integration:
  - **Seam test (real server + Edge UI):** the button recorded 720p30 with system audio and imported it. The global hotkey (simulated with keybd_event) started and stopped a recording and imported it.
  - **Taken default:** Ctrl+Alt+R is owned by another app on this machine. Added a fallback through DEFAULT_HOTKEYS (picked Ctrl+Shift+F9), and the hotkey is stored only when the user chooses one.
  - **Overlay:** REC and "Guardado ✓" checked visually.
  - **Checks:** e2e 155/155, and the dry-run build bundles soundcard and _cffi_backend.
- **L5** (2026-12-27) Concurrency verifier (Risk item 4). S1-S5 PASS; S6 FAIL with 3 blockers:
  - shutdown while starting;
  - a late `_idle.set` after a new start;
  - a cleanup error deleting an asset already imported.

  A slow loopback device was also reported as started. All four were fixed with the verifier's probes as regression tests; recorder tests 60 passed, full 1048 passed, node 345.
- **L6** (2026-12-27, user, verbatim): "si dale, publica la 1.0.11 y pasala a main".
