# Subject tracking ("Seguir a un sujeto")
Objective: a virtual camera that follows a subject the user marks (game character, person from behind, several people) and stays on it across scene changes; better faces for "Seguir al que habla".
Branch: feat/subject-tracking · Delivery: ask-on-risk · Runners: `pytest` (backend/tests), `node --test backend/tests/js`, e2e `backend/tests/e2e/browser_flow.py`.

## Specs
- **S1 Follow a marked subject.** User: "una herramientas que sirva para poder enfocar los personajes que la camara lo siga al personaje como a un juego, o el youtuber o al personaje de juego, o a varias personas". The user marks the subject once with a rectangle on a frame of the clip; the camera (existing `clip.keys`, horizontal pan, `fit: 'fill'`) follows it through the clip, before and after the marked moment. Works without faces (back view, game character). Offline, models bundled (VitTrack ONNX, Apache-2.0; fallback to OpenCV's MIL tracker).
- **S2 Scene changes.** User: "si en el video es un video que cambia mucho de ecesas caras algulos diferentes, pueda simpre manter enfocado a lo que se esta viendo". On a cut the camera jumps (no slow pan across the cut) and the subject is searched again by its look; when it is not found the camera goes to where the motion is, and holds still when nothing moves.
- **S3 Better faces for "Seguir al que habla" / "Persona fija".** Use the YuNet face detector (MIT, 230 KB) so profiles, small faces and several people are found; keep the Haar detector as fallback. The camera also jumps at scene cuts instead of panning across them.
- **S4 UI.** A "Seguir a un sujeto" action next to the existing reframe actions (inspector + IA tools) opens the rectangle dialog on the current frame of the selected clip, runs as a job with progress, applies the keys in one undo step, and reports how much of the clip the subject was found in.
- Constraints: no GPL/AGPL code; no network at run time; never touch real user data in tests; Spanish UI strings, English code/comments.

## Tasks
- [x] T1 — S1, S2: `tracking.py` (sequential sampling, forward/backward tracking, cut detection, re-acquisition, motion fallback, camera keys with jumps) + endpoint `POST /api/assets/<id>/track` + tests on synthetic videos. Route: inline. Evidence: 10 tests in test_tracking.py; 60 s 1080p tracked in 7.5 s.
- [x] T2 — S3: YuNet in `faces.analyze` with Haar fallback; cut-aware `keyframes`. Route: inline. Evidence: 4 new tests in test_faces_speed.py (YuNet on colour frames, Haar fallback, real model loads, cut jump).
- [x] T3 — S4: dialog + action + inspector/IA buttons + e2e step; THIRD-PARTY-NOTICES for the two models. Route: inline. Evidence: e2e 160/160 (new steps: keys in one undo step, undo clears); screenshot check of the dialog and the 9:16 result.

## Log
- L1 (2026-12-28, user, verbatim): "una pregunta el porgrama no tiene una herramientas que sirva para poder enfocar los personajes que la camara lo siga al personaje como a un juego, o el youtuber o al personaje de juego, o a varias personas no se, si en el video es un video que cambia mucho de ecesas caras algulos diferentes, pueda simpre manter enfocado a lo que se esta viendo?"
- L2 — Answer: existing "Reencuadre IA" only finds frontal faces (Haar) and ignores cuts. Proposed: mark-once subject tracking, re-acquire at cuts with motion fallback, YuNet faces, smooth camera. User: "si dale, armalo".
- L3 — Evidence: OpenCV 4.14 in the venv has TrackerVit, TrackerNano, TrackerMIL and FaceDetectorYN (no CSRT/KCF: contrib only). Models downloaded from opencv_zoo: face_detection_yunet_2023mar.onnx (232,589 B, MIT), object_tracking_vittrack_2023sep.onnx (714,726 B, Apache-2.0); both load and VitTrack followed a synthetic box (score 0.51).
- L4 — Verified: pytest 1124 passed (mutex test deselected: the installed app holds it), node 376, e2e 160/160. Benchmark: 60 s 1080p followed in 7.5 s.
- L5 (2026-12-28) user: "si dale, publica la 1.0.19 y pasala a main".
