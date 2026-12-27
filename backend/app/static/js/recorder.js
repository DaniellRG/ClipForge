// Screen recorder. On Windows the backend captures (ffmpeg) and owns the global hotkey: this module shows the
// top-bar button, the options dialog and the status. Elsewhere (`supported: false`) it records in the page
// with getDisplayMedia. The pure helpers are exported and there is no DOM access at import time.
import { h, icon, modal, toast, labelFor } from './util.js';
import { api } from './api.js';
import { notify } from './notifications.js';
import { setRecordShortcut, prettyCombo } from './shortcuts.js';

const DEFAULT_HOTKEY = 'Ctrl+Alt+R';
const HEIGHTS = [2160, 1440, 1080, 720];
const FPS = [30, 60, 120];

// ---------- pure logic ----------
// The combo a keydown describes ("Ctrl+Alt+Shift+Win+R"), or null when it cannot be a global hotkey:
// a letter or digit needs a modifier, F keys may stand alone.
export function hotkeyFromEvent(e) {
  const code = e.code || '';
  let key = null;
  if (/^F([1-9]|1\d|2[0-4])$/.test(e.key)) key = e.key;
  else if (/^Digit\d$|^Numpad\d$/.test(code)) key = code.slice(-1);
  else if (/^[a-z]$/i.test(e.key)) key = e.key.toUpperCase();
  else if (/^Key[A-Z]$/.test(code)) key = code.slice(3);
  if (!key) return null;
  const mods = [e.ctrlKey && 'Ctrl', e.altKey && 'Alt', e.shiftKey && 'Shift', e.metaKey && 'Win'].filter(Boolean);
  if (!mods.length && !/^F\d/.test(key)) return null;
  return [...mods, key].join('+');
}

// "Native" plus the standard heights that do not upscale the monitor.
export function resolutionOptions(monitor) {
  if (!monitor) return [{ value: 'native', label: 'Nativa' }];
  return [{ value: 'native', label: `Nativa (${monitor.width}×${monitor.height})` },
    ...HEIGHTS.filter(x => x <= monitor.height).map(x => ({ value: x, label: `${x}p` }))];
}

export function formatElapsed(seconds) {
  const t = Math.max(0, Math.floor(seconds || 0)), p = n => String(n).padStart(2, '0');
  const hr = Math.floor(t / 3600), m = Math.floor(t / 60) % 60;
  return (hr ? `${hr}:` : '') + `${p(m)}:${p(t % 60)}`;
}

// seen: highest `last.seq` known (null before the first status). `fresh` is the recording to announce.
export function newRecording(seen, status) {
  const last = status && status.last;
  const seq = last ? last.seq : 0;
  return { seen: seq, fresh: seen !== null && seq > seen ? last : null };
}

// ---------- browser side ----------
let options = null;          // GET /api/record/options
let button = null;
let view = { state: 'idle', elapsed: 0 };
let seenSeq = null;
let shownError = null;
let version = 0;             // bumps on start/stop so an older in-flight poll cannot overwrite their result
let pollTimer = null;
let dialog = null;
let local = null;            // browser fallback: the running MediaRecorder session

const native = () => !!(options && options.supported);
const hotkey = () => (options && options.settings && options.settings.hotkey) || DEFAULT_HOTKEY;
const busy = () => view.state === 'starting' || view.state === 'stopping';
const LABEL = { starting: 'Iniciando…', stopping: 'Guardando…' };

function render(next) {
  view = next;
  if (!button) return;
  const state = view.state === 'error' ? 'idle' : view.state;
  const text = state === 'recording' ? formatElapsed(view.elapsed) : LABEL[state] || '';
  const label = button.querySelector('.rec-label');
  button.dataset.state = state;
  label.textContent = text;
  label.hidden = !text;
  button.disabled = busy();
  const name = state === 'recording' ? 'Detener grabación' : 'Grabar pantalla';
  button.setAttribute('aria-label', name);
  button.title = `${name} (${prettyCombo(hotkey())})`;
}

function applyHotkey() {
  setRecordShortcut(hotkey(), !!options && !options.supported);
  render(view);
}

