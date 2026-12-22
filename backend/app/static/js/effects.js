// Pure catalogues and math for "Filtros" (clip.fx) and "Efectos" (clip.vfx = {type, amount}). No DOM, no store.
// The formulas of vfxState mirror _vfx_parts in timeline_render.py so the editor preview follows what FFmpeg renders.

export const normalizeText = s => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

// Items grouped by category (in category order) whose Spanish label contains the query; empty groups are dropped.
export function groupByCategory(items, categories, query = '') {
  const q = normalizeText(query);
  return categories.map(([id, label]) => ({ id, label, items: items.filter(i => i.cat === id && (!q || normalizeText(i.label).includes(q))) }))
    .filter(g => g.items.length);
}

// ---------- Filtros ----------
export const FILTER_CATEGORIES = [['featured', 'Destacado'], ['portrait', 'Retrato'], ['landscape', 'Paisaje'], ['film', 'Película'], ['retro', 'Retro'],
  ['bw', 'Blanco y negro'], ['cold', 'Frío'], ['warm', 'Cálido'], ['night', 'Noche'], ['food', 'Comida']];
const F = (id, label, cat, fx) => ({ id, label, cat, fx });
export const FILTERS = [
  F('none', 'Original', 'featured', {}), F('vivid', 'Vivo', 'featured', { sat: 1.4, contrast: 1.1 }), F('pop', 'Pop', 'featured', { sat: 1.7, contrast: 1.15, bright: .03 }),
  F('dark', 'Oscuro', 'featured', { bright: -.15, contrast: 1.2 }), F('soft', 'Suave', 'featured', { blur: .25, bright: .04, sat: 1.1 }), F('clear', 'Nítido', 'featured', { sharpen: 1, contrast: 1.08 }),
  F('skin', 'Piel suave', 'portrait', { blur: .12, bright: .04, warm: .2, sat: 1.05 }), F('glow', 'Brillo sutil', 'portrait', { bright: .06, contrast: .92, sat: 1.1, blur: .1 }),
  F('rosy', 'Rosado', 'portrait', { warm: .3, tint: .3, bright: .04 }), F('porcelain', 'Porcelana', 'portrait', { bright: .08, contrast: .9, sat: .85 }),
  F('studio', 'Estudio', 'portrait', { contrast: 1.1, sat: .95, sharpen: .6 }),
  F('green', 'Verde vivo', 'landscape', { sat: 1.5, contrast: 1.1, tint: -.3 }), F('sky', 'Cielo azul', 'landscape', { warm: -.3, sat: 1.35, contrast: 1.1 }),
  F('relief', 'Relieve', 'landscape', { contrast: 1.3, sat: 1.3, sharpen: 1.2 }), F('autumn', 'Otoño', 'landscape', { warm: .7, sat: 1.3, hue: -8 }),
  F('mist', 'Neblina', 'landscape', { bright: .06, contrast: .8, sat: .85, blur: .1 }),
  F('cine', 'Cine', 'film', { contrast: 1.2, sat: .85, bright: -.04, vignette: 1 }), F('teal', 'Naranja y turquesa', 'film', { contrast: 1.15, sat: 1.2, warm: .3, hue: -10 }),
  F('drama', 'Dramático', 'film', { contrast: 1.4, sat: .8, bright: -.06, vignette: 1 }), F('matte', 'Mate', 'film', { contrast: .85, bright: .05, sat: .85 }),
  F('epic', 'Épico', 'film', { contrast: 1.25, sat: 1.1, warm: .2, vignette: 1 }),
  F('sepia', 'Sepia', 'retro', { sepia: 1 }), F('vintage', 'Vintage', 'retro', { sepia: .5, contrast: .9, sat: .8, vignette: 1 }),
  F('instant', 'Instantánea', 'retro', { warm: .3, contrast: .9, bright: .06, sat: 1.1 }), F('faded', 'Desvaído', 'retro', { contrast: .8, bright: .08, sat: .7 }),
  F('seventies', 'Años 70', 'retro', { warm: .5, sat: 1.2, sepia: .25, grain: 10 }),
  F('bw', 'Blanco y negro', 'bw', { gray: 1, contrast: 1.15 }), F('noir', 'Noir', 'bw', { gray: 1, contrast: 1.5, bright: -.05, vignette: 1 }),
  F('silver', 'Plata', 'bw', { gray: 1, contrast: .9, bright: .06 }), F('graysoft', 'Gris suave', 'bw', { gray: 1, contrast: .85, blur: .1 }),
  F('graygrain', 'Gris con grano', 'bw', { gray: 1, contrast: 1.2, grain: 18 }),
  F('cool', 'Frío', 'cold', { warm: -.6 }), F('ice', 'Hielo', 'cold', { warm: -.8, bright: .06, sat: .9 }),
  F('winter', 'Invierno', 'cold', { warm: -.5, contrast: 1.1, bright: .04 }), F('ocean', 'Océano', 'cold', { warm: -.4, sat: 1.3, hue: 6 }),
  F('warm', 'Cálido', 'warm', { warm: .6, sat: 1.1 }), F('sunset', 'Atardecer', 'warm', { warm: .8, sat: 1.3, contrast: 1.1 }),
  F('golden', 'Hora dorada', 'warm', { warm: .6, bright: .05, sat: 1.2, sepia: .15 }), F('amber', 'Ámbar', 'warm', { warm: .9, sepia: .3 }),
  F('night', 'Noche', 'night', { bright: -.2, warm: -.3, contrast: 1.2 }), F('neon', 'Neón', 'night', { sat: 1.8, contrast: 1.3, bright: -.1, hue: 20 }),
  F('moon', 'Luz de luna', 'night', { warm: -.6, bright: -.12, sat: .7 }), F('cyber', 'Ciberpunk', 'night', { sat: 1.6, contrast: 1.3, tint: .5, warm: -.2 }),
  F('tasty', 'Apetitoso', 'food', { warm: .3, sat: 1.4, contrast: 1.1 }), F('fresh', 'Fresco', 'food', { sat: 1.3, bright: .05, tint: -.2 }),
  F('cozy', 'Acogedor', 'food', { warm: .5, bright: .03, contrast: 1.05 }),
];

