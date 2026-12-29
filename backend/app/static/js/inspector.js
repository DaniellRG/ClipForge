import { S, on, emit, change, snapshot, touch, selClip, selectedIds, assetById, srcSpan, canvasDims, isVertical, ASPECTS, saveNow, saveSettings, fps } from './store.js';
import { TRANSITION_TYPES, TRANSITIONS, TRANSITION_CATEGORIES, TRANSITION_DEFAULT, previousClip, clampDuration, eligibleClips } from './transitions.js';
import { FILTERS, VFX, vfxSpec, groupByCategory } from './effects.js';
import { $, h, icon, hydrate, toast, labelFor, clamp } from './util.js';
import { SHAPE_KINDS, kindOf, hasStroke, DEFAULT_STROKE } from './shapes.js';
import { cropDialog, openHooks } from './dialogs.js';
import { reframe, followSubject, autoZoom, cleanVoice, clearReframe, autoCaptions, removeSilences, removeRetakes, addSoundEffect, autoPace, reverseClip, stabilizeClip, STABILIZE_LEVELS } from './actions.js';
import { PRESET_IDS, PRESET_LABELS, makeRamp, rampOf, timelineDuration, curvePath, speedToY, yToSpeed, addPoint, movePoint, removePoint } from './speedramp.js';
import { derivedKind } from './clipops.js';
import { SFX_NAMES, SFX_LABELS, sfxFor } from './sfx.js';
import { api } from './api.js';
import { seek } from './preview.js';
import { fontOptions } from './fonts.js';
import { beatsFor, beatsPending } from './beats.js';
import { POSITIONS, SIZE_NAMES, posY, sizeValue, activeSize, activePos, sampleStyle } from './subtitles.js';
import { BLEND_MODES, BLEND_LABELS, blendOf } from './blendmodes.js';
import { PROPS, EASES, EASE_LABELS, TOL, hasKeys, hasKf, findKey, setKey, removeKey, setEase, prevKey, nextKey, scaleKfTime } from './keyframes.js';
import { IN_TYPES, IN_LABELS, OUT_LABELS, LOOP_TYPES, LOOP_LABELS, DUR_DEFAULT, SPEED_DEFAULT, baseValue, setMotionProp, setAnimSlot } from './clipanim.js';
import { MARKS, TREATMENTS, EFFECTS, formatDb, parseDb, dbToSlider, volToSlider, sliderToVol, linearToDb, fadeCurve, cleanAudio, effectUsesAmount } from './audiofx.js';

const root = $('#inspector');
export const FONTS = ['Arial', 'Arial Black', 'Impact', 'Segoe UI', 'Segoe UI Black', 'Bahnschrift', 'Comic Sans MS', 'Georgia', 'Times New Roman', 'Verdana', 'Trebuchet MS', 'Tahoma', 'Courier New', 'Segoe Print'];
// Filter presets keyed by id (the catalogue lives in effects.js); applying one sets clip.fx.
export const LOOKS = Object.fromEntries(FILTERS.map(f => [f.id, { n: f.label, fx: f.fx }]));
let tab = {}, snapped = false;
const reset = () => { snapped = false; };
document.addEventListener('change', reset, true); document.addEventListener('pointerup', () => setTimeout(reset, 0), true);

// ---------- helpers de campos ----------
function apply(fn) {
  const c = selClip(); if (!c) return;
  if (!snapped) { snapshot(); snapped = true; }
  fn(c); touch('inspector');
}
function row(label, ctl, val) { return h('div', { class: 'f' + (val === undefined ? ' nov' : '') }, labelFor(label, ctl), ctl, val === undefined ? null : val); }
export function slider(label, min, max, step, get, set, fmt = v => v.toFixed(2)) {
  const v = h('span', { class: 'v' }, fmt(get()));
  const i = h('input', { type: 'range', min, max, step, value: get(), onInput: e => { const x = +e.target.value; set(x); v.textContent = fmt(x); } });
  i.addEventListener('dblclick', () => { }); return row(label, i, v);
}
export function toggle(label, get, set) {
  const t = h('div', { class: 'tog' + (get() ? ' on' : ''), onClick: () => { const n = !t.classList.contains('on'); t.classList.toggle('on', n); set(n); } });
  return row(label, h('div', { class: 'sw' }, t));
}
export function color(label, get, set) { return row(label, h('input', { type: 'color', value: get() || '#ffffff', onInput: e => set(e.target.value) })); }
export function select(label, opts, get, set) {
  return row(label, h('select', { onChange: e => set(e.target.value) }, opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return h('option', { value: v, selected: String(v) === String(get()) }, l); })));
}
const pct = v => Math.round(v * 100) + '%';
// Small search box + category-grouped item list shared by the Filtros, Efectos and transition pickers (effects.js does the filtering).
export const searchBox = (placeholder, onInput) => h('input', { type: 'search', class: 'search-mini', placeholder, 'aria-label': placeholder, onInput: e => onInput(e.target.value) });
export function groupedItems(items, cats, query, renderItem) {
  const groups = groupByCategory(items, cats, query);
  if (!groups.length) return [h('p', { class: 'hint' }, 'Sin resultados.')];
  return groups.flatMap(g => [h('div', { class: 'grp-h' }, g.label), h('div', { class: 'grp-items' }, g.items.map(renderItem))]);
}
const chips = (items, active, fn) => h('div', { class: 'seg', style: { marginBottom: '10px' } }, items.map(([v, l]) => h('button', { class: 'chip' + (String(active) === String(v) ? ' on' : ''), onClick: () => fn(v) }, l)));