async function announce(rec) {
  const { loadAssets } = await import('./store.js');
  await loadAssets().catch(() => {});
  const message = `Grabación guardada: ${rec.name}`;
  toast(message, 'ok', 5000);
  // The asset id keeps the key unique when seq starts again after an app restart. The backend plays its own sound.
  notify({ key: `rec:${rec.seq}:${rec.asset_id}`, kind: 'ok', title: message, text: '', action: null }, { toast: false, sound: false });
}

function applyStatus(status) {
  const { seen, fresh } = newRecording(seenSeq, status);
  seenSeq = seen;
  if (status.error && status.error !== shownError) toast(status.error, 'err');
  shownError = status.error || null;
  render({ state: status.state, elapsed: status.elapsed });
  if (fresh) announce(fresh);
}

async function poll() {
  clearTimeout(pollTimer);
  const at = version;
  try {
    const status = await api('/api/record/status');
    if (at === version) applyStatus(status);
  } catch (e) { /* the app is closing or restarting: try again later */ }
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, view.state === 'recording' || busy() ? 1000 : 3000);
}

// start/stop on the backend. Resolves to true when it worked.
async function command(action, pending) {
  version++;
  render({ ...view, state: pending });
  let ok = false;
  try {
    const r = await api(`/api/record/${action}`, { body: {} });
    if (r.error) toast(r.error, 'err'); else ok = true;
    version++;
    if (r.status) applyStatus(r.status);
  } catch (e) { toast(e.message, 'err'); render({ state: action === 'stop' ? 'recording' : 'idle', elapsed: view.elapsed }); }
  poll();
  return ok;
}

// ---------- browser fallback ----------
async function localSettings() {
  const store = await import('./store.js');
  const saved = { resolution: 'native', fps: 30, mic: true, system_audio: true, ...store.S.settings.record };
  return { saved, save: patch => { Object.assign(saved, patch); store.S.settings.record = { ...saved }; store.saveSettings(); } };
}

async function startLocal() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) { toast('Tu navegador no permite grabar pantalla.', 'err'); return false; }
  render({ state: 'starting', elapsed: 0 });
  const streams = [];
  const release = () => streams.forEach(s => s.getTracks().forEach(t => t.stop()));
  try {
    const { saved } = await localSettings();
    const video = { frameRate: saved.fps };
    if (saved.resolution !== 'native') video.height = saved.resolution;
    const display = await navigator.mediaDevices.getDisplayMedia({ video, audio: saved.system_audio });
    streams.push(display);
    const audio = new AudioContext(), mix = audio.createMediaStreamDestination();
    let sources = 0;
    const connect = stream => { audio.createMediaStreamSource(stream).connect(mix); sources++; };
    if (display.getAudioTracks().length) connect(new MediaStream(display.getAudioTracks()));
    if (saved.mic) {
      try {
        const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
        streams.push(mic);
        connect(mic);
      } catch (e) { toast('No pude usar el micrófono.'); }
    }
    if (sources) await audio.resume();
    // An audio track nothing feeds can stall the muxer and leave a broken file.
    const out = new MediaStream([...display.getVideoTracks(), ...(sources ? mix.stream.getAudioTracks() : [])]);
    const mimeType = MediaRecorder.isTypeSupported('video/webm;codecs=vp9,opus') ? 'video/webm;codecs=vp9,opus' : 'video/webm';
    const recorder = new MediaRecorder(out, { mimeType });
    const chunks = [], started = Date.now();
    recorder.ondataavailable = e => e.data.size && chunks.push(e.data);
    recorder.onstop = async () => {
      clearInterval(local.clock);
      local = null;
      release(); audio.close();
      render({ state: 'idle', elapsed: 0 });
      const name = `grabacion_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.webm`;
      const { importMany } = await import('./actions.js');
      importMany([new File([new Blob(chunks, { type: 'video/webm' })], name)], true);
    };
    display.getVideoTracks()[0].addEventListener('ended', stopLocal);   // the browser's own "stop sharing"
    recorder.start(1000);
    local = { recorder, clock: setInterval(() => render({ state: 'recording', elapsed: (Date.now() - started) / 1000 }), 500) };
    render({ state: 'recording', elapsed: 0 });
    return true;
  } catch (e) {
    release();
    render({ state: 'idle', elapsed: 0 });
    toast('No se pudo empezar: ' + e.message, 'err');
    return false;
  }
}

