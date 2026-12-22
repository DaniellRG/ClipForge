// Range bar for picking clip ranges on a video: pure math plus a small DOM factory.
import { formatClock } from './timefmt.js';

export const MIN_CLIP = 0.5;
const round = t => Math.round(t * 1000) / 1000;

export function clampTime(t, duration) {
  if (!Number.isFinite(t)) return 0;
  return Math.min(Math.max(t, 0), Math.max(duration, 0));
}
export function xToTime(x, width, duration) {
  if (!(width > 0)) return 0;
  return round(clampTime((x / width) * duration, duration));
}
export function timeToFrac(t, duration) {
  if (!(duration > 0)) return 0;
  return Math.min(Math.max(t / duration, 0), 1);
}
// Move one end of the selection to time t, keeping at least `minLen` seconds between the ends.
export function dragHandle(which, t, sel, duration, minLen = MIN_CLIP) {
  const time = clampTime(t, duration);
  if (which === 'start') return { start: round(Math.max(0, Math.min(time, sel.end - minLen))), end: sel.end };
  return { start: sel.start, end: round(Math.min(duration, Math.max(time, sel.start + minLen))) };
}
export function nearestHandle(t, sel) {
  return Math.abs(t - sel.start) <= Math.abs(t - sel.end) ? 'start' : 'end';
}
export function stepTime(t, dir, fine, duration) {
  return round(clampTime(t + dir * (fine ? 0.1 : 1), duration));
}
export function segmentAt(t, ranges) {
  return ranges.findIndex(r => t >= r.start && t <= r.end);
}
// Returns null when the range is usable, otherwise 'order' | 'short' | 'bounds'.
export function validateRange(r, duration, minLen = MIN_CLIP) {
  if (!Number.isFinite(r.start) || !Number.isFinite(r.end) || r.end <= r.start) return 'order';
  if (r.start < 0 || r.end > duration) return 'bounds';
  if (r.end - r.start < minLen - 1e-9) return 'short';
  return null;
}
export function defaultSelection(duration) {
  return { start: 0, end: round(Math.min(30, duration)) };
}
// Selection to show after adding `added`: same length, starting where it ended.
export function nextSelection(added, duration, minLen = MIN_CLIP) {
  const len = added.end - added.start;
  const start = added.end, end = Math.min(duration, start + len);
  if (end - start >= minLen) return { start: round(start), end: round(end) };
  return { start: round(Math.max(0, duration - len)), end: round(duration) };
}

const el = (tag, cls, attrs = {}) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
};