// ---------- estilo global de subtítulos (se reutiliza en la biblioteca) ----------
const captionStyleOptions = () => {
  const presets = (S.presets && S.presets.caption) || {};
  return [...Object.entries(presets).map(([key, st]) => ({ key, label: st.label || key, style: st })),
    ...((S.presets && S.presets.saved_caption) || []).map(sv => ({ key: `saved:${sv.id}`, label: sv.name, style: sv.style }))];
};
// Choosing a style keeps the current size and position, like the old chips did; one undo step.
function applyCaptionStyle(opt) {
  change(pp => {
    const { size, pos, emoji } = pp.captionStyle;
    const st = { ...opt.style, preset: opt.key, word: true, keywords: true, size };
    if (emoji) st.emoji = true;          // a look change keeps the emojis switch
    delete st.label; delete st.cat;
    if (pos) st.pos = pos;
    pp.captionStyle = st;
  });
}
// Dropdown-like picker: a search box, presets grouped by category, and a live "Aa" sample for each style.
export function captionPicker(rerender) {
  const opts = captionStyleOptions().map(o => ({ ...o, cat: o.key.startsWith('saved:') ? 'saved' : (o.style.cat || 'all') }));
  const cats = [...((S.presets && S.presets.caption_categories) || []), ['all', 'Otros'], ['saved', 'Mis estilos']];
  const curKey = S.p.captionStyle.preset, cur = opts.find(o => o.key === curKey);
  const sample = st => h('span', { class: 'cs-sample', style: sampleStyle(st) }, 'Aa');
  const listId = 'cs-list-' + Math.random().toString(36).slice(2, 7);
  let active = 0, view = [];
  const search = searchBox('Buscar estilo', () => { build(); active = 0; mark(); });
  search.setAttribute('aria-controls', listId);
  const optsBox = h('div', { role: 'listbox', id: listId, 'aria-label': 'Estilos de subtítulos' });
  const list = h('div', { class: 'cs-list', hidden: true }, search, optsBox);
  const btn = h('button', { class: 'cs-pick', type: 'button', 'aria-haspopup': 'listbox', 'aria-expanded': 'false', 'aria-controls': listId,
    title: 'Elegir el estilo de los subtítulos' }, sample(cur ? cur.style : S.p.captionStyle), h('span', { class: 'cs-name' }, cur ? cur.label : 'Personalizado'), icon('chev'));
  const wrap = h('div', { class: 'cs-picker' }, btn, list);
  function build() {
    const groups = groupByCategory(opts, cats, search.value);
    view = groups.flatMap(g => g.items);
    optsBox.replaceChildren(...(groups.length ? groups.flatMap(g => [h('div', { class: 'grp-h', role: 'presentation' }, g.label),
      ...g.items.map(o => { const i = view.indexOf(o); return h('div', { class: 'cs-opt' + (o.key === curKey ? ' sel' : ''), id: `${listId}-${i}`, 'data-key': o.key, role: 'option', 'aria-selected': String(o.key === curKey), onClick: () => choose(i) },
        sample(o.style), h('span', { class: 'cs-name' }, o.label)); })]) : [h('p', { class: 'hint' }, 'Sin resultados.')]));
  }
  const optEls = () => [...optsBox.querySelectorAll('[role=option]')];
  const mark = () => {
    const els = optEls();
    els.forEach((el, i) => el.classList.toggle('act', i === active));
    if (els[active]) { search.setAttribute('aria-activedescendant', els[active].id); els[active].scrollIntoView({ block: 'nearest' }); } else search.removeAttribute('aria-activedescendant');
  };
  const openList = () => { search.value = ''; build(); active = Math.max(0, view.findIndex(o => o.key === curKey)); list.hidden = false; btn.setAttribute('aria-expanded', 'true'); mark(); search.focus(); document.addEventListener('pointerdown', outside, true); };
  const closeList = (focusBtn = true) => { list.hidden = true; btn.setAttribute('aria-expanded', 'false'); document.removeEventListener('pointerdown', outside, true); if (focusBtn) btn.focus(); };
  const outside = e => { if (!wrap.contains(e.target)) closeList(false); };
  const choose = i => { closeList(false); if (view[i]) { applyCaptionStyle(view[i]); rerender && rerender(); } };
  btn.addEventListener('click', () => (list.hidden ? openList() : closeList()));
  btn.addEventListener('keydown', e => { if (list.hidden && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); openList(); } });
  list.addEventListener('keydown', e => {
    const typing = e.target === search, n = view.length;
    if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.min(n - 1, active + 1); mark(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(0, active - 1); mark(); }
    else if (e.key === 'Home' && !typing) { e.preventDefault(); active = 0; mark(); }
    else if (e.key === 'End' && !typing) { e.preventDefault(); active = n - 1; mark(); }
    else if (e.key === 'Enter' || (e.key === ' ' && !typing)) { e.preventDefault(); e.stopPropagation(); choose(active); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeList(); }
    else if (e.key === 'Tab') closeList(false);
  });
  build();
  return wrap;
}
// One-click "Posición" and "Tamaño" segments; each applies in one undo step and the active one follows the data.
export function captionPlacement(rerender) {
  const vertical = isVertical(S.p.aspect), caps = S.p.clips.filter(c => c.type === 'caption');
  const pos = activePos(caps.map(c => c.y), vertical, S.p.captionStyle.pos), size = activeSize(S.p.captionStyle.size, vertical);
  const seg = (label, items, active, fn) => h('div', { class: 'f nov' }, h('label', {}, label),
    h('div', { class: 'seg3', role: 'group', 'aria-label': label }, items.map(([k, l]) => h('button', { class: 'chip' + (active === k ? ' on' : ''), type: 'button', 'aria-pressed': String(active === k), onClick: () => { fn(k); rerender && rerender(); } }, l))));
  return h('div', { class: 'cs-place' },
    seg('Posición', POSITIONS, pos, k => change(p => { const y = posY(k, isVertical(p.aspect)); p.captionStyle.pos = k; for (const c of p.clips) if (c.type === 'caption') c.y = y; })),
    seg('Tamaño', SIZE_NAMES, size, k => change(p => { p.captionStyle.size = sizeValue(k, isVertical(p.aspect)); })));
}
export function captionFineControls(rerender) {
  const cs = () => S.p.captionStyle;
  const set = (k, v) => { change(p => { p.captionStyle[k] = v; p.captionStyle.preset = 'custom'; }, { snap: !snapped, src: 'inspector' }); snapped = true; };
  const box = h('div', {});
  box.append(
    select('Fuente', fontOptions(FONTS), () => cs().font, v => set('font', v)),
    slider('Tamaño', .02, .1, .001, () => cs().size ?? .045, v => set('size', v), v => (v * 100).toFixed(1)),
    color('Texto', () => cs().base, v => set('base', v)), color('Palabra activa', () => cs().hl || '#ffe14a', v => set('hl', v)),
    color('Palabras clave', () => cs().key || '#7cff6b', v => set('key', v)), color('Contorno', () => cs().out, v => set('out', v)),
    slider('Grosor borde', 0, .25, .005, () => cs().ow ?? .08, v => set('ow', v)),
    toggle('Resaltar palabra', () => cs().word !== false, v => set('word', v)), toggle('Resaltar claves', () => cs().keywords !== false, v => set('keywords', v)),
    toggle('MAYÚSCULAS', () => !!cs().upper, v => set('upper', v)), toggle('Caja de fondo', () => !!cs().box, v => set('box', v)), toggle('Animación pop', () => !!cs().anim, v => set('anim', v)),
    toggle('Emojis', () => !!cs().emoji, v => set('emoji', v)));
  box.append(h('button', { class: 'btn sm mt', onClick: async () => {
    const name = prompt('Nombre para este estilo de subtítulos');
    if (!name || !name.trim()) return;
    const brandName = prompt('Marca de texto opcional para tus clips (dejalo vacío si no querés agregar una)', '');
    try {
      const { pos, ...rest } = cs();   // the position is a per-project choice, not part of a reusable style
      const style = { ...rest, ...(brandName && brandName.trim() ? { brand: { text: brandName.trim(), color: '#FFFFFF' } } : {}) };
      await api('/api/caption-styles', { method: 'POST', body: { name: name.trim(), style } });
      S.presets = await api('/api/presets');
      toast('Estilo guardado y disponible para tus tandas.', 'ok');
      rerender && rerender();
    } catch (e) { toast(e.message, 'err'); }
  } }, 'Guardar estilo reutilizable'));
  return box;
}
export function captionControls(rerender) {
  return h('div', {}, captionPicker(rerender), captionPlacement(rerender), captionFineControls(rerender));
}