// ---------- Efectos ----------
export const VFX_CATEGORIES = [['move', 'Movimiento'], ['distort', 'Distorsión'], ['light', 'Luz'], ['retro', 'Retro']];
export const VFX_DEFAULT_AMOUNT = 0.5;
const V = (id, label, cat, noAmount = false) => ({ id, label, cat, css: 'vfx-' + id, noAmount });
export const VFX = [
  V('shake', 'Temblor', 'move'), V('pulse', 'Latido', 'move'), V('zoomin', 'Acercamiento lento', 'move'), V('zoomout', 'Alejamiento lento', 'move'), V('sway', 'Vaivén', 'move'),
  V('glitch', 'Falla digital', 'distort'), V('pixelate', 'Pixelado', 'distort'), V('mirror', 'Espejo', 'distort', true), V('blurpulse', 'Desenfoque pulsante', 'distort'),
  V('chroma', 'Aberración de color', 'distort'), V('invert', 'Inversión intermitente', 'distort'),
  V('flash', 'Destello', 'light'), V('leak', 'Fuga de luz', 'light'), V('breathe', 'Respiración de luz', 'light'), V('dream', 'Ensueño', 'light'), V('strobe', 'Estroboscopio', 'light'),
  V('vhs', 'Cinta VHS', 'retro'), V('grain', 'Grano de película', 'retro'), V('oldfilm', 'Cine antiguo', 'retro'), V('vpulse', 'Viñeta pulsante', 'retro'), V('bwflicker', 'Parpadeo B/N', 'retro'),
];
export const VFX_TYPES = VFX.map(v => v.id);

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