// DOM factory. onSeek(t) fires while a handle moves or the bar is clicked; onChange({start,end}) on any
// selection change; onSelectRange(i) when an added segment is clicked.
export function createRangeBar({ duration, onSeek = () => {}, onChange = () => {}, onSelectRange = () => {} }) {
  let sel = defaultSelection(duration), ranges = [], active = -1, disabled = false, drag = null, lastSeek = null;
  const root = el('div', 'rb');
  const track = el('div', 'rb-track');
  const fill = el('div', 'rb-fill');
  const segLayer = el('div', 'rb-segs');
  const play = el('div', 'rb-play', { 'aria-hidden': 'true' });
  const handles = {
    start: el('div', 'rb-h rb-h-start', { role: 'slider', tabindex: '0', 'aria-label': 'Inicio del clip' }),
    end: el('div', 'rb-h rb-h-end', { role: 'slider', tabindex: '0', 'aria-label': 'Final del clip' }),
  };
  const startLabel = el('span', 'rb-lab'), endLabel = el('span', 'rb-lab'), lenLabel = el('span', 'rb-lab rb-len');
  track.append(fill, segLayer, play, handles.start, handles.end);
  root.append(track, el('div', 'rb-labels'));
  root.lastChild.append(startLabel, lenLabel, endLabel);

  const pct = t => (timeToFrac(t, duration) * 100) + '%';
  function render() {
    fill.style.left = pct(sel.start); fill.style.width = (timeToFrac(sel.end, duration) - timeToFrac(sel.start, duration)) * 100 + '%';
    for (const w of ['start', 'end']) {
      const h = handles[w], t = sel[w];
      h.style.left = pct(t);
      h.setAttribute('aria-valuemin', w === 'start' ? '0' : String(round(sel.start + MIN_CLIP)));
      h.setAttribute('aria-valuemax', w === 'start' ? String(round(sel.end - MIN_CLIP)) : String(round(duration)));
      h.setAttribute('aria-valuenow', String(t));
      h.setAttribute('aria-valuetext', formatClock(t));
      h.setAttribute('aria-disabled', String(disabled));
      h.tabIndex = disabled ? -1 : 0;
    }
    startLabel.textContent = 'Inicio ' + formatClock(sel.start);
    endLabel.textContent = 'Final ' + formatClock(sel.end);
    lenLabel.textContent = 'Duración ' + formatClock(sel.end - sel.start);
    root.classList.toggle('disabled', disabled);
  }
  function renderSegments() {
    segLayer.replaceChildren(...ranges.map((r, i) => {
      const seg = el('button', 'rb-seg' + (i === active ? ' on' : ''), { type: 'button', 'aria-label': `Clip ${i + 1}, ${formatClock(r.start)} a ${formatClock(r.end)}` });
      seg.style.left = pct(r.start); seg.style.width = (timeToFrac(r.end, duration) - timeToFrac(r.start, duration)) * 100 + '%';
      seg.textContent = String(i + 1);
      seg.disabled = disabled;
      seg.addEventListener('pointerdown', e => e.stopPropagation());
      seg.addEventListener('click', () => { if (!disabled) onSelectRange(i); });
      return seg;
    }));
  }
  function apply(next, seekTo) {
    const changed = next.start !== sel.start || next.end !== sel.end;
    sel = next; render();
    if (changed) onChange({ ...sel });
    if (seekTo != null && seekTo !== lastSeek) { lastSeek = seekTo; onSeek(seekTo); }
  }
  const timeAt = e => { const r = track.getBoundingClientRect(); return xToTime(e.clientX - r.left, r.width, duration); };

  for (const which of ['start', 'end']) {
    const h = handles[which];
    h.addEventListener('pointerdown', e => {
      if (disabled || e.button > 0) return;
      e.preventDefault(); e.stopPropagation();
      drag = which; h.setPointerCapture(e.pointerId); h.classList.add('drag'); h.focus();
    });
    h.addEventListener('pointermove', e => {
      if (drag !== which) return;
      const next = dragHandle(which, timeAt(e), sel, duration);
      apply(next, next[which]);
    });
    const stop = e => { if (drag !== which) return; drag = null; h.classList.remove('drag'); if (h.hasPointerCapture(e.pointerId)) h.releasePointerCapture(e.pointerId); };
    h.addEventListener('pointerup', stop); h.addEventListener('pointercancel', stop);
    h.addEventListener('keydown', e => {
      if (disabled) return;
      const dir = (e.key === 'ArrowRight' || e.key === 'ArrowUp') ? 1 : (e.key === 'ArrowLeft' || e.key === 'ArrowDown') ? -1 : 0;
      if (!dir) return;
      e.preventDefault();
      const next = dragHandle(which, stepTime(sel[which], dir, e.shiftKey, duration), sel, duration);
      apply(next, next[which]);
    });
  }
  track.addEventListener('pointerdown', e => {
    if (disabled || e.button > 0) return;
    const t = timeAt(e), which = nearestHandle(t, sel);
    const next = dragHandle(which, t, sel, duration);
    apply(next, next[which]);
    handles[which].dispatchEvent(new PointerEvent('pointerdown', { pointerId: e.pointerId, clientX: e.clientX, clientY: e.clientY, button: 0, bubbles: false }));
  });

  render(); renderSegments();
  return {
    el: root,
    getSelection: () => ({ ...sel }),
    setSelection(next) { lastSeek = null; sel = { start: round(clampTime(next.start, duration)), end: round(clampTime(next.end, duration)) }; render(); },
    setRanges(list, activeIndex = -1) { ranges = list.map(r => ({ start: r.start, end: r.end })); active = activeIndex; renderSegments(); },
    setPlayhead(t) { play.style.left = pct(t); play.style.display = Number.isFinite(t) ? '' : 'none'; },
    setDisabled(value) { disabled = !!value; render(); renderSegments(); },
  };
}