function stopLocal() {
  if (!local || local.recorder.state === 'inactive') return;
  render({ ...view, state: 'stopping' });
  local.recorder.stop();
}

const start = () => (native() ? command('start', 'starting') : startLocal());
const stop = () => (native() ? command('stop', 'stopping') : stopLocal());

// The in-page hotkey (browser fallback only; on Windows the backend registers it globally).
export function toggleRecording() {
  if (busy()) return;
  if (view.state === 'recording') return void stop();
  if (dialog) dialog.close();
  start();
}

// ---------- dialog ----------
function select(choices, value, onChange) {
  const el = h('select', { onChange: e => onChange(e.target.value) });
  fill(el, choices, value);
  return el;
}
function fill(el, choices, value) {
  el.replaceChildren(...choices.map(([v, label]) => h('option', { value: v }, label)));
  el.value = String(value ?? '');
  if (el.selectedIndex < 0) el.selectedIndex = 0;
}
const field = (label, el) => h('div', { class: 'f nov' }, labelFor(label, el), el);
function toggle(label, on, onChange) {
  const flip = () => { on = !on; t.classList.toggle('on', on); t.setAttribute('aria-checked', String(on)); onChange(on); };
  const t = h('div', { class: 'tog' + (on ? ' on' : ''), role: 'switch', tabindex: '0', 'aria-checked': String(on), 'aria-label': label, onClick: flip,
    onKeydown: e => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); flip(); } } });
  return h('div', { class: 'sw rec-sw' }, t, h('span', {}, label));
}
const resolutionValue = v => (v === 'native' ? v : +v);

// A button that, once clicked, takes the next key combination. Listens on window in the capture phase so
// Escape cancels the capture instead of closing the dialog, and no app shortcut fires meanwhile.
function hotkeyField(value, onPick) {
  let capturing = false;
  const el = h('button', { type: 'button', id: 'rec-hotkey', class: 'btn rec-hotkey', onClick: () => (capturing ? end() : begin()), onBlur: () => end() }, prettyCombo(value));
  const onKey = e => {
    if (e.key === 'Tab') return end();
    e.preventDefault(); e.stopImmediatePropagation();
    if (e.key === 'Escape') return end();
    const combo = hotkeyFromEvent(e);
    if (!combo) return;
    value = combo;
    end();
    onPick(combo);
  };
  function begin() { capturing = true; el.classList.add('capturing'); el.textContent = 'Apretá la combinación… (Esc cancela)'; window.addEventListener('keydown', onKey, true); }
  function end() { capturing = false; el.classList.remove('capturing'); el.textContent = prettyCombo(value); window.removeEventListener('keydown', onKey, true); }
  return { el, set: v => { value = v; end(); }, end };
}