// The clip's effect as {type, amount 0-1} or null when it has none / it is invalid.
export function vfxSpec(clip) {
  const s = clip && clip.vfx;
  if (!s || typeof s !== 'object' || !VFX_TYPES.includes(s.type)) return null;
  const a = typeof s.amount === 'number' && Number.isFinite(s.amount) ? clamp(s.amount, 0, 1) : VFX_DEFAULT_AMOUNT;
  return { type: s.type, amount: a };
}

// Preview state of an effect `t` seconds into a clip of `dur` seconds.
// scale: layer zoom; tx/ty: layer offset in canvas widths/heights; blur: gaussian blur as a fraction of the canvas height;
// filter: extra CSS filter functions; k: 0-1 strength for the CSS overlays (grain, scanlines, vignette) of effects.css.
export function vfxState(type, a, t, dur) {
  const s = { scale: 1, tx: 0, ty: 0, blur: 0, filter: '', k: 0 };
  const sin = Math.sin, wave = x => .5 + .5 * sin(x);
  switch (type) {
    case 'shake': Object.assign(s, { scale: 1 + .1 * a, tx: .03 * a * sin(37 * t), ty: .02 * a * Math.cos(43 * t) }); break;
    case 'pulse': s.scale = 1 + .12 * a * sin(Math.PI * 1.2 * t) ** 2; break;
    case 'zoomin': s.scale = 1 + .3 * a * Math.min(1, t / dur); break;
    case 'zoomout': s.scale = 1 + .3 * a * (1 - Math.min(1, t / dur)); break;
    case 'sway': Object.assign(s, { scale: 1 + .08 * a, tx: .035 * a * sin(1.8 * t) }); break;
    case 'glitch': if (sin(t * 17) * sin(t * 5.3) > .55) s.filter = 'hue-rotate(70deg) saturate(2) contrast(1.2)'; break;
    case 'pixelate': s.blur = .002 + .004 * a; s.filter = 'contrast(1.25) saturate(1.2)'; break;
    case 'mirror': s.k = 1; break;
    case 'blurpulse': if (t % 1.2 < .6) s.blur = .002 + .014 * a; break;
    case 'chroma': s.filter = `saturate(${(1 + .4 * a).toFixed(3)}) contrast(1.05)`; break;
    case 'invert': if (sin(t * 9) > .95 - .4 * a) s.filter = 'invert(1)'; break;
    case 'flash': s.filter = `brightness(${(1 + 4 * .9 * a * Math.max(0, sin(Math.PI * 1.5 * t)) ** 16).toFixed(3)})`; break;
    case 'leak': { const w = wave(1.3 * t); s.filter = `sepia(${(.5 * a * w).toFixed(3)}) saturate(${(1 + .5 * a * w).toFixed(3)}) brightness(${(1 + .5 * .12 * a * wave(2.1 * t)).toFixed(3)})`; break; }
    case 'breathe': s.filter = `brightness(${(1 + .08 * a * sin(2 * t)).toFixed(3)}) contrast(${(1 + .15 * a * sin(2 * t)).toFixed(3)})`; break;
    case 'dream': s.blur = .002 + .006 * a; s.filter = `brightness(${(1 + .05 * a).toFixed(3)}) saturate(${(1 + .3 * a).toFixed(3)})`; break;
    case 'strobe': if (t % .25 < .05) s.filter = `brightness(${(1 + 2 * .7 * a).toFixed(3)})`; break;
    case 'vhs': s.filter = 'saturate(1.25) contrast(1.05)'; s.k = .1 + .25 * a; break;
    case 'grain': s.k = a; break;
    case 'oldfilm': s.filter = `sepia(1) brightness(${(1 + .06 * a * (sin(t * 91) * 2)).toFixed(3)})`; s.k = a; break;
    case 'vpulse': s.k = a * wave(3 * t); break;
    case 'bwflicker': if (t % .6 < .3) s.filter = `grayscale(${a.toFixed(3)})`; break;
    default: break;
  }
  return s;
}