// ---------- secciones ----------
// ---------- puntos clave de movimiento (video, imagen y texto) ----------
const keyable = c => c.type === 'video' || c.type === 'image' || c.type === 'text';
const localT = c => Math.min(Math.max(0, S.t - c.start), c.dur);
// Slider value: the keyed value at the playhead when the property has keys, else the static field. Edits follow S1: they update the
// key under the playhead, add one when the playhead is elsewhere, and only touch the static field while the property has no keys.
const motionValue = (c, prop) => baseValue(c, prop, localT(c));
let keysChanged = false;      // a slider edit created a key: redraw the diamonds once the control is released (rebuilding mid-drag would drop it)
const setMotion = (prop, v) => apply(k => { const before = (k.kf && k.kf[prop] || []).length; setMotionProp(k, prop, v, localT(k)); if ((k.kf && k.kf[prop] || []).length !== before) keysChanged = true; });
document.addEventListener('change', () => { if (keysChanged) { keysChanged = false; setTimeout(renderInspector, 0); } }, true);
// ◆ filled: a key sits at the playhead. ◇ outline: none. Clicking toggles it in one undo step; the arrows jump to the previous/next key.
function keyButtons(c, prop) {
  const keys = (c.kf && c.kf[prop]) || [], t = localT(c), onKey = findKey(keys, t) >= 0, prev = prevKey(keys, t), next = nextKey(keys, t);
  const go = k => k && seek(c.start + k[0]);
  const toggleKey = () => change(() => {
    const live = (c.kf && c.kf[prop]) || [], now = localT(c);
    if (findKey(live, now) >= 0) {
      const value = baseValue(c, prop, now), rest = removeKey(live, now);
      if (rest.length) c.kf[prop] = rest; else { delete c.kf[prop]; c[prop] = value; if (!hasKf(c)) c.kf = null; }
    } else { c.kf = c.kf || {}; c.kf[prop] = setKey(live, now, baseValue(c, prop, now)); }
  });
  return h('span', { class: 'kfb' },
    h('button', { class: 'kf-arrow', type: 'button', disabled: !prev, title: 'Punto clave anterior', 'aria-label': 'Punto clave anterior', onClick: () => go(prev) }, '‹'),
    h('button', { class: 'kf-btn' + (onKey ? ' on' : ''), type: 'button', title: onKey ? 'Quitar el punto clave' : 'Agregar un punto clave aquí', 'aria-label': onKey ? 'Quitar el punto clave' : 'Agregar un punto clave aquí', 'aria-pressed': String(onKey), onClick: toggleKey }, onKey ? '◆' : '◇'),
    h('button', { class: 'kf-arrow', type: 'button', disabled: !next, title: 'Punto clave siguiente', 'aria-label': 'Punto clave siguiente', onClick: () => go(next) }, '›'));
}
function motionSlider(c, prop, label, min, max, step, fmt) {
  const row = slider(label, min, max, step, () => motionValue(c, prop), v => setMotion(prop, v), fmt);
  if (keyable(c)) { row.classList.add('fk'); row.append(keyButtons(c, prop)); }
  return row;
}
// "Suavizado" of the keys under the playhead (every keyed property that has one there).
function keyEaseRow(c) {
  const t = localT(c), here = PROPS.filter(p => findKey((c.kf && c.kf[p]) || [], t) >= 0);
  if (!here.length) return [];
  const cur = c.kf[here[0]][findKey(c.kf[here[0]], t)][2] || 'linear';
  return [select('Suavizado', EASES.map(k => [k, EASE_LABELS[k]]), () => cur, v => change(() => { for (const p of here) c.kf[p] = setEase(c.kf[p], localT(c), v); }))];
}
function keyframeRows(c) {
  if (!keyable(c) || !hasKf(c)) return [];
  return [h('div', { class: 'sec' }, h('h4', {}, 'Puntos clave de movimiento')), ...keyEaseRow(c),
    h('p', { class: 'hint' }, 'El rombo marca un punto clave en la posición actual. Con puntos clave, cambiar un valor mueve el punto bajo el cursor o crea uno nuevo.'),
    h('button', { class: 'btn sm', onClick: () => change(() => { c.kf = null; }) }, 'Quitar todos los puntos clave')];
}
// ---------- animaciones de clip: Entrada, Salida y Bucle ----------
function animRows(c) {
  if (!keyable(c)) return [];
  const slot = k => (c.anim && c.anim[k]) || null, type = k => (slot(k) && slot(k).type) || 'none';
  const pick = (k, v) => change(() => {
    const old = slot(k);
    c.anim = setAnimSlot(c.anim, k, v === 'none' ? null : k === 'loop' ? { type: v, speed: old?.speed ?? SPEED_DEFAULT } : { type: v, dur: old?.dur ?? DUR_DEFAULT });
  });
  const durRow = (k, label) => type(k) === 'none' ? [] : [slider(label, .1, Math.max(.1, Math.min(3, +(c.dur / 2).toFixed(2))), .05, () => Math.min(slot(k).dur ?? DUR_DEFAULT, c.dur / 2), v => apply(x => { x.anim[k] = { ...x.anim[k], dur: v }; }), v => v.toFixed(2) + 's')];
  return [h('div', { class: 'sec' }, h('h4', {}, 'Animación')),
    select('Entrada', IN_TYPES.map(k => [k, IN_LABELS[k]]), () => type('in'), v => pick('in', v)), ...durRow('in', 'Duración de entrada'),
    select('Salida', IN_TYPES.map(k => [k, OUT_LABELS[k]]), () => type('out'), v => pick('out', v)), ...durRow('out', 'Duración de salida'),
    select('Bucle', LOOP_TYPES.map(k => [k, LOOP_LABELS[k]]), () => type('loop'), v => pick('loop', v)),
    ...(type('loop') === 'none' ? [] : [slider('Velocidad del bucle', .25, 4, .05, () => slot('loop').speed ?? SPEED_DEFAULT, v => apply(x => { x.anim.loop = { ...x.anim.loop, speed: v }; }), v => v.toFixed(2) + '×')]),
    h('p', { class: 'hint' }, c.type === 'text' ? 'Se combina con los puntos clave y reemplaza la animación propia del texto. La entrada y la salida ocupan como máximo la mitad del clip.' : 'Se combina con los puntos clave y con los fundidos. La entrada y la salida ocupan como máximo la mitad del clip.')];
}
function positionRows(c) {
  return [motionSlider(c, 'x', 'Posición X', 0, 1, .005, pct), motionSlider(c, 'y', 'Posición Y', 0, 1, .005, pct),
    motionSlider(c, 'scale', 'Escala', .1, 4, .01, v => v.toFixed(2) + '×'), motionSlider(c, 'rot', 'Rotación', -180, 180, 1, v => Math.round(v) + '°'),
    motionSlider(c, 'opacity', 'Opacidad', 0, 1, .01, pct), ...stretchRows(c)];
}
function stretchRows(c) {
  if (c.type === 'video' || c.type === 'image') {
    const fr = k => (c.frame && c.frame[k]) ?? 1;
    const set = (k, v) => apply(x => { x.frame = { w: fr('w'), h: fr('h'), ...(x.frame || {}) }; x.frame[k] = v; });
    return [slider('Ancho del marco', .05, 3, .01, () => fr('w'), v => set('w', v), pct), slider('Alto del marco', .05, 3, .01, () => fr('h'), v => set('h', v), pct)];
  }
  if (c.type === 'text' || c.type === 'caption')
    return [slider('Estirar ancho', .2, 4, .01, () => c.sx ?? 1, v => apply(k => { k.sx = v; }), v => v.toFixed(2) + '×'), slider('Estirar alto', .2, 4, .01, () => c.sy ?? 1, v => apply(k => { k.sy = v; }), v => v.toFixed(2) + '×')];
  return [];
}
function fadeRows(c) {
  return [slider('Entrada', 0, 2, .05, () => c.fadeIn || 0, v => apply(k => { k.fadeIn = v; }), v => v.toFixed(1) + 's'), slider('Salida', 0, 2, .05, () => c.fadeOut || 0, v => apply(k => { k.fadeOut = v; }), v => v.toFixed(1) + 's')];
}
function transitionPicker(get, set) {
  const list = h('div', { class: 'tp-list' });
  const draw = q => list.replaceChildren(...groupedItems(TRANSITIONS, TRANSITION_CATEGORIES, q,
    t => h('button', { class: 'chip' + (get() === t.id ? ' on' : ''), 'data-id': t.id, 'aria-pressed': String(get() === t.id), onClick: () => set(t.id) }, t.label)));
  draw('');
  return h('div', { class: 'f nov', role: 'group', 'aria-label': 'Transición de entrada' }, searchBox('Buscar transición', draw),
    h('button', { class: 'chip' + (get() ? '' : ' on'), 'data-id': '', 'aria-pressed': String(!get()), onClick: () => set('') }, 'Ninguna'), list);
}
// "Transición de entrada": only on a video/image clip that starts where the previous clip of its track ends.
function transitionRows(c) {
  const prev = previousClip(S.p.clips, c, fps());
  if (!prev) return [];
  const type = () => (c.transIn && TRANSITION_TYPES.includes(c.transIn.type) ? c.transIn.type : '');
  const dur = () => c.transIn?.dur ?? TRANSITION_DEFAULT;
  const rows = [h('div', { class: 'sec' }, h('h4', {}, 'Transición de entrada')),
    transitionPicker(type, v => { change(() => { if (v) c.transIn = { type: v, dur: dur() }; else delete c.transIn; }); })];
  if (type()) {
    const max = Math.max(.2, Math.min(2, prev.dur / 2, c.dur / 2));
    rows.push(slider('Duración', .2, +max.toFixed(2), .05, () => clampDuration(dur(), prev, c) ?? .2,
      v => apply(k => { k.transIn = { type: type(), dur: v }; }), v => v.toFixed(2) + 's'),
      h('button', { class: 'btn sm mt', onClick: () => change(p => {
        const spec = { ...c.transIn };
        for (const k of eligibleClips(p.clips, c.track, fps())) k.transIn = { ...spec };
      }) }, 'Aplicar a todos los cortes'));
  }
  rows.push(h('p', { class: 'hint' }, 'El clip anterior se mantiene visible durante la transición; la duración total del video no cambia.'));
  return rows;
}
// "Efecto de sonido": one click adds a built-in effect where the text animation or transition starts.
const sfxChoice = {};
function sfxRows(c) {
  const suggested = sfxFor(c);
  if (!suggested) return [];
  const pick = () => sfxChoice[c.id] || suggested;
  return [h('div', { class: 'sec' }, h('h4', {}, 'Efecto de sonido')),
    select('Efecto', SFX_NAMES.map(k => [k, SFX_LABELS[k]]), pick, v => { sfxChoice[c.id] = v; }),
    h('button', { class: 'btn sm', onClick: () => addSoundEffect(c, pick()) }, 'Agregar sonido'),
    h('p', { class: 'hint' }, 'Se agrega en la pista de audio “Efectos”, al inicio del clip. Los sonidos se generan en tu PC.')];
}
// "Voltear" and "Modo de fusión" for video and image clips; each edit is one undo step.
function flipBlendRows(c) {
  const flip = key => v => change(() => { if (v) c[key] = true; else delete c[key]; });
  return [h('div', { class: 'sec' }, h('h4', {}, 'Voltear y fusión')),
    toggle('Voltear horizontal', () => c.flipH === true, flip('flipH')),
    toggle('Voltear vertical', () => c.flipV === true, flip('flipV')),
    select('Modo de fusión', BLEND_MODES.map(m => [m, BLEND_LABELS[m]]), () => blendOf(c), v => change(() => { if (v === 'normal') delete c.blend; else c.blend = v; })),
    h('p', { class: 'hint' }, 'El modo de fusión mezcla el clip con lo que hay debajo (Pantalla aclara, Multiplicar oscurece). Se ve igual al exportar.')];
}
function tabVideo(c) {
  const a = assetById(c.asset), box = h('div', {});
  box.append(chips([['fill', 'Llenar'], ['fit', 'Ajustar']], c.fit, v => { change(() => { c.fit = v; }); }),
    ...positionRows(c), ...keyframeRows(c), ...flipBlendRows(c), ...animRows(c), h('div', { class: 'sec' }, h('h4', {}, 'Recorte y encuadre')));
  const [W, H] = canvasDims(), fr = c.frame || {};
  box.append(h('div', { class: 'seg' },
    h('button', { class: 'btn sm', onClick: async () => { try { const r = await cropDialog(a, c.in + (Math.max(0, S.t - c.start)) * (c.speed || 1), (W * (fr.w ?? 1)) / (H * (fr.h ?? 1)), 'Elegí la zona que se verá'); change(() => { c.crop = r; c.keys = null; }); } catch (e) { /* cancelado */ } } }, icon('crop'), 'Recortar…'),
    c.crop ? h('button', { class: 'btn sm', onClick: () => change(() => { c.crop = null; }) }, 'Quitar recorte') : null,
    c.type === 'video' ? h('button', { class: 'btn sm', onClick: () => reframe('follow', c) }, icon('sparkle'), c.keys ? 'Repetir reencuadre IA' : 'Reencuadre IA') : null,
    c.type === 'video' ? h('button', { class: 'btn sm', title: 'Marcá a una persona o personaje y la cámara lo sigue, aunque cambie la escena', onClick: () => followSubject(c) }, icon('cursor'), 'Seguir a un sujeto…') : null,
    c.keys ? h('button', { class: 'btn sm', onClick: () => clearReframe(c) }, 'Quitar reencuadre') : null,
    c.type === 'video' ? h('button', { class: 'btn sm', title: 'Zoom corto en los gritos, risas y golpes del clip', onClick: () => autoZoom(c) }, icon('sparkle'), 'Zoom en momentos fuertes…') : null,
    h('button', { class: 'btn sm', onClick: () => autoPace(c) }, icon('sparkle'), 'Auto-ritmo…')));
  if (c.keys) box.append(h('p', { class: 'hint mt' }, '✓ Reencuadre automático activo: la cámara virtual sigue a la persona o al sujeto marcado.'));
  if (c.type === 'video') {
    const chromaSet = (key, value) => apply(x => {
      x.chroma = { enabled: false, color: '#00ff00', similarity: .12, blend: .08, ...(x.chroma || {}), [key]: value };
    });
    box.append(h('div', { class: 'sec' }, h('h4', {}, 'Fondo verde')),
      toggle('Quitar fondo verde', () => !!c.chroma?.enabled, v => chromaSet('enabled', v)),
      color('Color a quitar', () => c.chroma?.color || '#00ff00', v => chromaSet('color', v)),
      slider('Tolerancia', .01, .5, .005, () => c.chroma?.similarity ?? .12, v => chromaSet('similarity', v), v => v.toFixed(2)),
      slider('Suavidad del borde', 0, .5, .005, () => c.chroma?.blend ?? .08, v => chromaSet('blend', v), v => v.toFixed(2)),
      h('p', { class: 'hint' }, 'El verde se vuelve transparente y deja ver las pistas inferiores. Ajusta la tolerancia para limpiar el fondo y la suavidad para los bordes.'));
  }
  box.append(h('div', { class: 'sec' }, h('h4', {}, 'Fundidos')), ...fadeRows(c), ...transitionRows(c), ...sfxRows(c),
    h('button', { class: 'btn sm mt', onClick: () => change(() => { Object.assign(c, { x: .5, y: .5, scale: 1, rot: 0, opacity: 1, kf: null, crop: null, keys: null, frame: null, sx: 1, sy: 1, fadeIn: 0, fadeOut: 0 }); }) }, 'Restablecer transformación'));
  return box;
}
// ---------- velocidad: constante, rampa, al revés y estabilizar ----------
const SVG_NS = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attrs = {}) => { const e = document.createElementNS(SVG_NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
// A change of duration moves the keys that live on the clip's own timeline with it, as the speed slider does.
const rescaleKeys = (k, oldDur) => {
  if (!(oldDur > 0) || k.dur === oldDur) return;
  const f = k.dur / oldDur;
  if (k.volKeys) k.volKeys = k.volKeys.map(([t, level]) => [t * f, level]);
  if (k.kf) k.kf = scaleKfTime(k.kf, f);
};
function setRamp(c, preset) {
  change(() => {
    const oldDur = c.dur, cur = rampOf(c), span = cur ? cur.span : srcSpan(c);
    if (preset === 'none') { delete c.ramp; c.dur = Math.max(.1, span / (c.speed || 1)); }
    else { c.ramp = makeRamp(preset, span, preset === 'custom' && cur ? cur.points : undefined); c.dur = Math.max(.1, timelineDuration(span, c.ramp.points)); }
    rescaleKeys(c, oldDur);
  });
}
// Curve of the clip's ramp: speed (log scale, 0.1x to 10x) over the source range. Presets are drawn; Personalizada has draggable points.
function rampCurve(c) {
  const W = 240, H = 110, editable = rampOf(c).preset === 'custom';
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, class: 'ramp-curve', role: 'img', 'aria-label': 'Curva de velocidad del clip' });
  const info = h('p', { class: 'hint', 'aria-live': 'polite' });
  const setPoints = pts => apply(k => { const r = rampOf(k), od = k.dur; k.ramp = { preset: 'custom', points: pts, span: r.span }; k.dur = Math.max(.1, timelineDuration(r.span, pts)); rescaleKeys(k, od); });
  const readout = () => { const r = rampOf(c); info.textContent = `Dura ${c.dur.toFixed(2)} s para ${r.span.toFixed(2)} s del medio.` + (editable ? ' Tocá la curva para agregar un punto (hasta 6); doble toque en un punto lo quita.' : ''); };
  const at = ev => { const b = svg.getBoundingClientRect(); return [clamp((ev.clientX - b.left) / b.width, 0, 1), yToSpeed(clamp((ev.clientY - b.top) / b.height, 0, 1) * H, H)]; };
  const paint = () => {
    const pts = rampOf(c).points;
    svg.replaceChildren();
    for (const s of [.1, .5, 1, 2, 10]) {
      const y = speedToY(s, H);
      svg.append(svgEl('line', { x1: 0, x2: W, y1: y, y2: y, class: s === 1 ? 'ramp-one' : 'ramp-grid' }));
      const t = svgEl('text', { x: 3, y: Math.max(10, y - 2), class: 'ramp-label' }); t.textContent = s + '×'; svg.append(t);
    }
    svg.append(svgEl('path', { d: curvePath(pts, W, H), class: 'ramp-path', fill: 'none' }));
    if (!editable) return;
    pts.forEach(([u, s], i) => {
      const dot = svgEl('circle', { cx: u * W, cy: speedToY(s, H), r: 6, class: 'ramp-dot', tabindex: 0, role: 'slider', 'aria-label': `Punto ${i + 1}: ${s.toFixed(2)}×`, 'aria-valuenow': s.toFixed(2) });
      const edge = i === 0 || i === pts.length - 1;
      dot.addEventListener('pointerdown', e => {
        e.preventDefault(); e.stopPropagation();
        const move = ev => { const [nu, ns] = at(ev); setPoints(movePoint(rampOf(c).points, i, nu, ns)); paint(); readout(); };
        const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
        window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
      });
      dot.addEventListener('dblclick', e => { e.stopPropagation(); if (!edge) { setPoints(removePoint(rampOf(c).points, i)); paint(); readout(); } });
      dot.addEventListener('keydown', e => {
        const step = e.key === 'ArrowUp' ? 1.1 : e.key === 'ArrowDown' ? 1 / 1.1 : 1, dx = e.key === 'ArrowRight' ? .02 : e.key === 'ArrowLeft' ? -.02 : 0;
        if (e.key === 'Delete' && !edge) { e.preventDefault(); setPoints(removePoint(rampOf(c).points, i)); paint(); readout(); return; }
        if (step === 1 && !dx) return;
        e.preventDefault(); setPoints(movePoint(rampOf(c).points, i, u + dx, s * step)); paint(); readout();
        const next = svg.querySelectorAll('.ramp-dot')[i]; if (next) next.focus();
      });
      svg.append(dot);
    });
  };
  if (editable) svg.addEventListener('pointerdown', e => {
    if (e.target.classList && e.target.classList.contains('ramp-dot')) return;
    const [u, s] = at(e), pts = rampOf(c).points;
    if (pts.length >= 6) return toast('La curva admite hasta 6 puntos.');
    setPoints(addPoint(pts, u, s)); paint(); readout();
  });
  paint(); readout();
  return h('div', { class: 'ramp-box' }, svg, info);
}
function derivedRows(c) {
  const lock = (S.assets && (assetById(c.asset) || {}).missing) ? 'El archivo del medio ya no existe.' : null;
  const reversed = derivedKind(c) === 'reverse', stabilized = derivedKind(c) === 'stabilize';
  const rows = [h('div', { class: 'sec' }, h('h4', {}, 'Dirección')),
    h('button', { class: 'btn sm', disabled: lock, title: lock, onClick: () => reverseClip(c) }, reversed ? 'Volver al sentido original' : 'Reproducir al revés'),
    h('p', { class: 'hint mt' }, 'Crea una copia invertida del tramo que usa el clip (también el audio) y el clip pasa a usarla. Se puede deshacer.')];
  if (c.type === 'video') rows.push(h('div', { class: 'sec' }, h('h4', {}, 'Estabilizar')),
    select('Nivel', STABILIZE_LEVELS, () => S.settings.stabilize || 'normal', v => { S.settings.stabilize = v; saveSettings(); }),
    h('button', { class: 'btn sm', disabled: lock, title: lock, onClick: () => stabilizeClip(c, S.settings.stabilize || 'normal') }, stabilized ? 'Quitar estabilización' : 'Estabilizar'),
    h('p', { class: 'hint mt' }, 'Crea una copia más firme del tramo del clip con menos temblor de cámara y el clip pasa a usarla. Puede tardar un rato; se puede cancelar.'));
  return rows;
}
function tabSpeed(c) {
  const ramp = rampOf(c);
  const set = v => apply(k => { const oldDur = k.dur, span = srcSpan(k); k.speed = v; k.dur = Math.max(.1, span / v); if (k.volKeys && oldDur > 0) k.volKeys = k.volKeys.map(([t, level]) => [t * k.dur / oldDur, level]); if (k.kf && oldDur > 0) k.kf = scaleKfTime(k.kf, k.dur / oldDur); });
  const box = h('div', {});
  if (c.type === 'video') box.append(h('div', { class: 'sec' }, h('h4', {}, 'Rampa de velocidad')),
    select('Rampa de velocidad', [['none', PRESET_LABELS.none], ...PRESET_IDS.map(k => [k, PRESET_LABELS[k]]), ['custom', PRESET_LABELS.custom]], () => ramp ? ramp.preset : 'none', v => setRamp(c, v)));
  if (ramp && c.type === 'video') box.append(rampCurve(c), h('p', { class: 'hint' }, 'La rampa reemplaza la velocidad constante. La duración del clip sigue la curva y el audio la acompaña.'));
  else if (ramp) box.append(h('p', { class: 'hint' }, 'Este clip sigue una rampa de velocidad. Se edita en el clip de video.'));
  else box.append(h('div', { class: 'sec' }, h('h4', {}, 'Velocidad constante')), slider('Velocidad', .25, 4, .05, () => c.speed || 1, set, v => v.toFixed(2) + '×'),
    h('div', { class: 'seg' }, [.5, .75, 1, 1.25, 1.5, 2, 3].map(v => h('button', { class: 'chip' + ((c.speed || 1) === v ? ' on' : ''), onClick: () => { change(() => { const span = srcSpan(c), oldDur = c.dur; c.speed = v; c.dur = Math.max(.1, span / v); if (c.kf && oldDur > 0) c.kf = scaleKfTime(c.kf, c.dur / oldDur); }); } }, v + '×'))),
    h('p', { class: 'hint mt' }, 'La duración del clip se ajusta sola. El audio también cambia de velocidad.'));
  box.append(...derivedRows(c));
  return box;
}
function tabLook(c) {
  c.fx = c.fx || {};
  const f = c.fx, set = (k, v) => apply(x => { x.fx = { ...x.fx, [k]: v }; });
  const vs = vfxSpec(c), vdef = vs && VFX.find(v => v.id === vs.type);
  return h('div', {}, h('div', { class: 'seg', style: { marginBottom: '12px' } }, FILTERS.filter(f => f.cat === 'featured').map(l => h('button', { class: 'chip', onClick: () => change(() => { c.fx = { ...l.fx }; }) }, l.label))),
    h('p', { class: 'hint' }, 'Más filtros en la pestaña Filtros de la biblioteca.'),
    slider('Brillo', -.5, .5, .01, () => f.bright || 0, v => set('bright', v), v => v.toFixed(2)), slider('Contraste', .4, 2, .01, () => f.contrast ?? 1, v => set('contrast', v)),
    slider('Saturación', 0, 2.5, .01, () => f.sat ?? 1, v => set('sat', v)), slider('Temperatura', -1, 1, .01, () => f.warm || 0, v => set('warm', v)),
    slider('Desenfoque', 0, 4, .05, () => f.blur || 0, v => set('blur', v)), toggle('Blanco y negro', () => !!f.gray, v => set('gray', v ? 1 : 0)),
    toggle('Viñeta (solo al exportar)', () => !!f.vignette, v => set('vignette', v ? 1 : 0)),
    slider('Matiz', -180, 180, 1, () => f.hue || 0, v => set('hue', v), v => v.toFixed(0) + '°'), slider('Sepia', 0, 1, .01, () => f.sepia || 0, v => set('sepia', v)),
    slider('Nitidez (solo al exportar)', 0, 3, .05, () => f.sharpen || 0, v => set('sharpen', v)), slider('Grano (solo al exportar)', 0, 60, 1, () => f.grain || 0, v => set('grain', v), v => v.toFixed(0)),
    h('div', { class: 'sec' }, h('h4', {}, 'Efecto')),
    vdef ? h('p', { class: 'hint' }, `Efecto aplicado: ${vdef.label}`) : h('p', { class: 'hint' }, 'Sin efecto. Elegí uno en la pestaña Efectos de la biblioteca.'),
    vdef && !vdef.noAmount ? slider('Intensidad', 0, 1, .01, () => vfxSpec(c)?.amount ?? .5, v => apply(x => { if (x.vfx) x.vfx = { ...x.vfx, amount: v }; }), pct) : null,
    vdef ? h('button', { class: 'btn sm mt', onClick: () => change(() => { delete c.vfx; }) }, 'Quitar efecto') : null);
}
// ---------- audio ----------
let audioSub = 'basic';
const AUDIO_NOTE = 'Los tratamientos y efectos se escuchan en la vista previa de 15 s y en la exportación.';
const setAudio = (k, patch) => { k.audio = { ...(k.audio || {}), ...patch }; };
function addVolumeKey(c) {
  change(() => {
    const t = Math.max(0, Math.min(c.dur, S.t - c.start));
    const keys = (c.volKeys || []).map(k => [...k]);
    const valueAt = time => {
      if (!keys.length) return c.vol ?? 1;
      const sorted = [...keys].sort((a, b) => a[0] - b[0]);
      const right = sorted.findIndex(k => k[0] >= time);
      if (right < 0) return sorted.at(-1)[1];
      if (right === 0) return sorted[0][1];
      const [ta, va] = sorted[right - 1], [tb, vb] = sorted[right];
      return va + (vb - va) * ((time - ta) / Math.max(.001, tb - ta));
    };
    if (!keys.length) keys.push([0, c.vol ?? 1], [c.dur, c.vol ?? 1]);
    const existing = keys.findIndex(k => Math.abs(k[0] - t) < .03);
    if (existing >= 0) keys[existing] = [t, valueAt(t)]; else keys.push([t, valueAt(t)]);
    c.volKeys = keys.sort((a, b) => a[0] - b[0]);
  });
}
function jumpToVolumeKey(c, dir) {
  const times = (c.volKeys || []).map(k => c.start + k[0]).sort((a, b) => a - b), eps = .02;
  const target = dir < 0 ? [...times].reverse().find(t => t < S.t - eps) : times.find(t => t > S.t + eps);
  if (target != null) seek(target);
}
function volumeSection(c) {
  const db = h('input', { type: 'text', class: 'db-field', inputmode: 'decimal', value: formatDb(c.vol ?? 1), 'aria-label': 'Nivel de volumen en dB', onChange: e => {
    const v = parseDb(e.target.value);
    if (v == null) { e.target.value = formatDb(c.vol ?? 1); return; }
    change(() => { c.vol = v; });
  } });
  const range = h('input', { type: 'range', class: 'db-range', min: 0, max: 1, step: .001, value: volToSlider(c.vol ?? 1), 'aria-label': 'Nivel de volumen', onInput: e => {
    let v = sliderToVol(+e.target.value);
    if (Math.abs(linearToDb(v)) < .4) v = 1;                    // magnet at 0 dB
    apply(k => { k.vol = v; }); db.value = formatDb(v);
  } });
  const marks = h('div', { class: 'db-marks', 'aria-hidden': 'true' }, h('span', { style: { left: '0%' } }, '−∞'),
    MARKS.map(m => h('span', { style: { left: (dbToSlider(m) * 100) + '%' } }, (m > 0 ? '+' : m < 0 ? '−' : '') + Math.abs(m))));
  const hasKeys = !!(c.volKeys && c.volKeys.length);
  return h('div', {}, h('div', { class: 'sec' }, h('h4', {}, 'Nivel de volumen')),
    h('div', { class: 'db-row' }, range, db, h('span', { class: 'unit' }, 'dB')), marks,
    h('div', { class: 'kf-row' },
      h('button', { class: 'btn sm', title: 'Punto anterior', 'aria-label': 'Punto anterior', disabled: hasKeys ? null : true, onClick: () => jumpToVolumeKey(c, -1) }, '‹'),
      h('button', { class: 'btn sm', onClick: () => addVolumeKey(c) }, '◆ Agregar punto en el cursor'),
      h('button', { class: 'btn sm', title: 'Punto siguiente', 'aria-label': 'Punto siguiente', disabled: hasKeys ? null : true, onClick: () => jumpToVolumeKey(c, 1) }, '›')));
}
function fadeSection(c) {
  const cell = (label, key) => {
    const input = h('input', { type: 'number', min: 0, max: +c.dur.toFixed(2), step: .1, value: (c[key] || 0).toFixed(1), onChange: e => {
      let v = parseFloat(String(e.target.value).replace(',', '.'));
      if (!Number.isFinite(v)) v = 0;
      change(() => { c[key] = +Math.min(Math.max(0, v), c.dur).toFixed(2); });
    } });
    return h('div', { class: 'fade-cell' }, labelFor(label, input), h('div', { class: 'with-unit' }, input, h('span', {}, 's')));
  };
  const pts = fadeCurve(c.dur, c.fadeIn, c.fadeOut).map(([t, g]) => `${(t / Math.max(.001, c.dur) * 100).toFixed(2)},${(28 - g * 26).toFixed(2)}`);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'fade-curve'); svg.setAttribute('viewBox', '0 0 100 30'); svg.setAttribute('preserveAspectRatio', 'none'); svg.setAttribute('aria-label', 'Curva de los fundidos');
  svg.innerHTML = `<polygon points="0,30 ${pts.join(' ')} 100,30" class="fill"/><polyline points="${pts.join(' ')}" class="line"/>`;
  return h('div', {}, h('div', { class: 'sec' }, h('h4', {}, 'Fundidos')), svg,
    h('div', { class: 'fade-grid' }, cell('Fundido de entrada', 'fadeIn'), cell('Fundido de salida', 'fadeOut')));
}
function audioBasic(c) {
  const a = cleanAudio(c.audio);
  return h('div', {}, volumeSection(c), fadeSection(c),
    h('div', { class: 'sec' }, h('h4', {}, 'Velocidad y silencio')),
    toggle('Cambiar el tono con la velocidad', () => a.pitchWithSpeed, v => apply(k => setAudio(k, { pitchWithSpeed: v }))),
    toggle('Silenciar este clip', () => !!c.mute, v => apply(k => { k.mute = v; })),
    ...(c.type === 'audio' ? [toggle('Bajar durante la voz', () => !!c.duck, v => apply(k => { k.duck = v; }))] : []),
    h('p', { class: 'hint' }, 'Arrastra los puntos de la línea de volumen para automatizarlo. Rango de −∞ a +6 dB. En la exportación, “Bajar durante la voz” usa el audio de los otros clips como referencia. “Cambiar el tono con la velocidad” suena como una cinta: más rápido es más agudo.'),
    c.type === 'video' ? h('button', { class: 'btn sm', onClick: () => removeSilences(c) }, icon('sparkle'), 'Quitar silencios') : null,
    c.type === 'video' ? h('button', { class: 'btn sm', onClick: () => removeRetakes(c) }, icon('scissors'), 'Quitar tomas repetidas') : null);
}
function audioEffects(c) {
  const a = cleanAudio(c.audio);
  return h('div', {}, h('div', { class: 'sec' }, h('h4', {}, 'Tratamientos')),
    h('button', { class: 'btn sm', 'data-act': 'clean-voice', onClick: () => cleanVoice() }, icon('mic'), 'Limpiar voz (los tres de una)'),
    ...TREATMENTS.map(([key, label]) => toggle(label, () => a[key], v => apply(k => setAudio(k, { [key]: v })))),
    h('div', { class: 'sec' }, h('h4', {}, 'Efecto')),
    select('Efecto', EFFECTS.map(([id, label]) => [id, label]), () => a.effect, v => change(() => setAudio(c, { effect: v }))),
    effectUsesAmount(a.effect) ? slider('Intensidad', 0, 1, .01, () => a.amount, v => apply(k => setAudio(k, { amount: v })), pct) : null,
    h('p', { class: 'hint' }, AUDIO_NOTE),
    beatRows(c));
}
// "Ritmo": detects the beats of the clip's media, marks them on the clip and adds them to the timeline snapping.
function beatRows(c) {
  const asset = assetById(c.asset), usable = asset && asset.has_audio;
  const data = usable ? beatsFor(c.asset) : null;
  let info = null;
  if (c.beats === true && usable) {
    if (beatsPending(c.asset) || !data) info = 'Buscando los pulsos…';
    else if (data.error) info = data.error;
    else if (!data.bpm) info = 'No se encontró un ritmo claro en este audio.';
    else info = `${Math.round(data.bpm)} BPM · ${data.beats.length} pulsos`;
  }
  return h('div', {}, h('div', { class: 'sec' }, h('h4', {}, 'Ritmo')),
    usable ? toggle('Ritmo', () => c.beats === true, v => change(() => { c.beats = v; })) : h('p', { class: 'hint' }, 'Este medio no tiene audio.'),
    info ? h('p', { class: 'beat-info', 'aria-live': 'polite' }, info) : null,
    h('p', { class: 'hint' }, 'Encuentra los pulsos de la canción, los marca en su clip y hace que los cortes se ajusten a ellos.'));
}
function tabAudio(c) {
  const subs = [['basic', 'Básico'], ['fx', 'Efectos de audio']];
  return h('div', {}, h('div', { class: 'seg subtabs', role: 'tablist' }, subs.map(([k, l]) =>
    h('button', { class: 'chip' + (audioSub === k ? ' on' : ''), role: 'tab', 'aria-selected': String(audioSub === k), onClick: () => { audioSub = k; renderInspector(); } }, l))),
    audioSub === 'fx' ? audioEffects(c) : audioBasic(c));
}
function tabText(c) {
  const t = c.text, set = (k, v) => apply(x => { x.text[k] = v; });
  return h('div', {}, h('textarea', { onInput: e => set('content', e.target.value) }, t.content), h('div', { style: { height: '10px' } }),
    select('Fuente', fontOptions(FONTS), () => t.font, v => set('font', v)), slider('Tamaño', .02, .2, .002, () => t.size, v => set('size', v), v => (v * 100).toFixed(1)),
    color('Color', () => t.color, v => set('color', v)), toggle('Negrita', () => t.bold !== false, v => set('bold', v)), toggle('Cursiva', () => !!t.italic, v => set('italic', v)), toggle('MAYÚSCULAS', () => !!t.upper, v => set('upper', v)),
    color('Contorno', () => t.stroke || '#000000', v => set('stroke', v)), slider('Grosor', 0, .25, .005, () => t.strokeW || 0, v => set('strokeW', v)),
    color('Fondo', () => t.bg || '#000000', v => set('bg', v)), slider('Op. fondo', 0, 1, .01, () => t.bgOpacity || 0, v => set('bgOpacity', v), pct),
    slider('Sombra', 0, .15, .005, () => t.shadow || 0, v => set('shadow', v)), select('Animación', [['none', 'Ninguna'], ['pop', 'Pop'], ['fade', 'Aparecer'], ['bounce', 'Rebote'], ['slide', 'Subir'], ['zoom', 'Zoom'], ['blur', 'Desenfoque'], ['typewriter', 'Letra por letra']], () => t.anim || 'none', v => set('anim', v)), ...animRows(c), ...sfxRows(c));
}
function tabCaption(c) {
  const ta = h('textarea', { onChange: e => {
    const words = e.target.value.trim().split(/\s+/).filter(Boolean), old = c.caption.words;
    change(() => { c.caption.words = words.map((w, i) => words.length === old.length ? [w, old[i][1], old[i][2]] : [w, +(i * c.dur / words.length).toFixed(3), +((i + 1) * c.dur / words.length).toFixed(3)]); });
  } }, c.caption.words.map(w => w[0]).join(' '));
  return h('div', {}, h('p', { class: 'hint' }, 'Corregí el texto de esta línea. El estilo (colores, fuente) se cambia en la pestaña Estilo y vale para todos.'), ta, h('div', { style: { height: '10px' } }), ...positionRows(c).slice(0, 3));
}
function tabShape(c) {
  const s = c.shape, set = (k, v) => apply(x => { x.shape[k] = v; });
  const kind = kindOf(s), setKind = v => { apply(x => { if (v === 'rect') delete x.shape.kind; else x.shape.kind = v; }); renderInspector(); };
  return h('div', {}, select('Forma', SHAPE_KINDS.map(k => [k.id, k.label]), () => kindOf(s), setKind), color('Color', () => s.color, v => set('color', v)),
    ...(hasStroke(kind) ? [slider('Grosor', .02, .5, .01, () => s.stroke ?? DEFAULT_STROKE, v => set('stroke', v), pct)] : []), slider('Ancho', .02, 1, .005, () => s.w, v => set('w', v), pct), slider('Alto', .005, 1, .005, () => s.h, v => set('h', v), pct), ...positionRows(c).slice(0, 2), slider('Opacidad', 0, 1, .01, () => c.opacity ?? 1, v => apply(k => { k.opacity = v; }), pct));
}

