// Stereo level meter next to the timeline, fed by a WebAudio graph that taps the editor's playback.
// Every media element is routed through its own GainNode into one master node (-> speakers + L/R analysers).
// createMediaElementSource() works once per element, so taps are cached; elements are only tapped while the context
// is running, so a blocked or missing AudioContext never silences the preview.
import { S, on, saveSettings } from './store.js';
import { $ } from './util.js';
import { peakDb, meterFraction, meterColor, newMeter, stepMeter, METER_MIN } from './audiofx.js';

let ctx = null, master = null, analysers = null, failed = false;
const taps = new WeakMap(), live = new Set();

function ensure() {
  if (ctx || failed) return ctx;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) { failed = true; return null; }
    const c = new AC();
    const m = c.createGain(), split = c.createChannelSplitter(2), L = c.createAnalyser(), R = c.createAnalyser();
    m.channelCount = 2; m.channelCountMode = 'explicit'; m.channelInterpretation = 'speakers';   // mono sources feed both meters
    L.fftSize = R.fftSize = 1024;
    m.connect(c.destination); m.connect(split); split.connect(L, 0); split.connect(R, 1);
    ctx = c; master = m; analysers = [L, R];
  } catch (e) { failed = true; ctx = null; }
  return ctx;
}
export function resumeAudio() {
  const c = ensure();
  if (c && c.state === 'suspended') c.resume().catch(() => {});
}
// Route a media element through the graph; returns {gain} or null (not available yet / unsupported).
// An element stays wrapped for its whole life (createMediaElementSource is single-use), so it is looked up first.
export function tapMedia(el) {
  if (taps.has(el)) return taps.get(el);
  if (!ctx || ctx.state !== 'running') return null;
  let tap = null;
  try {
    const src = ctx.createMediaElementSource(el), gain = ctx.createGain();
    src.connect(gain); gain.connect(master); tap = { src, gain };
    live.add(tap);
  } catch (e) { tap = null; }
  taps.set(el, tap);
  return tap;
}
// Gain above 0 dB for a wrapped element (the element's own volume covers 0 … 1).
export function setTapGain(tap, value) { if (tap) tap.gain.gain.value = value; }
// Disconnect an element's nodes when its clip leaves the stage, so long sessions do not pile up audio nodes.
export function untapMedia(el) {
  const tap = taps.get(el);
  if (tap) { try { tap.src.disconnect(); tap.gain.disconnect(); } catch (e) { /* already disconnected */ } live.delete(tap); }
  taps.delete(el);
}
export const liveTapGains = () => [...live].map(t => t.gain.gain.value);

// ---------- drawing ----------
const root = $('#meter'), canvas = root && root.querySelector('canvas'), toggleBtn = root && root.querySelector('.mt-toggle');
const COLORS = { green: '#3ddc84', yellow: '#ffd23f', red: '#ff4d4d' }, MARKS_DB = [0, -6, -12, -24, -36, -48, -60];
const states = [newMeter(), newMeter()], bufs = [new Float32Array(1024), new Float32Array(1024)];
let raf = 0;

function resize() {
  if (!canvas) return;
  const dpr = window.devicePixelRatio || 1, r = canvas.getBoundingClientRect();
  canvas.width = Math.max(1, Math.round(r.width * dpr)); canvas.height = Math.max(1, Math.round(r.height * dpr));
}
function draw() {
  if (!canvas || root.classList.contains('off')) return;
  const g = canvas.getContext('2d'), dpr = window.devicePixelRatio || 1, W = canvas.width / dpr, H = canvas.height / dpr;
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const top = 6, bot = H - 6, span = bot - top, yOf = db => bot - meterFraction(db) * span;
  g.font = '9px Segoe UI, sans-serif'; g.textBaseline = 'middle'; g.fillStyle = '#8a8a8a'; g.textAlign = 'right';
  for (const db of MARKS_DB) { const y = yOf(db); g.fillText(String(db), 22, y); g.fillRect(25, Math.round(y), 3, 1); }
  const barW = 11, xs = [32, 32 + barW + 4];
  states.forEach((s, i) => {
    g.fillStyle = '#242424'; g.fillRect(xs[i], top, barW, span);
    if (s.level > METER_MIN) {
      for (const [lo, hi, col] of [[METER_MIN, -12, 'green'], [-12, -6, 'yellow'], [-6, 0, 'red']]) {
        const a = Math.max(lo, Math.min(hi, s.level)); if (a <= lo) continue;
        g.fillStyle = COLORS[col]; g.fillRect(xs[i], yOf(a), barW, yOf(lo) - yOf(a));
      }
    }
    if (s.peak > METER_MIN) { g.fillStyle = COLORS[meterColor(s.peak)]; g.fillRect(xs[i], Math.round(yOf(s.peak)), barW, 2); }
    g.fillStyle = '#9a9a9a'; g.textAlign = 'center'; g.fillText(i ? 'R' : 'L', xs[i] + barW / 2, H - 1);
  });
}
function publish() {
  const f = v => (v > METER_MIN - 20 && v > -Infinity ? v.toFixed(1) : '-inf');
  root.dataset.l = f(states[0].level); root.dataset.r = f(states[1].level);
  root.dataset.peakL = f(states[0].peak); root.dataset.peakR = f(states[1].peak);
  root.dataset.state = states.some(s => s.level > -Infinity) ? 'active' : 'idle';
}
function frame(now) {
  raf = 0;
  analysers && analysers.forEach((a, i) => {
    let db = -Infinity;
    if (ctx && ctx.state === 'running') { try { a.getFloatTimeDomainData(bufs[i]); db = peakDb(bufs[i]); } catch (e) { /* analyser gone */ } }
    stepMeter(states[i], db, now);
  });
  publish(); draw();
  if (S.playing || states.some(s => s.level > -Infinity || s.peak > -Infinity)) raf = requestAnimationFrame(frame);
}
function kick() { if (!raf && root) raf = requestAnimationFrame(frame); }

function applyVisibility() {
  const shown = S.settings.meter !== false;
  root.classList.toggle('off', !shown);
  toggleBtn.title = shown ? 'Ocultar medidor de nivel' : 'Mostrar medidor de nivel';
  toggleBtn.setAttribute('aria-pressed', String(shown));
  if (shown) { resize(); draw(); }
}
if (root && canvas) {
  toggleBtn.addEventListener('click', () => { S.settings.meter = S.settings.meter === false; saveSettings(); applyVisibility(); });
  if (window.ResizeObserver) new ResizeObserver(() => { resize(); draw(); }).observe(canvas);
  on('play', () => { if (S.playing) { resumeAudio(); } kick(); });
  // a context the browser suspended (tab in background, device change) would leave wrapped elements silent until the next play
  for (const ev of ['pointerdown', 'keydown']) document.addEventListener(ev, () => { if (ctx && ctx.state === 'suspended') resumeAudio(); }, true);
  applyVisibility(); publish();
}
