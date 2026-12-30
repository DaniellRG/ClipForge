// Guided tour: one card at a time with an arrow at the part of the screen it explains.
// First run → welcome tour; after a feature release → its news; maintenance releases → nothing.
import { h } from './util.js';
import { WELCOME, tourFor, doneState, cmpVersion } from './tour_steps.js';

const KEY = 'cfs.tour';
const read = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
// Read when the module loads, before this session writes them: was the app used before the tour existed?
const usedBefore = read('cfs.lastVersion') || (read('cfs.last') ? true : false);

function savedState() {
  try { return JSON.parse(read(KEY) || 'null'); } catch (e) { return null; }
}
function save(current, desktop) {
  if (desktop && cmpVersion(current, desktop.seen) > 0) {
    fetch('/api/tour/seen', { method: 'POST', keepalive: true }).catch(() => {});
  }
  if (cmpVersion(savedState()?.seen, current) >= 0) return;
  try { localStorage.setItem(KEY, JSON.stringify(doneState(current))); } catch (e) { /* storage unavailable */ }
}

let live = null;

const GAP = 14, MARGIN = 10;

function visibleRect(sel) {
  if (!sel) return null;
  const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return r.width > 2 && r.height > 2 ? r : null;
}

// Puts the card beside the target (below, above, right or left, whichever fits) with its arrow at the target.
function place(card, spot, rect) {
  card.className = 'tour-card';
  if (!rect) {
    spot.hidden = true;
    card.classList.add('center');
    card.style.left = card.style.top = '';
    return;
  }
  spot.hidden = false;
  Object.assign(spot.style, { left: rect.left - 4 + 'px', top: rect.top - 4 + 'px', width: rect.width + 8 + 'px', height: rect.height + 8 + 'px' });
  const vw = innerWidth, vh = innerHeight, cw = card.offsetWidth, ch = card.offsetHeight;
  const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
  const fits = { bottom: vh - rect.bottom >= ch + GAP + MARGIN, top: rect.top >= ch + GAP + MARGIN,
    right: vw - rect.right >= cw + GAP + MARGIN, left: rect.left >= cw + GAP + MARGIN };
  const side = ['bottom', 'top', 'right', 'left'].find(s => fits[s]) || 'inside';
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  let x, y;
  if (side === 'bottom' || side === 'top') {
    x = clamp(cx - cw / 2, MARGIN, vw - cw - MARGIN);
    y = side === 'bottom' ? rect.bottom + GAP : rect.top - ch - GAP;
    card.style.setProperty('--arrow', clamp(cx - x, 18, cw - 18) + 'px');
  } else if (side === 'right' || side === 'left') {
    x = side === 'right' ? rect.right + GAP : rect.left - cw - GAP;
    y = clamp(cy - ch / 2, MARGIN, vh - ch - MARGIN);
    card.style.setProperty('--arrow', clamp(cy - y, 18, ch - 18) + 'px');
  } else {   // the target fills the screen: show the card over it, near its top
    x = clamp(cx - cw / 2, MARGIN, vw - cw - MARGIN);
    y = clamp(rect.top + 40, MARGIN, vh - ch - MARGIN);
  }
  card.classList.add('arrow-' + side);
  card.style.left = x + 'px';
  card.style.top = y + 'px';
}

function run(tour) {
  if (live) live.close();
  let i = 0;
  const title = h('h4', { id: 'tour-title' });
  const text = h('p', { id: 'tour-text' });
  const count = h('span', { class: 'small muted tour-count' });
  const prev = h('button', { class: 'btn sm', type: 'button', id: 'tour-prev' }, 'Anterior');
  const next = h('button', { class: 'btn sm pri', type: 'button', id: 'tour-next' }, 'Siguiente');
  const skip = h('button', { class: 'btn sm tour-skip', type: 'button', id: 'tour-skip' }, 'Saltar');
  const card = h('div', { class: 'tour-card', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'tour-title', 'aria-describedby': 'tour-text' },
    h('div', { class: 'tour-kicker small' }, tour.title), title, text,
    h('div', { class: 'tour-actions' }, skip, h('span', { class: 'spacer' }), count, prev, next));
  const spot = h('div', { class: 'tour-spot', hidden: true });
  const shade = h('div', { class: 'tour-shade', id: 'tour' }, spot, card);
  const show = () => {
    const step = tour.steps[i];
    title.textContent = step.title;
    text.textContent = step.text;
    count.textContent = tour.steps.length > 1 ? `${i + 1} de ${tour.steps.length}` : '';
    prev.hidden = i === 0;
    next.textContent = i === tour.steps.length - 1 ? (tour.kind === 'welcome' ? 'Empezar' : 'Entendido') : 'Siguiente';
    const el = step.target && document.querySelector(step.target);
    if (el && el.scrollIntoView) el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    place(card, spot, visibleRect(step.target));
    next.focus();
  };
  const close = () => {
    if (live !== api) return;
    live = null;
    shade.remove();
    removeEventListener('resize', show);
    document.removeEventListener('keydown', keys, true);
  };
  const keys = e => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); next.click(); }
    else if (e.key === 'ArrowLeft' && i > 0) { e.preventDefault(); prev.click(); }
    else if (e.key === 'Tab') { e.preventDefault(); const f = [skip, prev, next].filter(b => !b.hidden); f[(f.indexOf(document.activeElement) + 1) % f.length].focus(); }
  };
  next.onclick = () => { if (i < tour.steps.length - 1) { i++; show(); } else close(); };
  prev.onclick = () => { if (i > 0) { i--; show(); } };
  skip.onclick = () => close();
  const api = { close };
  live = api;
  document.body.append(shade);
  addEventListener('resize', show);
  document.addEventListener('keydown', keys, true);
  show();
}

// Waits until no dialog (for example the update window) is open, so the tour never covers it.
function whenNoDialog(fn) {
  const root = document.getElementById('modal-root');
  if (!root || !root.children.length) return fn();
  const obs = new MutationObserver(() => { if (!root.children.length) { obs.disconnect(); fn(); } });
  obs.observe(root, { childList: true });
}

export function startTour(current, desktop) {
  if (!current) return;
  let state = savedState();
  if (desktop?.seen && cmpVersion(desktop.seen, state?.seen) > 0) state = doneState(desktop.seen);
  const tour = tourFor(state, usedBefore || desktop?.existing, current);
  if (!tour) { save(current, desktop); return; }
  setTimeout(() => whenNoDialog(() => {
    if (!live) run(tour);
    save(current, desktop);
  }), 600);
}

export function replayTour() {
  run({ kind: 'welcome', title: 'Tutorial', steps: WELCOME });
}