// ---------- panel principal ----------
function projectPanel() {
  const p = S.p;
  return h('div', { class: 'pb' }, h('div', { class: 'empty', style: { height: 'auto', padding: '10px 0 22px' } }, h('div', { class: 'ico' }, icon('film2')), h('h3', {}, 'Aquí está vacío'), h('span', { class: 'small' }, 'Seleccioná un clip en la línea de tiempo para editarlo'),
    h('div', { class: 'seg', style: { justifyContent: 'center' } }, [['subs', 'Captions'], ['ai', 'IA'], ['fx', 'Look'], ['text', 'Texto'], ['tpl', 'Fondo']].map(([k, l]) => h('button', { class: 'chip', onClick: () => emit('goto-tab', { tab: k }) }, l)))),
    h('div', { class: 'sec' }, h('h4', {}, 'Proyecto')),
    row('Nombre', h('input', { type: 'text', value: p.name || '', onChange: e => change(x => { x.name = e.target.value; }) })),
    select('Formato', Object.keys(ASPECTS), () => p.aspect, v => change(x => { x.aspect = v; })), color('Fondo', () => p.bg, v => { p.bg = v; touch('inspector'); }),
    select('FPS', [24, 30, 60], () => p.fps, v => change(x => { x.fps = +v; })));
}
const TABS = {
  video: [['video', 'Vídeo'], ['speed', 'Velocidad'], ['look', 'Look'], ['audio', 'Audio']], image: [['video', 'Imagen'], ['look', 'Look']], audio: [['audio', 'Audio'], ['speed', 'Velocidad']],
  text: [['text', 'Texto'], ['pos', 'Posición']], caption: [['cap', 'Línea'], ['style', 'Estilo']], shape: [['shape', 'Forma']],
};
export function renderInspector() {
  root.replaceChildren();
  if (!S.p) return;
  const c = selClip();
  if (!c) { root.append(projectPanel()); hydrate(root); return; }
  const tabs = TABS[c.type], cur = (tab[c.type] && tabs.some(t => t[0] === tab[c.type])) ? tab[c.type] : tabs[0][0];
  const body = h('div', { class: 'pb' });
  const fn = { video: tabVideo, speed: tabSpeed, look: tabLook, audio: tabAudio, text: tabText, pos: x => h('div', {}, ...positionRows(x), ...keyframeRows(x)), cap: tabCaption, style: () => captionControls(renderInspector), shape: tabShape }[cur];
  body.append(fn(c));
  const many = selectedIds().length;
  if (many > 1) root.append(h('div', { class: 'multi-note' }, `${many} clips seleccionados`));
  root.append(h('div', { class: 'tabs' }, tabs.map(([k, l]) => h('button', { class: k === cur ? 'on' : '', onClick: () => { tab[c.type] = k; renderInspector(); } }, l))), body);
  hydrate(root);
}
on('select', renderInspector);
// The diamonds and sliders follow the playhead while it is parked or scrubbed (not during playback: that would rebuild the panel every frame).
let kfRefresh = 0;
const refreshForKeys = () => { const c = selClip(); if (!c || S.playing || !keyable(c) || !hasKf(c)) return; cancelAnimationFrame(kfRefresh); kfRefresh = requestAnimationFrame(renderInspector); };
on('time', refreshForKeys); on('play', refreshForKeys);
on('assets', () => { if (selClip()) renderInspector(); });
on('inspect-refresh', renderInspector);
on('project', d => { if (d.src !== 'inspector' && d.src !== 'timeline' && d.src !== 'preview') renderInspector(); else if (d.src === 'timeline' && selClip()) { /* sin reconstruir mientras se arrastra */ } });
