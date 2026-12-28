// A video player that only plays one stretch [start, end] of a file, with its own controls,
// so an AI clip preview shows the suggested 20–60 s and not the whole recording.
import { h, icon, hydrate } from './util.js';

export const clampToRange = (t, start, end) => Math.min(end, Math.max(start, t));
export const localTime = (t, start, end) => clampToRange(t, start, end) - start;
const mmss = s => { s = Math.max(0, Math.round(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
export const fmtRange = (t, start, end) => `${mmss(localTime(t, start, end))} / ${mmss(end - start)}`;

export function clipPlayer(src, start, end) {
  const dur = Math.max(0.1, end - start);
  const v = h('video', { src: `${src}#t=${start},${end}`, preload: 'auto', playsinline: true, class: 'cp-video' });
  const playBtn = h('button', { class: 'cp-btn', 'aria-label': 'Reproducir', title: 'Reproducir / pausar (Espacio)' }, icon('play'));
  const bar = h('input', { type: 'range', class: 'cp-bar', min: 0, max: dur.toFixed(2), step: 0.05, value: 0, 'aria-label': 'Posición dentro del clip' });
  const clock = h('span', { class: 'cp-time' }, fmtRange(start, start, end));
  const muteBtn = h('button', { class: 'cp-btn', 'aria-label': 'Silenciar', title: 'Silenciar' }, icon('vol'));
  let dragging = false;

  const setIcon = (btn, name) => { btn.replaceChildren(icon(name)); hydrate(btn); };
  const sync = () => {
    if (!dragging) bar.value = localTime(v.currentTime, start, end).toFixed(2);
    clock.textContent = fmtRange(v.currentTime, start, end);
  };
  const toggle = () => {
    if (v.paused) {
      if (v.currentTime >= end - 0.05 || v.currentTime < start) v.currentTime = start;
      v.play().catch(() => {});
    } else v.pause();
  };
  v.addEventListener('loadedmetadata', () => { v.currentTime = start; v.play().catch(() => {}); });
  v.addEventListener('timeupdate', () => {
    if (v.currentTime >= end) { v.pause(); v.currentTime = end; }
    sync();
  });
  v.addEventListener('seeking', () => { const c = clampToRange(v.currentTime, start, end); if (Math.abs(c - v.currentTime) > 0.01) v.currentTime = c; });
  v.addEventListener('play', () => { setIcon(playBtn, 'pause'); playBtn.setAttribute('aria-label', 'Pausar'); });
  v.addEventListener('pause', () => { setIcon(playBtn, 'play'); playBtn.setAttribute('aria-label', 'Reproducir'); });
  v.addEventListener('click', toggle);
  playBtn.addEventListener('click', toggle);
  muteBtn.addEventListener('click', () => { v.muted = !v.muted; setIcon(muteBtn, v.muted ? 'volmute' : 'vol'); muteBtn.setAttribute('aria-label', v.muted ? 'Activar sonido' : 'Silenciar'); });
  bar.addEventListener('input', () => { dragging = true; v.currentTime = start + Number(bar.value); clock.textContent = fmtRange(v.currentTime, start, end); });
  bar.addEventListener('change', () => { dragging = false; });

  const el = h('div', { class: 'cp', tabindex: 0, onKeydown: e => { if (e.key === ' ' && e.target.tagName !== 'INPUT') { e.preventDefault(); toggle(); } } },
    v, h('div', { class: 'cp-controls' }, playBtn, bar, clock, muteBtn));
  return { el, video: v, stop: () => v.pause() };
}
