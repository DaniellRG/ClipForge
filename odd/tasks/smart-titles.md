# Smart title ideas
Objective: title ideas that come from what the clip actually says (step 1), then from what it shows (step 2, only if it stays fast).
Branch: feat/smart-titles (on top of feat/multi-subject) · Delivery: ask-on-risk · Runners: `pytest` (backend/tests), `node --test backend/tests/js`, e2e `backend/tests/e2e/browser_flow.py`.

## Specs
- **S1 Listen to the clip.** User: "quiero que la IA analice los clip antes de darme titulos sin sentido que no tiene nada que ver con los clip, quiero que la IA conforme a los clip que saque etc ella analice el video se entere de lo que se trata y asi darme mejores ideas de titulo". When "Ideas de título" opens on a clip whose range has no transcript, the app transcribes only that range (local Whisper, at most the first 180 s of the range) as a job with progress, keeps the text for the next "Más ideas" pages, and builds the ideas from it. Nothing is downloaded beyond the Whisper model the app already uses.
- **S2 Titles from the content.** Ideas use what was said: the topic is a key phrase from the transcript (not "este video"), names said in it, a strong short line quoted («…»), and a question that was asked. When the clip has no speech, the dialog says so instead of showing generic "este video" titles.
- **S3 Fast.** User: "busco que el programa no demore en hacer los clip que no pece tanto … que todo sea rapido". This work runs only when the user asks for title ideas; making clips is unchanged. Step 2 (a model that looks at frames) is added only if measured fast; report the numbers first.
- Constraints: no GPL/AGPL in the Windows installer; no network at run time beyond the existing model download; tests never touch real user data and never use the network; Spanish UI strings, English code/comments.

## Tasks
- [x] T1 — S1, S2, S3: range transcription job + cache, content analysis + new formulas in `titles.py`, dialog flow + tests. Route: inline.
- [ ] T2 — S3: measure a local frame-captioning model; add it only if fast (needs the user's OK for the download).

## Log
- L1 (2026-12-28, user, verbatim): "aaa otra cosa a mejorar, quiero que la IA analice los clip antes de darme [Image #1]  titulos sin sentido que no tiene nada que ver con los clip, quiero que la IA conforme a los clip que saque etc ella analice el video se entere de lo que se trata y asi darme mejores ideas de titulo si me entiendes"
- L2 — Evidence: titles come from fixed formulas filled with the file name and the transcript (`titles.analyze`); with a junk name and no transcript the topic falls back to "este video" (titles.py:249). Proposed: 1) transcribe + content, 2) + frame captioning model, 3) + local LLM.
- L3 (2026-12-28, user, verbatim): "si dale, armá la 1 y después la 2 vamos primero por el primero por que busco que el programa no demore en hacer los clip que no pece tanto etc que tenga su buen funcionamiento que todo sea rapido que salque las buenas cosas si me entiendes sea un proma util en utilizar, si tu me confirmas que el 2 tambien puede hser rapido en ahcer las cosas no se va a demorar en hacer los clip y demas cosas etc lo puedes colocar"
- L4 — T1 done: `titles.content` (key phrase 1-3 words with its spoken capitals, names, strong line, question), generic names (stream, gameplay, clip, directo…) give way to speech, new quote/question/name formulas, buying formulas skipped for spoken topics, no ideas with no speech and a meaningless name. `POST /api/assets/<id>/listen` transcribes only the clip range (max 180 s) into an in-memory cache; `/hooks` returns `listened` and `speech`. RED 11 → GREEN; pytest 1150 passed (mutex deselected), node 376, e2e 163/163. Measured with 88 s of Windows TTS speech: 12.5 s first run (model load), 7.5 s warm; topic found. Listen capped to Whisper base (tiny if chosen).