function nativeForm() {
  const s = options.settings;
  const monitorAt = i => options.monitors.find(m => m.index === +i);
  const current = monitorAt(s.monitor) || options.monitors.find(m => m.primary) || options.monitors[0];
  let saving = Promise.resolve(true);
  const save = patch => {   // one at a time, in order
    saving = saving.then(async () => {
      let ok = true;
      try { options = { ...options, ...await api('/api/record/settings', { body: patch }) }; }
      catch (e) { toast(e.message, 'err'); ok = false; }
      key.set(hotkey()); showHotkeyError(); applyHotkey();
      return ok;
    });
    return saving;
  };
  const resolutions = m => resolutionOptions(m).map(o => [o.value, o.label]);
  const resolution = select(resolutions(current), s.resolution, v => save({ resolution: resolutionValue(v) }));
  const monitor = select(options.monitors.map(m => [m.index, `${m.name} · ${m.width}×${m.height}${m.primary ? ' (principal)' : ''}`]), current && current.index, v => {
    fill(resolution, resolutions(monitorAt(v)), resolution.value);
    save({ monitor: +v, resolution: resolutionValue(resolution.value) });
  });
  const fps = select(FPS.map(x => [x, String(x)]), s.fps, v => save({ fps: +v }));
  const mic = select([['', 'Sin micrófono'], ...options.mics.map(x => [x, x])], s.mic || '', v => save({ mic: v || null }));
  const encoder = select([['auto', 'Automático (recomendado)'], ...options.encoders.filter(x => x.id !== 'auto').map(x => [x.id, x.label])], s.encoder, v => save({ encoder: v }));
  let sys = !!s.system_audio && options.system_audio;
  const key = hotkeyField(hotkey(), combo => save({ hotkey: combo }));
  const error = h('p', { class: 'rec-error', role: 'alert' });
  const showHotkeyError = () => {
    error.hidden = options.hotkey_ok !== false;
    error.textContent = options.hotkey_error || 'No se pudo registrar el atajo. Probá con otro.';
  };
  showHotkeyError();
  return {
    body: h('div', { class: 'rec-form' },
      field('Monitor', monitor), field('Resolución', resolution), field('FPS', fps), field('Micrófono', mic),
      options.system_audio ? toggle('Audio del sistema', sys, v => { sys = v; save({ system_audio: v }); }) : null,
      field('Codificador', encoder), field('Atajo', key.el), error,
      h('p', { class: 'hint rec-hint' }, 'Funciona aunque estés en un juego o con la app minimizada. En juegos en pantalla completa exclusiva no se ve el cartel REC, pero vas a oír el sonido de inicio.')),
    // What is on screen is what gets recorded, even if the saved settings pointed to something gone.
    commit: () => save({ monitor: +monitor.value, resolution: resolutionValue(resolution.value), fps: +fps.value, mic: mic.value || null, system_audio: sys, encoder: encoder.value }),
    dispose: key.end,
  };
}

async function localForm() {
  const { saved, save } = await localSettings();
  const resolution = select([['native', 'Nativa'], ...HEIGHTS.map(x => [x, `${x}p`])], saved.resolution, v => save({ resolution: resolutionValue(v) }));
  const fps = select(FPS.map(x => [x, String(x)]), saved.fps, v => save({ fps: +v }));
  return {
    body: h('div', { class: 'rec-form' },
      field('Resolución', resolution), field('FPS', fps),
      toggle('Micrófono', saved.mic, v => save({ mic: v })),
      toggle('Audio del sistema / pestaña', saved.system_audio, v => save({ system_audio: v })),
      h('p', { class: 'hint rec-hint' }, `El navegador te va a pedir qué compartir. Se guarda en tu biblioteca. Con la app en foco, ${prettyCombo(hotkey())} empieza y detiene.`)),
    commit: () => true,
    dispose: () => {},
  };
}

async function openDialog() {
  if (dialog) return;
  try {
    options = await api('/api/record/options');   // devices and monitors change while the app is open
    applyHotkey();
  } catch (e) { return toast(e.message, 'err'); }
  if (dialog) return;
  const form = native() ? nativeForm() : await localForm();
  let starting = false;
  dialog = modal({ title: 'Grabar pantalla', body: form.body, onClose: () => { dialog = null; form.dispose(); }, actions: [{ label: 'Cerrar' },
    { label: 'Empezar a grabar', primary: true, keepOpen: true, onClick: async (e, close) => {
      if (starting) return;
      starting = true;
      // The fallback must call getDisplayMedia right away: it needs the click's user activation.
      if ((!native() || await form.commit()) && await start()) close();
      starting = false;
    } }] });
}

async function init() {
  button = document.getElementById('btn-rec');
  if (!button) return;
  button.addEventListener('click', () => (view.state === 'recording' ? stop() : busy() ? null : openDialog()));
  render(view);
  try { options = await api('/api/record/options'); } catch (e) { return; }   // opening the dialog retries
  applyHotkey();
  if (native()) poll();
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
}
